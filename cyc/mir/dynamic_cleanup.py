"""动态运行时 cleanup stack 的元数据与纯 AST 判定函数。"""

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
    HirIf,
    HirIsinstance,
    HirListLiteral,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirPrimitiveType,
    HirRaise,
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
    "function_needs_dynamic_cleanup",
    "subscript_assigned_local_names",
]


@dataclass(frozen=True, slots=True)
class DynamicCleanupPushPayload:
    """描述压入运行时 cleanup stack 的对象地址、类型与释放契约。"""

    ptr_var: MirVar
    kind: CleanupKind
    hir_type: HirType | None
    class_name: str | None = None
    owns_heap: bool = False
    guarded_elements: bool = False
    callable_abi: str | None = None
    callable_storage_abi: CallableStorageAbi | None = None
    tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


def _expr_may_create_temporary(expr: HirExpression | None) -> bool:
    """判断表达式树是否可能构造需要作用域跟踪的临时对象。"""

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
    """判断表达式中是否存在右侧可能构造临时值的短路布尔运算。"""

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
    """判断分支声明的变量类型是否可能拥有需要清理的资源。"""

    if (
        decl.function_alias_target is not None
        or decl.class_alias_target is not None
        or decl.type_alias_target is not None
    ):
        return False
    typ = decl.resolved_type or decl.type_annotation
    while isinstance(typ, HirConstType):
        typ = typ.inner
    return not isinstance(
        typ, (HirPrimitiveType, HirRefType, HirCrefType, HirUrefType, HirVrefType)
    )


def _stmts_contain_value_var_decl(stmts: Iterable[HirStatement] | None) -> bool:
    """判断分支语句序列中是否声明了可能拥有清理资源的运行时变量。"""

    if stmts is None:
        return False
    for stmt in stmts:
        if isinstance(stmt, HirVarDecl):
            if _var_decl_may_own_cleanup_resource(stmt):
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
        elif isinstance(stmt, HirMatch) and any(
            _stmts_contain_value_var_decl(case.body) for case in stmt.cases
        ):
            return True
    return False


def _stmts_need_dynamic_cleanup(stmts: Iterable[HirStatement] | None) -> bool:
    """递归扫描函数内语句，判断是否需要启用动态运行时 cleanup stack。"""

    if stmts is None:
        return False
    for stmt in stmts:
        if isinstance(stmt, HirFunction):
            # 嵌套函数各自独立判定，不把内层需求误扩散到外层。
            continue
        if isinstance(stmt, HirVarDecl):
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
            for idx, body in enumerate(branch_bodies):
                if idx not in stmt.isolated_exit_branches and _stmts_contain_value_var_decl(
                    body
                ):
                    return True
                if _stmts_need_dynamic_cleanup(body):
                    return True
        elif isinstance(stmt, HirMatch):
            if _expr_has_dynamic_short_circuit_temp(stmt.subject):
                return True
            for case in stmt.cases:
                if _expr_has_dynamic_short_circuit_temp(case.guard):
                    return True
                if _stmts_need_dynamic_cleanup(case.body):
                    return True
        elif isinstance(stmt, HirWhile):
            if _expr_may_create_temporary(stmt.cond):
                return True
            if _stmts_need_dynamic_cleanup(stmt.body):
                return True
        elif isinstance(stmt, HirFor):
            if _expr_has_dynamic_short_circuit_temp(stmt.iterable):
                return True
            if _stmts_need_dynamic_cleanup(stmt.body):
                return True
        elif isinstance(stmt, HirTry):
            if _stmts_need_dynamic_cleanup(stmt.body):
                return True
            for _, _, handler_body in stmt.except_clauses:
                if _stmts_need_dynamic_cleanup(handler_body):
                    return True
            if _stmts_need_dynamic_cleanup(stmt.finally_body):
                return True
    return False


def function_needs_dynamic_cleanup(func: HirFunction) -> bool:
    """判断函数是否包含分支变量、短路临时值或循环条件临时值等动态清理需求。"""

    node: HirNode = func
    _ = node
    return _stmts_need_dynamic_cleanup(func.body)


def _collect_subscript_assigned_names(
    stmts: Iterable[HirStatement],
    names: set[str],
) -> None:
    """递归收集语句块中通过下标原地赋值的局部目标变量名。"""

    for stmt in stmts:
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirSubscript)
            and isinstance(stmt.target.obj, HirNameRef)
            and not isinstance(stmt.target.index, HirSlice)
        ):
            names.add(stmt.target.obj.name)
        elif isinstance(stmt, HirIf):
            _collect_subscript_assigned_names(stmt.then_body, names)
            for _, elif_body in stmt.elif_clauses:
                _collect_subscript_assigned_names(elif_body, names)
            if stmt.else_body:
                _collect_subscript_assigned_names(stmt.else_body, names)
        elif isinstance(stmt, HirMatch):
            for case in stmt.cases:
                _collect_subscript_assigned_names(case.body, names)
        elif isinstance(stmt, (HirWhile, HirFor)):
            _collect_subscript_assigned_names(stmt.body, names)
        elif isinstance(stmt, HirTry):
            _collect_subscript_assigned_names(stmt.body, names)
            for _, _, handler_body in stmt.except_clauses:
                _collect_subscript_assigned_names(handler_body, names)
            if stmt.finally_body:
                _collect_subscript_assigned_names(stmt.finally_body, names)


def subscript_assigned_local_names(func: HirFunction) -> frozenset[str]:
    """返回函数内作为非切片下标赋值对象的局部名称集合。"""

    names: set[str] = set()
    _collect_subscript_assigned_names(func.body, names)
    return frozenset(names)
