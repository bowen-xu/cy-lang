"""Metadata and pure AST predicates for the dynamic runtime cleanup stack."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstType,
    HirCrefType,
    HirDel,
    HirDictLiteral,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirFuncType,
    HirIf,
    HirIsinstance,
    HirListLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirPrimitiveType,
    HirRaise,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStatement,
    HirSubscript,
    HirTry,
    HirTupleLiteral,
    HirType,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirUrefType,
    HirVarDecl,
    HirVrefExpr,
    HirVrefType,
    HirWhile,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_models import CleanupKind
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "DynamicCleanupPushPayload",
    "field_assigned_local_names",
    "function_has_ref_deref_assignment",
    "function_needs_dynamic_cleanup",
    "subscript_assigned_local_names",
]


@dataclass(frozen=True, slots=True)
class DynamicCleanupPushPayload:
    """Describe the object address, type, and release contract pushed onto the runtime cleanup stack."""

    ptr_var: MirVar
    kind: CleanupKind
    hir_type: HirType | None
    class_name: str | None = None
    owns_heap: bool = False
    guarded_elements: bool = False
    guarded_fields: bool = False
    callable_abi: str | None = None
    callable_storage_abi: CallableStorageAbi | None = None
    tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


def _expr_may_create_temporary(expr: HirExpression | None) -> bool:
    """Determine whether an expression tree may construct temporaries requiring scope tracking."""

    if expr is None:
        return False
    if isinstance(
        expr,
        (
            HirCall,
            HirListLiteral,
            HirDictLiteral,
            HirSetLiteral,
            HirTupleLiteral,
            HirArrayConsExpr,
            HirNewExpr,
        ),
    ):
        return True
    if isinstance(expr, HirVrefExpr):
        return _expr_may_create_temporary(expr.target)
    if isinstance(expr, HirBinOp):
        return _expr_may_create_temporary(expr.left) or _expr_may_create_temporary(
            expr.right
        )
    if isinstance(expr, HirUnaryOp):
        return _expr_may_create_temporary(expr.operand)
    if isinstance(expr, HirAttr):
        return _expr_may_create_temporary(expr.obj)
    if isinstance(expr, HirSubscript):
        return _expr_may_create_temporary(expr.obj) or _expr_may_create_temporary(
            expr.index
        )
    if isinstance(expr, HirUnsafeCastExpr):
        return _expr_may_create_temporary(expr.value)
    if isinstance(expr, HirIsinstance):
        return _expr_may_create_temporary(expr.expr)
    return False


def _expr_has_dynamic_short_circuit_temp(expr: HirExpression | None) -> bool:
    """Determine whether an expression contains a short-circuit boolean operation whose RHS may construct temporaries."""

    if expr is None:
        return False
    if isinstance(expr, HirBinOp):
        if expr.op in {"and", "or"} and _expr_may_create_temporary(expr.right):
            return True
        return _expr_has_dynamic_short_circuit_temp(
            expr.left
        ) or _expr_has_dynamic_short_circuit_temp(expr.right)
    if isinstance(expr, HirUnaryOp):
        return _expr_has_dynamic_short_circuit_temp(expr.operand)
    if isinstance(expr, HirCall):
        return (
            _expr_has_dynamic_short_circuit_temp(expr.callee)
            or any(_expr_has_dynamic_short_circuit_temp(arg) for arg in expr.args)
            or any(
                _expr_has_dynamic_short_circuit_temp(value)
                for value in expr.kwargs.values()
            )
            or any(
                _expr_has_dynamic_short_circuit_temp(unpack.value)
                for unpack in expr.kw_unpack_args
            )
        )
    if isinstance(expr, HirAttr):
        return _expr_has_dynamic_short_circuit_temp(expr.obj)
    if isinstance(expr, HirSubscript):
        return _expr_has_dynamic_short_circuit_temp(
            expr.obj
        ) or _expr_has_dynamic_short_circuit_temp(expr.index)
    if isinstance(expr, (HirListLiteral, HirSetLiteral, HirTupleLiteral, HirArrayConsExpr)):
        return any(_expr_has_dynamic_short_circuit_temp(item) for item in expr.elements)
    if isinstance(expr, HirDictLiteral):
        return any(
            _expr_has_dynamic_short_circuit_temp(key)
            or _expr_has_dynamic_short_circuit_temp(val)
            for key, val in expr.entries
        )
    if isinstance(expr, HirNewExpr):
        return any(_expr_has_dynamic_short_circuit_temp(arg) for arg in expr.args)
    if isinstance(expr, HirVrefExpr):
        return _expr_has_dynamic_short_circuit_temp(expr.target)
    if isinstance(expr, HirUnsafeCastExpr):
        return _expr_has_dynamic_short_circuit_temp(expr.value)
    if isinstance(expr, HirIsinstance):
        return _expr_has_dynamic_short_circuit_temp(expr.expr)
    return False


def _var_decl_may_own_cleanup_resource(decl: HirVarDecl) -> bool:
    """Determine whether a branch-declared variable type may own resources requiring cleanup."""

    if decl.class_alias_target is not None or decl.type_alias_target is not None:
        return False
    if decl.function_alias_target is not None:
        target = decl.function_alias_target
        if isinstance(target, HirFunction) and target.captured_vars:
            return True
        return isinstance(decl.type_annotation, HirFuncType)
    typ = decl.resolved_type or decl.type_annotation
    while isinstance(typ, HirConstType):
        typ = typ.inner
    return not isinstance(
        typ, (HirPrimitiveType, HirRefType, HirCrefType, HirUrefType, HirVrefType)
    )


def _assign_target_has_implicit_value_var_decl(target: HirExpression) -> bool:
    """Determine whether an assignment target introduces an implicit local declaration that may own cleanup resources."""

    if isinstance(target, HirNameRef):
        return (
            isinstance(target.resolved_def, HirVarDecl)
            and target.resolved_def.is_implicit_assignment_helper
            and _var_decl_may_own_cleanup_resource(target.resolved_def)
        )
    if isinstance(target, HirTupleLiteral):
        return any(
            _assign_target_has_implicit_value_var_decl(element)
            for element in target.elements
        )
    return False


def _match_case_has_value_binding(case: HirMatchCase) -> bool:
    """Determine whether a match case or nested pattern binds a resource-owning variable."""

    if isinstance(case.bind_decl, HirVarDecl) and _var_decl_may_own_cleanup_resource(
        case.bind_decl
    ):
        return True
    return any(
        _match_case_has_value_binding(child)
        for child in (*case.pattern_elements, *case.pattern_fields)
    )


def _stmts_contain_value_var_decl(stmts: Iterable[HirStatement] | None) -> bool:
    """Determine whether a control-flow statement sequence declares runtime variables that may own cleanup resources."""

    if stmts is None:
        return False
    for stmt in stmts:
        if isinstance(stmt, HirFunction):
            continue
        if isinstance(stmt, HirVarDecl):
            if _var_decl_may_own_cleanup_resource(stmt):
                return True
        elif isinstance(stmt, HirAssign):
            if _assign_target_has_implicit_value_var_decl(stmt.target):
                return True
        elif isinstance(stmt, HirIf):
            if (
                _stmts_contain_value_var_decl(stmt.then_body)
                or any(
                    _stmts_contain_value_var_decl(body)
                    for _, body in stmt.elif_clauses
                )
                or _stmts_contain_value_var_decl(stmt.else_body)
            ):
                return True
        elif isinstance(stmt, HirMatch):
            if any(
                _match_case_has_value_binding(case)
                or _stmts_contain_value_var_decl(case.body)
                for case in stmt.cases
            ):
                return True
        elif isinstance(stmt, HirWhile):
            if _stmts_contain_value_var_decl(stmt.body):
                return True
        elif isinstance(stmt, HirFor):
            if any(
                _var_decl_may_own_cleanup_resource(target_decl)
                for target_decl in stmt.target_declarations
            ) or _stmts_contain_value_var_decl(stmt.body):
                return True
        elif isinstance(stmt, HirTry) and (
            _stmts_contain_value_var_decl(stmt.body)
            or any(
                _stmts_contain_value_var_decl(handler_body)
                for _, _, handler_body in stmt.except_clauses
            )
            or _stmts_contain_value_var_decl(stmt.finally_body)
        ):
            return True
    return False


def _stmts_need_dynamic_cleanup(stmts: Iterable[HirStatement] | None) -> bool:
    """Recursively scan statements in a function to determine whether the dynamic runtime cleanup stack is needed."""

    if stmts is None:
        return False
    for stmt in stmts:
        if isinstance(stmt, HirFunction):
            # Evaluate nested functions independently without propagating inner requirements to outer scopes.
            continue
        if isinstance(stmt, HirVarDecl):
            if (
                stmt.initializer is None
                and _var_decl_may_own_cleanup_resource(stmt)
            ):
                return True
            if _expr_has_dynamic_short_circuit_temp(stmt.initializer):
                return True
        elif isinstance(stmt, HirAssign):
            if _expr_has_dynamic_short_circuit_temp(
                stmt.target
            ) or _expr_has_dynamic_short_circuit_temp(stmt.value):
                return True
        elif isinstance(stmt, HirExprStmt):
            if _expr_has_dynamic_short_circuit_temp(stmt.expr):
                return True
        elif isinstance(stmt, HirReturn):
            if _expr_has_dynamic_short_circuit_temp(stmt.value):
                return True
        elif isinstance(stmt, HirRaise):
            if _expr_has_dynamic_short_circuit_temp(stmt.expr):
                return True
        elif isinstance(stmt, HirDel):
            if _expr_has_dynamic_short_circuit_temp(stmt.target):
                return True
        elif isinstance(stmt, HirIf):
            if _expr_has_dynamic_short_circuit_temp(stmt.cond):
                return True
            branch_bodies: list[list[HirStatement]] = [stmt.then_body]
            for cond, body in stmt.elif_clauses:
                if _expr_has_dynamic_short_circuit_temp(cond):
                    return True
                branch_bodies.append(body)
            if stmt.else_body:
                branch_bodies.append(stmt.else_body)
            for body in branch_bodies:
                if _stmts_contain_value_var_decl(body):
                    return True
                if _stmts_need_dynamic_cleanup(body):
                    return True
        elif isinstance(stmt, HirMatch):
            if _expr_has_dynamic_short_circuit_temp(stmt.subject):
                return True
            for case in stmt.cases:
                if _match_case_has_value_binding(case):
                    return True
                if _expr_has_dynamic_short_circuit_temp(case.guard):
                    return True
                if _stmts_contain_value_var_decl(case.body):
                    return True
                if _stmts_need_dynamic_cleanup(case.body):
                    return True
        elif isinstance(stmt, HirWhile):
            if _expr_may_create_temporary(stmt.cond):
                return True
            if _stmts_contain_value_var_decl(stmt.body):
                return True
            if _stmts_need_dynamic_cleanup(stmt.body):
                return True
        elif isinstance(stmt, HirFor):
            if _expr_has_dynamic_short_circuit_temp(stmt.iterable):
                return True
            if any(
                _var_decl_may_own_cleanup_resource(target_decl)
                for target_decl in stmt.target_declarations
            ):
                return True
            if _stmts_contain_value_var_decl(stmt.body):
                return True
            if _stmts_need_dynamic_cleanup(stmt.body):
                return True
        elif isinstance(stmt, HirTry):
            if (
                _stmts_contain_value_var_decl(stmt.body)
                or _stmts_need_dynamic_cleanup(stmt.body)
            ):
                return True
            for _, _, handler_body in stmt.except_clauses:
                if (
                    _stmts_contain_value_var_decl(handler_body)
                    or _stmts_need_dynamic_cleanup(handler_body)
                ):
                    return True
            if (
                _stmts_contain_value_var_decl(stmt.finally_body)
                or _stmts_need_dynamic_cleanup(stmt.finally_body)
            ):
                return True
    return False


def function_needs_dynamic_cleanup(func: HirFunction) -> bool:
    """Determine whether a function has dynamic cleanup requirements such as branch variables, short-circuit temporaries, or loop-condition temporaries."""

    node: HirNode = func
    _ = node
    return _stmts_need_dynamic_cleanup(func.body)


def _collect_ref_borrowed_targets_in_expr(
    expr: HirExpression | None,
    subscript_ref_names: set[str],
    field_ref_names: set[str],
) -> None:
    """Recursively scan local target root names for ``ref(x.f)`` and ``ref(x[i])`` in an expression."""

    if expr is None:
        return
    if isinstance(expr, HirRefExpr):
        target = expr.target
        if (
            isinstance(target, HirSubscript)
            and isinstance(target.obj, HirNameRef)
            and not isinstance(target.index, HirSlice)
        ):
            subscript_ref_names.add(target.obj.name)
        elif isinstance(target, HirAttr) and isinstance(target.obj, HirNameRef):
            field_ref_names.add(target.obj.name)
        _collect_ref_borrowed_targets_in_expr(
            target, subscript_ref_names, field_ref_names
        )
        return
    if isinstance(expr, HirBinOp):
        _collect_ref_borrowed_targets_in_expr(
            expr.left, subscript_ref_names, field_ref_names
        )
        _collect_ref_borrowed_targets_in_expr(
            expr.right, subscript_ref_names, field_ref_names
        )
    elif isinstance(expr, HirUnaryOp):
        _collect_ref_borrowed_targets_in_expr(
            expr.operand, subscript_ref_names, field_ref_names
        )
    elif isinstance(expr, HirCall):
        _collect_ref_borrowed_targets_in_expr(
            expr.callee, subscript_ref_names, field_ref_names
        )
        for arg in expr.args:
            _collect_ref_borrowed_targets_in_expr(
                arg, subscript_ref_names, field_ref_names
            )
        for val in expr.kwargs.values():
            _collect_ref_borrowed_targets_in_expr(
                val, subscript_ref_names, field_ref_names
            )
        for unpack in expr.kw_unpack_args:
            _collect_ref_borrowed_targets_in_expr(
                unpack.value, subscript_ref_names, field_ref_names
            )
    elif isinstance(expr, HirAttr):
        _collect_ref_borrowed_targets_in_expr(
            expr.obj, subscript_ref_names, field_ref_names
        )
    elif isinstance(expr, HirSubscript):
        _collect_ref_borrowed_targets_in_expr(
            expr.obj, subscript_ref_names, field_ref_names
        )
        _collect_ref_borrowed_targets_in_expr(
            expr.index, subscript_ref_names, field_ref_names
        )
    elif isinstance(
        expr, (HirListLiteral, HirSetLiteral, HirTupleLiteral, HirArrayConsExpr)
    ):
        for item in expr.elements:
            _collect_ref_borrowed_targets_in_expr(
                item, subscript_ref_names, field_ref_names
            )
    elif isinstance(expr, HirDictLiteral):
        for key, val in expr.entries:
            _collect_ref_borrowed_targets_in_expr(
                key, subscript_ref_names, field_ref_names
            )
            _collect_ref_borrowed_targets_in_expr(
                val, subscript_ref_names, field_ref_names
            )
    elif isinstance(expr, HirNewExpr):
        for arg in expr.args:
            _collect_ref_borrowed_targets_in_expr(
                arg, subscript_ref_names, field_ref_names
            )
    elif isinstance(expr, HirVrefExpr):
        _collect_ref_borrowed_targets_in_expr(
            expr.target, subscript_ref_names, field_ref_names
        )
    elif isinstance(expr, HirUnsafeCastExpr):
        _collect_ref_borrowed_targets_in_expr(
            expr.value, subscript_ref_names, field_ref_names
        )
    elif isinstance(expr, HirIsinstance):
        _collect_ref_borrowed_targets_in_expr(
            expr.expr, subscript_ref_names, field_ref_names
        )


def _scan_inplace_targets(
    stmts: Iterable[HirStatement] | None,
    subscript_names: set[str],
    field_names: set[str],
    subscript_ref_names: set[str],
    field_ref_names: set[str],
) -> bool:
    """Recursively scan in-place mutation targets and whether ``r() = ...`` assignments exist in a function body."""

    if stmts is None:
        return False
    has_ref_deref_assign = False
    for stmt in stmts:
        if isinstance(stmt, HirFunction):
            continue
        if isinstance(stmt, HirVarDecl):
            _collect_ref_borrowed_targets_in_expr(
                stmt.initializer, subscript_ref_names, field_ref_names
            )
        elif isinstance(stmt, HirAssign):
            if (
                isinstance(stmt.target, HirSubscript)
                and isinstance(stmt.target.obj, HirNameRef)
                and not isinstance(stmt.target.index, HirSlice)
            ):
                subscript_names.add(stmt.target.obj.name)
            elif isinstance(stmt.target, HirAttr) and isinstance(
                stmt.target.obj, HirNameRef
            ):
                field_names.add(stmt.target.obj.name)
            elif isinstance(stmt.target, HirCall) and not stmt.target.args:
                has_ref_deref_assign = True
            _collect_ref_borrowed_targets_in_expr(
                stmt.target, subscript_ref_names, field_ref_names
            )
            _collect_ref_borrowed_targets_in_expr(
                stmt.value, subscript_ref_names, field_ref_names
            )
        elif isinstance(stmt, HirExprStmt):
            _collect_ref_borrowed_targets_in_expr(
                stmt.expr, subscript_ref_names, field_ref_names
            )
        elif isinstance(stmt, HirReturn):
            _collect_ref_borrowed_targets_in_expr(
                stmt.value, subscript_ref_names, field_ref_names
            )
        elif isinstance(stmt, HirRaise):
            _collect_ref_borrowed_targets_in_expr(
                stmt.expr, subscript_ref_names, field_ref_names
            )
        elif isinstance(stmt, HirDel):
            _collect_ref_borrowed_targets_in_expr(
                stmt.target, subscript_ref_names, field_ref_names
            )
        elif isinstance(stmt, HirIf):
            _collect_ref_borrowed_targets_in_expr(
                stmt.cond, subscript_ref_names, field_ref_names
            )
            if _scan_inplace_targets(
                stmt.then_body,
                subscript_names,
                field_names,
                subscript_ref_names,
                field_ref_names,
            ):
                has_ref_deref_assign = True
            for cond, elif_body in stmt.elif_clauses:
                _collect_ref_borrowed_targets_in_expr(
                    cond, subscript_ref_names, field_ref_names
                )
                if _scan_inplace_targets(
                    elif_body,
                    subscript_names,
                    field_names,
                    subscript_ref_names,
                    field_ref_names,
                ):
                    has_ref_deref_assign = True
            if _scan_inplace_targets(
                stmt.else_body,
                subscript_names,
                field_names,
                subscript_ref_names,
                field_ref_names,
            ):
                has_ref_deref_assign = True
        elif isinstance(stmt, HirMatch):
            _collect_ref_borrowed_targets_in_expr(
                stmt.subject, subscript_ref_names, field_ref_names
            )
            for case in stmt.cases:
                _collect_ref_borrowed_targets_in_expr(
                    case.guard, subscript_ref_names, field_ref_names
                )
                if _scan_inplace_targets(
                    case.body,
                    subscript_names,
                    field_names,
                    subscript_ref_names,
                    field_ref_names,
                ):
                    has_ref_deref_assign = True
        elif isinstance(stmt, HirWhile):
            _collect_ref_borrowed_targets_in_expr(
                stmt.cond, subscript_ref_names, field_ref_names
            )
            if _scan_inplace_targets(
                stmt.body,
                subscript_names,
                field_names,
                subscript_ref_names,
                field_ref_names,
            ):
                has_ref_deref_assign = True
        elif isinstance(stmt, HirFor):
            _collect_ref_borrowed_targets_in_expr(
                stmt.iterable, subscript_ref_names, field_ref_names
            )
            if _scan_inplace_targets(
                stmt.body,
                subscript_names,
                field_names,
                subscript_ref_names,
                field_ref_names,
            ):
                has_ref_deref_assign = True
        elif isinstance(stmt, HirTry):
            if _scan_inplace_targets(
                stmt.body,
                subscript_names,
                field_names,
                subscript_ref_names,
                field_ref_names,
            ):
                has_ref_deref_assign = True
            for _, _, handler_body in stmt.except_clauses:
                if _scan_inplace_targets(
                    handler_body,
                    subscript_names,
                    field_names,
                    subscript_ref_names,
                    field_ref_names,
                ):
                    has_ref_deref_assign = True
            if _scan_inplace_targets(
                stmt.finally_body,
                subscript_names,
                field_names,
                subscript_ref_names,
                field_ref_names,
            ):
                has_ref_deref_assign = True
    return has_ref_deref_assign


def subscript_assigned_local_names(func: HirFunction) -> frozenset[str]:
    """Return the set of local names written in place via non-slice subscript assignment or ``ref(arr[i])`` in a function."""

    subscript_names: set[str] = set()
    field_names: set[str] = set()
    subscript_ref_names: set[str] = set()
    field_ref_names: set[str] = set()
    if _scan_inplace_targets(
        func.body,
        subscript_names,
        field_names,
        subscript_ref_names,
        field_ref_names,
    ):
        subscript_names.update(subscript_ref_names)
    return frozenset(subscript_names)


def field_assigned_local_names(func: HirFunction) -> frozenset[str]:
    """Return the set of local names written in place via field assignment or ``ref(obj.f)`` in a function."""

    subscript_names: set[str] = set()
    field_names: set[str] = set()
    subscript_ref_names: set[str] = set()
    field_ref_names: set[str] = set()
    if _scan_inplace_targets(
        func.body,
        subscript_names,
        field_names,
        subscript_ref_names,
        field_ref_names,
    ):
        field_names.update(field_ref_names)
    return frozenset(field_names)


def function_has_ref_deref_assignment(func: HirFunction) -> bool:
    """Return whether the function contains dereference writes of the form ``r() = ...``."""

    return _scan_inplace_targets(func.body, set(), set(), set(), set())
