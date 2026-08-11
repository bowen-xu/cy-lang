"""Generic call inference 的 variadic_rewrite 职责分片 3。"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

from cyc.hir._nodes_declarations import HirFunction

from cyc.hir._nodes_expressions import (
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
    HirVrefExpr,
)
from cyc.hir._nodes_statements import (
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

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.generic_call_contract import GenericCallInferenceContext

__all__: list[str] = ["VariadicNameRewriteMixin"]

_TransformNodeT = TypeVar("_TransformNodeT", HirExpression, HirStatement)


class VariadicNameRewriteMixin:
    """封装 variadic_rewrite 阶段的特化与替换规则。"""

    def _substitute_vararg_names(
        self: GenericCallInferenceContext,
        node: _TransformNodeT,
        replacements: dict[str, HirExpression],
    ) -> _TransformNodeT:
        if isinstance(node, HirNameRef) and node.name in replacements:
            return self._clone_vararg_replacement(replacements[node.name])
        if isinstance(node, HirVarDecl):
            if node.initializer is not None:
                node.initializer = self._substitute_vararg_names(node.initializer, replacements)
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
        if isinstance(node, HirCall):
            node.callee = self._substitute_vararg_names(node.callee, replacements)
            node.args = [self._substitute_vararg_names(arg, replacements) for arg in node.args]
            node.kwargs = {
                name: self._substitute_vararg_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            node.kw_unpack_args = [
                self._substitute_vararg_names(arg, replacements) for arg in node.kw_unpack_args
            ]
            return node
        if isinstance(node, HirStarArg):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirKwStarArg):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirNewExpr):
            if node.placement is not None:
                node.placement = self._substitute_vararg_names(node.placement, replacements)
            node.args = [self._substitute_vararg_names(arg, replacements) for arg in node.args]
            node.kwargs = {
                name: self._substitute_vararg_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            node.kw_unpack_args = [
                self._substitute_vararg_names(arg, replacements) for arg in node.kw_unpack_args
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
                self._substitute_vararg_names(element, replacements) for element in node.elements
            ]
            return node
        if isinstance(node, HirListLiteral):
            node.elements = [
                self._substitute_vararg_names(element, replacements) for element in node.elements
            ]
            return node
        if isinstance(node, HirTupleLiteral):
            node.elements = [
                self._substitute_vararg_names(element, replacements) for element in node.elements
            ]
            return node
        if isinstance(node, HirSetLiteral):
            node.elements = [
                self._substitute_vararg_names(element, replacements) for element in node.elements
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
        if isinstance(node, HirIf):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.then_body = [
                self._substitute_vararg_names(stmt, replacements) for stmt in node.then_body
            ]
            node.elif_clauses = [
                (
                    self._substitute_vararg_names(cond, replacements),
                    [self._substitute_vararg_names(stmt, replacements) for stmt in body],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [
                    self._substitute_vararg_names(stmt, replacements) for stmt in node.else_body
                ]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.body]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_vararg_names(node.iterable, replacements)
            node.body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.body]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_vararg_names(node.subject, replacements)
            for case in node.cases:
                self._substitute_vararg_match_case(case, replacements)
            return node
        if isinstance(node, HirTry):
            node.body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.body]
            node.except_clauses = [
                (
                    exc_type,
                    as_name,
                    [self._substitute_vararg_names(stmt, replacements) for stmt in body],
                )
                for exc_type, as_name, body in node.except_clauses
            ]
            node.finally_body = [
                self._substitute_vararg_names(stmt, replacements) for stmt in node.finally_body
            ]
            return node
        return node

    def _substitute_vararg_match_case(
        self: GenericCallInferenceContext,
        case: HirMatchCase,
        replacements: dict[str, HirExpression],
    ) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_vararg_names(case.pattern_expr, replacements)
        if case.guard is not None:
            case.guard = self._substitute_vararg_names(case.guard, replacements)
        case.body = [self._substitute_vararg_names(stmt, replacements) for stmt in case.body]
        for element in case.pattern_elements:
            self._substitute_vararg_match_case(element, replacements)
        for field in case.pattern_fields:
            self._substitute_vararg_match_case(field, replacements)

    def _expr_key(self: GenericCallInferenceContext, expr: HirExpression) -> str:
        return self._type_key(expr.resolved_type)

    def _rebind_varargs_instance_locals(
        self: GenericCallInferenceContext,
        func: HirFunction,
    ) -> None:
        env: dict[str, HirVarDecl] = {}
        for param in func.params:
            decl = param.declaration
            if isinstance(decl, HirVarDecl):
                env[param.name] = decl
        self._rebind_varargs_stmt_list(func.body, env)

    def _rebind_varargs_stmt_list(
        self: GenericCallInferenceContext,
        body: list[HirStatement],
        env: dict[str, HirVarDecl],
    ) -> None:
        for stmt in body:
            self._rebind_varargs_stmt(stmt, env)

    def _rebind_varargs_stmt(
        self: GenericCallInferenceContext,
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
