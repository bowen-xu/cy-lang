"""Variadic function-body rewriting responsibility for generic call inference."""

from __future__ import annotations

import copy
from typing import TypeVar, override

from cyc.hir.declaration_nodes import HirFunction, HirParam
from cyc.hir.expression_nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirKwStarArg,
    HirListLiteral,
    HirNameRef,
    HirNewExpr,
    HirRefExpr,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir.semantic_analysis.generic_call_host import GenericCallInferenceMixinBase
from cyc.hir.statement_nodes import (
    HirAssign,
    HirExprStmt,
    HirFor,
    HirIf,
    HirMatch,
    HirMatchCase,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.traversal import walk_hir

__all__: list[str] = ["VariadicBodyRewriteMixin"]

_TransformNodeT = TypeVar("_TransformNodeT", HirExpression, HirStatement)


class VariadicBodyRewriteMixin(GenericCallInferenceMixinBase):
    """Encapsulate name substitution, expansion, and local rebinding rules for variadic function bodies."""

    @override
    def _substitute_vararg_names(
        self,
        node: _TransformNodeT,
        replacements: dict[str, HirExpression],
    ) -> _TransformNodeT:
        if isinstance(node, HirNameRef) and node.name in replacements:
            return self._clone_vararg_replacement(replacements[node.name])
        for handler in (
            self._substitute_vararg_simple,
            self._substitute_vararg_call_and_operator,
            self._substitute_vararg_reference_and_construction,
            self._substitute_vararg_control,
        ):
            result = handler(node, replacements)
            if result is not None:
                return result
        return node

    def _substitute_vararg_simple(
        self,
        node: _TransformNodeT,
        replacements: dict[str, HirExpression],
    ) -> _TransformNodeT | None:
        if isinstance(node, HirVarDecl):
            if node.initializer is not None:
                node.initializer = self._substitute_vararg_names(
                    node.initializer, replacements
                )
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_vararg_names(node.target, replacements)
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirReturn):
            if node.value is not None:
                node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirRaise):
            if node.expr is not None:
                node.expr = self._substitute_vararg_names(node.expr, replacements)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_vararg_names(node.expr, replacements)
            return node
        return None

    def _substitute_vararg_call_and_operator(
        self,
        node: _TransformNodeT,
        replacements: dict[str, HirExpression],
    ) -> _TransformNodeT | None:
        if isinstance(node, HirCall):
            node.callee = self._substitute_vararg_names(node.callee, replacements)
            node.args = [
                self._substitute_vararg_names(arg, replacements) for arg in node.args
            ]
            node.kwargs = {
                name: self._substitute_vararg_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            rewritten_unpack_args: list[HirKwStarArg] = []
            for arg in node.kw_unpack_args:
                rewritten_arg = self._substitute_vararg_names(arg, replacements)
                if not isinstance(rewritten_arg, HirKwStarArg):
                    raise TypeError("关键字展开参数重写后必须保持 HirKwStarArg")
                rewritten_unpack_args.append(rewritten_arg)
            node.kw_unpack_args = rewritten_unpack_args
            return node
        if isinstance(node, HirStarArg):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirKwStarArg):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirNewExpr):
            if node.placement is not None:
                node.placement = self._substitute_vararg_names(
                    node.placement, replacements
                )
            node.args = [
                self._substitute_vararg_names(arg, replacements) for arg in node.args
            ]
            node.kwargs = {
                name: self._substitute_vararg_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            node.kw_unpack_args = [
                self._substitute_vararg_names(arg, replacements)
                for arg in node.kw_unpack_args
            ]
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_vararg_names(node.obj, replacements)
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_vararg_names(node.left, replacements)
            node.right = self._substitute_vararg_names(node.right, replacements)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_vararg_names(node.operand, replacements)
            return node
        if isinstance(node, HirTernary):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.true_val = self._substitute_vararg_names(node.true_val, replacements)
            node.false_val = self._substitute_vararg_names(node.false_val, replacements)
            return node
        if isinstance(node, HirSubscript):
            node.obj = self._substitute_vararg_names(node.obj, replacements)
            node.index = self._substitute_vararg_names(node.index, replacements)
            return node
        if isinstance(node, HirSlice):
            if node.start is not None:
                node.start = self._substitute_vararg_names(node.start, replacements)
            if node.stop is not None:
                node.stop = self._substitute_vararg_names(node.stop, replacements)
            if node.step is not None:
                node.step = self._substitute_vararg_names(node.step, replacements)
            return node
        return None

    def _substitute_vararg_reference_and_construction(
        self,
        node: _TransformNodeT,
        replacements: dict[str, HirExpression],
    ) -> _TransformNodeT | None:
        if isinstance(node, (HirRefExpr, HirCrefExpr)):
            node.target = self._substitute_vararg_names(node.target, replacements)
            return node
        if isinstance(node, HirCrefLoadExpr):
            node.source = self._substitute_vararg_names(node.source, replacements)
            return node
        if isinstance(node, HirVrefExpr):
            node.target = self._substitute_vararg_names(node.target, replacements)
            return node
        if isinstance(node, HirUnsafeCastExpr):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirArrayConsExpr):
            node.elements = [
                self._substitute_vararg_names(element, replacements)
                for element in node.elements
            ]
            return node
        if isinstance(node, HirListLiteral):
            node.elements = [
                self._substitute_vararg_names(element, replacements)
                for element in node.elements
            ]
            return node
        if isinstance(node, HirTupleLiteral):
            node.elements = [
                self._substitute_vararg_names(element, replacements)
                for element in node.elements
            ]
            return node
        if isinstance(node, HirSetLiteral):
            node.elements = [
                self._substitute_vararg_names(element, replacements)
                for element in node.elements
            ]
            return node
        if isinstance(node, HirDictLiteral):
            node.entries = [
                (
                    self._substitute_vararg_names(key, replacements),
                    self._substitute_vararg_names(value, replacements),
                )
                for key, value in node.entries
            ]
            return node
        return None

    def _substitute_vararg_control(
        self,
        node: _TransformNodeT,
        replacements: dict[str, HirExpression],
    ) -> _TransformNodeT | None:
        if isinstance(node, HirIf):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.then_body = [
                self._substitute_vararg_names(stmt, replacements)
                for stmt in node.then_body
            ]
            node.elif_clauses = [
                (
                    self._substitute_vararg_names(cond, replacements),
                    [
                        self._substitute_vararg_names(stmt, replacements)
                        for stmt in body
                    ],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [
                    self._substitute_vararg_names(stmt, replacements)
                    for stmt in node.else_body
                ]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.body = [
                self._substitute_vararg_names(stmt, replacements) for stmt in node.body
            ]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_vararg_names(node.iterable, replacements)
            node.body = [
                self._substitute_vararg_names(stmt, replacements) for stmt in node.body
            ]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_vararg_names(node.subject, replacements)
            for case in node.cases:
                self._substitute_vararg_match_case(case, replacements)
            return node
        if isinstance(node, HirTry):
            node.body = [
                self._substitute_vararg_names(stmt, replacements) for stmt in node.body
            ]
            node.except_clauses = [
                (
                    exc_type,
                    as_name,
                    [
                        self._substitute_vararg_names(stmt, replacements)
                        for stmt in body
                    ],
                )
                for exc_type, as_name, body in node.except_clauses
            ]
            node.finally_body = [
                self._substitute_vararg_names(stmt, replacements)
                for stmt in node.finally_body
            ]
            return node
        return None

    @override
    def _substitute_vararg_match_case(
        self,
        case: HirMatchCase,
        replacements: dict[str, HirExpression],
    ) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_vararg_names(
                case.pattern_expr, replacements
            )
        if case.guard is not None:
            case.guard = self._substitute_vararg_names(case.guard, replacements)
        case.body = [
            self._substitute_vararg_names(stmt, replacements) for stmt in case.body
        ]
        for element in case.pattern_elements:
            self._substitute_vararg_match_case(element, replacements)
        for field in case.pattern_fields:
            self._substitute_vararg_match_case(field, replacements)

    @override
    def _rewrite_varargs_body(
        self,
        body: list[HirStatement],
        vararg_name: str,
        generated_params: list[HirParam],
        defaults: dict[str, HirExpression],
        func_name: str,
    ) -> list[HirStatement]:
        rewritten: list[HirStatement] = []
        for stmt in body:
            if (
                isinstance(stmt, HirFor)
                and isinstance(stmt.iterable, HirNameRef)
                and stmt.iterable.name == vararg_name
            ):
                for index, param in enumerate(generated_params):
                    loop_body = [
                        self._clone_vararg_template(inner) for inner in stmt.body
                    ]
                    if func_name == "print":
                        loop_body = self._without_print_sep(loop_body)
                        if index > 0 and "sep" in defaults:
                            rewritten.append(
                                HirExprStmt(
                                    expr=HirCall(
                                        callee=HirNameRef(name="_print"),
                                        args=[
                                            self._clone_vararg_replacement(
                                                defaults["sep"]
                                            )
                                        ],
                                    )
                                )
                            )
                    replacement = HirNameRef(name=param.name)
                    replacement.resolved_type = param.type_annotation
                    replacement.resolved_def = param.declaration
                    for inner in loop_body:
                        rewritten.append(
                            self._substitute_vararg_names(
                                inner, {stmt.targets[0]: replacement, **defaults}
                            )
                        )
                continue
            rewritten.append(
                self._substitute_vararg_names(
                    self._clone_vararg_template(stmt), defaults
                )
            )
        return rewritten

    @override
    def _without_print_sep(self, body: list[HirStatement]) -> list[HirStatement]:
        result: list[HirStatement] = []
        for stmt in body:
            if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
                call = stmt.expr
                if (
                    isinstance(call.callee, HirNameRef)
                    and call.callee.name == "_print"
                    and len(call.args) == 1
                ):
                    arg = call.args[0]
                    if isinstance(arg, HirNameRef) and arg.name == "sep":
                        continue
            result.append(stmt)
        return result

    @override
    def _clone_vararg_replacement(self, expr: HirExpression) -> HirExpression:
        if isinstance(expr, HirNameRef):
            cloned = HirNameRef(name=expr.name, resolved_def=expr.resolved_def)
            cloned.resolved_type = copy.deepcopy(expr.resolved_type)
            return cloned
        return self._clone_vararg_template(expr)

    @override
    def _clone_vararg_template(
        self,
        node: _TransformNodeT,
    ) -> _TransformNodeT:
        """Clone a variadic template while preserving name bindings and scope object identities."""
        memo: dict[int, object] = {}
        for item in walk_hir([node]):
            if isinstance(item, HirNameRef) and item.resolved_def is not None:
                memo[id(item.resolved_def)] = item.resolved_def
            if isinstance(item, HirExpression) and item.scope is not None:
                memo[id(item.scope)] = item.scope
        return copy.deepcopy(node, memo)

    @override
    def _expr_key(self, expr: HirExpression) -> str:
        return self._type_key(expr.resolved_type)

    @override
    def _rebind_varargs_expr(
        self,
        expr: HirExpression,
        env: dict[str, HirVarDecl],
    ) -> None:
        if isinstance(expr, HirNameRef):
            target = env.get(expr.name)
            if target is not None:
                expr.resolved_def = target
                expr.resolved_type = target.resolved_type
            return
        if isinstance(expr, HirCall):
            self._rebind_varargs_expr(expr.callee, env)
            for arg in expr.args:
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kwargs.values():
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kw_unpack_args:
                self._rebind_varargs_expr(arg, env)
            return
        if isinstance(expr, (HirStarArg, HirKwStarArg)):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirBinOp):
            self._rebind_varargs_expr(expr.left, env)
            self._rebind_varargs_expr(expr.right, env)
            return
        if isinstance(expr, HirUnaryOp):
            self._rebind_varargs_expr(expr.operand, env)
            return
        if isinstance(expr, HirTernary):
            self._rebind_varargs_expr(expr.cond, env)
            self._rebind_varargs_expr(expr.true_val, env)
            self._rebind_varargs_expr(expr.false_val, env)
            return
        if isinstance(expr, HirAttr):
            self._rebind_varargs_expr(expr.obj, env)
            return
        if isinstance(expr, HirSubscript):
            self._rebind_varargs_expr(expr.obj, env)
            self._rebind_varargs_expr(expr.index, env)
            return
        if isinstance(expr, HirSlice):
            for part in (expr.start, expr.stop, expr.step):
                if part is not None:
                    self._rebind_varargs_expr(part, env)
            return
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            self._rebind_varargs_expr(expr.target, env)
            return
        if isinstance(expr, HirCrefLoadExpr):
            self._rebind_varargs_expr(expr.source, env)
            return
        if isinstance(expr, HirVrefExpr):
            self._rebind_varargs_expr(expr.target, env)
            return
        if isinstance(expr, HirUnsafeCastExpr):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirNewExpr):
            if expr.placement is not None:
                self._rebind_varargs_expr(expr.placement, env)
            for arg in expr.args:
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kwargs.values():
                self._rebind_varargs_expr(arg, env)
            return
        if isinstance(expr, HirArrayConsExpr):
            for element in expr.elements:
                self._rebind_varargs_expr(element, env)
            return
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            for element in expr.elements:
                self._rebind_varargs_expr(element, env)
            return
        if isinstance(expr, HirDictLiteral):
            for key, value in expr.entries:
                self._rebind_varargs_expr(key, env)
                self._rebind_varargs_expr(value, env)
            return
        if isinstance(expr, HirVariantConsExpr):
            self._rebind_varargs_expr(expr.value, env)

    @override
    def _rebind_varargs_instance_locals(
        self,
        func: HirFunction,
    ) -> None:
        env: dict[str, HirVarDecl] = {}
        for param in func.params:
            decl = param.declaration
            if isinstance(decl, HirVarDecl):
                env[param.name] = decl
        self._rebind_varargs_stmt_list(func.body, env)

    @override
    def _rebind_varargs_stmt_list(
        self,
        body: list[HirStatement],
        env: dict[str, HirVarDecl],
    ) -> None:
        for stmt in body:
            self._rebind_varargs_stmt(stmt, env)

    @override
    def _rebind_varargs_stmt(
        self,
        stmt: HirStatement,
        env: dict[str, HirVarDecl],
    ) -> None:
        if isinstance(stmt, HirVarDecl):
            if stmt.initializer is not None:
                self._rebind_varargs_expr(stmt.initializer, env)
            existing = env.get(stmt.name)
            if existing is not None and existing is not stmt:
                stmt.is_redefinition = True
                stmt.redefined_target = existing
            env[stmt.name] = stmt
            return
        if isinstance(stmt, HirAssign):
            self._rebind_varargs_expr(stmt.target, env)
            self._rebind_varargs_expr(stmt.value, env)
            return
        if isinstance(stmt, HirReturn):
            if stmt.value is not None:
                self._rebind_varargs_expr(stmt.value, env)
            return
        if isinstance(stmt, HirExprStmt):
            self._rebind_varargs_expr(stmt.expr, env)
            return
        if isinstance(stmt, HirIf):
            self._rebind_varargs_expr(stmt.cond, env)
            self._rebind_varargs_stmt_list(stmt.then_body, dict(env))
            for cond, body in stmt.elif_clauses:
                self._rebind_varargs_expr(cond, env)
                self._rebind_varargs_stmt_list(body, dict(env))
            if stmt.else_body is not None:
                self._rebind_varargs_stmt_list(stmt.else_body, dict(env))
            return
        if isinstance(stmt, HirWhile):
            self._rebind_varargs_expr(stmt.cond, env)
            self._rebind_varargs_stmt_list(stmt.body, dict(env))
            return
        if isinstance(stmt, HirFor):
            self._rebind_varargs_expr(stmt.iterable, env)
            loop_env = dict(env)
            for target in stmt.targets:
                loop_env[target] = HirVarDecl(name=target)
            self._rebind_varargs_stmt_list(stmt.body, loop_env)
            return
        if isinstance(stmt, HirMatch):
            self._rebind_varargs_expr(stmt.subject, env)
            for case in stmt.cases:
                if case.pattern_expr is not None:
                    self._rebind_varargs_expr(case.pattern_expr, env)
                if case.guard is not None:
                    self._rebind_varargs_expr(case.guard, env)
                self._rebind_varargs_stmt_list(case.body, dict(env))
            return
