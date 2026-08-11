"""Generic call inference 的 variadic_rewrite 职责分片 2。"""

from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import TYPE_CHECKING, TypeVar, cast

from cyc.hir._nodes_declarations import HirParam
from cyc.hir._nodes_expressions import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirDictLiteral,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirSetLiteral,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirUnaryOp,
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
from cyc.hir._nodes_types import HirNode
from cyc.hir.traversal import walk_hir

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.generic_call_contract import GenericCallInferenceContext

__all__: list[str] = ["KeywordArgumentRewriteMixin"]

_TransformNodeT = TypeVar("_TransformNodeT", HirExpression, HirStatement)


class KeywordArgumentRewriteMixin:
    """封装 variadic_rewrite 阶段的特化与替换规则。"""

    def _substitute_kwargs_access_children(
        self: GenericCallInferenceContext,
        node: _TransformNodeT,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> _TransformNodeT:
        if isinstance(node, HirVarDecl):
            if node.initializer is not None:
                node.initializer = self._substitute_kwargs_access(
                    node.initializer, kwargs_name, replacements, runtime_replacement
                )
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_kwargs_access(
                node.target, kwargs_name, replacements, runtime_replacement
            )
            node.value = self._substitute_kwargs_access(
                node.value, kwargs_name, replacements, runtime_replacement
            )
            return node
        if isinstance(node, HirReturn):
            if node.value is not None:
                node.value = self._substitute_kwargs_access(
                    node.value, kwargs_name, replacements, runtime_replacement
                )
            return node
        if isinstance(node, HirRaise):
            if node.expr is not None:
                node.expr = self._substitute_kwargs_access(
                    node.expr, kwargs_name, replacements, runtime_replacement
                )
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_kwargs_access(
                node.expr, kwargs_name, replacements, runtime_replacement
            )
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_kwargs_access(
                node.callee, kwargs_name, replacements, runtime_replacement
            )
            node.args = [
                self._substitute_kwargs_access(arg, kwargs_name, replacements, runtime_replacement)
                for arg in node.args
            ]
            node.kwargs = {
                name: self._substitute_kwargs_access(
                    arg, kwargs_name, replacements, runtime_replacement
                )
                for name, arg in node.kwargs.items()
            }
            node.kw_unpack_args = [
                self._substitute_kwargs_access(arg, kwargs_name, replacements, runtime_replacement)
                for arg in node.kw_unpack_args
            ]
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_kwargs_access(
                node.left, kwargs_name, replacements, runtime_replacement
            )
            node.right = self._substitute_kwargs_access(
                node.right, kwargs_name, replacements, runtime_replacement
            )
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_kwargs_access(
                node.operand, kwargs_name, replacements, runtime_replacement
            )
            return node
        if isinstance(node, HirTernary):
            node.cond = self._substitute_kwargs_access(
                node.cond, kwargs_name, replacements, runtime_replacement
            )
            node.true_val = self._substitute_kwargs_access(
                node.true_val, kwargs_name, replacements, runtime_replacement
            )
            node.false_val = self._substitute_kwargs_access(
                node.false_val, kwargs_name, replacements, runtime_replacement
            )
            return node
        if isinstance(node, HirSubscript):
            node.obj = self._substitute_kwargs_access(
                node.obj, kwargs_name, replacements, runtime_replacement
            )
            node.index = self._substitute_kwargs_access(
                node.index, kwargs_name, replacements, runtime_replacement
            )
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_kwargs_access(
                node.obj, kwargs_name, replacements, runtime_replacement
            )
            return node
        if isinstance(node, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            node.elements = [
                self._substitute_kwargs_access(
                    element, kwargs_name, replacements, runtime_replacement
                )
                for element in node.elements
            ]
            return node
        if isinstance(node, HirDictLiteral):
            node.entries = [
                (
                    self._substitute_kwargs_access(
                        key, kwargs_name, replacements, runtime_replacement
                    ),
                    self._substitute_kwargs_access(
                        value, kwargs_name, replacements, runtime_replacement
                    ),
                )
                for key, value in node.entries
            ]
            return node
        if isinstance(node, HirGenericClassConsExpr):
            fallback = node.call_metadata.fallback
            if fallback is not None:
                if (
                    isinstance(fallback, HirCall)
                    and isinstance(fallback.callee, HirSubscript)
                    and isinstance(fallback.callee.obj, HirNameRef)
                    and fallback.callee.obj.name == kwargs_name
                    and (
                        not isinstance(fallback.callee.index, HirLiteral)
                        or fallback.callee.index.kind != "str"
                    )
                ):
                    raise self._type_error_cls(
                        f"**{kwargs_name} currently supports only string literal key access"
                    )
                substituted = self._substitute_kwargs_access(
                    fallback,
                    kwargs_name,
                    replacements,
                    runtime_replacement,
                )
                assert isinstance(substituted, HirCall)
                node.call_metadata.fallback = substituted
            return node
        if isinstance(node, HirGenericClassTypeObjectExpr):
            if node.class_name == kwargs_name:
                raise self._type_error_cls(
                    f"**{kwargs_name} currently supports only string literal key access"
                )
            if node.subscript_fallback is not None:
                fallback = node.subscript_fallback
                if (
                    isinstance(fallback, HirSubscript)
                    and isinstance(fallback.obj, HirNameRef)
                    and fallback.obj.name == kwargs_name
                    and (not isinstance(fallback.index, HirLiteral) or fallback.index.kind != "str")
                ):
                    raise self._type_error_cls(
                        f"**{kwargs_name} currently supports only string literal key access"
                    )
                substituted = self._substitute_kwargs_access(
                    fallback,
                    kwargs_name,
                    replacements,
                    runtime_replacement,
                )
                assert isinstance(substituted, HirSubscript)
                node.subscript_fallback = substituted
            return node
        if isinstance(node, HirIf):
            node.cond = self._substitute_kwargs_access(
                node.cond, kwargs_name, replacements, runtime_replacement
            )
            node.then_body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.then_body
            ]
            node.elif_clauses = [
                (
                    self._substitute_kwargs_access(
                        cond, kwargs_name, replacements, runtime_replacement
                    ),
                    [
                        self._substitute_kwargs_access(
                            stmt, kwargs_name, replacements, runtime_replacement
                        )
                        for stmt in body
                    ],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [
                    self._substitute_kwargs_access(
                        stmt, kwargs_name, replacements, runtime_replacement
                    )
                    for stmt in node.else_body
                ]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_kwargs_access(
                node.cond, kwargs_name, replacements, runtime_replacement
            )
            node.body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.body
            ]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_kwargs_access(
                node.iterable, kwargs_name, replacements, runtime_replacement
            )
            node.body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.body
            ]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_kwargs_access(
                node.subject, kwargs_name, replacements, runtime_replacement
            )
            for case in node.cases:
                self._substitute_kwargs_match_case(
                    case, kwargs_name, replacements, runtime_replacement
                )
            return node
        if isinstance(node, HirTry):
            node.body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.body
            ]
            node.except_clauses = [
                (
                    exc_type,
                    as_name,
                    [
                        self._substitute_kwargs_access(
                            stmt, kwargs_name, replacements, runtime_replacement
                        )
                        for stmt in body
                    ],
                )
                for exc_type, as_name, body in node.except_clauses
            ]
            node.finally_body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.finally_body
            ]
            return node
        return node

    def _substitute_kwargs_match_case(
        self: GenericCallInferenceContext,
        case: HirMatchCase,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_kwargs_access(
                case.pattern_expr,
                kwargs_name,
                replacements,
                runtime_replacement,
            )
        if case.guard is not None:
            case.guard = self._substitute_kwargs_access(
                case.guard,
                kwargs_name,
                replacements,
                runtime_replacement,
            )
        case.body = [
            self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
            for stmt in case.body
        ]
        for element in case.pattern_elements:
            self._substitute_kwargs_match_case(
                element, kwargs_name, replacements, runtime_replacement
            )
        for field in case.pattern_fields:
            self._substitute_kwargs_match_case(
                field, kwargs_name, replacements, runtime_replacement
            )

    def _rewrite_varargs_body(
        self: GenericCallInferenceContext,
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
                    loop_body = [self._clone_vararg_template(inner) for inner in stmt.body]
                    if func_name == "print":
                        loop_body = self._without_print_sep(loop_body)
                        if index > 0 and "sep" in defaults:
                            rewritten.append(
                                HirExprStmt(
                                    expr=HirCall(
                                        callee=HirNameRef(name="_print"),
                                        args=[self._clone_vararg_replacement(defaults["sep"])],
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
            else:
                rewritten.append(
                    self._substitute_vararg_names(self._clone_vararg_template(stmt), defaults)
                )
        return rewritten

    def _without_print_sep(
        self: GenericCallInferenceContext,
        body: list[HirStatement],
    ) -> list[HirStatement]:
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

    def _clone_vararg_replacement(
        self: GenericCallInferenceContext,
        expr: HirExpression,
    ) -> HirExpression:
        if isinstance(expr, HirNameRef):
            cloned = HirNameRef(name=expr.name, resolved_def=expr.resolved_def)
            cloned.resolved_type = copy.deepcopy(expr.resolved_type)
            return cloned
        return self._clone_vararg_template(expr)

    def _clone_vararg_template(
        self: GenericCallInferenceContext,
        node: _TransformNodeT,
    ) -> _TransformNodeT:
        """复制变参模板，并保持名称绑定和作用域对象的身份。"""
        memo: dict[int, object] = {}
        nodes = cast(Iterable[HirNode], walk_hir([node]))
        for item in nodes:
            if isinstance(item, HirNameRef) and item.resolved_def is not None:
                memo[id(item.resolved_def)] = item.resolved_def
            if isinstance(item, HirExpression) and item.scope is not None:
                memo[id(item.scope)] = item.scope
        return copy.deepcopy(node, memo)
