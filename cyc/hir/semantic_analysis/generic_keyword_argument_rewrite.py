"""Keyword argument rewriting responsibility for generic call inference."""

from __future__ import annotations

import copy
from typing import overload, override

from cyc.hir.expression_nodes import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirDictLiteral,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirSetLiteral,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirUnaryOp,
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

__all__: list[str] = ["KeywordArgumentRewriteMixin"]


class KeywordArgumentRewriteMixin(GenericCallInferenceMixinBase):
    """Encapsulate specialization and substitution rules for the variadic_rewrite phase."""

    @overload
    def _substitute_kwargs_access(
        self,
        node: HirExpression,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirExpression: ...

    @overload
    def _substitute_kwargs_access(
        self,
        node: HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirStatement: ...

    @override
    def _substitute_kwargs_access(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirExpression | HirStatement:
        if (
            isinstance(node, HirSubscript)
            and isinstance(node.obj, HirNameRef)
            and node.obj.name == kwargs_name
        ):
            key = node.index
            if (
                not isinstance(key, HirLiteral)
                or key.kind != "str"
                or not isinstance(key.value, str)
            ):
                raise self._type_error_cls(
                    f"**{kwargs_name} currently supports only string literal key access"
                )
            replacement = replacements.get(key.value)
            if replacement is None and runtime_replacement is not None:
                replacement = HirSubscript(
                    obj=copy.deepcopy(runtime_replacement),
                    index=copy.deepcopy(key),
                )
                replacement.scope = node.scope
            if replacement is None:
                raise self._type_error_cls(
                    f"Missing keyword argument {key.value} for **{kwargs_name}"
                )
            return copy.deepcopy(replacement)
        return self._substitute_kwargs_access_children(
            node, kwargs_name, replacements, runtime_replacement
        )

    @overload
    def _substitute_kwargs_access_children(
        self,
        node: HirExpression,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirExpression: ...

    @overload
    def _substitute_kwargs_access_children(
        self,
        node: HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirStatement: ...

    @override
    def _substitute_kwargs_access_children(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirExpression | HirStatement:
        for handler in (
            self._substitute_kwargs_simple,
            self._substitute_kwargs_call,
            self._substitute_kwargs_operator,
            self._substitute_kwargs_collection,
            self._substitute_kwargs_special,
            self._substitute_kwargs_control,
        ):
            result = handler(node, kwargs_name, replacements, runtime_replacement)
            if result is not None:
                return result
        return node

    def _substitute_kwargs_simple(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None,
    ) -> HirExpression | HirStatement | None:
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
        return None

    def _substitute_kwargs_call(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None,
    ) -> HirExpression | HirStatement | None:
        if not isinstance(node, HirCall):
            return None
        node.callee = self._substitute_kwargs_access(
            node.callee, kwargs_name, replacements, runtime_replacement
        )
        node.args = [
            self._substitute_kwargs_access(
                arg, kwargs_name, replacements, runtime_replacement
            )
            for arg in node.args
        ]
        node.kwargs = {
            name: self._substitute_kwargs_access(
                arg, kwargs_name, replacements, runtime_replacement
            )
            for name, arg in node.kwargs.items()
        }
        rewritten_unpack_args: list[HirKwStarArg] = []
        for arg in node.kw_unpack_args:
            rewritten_arg = self._substitute_kwargs_access(
                arg,
                kwargs_name,
                replacements,
                runtime_replacement,
            )
            if not isinstance(rewritten_arg, HirKwStarArg):
                raise TypeError("kwargs rewrite must preserve ** argument nodes")
            rewritten_unpack_args.append(rewritten_arg)
        node.kw_unpack_args = rewritten_unpack_args
        return node

    def _substitute_kwargs_operator(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None,
    ) -> HirExpression | HirStatement | None:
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
        return None

    def _substitute_kwargs_collection(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None,
    ) -> HirExpression | HirStatement | None:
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
        return None

    def _substitute_kwargs_special(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None,
    ) -> HirExpression | HirStatement | None:
        if isinstance(node, HirGenericClassConsExpr):
            fallback = node.call_metadata.fallback
            if fallback is not None:
                if (
                    isinstance(fallback.callee, HirSubscript)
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
                    isinstance(fallback.obj, HirNameRef)
                    and fallback.obj.name == kwargs_name
                    and (
                        not isinstance(fallback.index, HirLiteral)
                        or fallback.index.kind != "str"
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
                assert isinstance(substituted, HirSubscript)
                node.subscript_fallback = substituted
            return node
        return None

    def _substitute_kwargs_control(
        self,
        node: HirExpression | HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None,
    ) -> HirExpression | HirStatement | None:
        if isinstance(node, HirIf):
            node.cond = self._substitute_kwargs_access(
                node.cond, kwargs_name, replacements, runtime_replacement
            )
            node.then_body = [
                self._substitute_kwargs_access(
                    stmt, kwargs_name, replacements, runtime_replacement
                )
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
                self._substitute_kwargs_access(
                    stmt, kwargs_name, replacements, runtime_replacement
                )
                for stmt in node.body
            ]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_kwargs_access(
                node.iterable, kwargs_name, replacements, runtime_replacement
            )
            node.body = [
                self._substitute_kwargs_access(
                    stmt, kwargs_name, replacements, runtime_replacement
                )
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
                self._substitute_kwargs_access(
                    stmt, kwargs_name, replacements, runtime_replacement
                )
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
                self._substitute_kwargs_access(
                    stmt, kwargs_name, replacements, runtime_replacement
                )
                for stmt in node.finally_body
            ]
            return node
        return None

    @override
    def _substitute_kwargs_match_case(
        self,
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
            self._substitute_kwargs_access(
                stmt, kwargs_name, replacements, runtime_replacement
            )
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
