"""Unified structured exception effect analysis for HIR statements and expressions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from cyc.hir.exception_effects import (
    CatchExitEffect,
    ExceptionEffectSummary,
)
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDel,
    HirDictLiteral,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirGlobal,
    HirHasattr,
    HirIf,
    HirImport,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirNonlocal,
    HirPass,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirStatement,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTypeAlias,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
    HirWhile,
)

__all__: list[str] = [
    "DefaultExceptionEffectResolver",
    "ExceptionEffectResolver",
    "HirExceptionEffectAnalyzer",
]


class ExceptionEffectResolver(Protocol):
    """Provide effects for semantic leaf nodes that cannot be determined by structural traversal alone."""

    def expression_leaf_effect(
        self,
        expression: HirExpression,
    ) -> ExceptionEffectSummary:
        """Return the expression's own effect, excluding child expressions."""
        ...

    def statement_leaf_effect(self, statement: object) -> ExceptionEffectSummary:
        """Return the statement's own effect, excluding child statements and expressions."""
        ...

    def catches_all(self, exception_name: str) -> bool:
        """Return whether an except type consumes all Cy exceptions."""
        ...


class DefaultExceptionEffectResolver:
    """Conservative default resolver; unresolved call/new/raise nodes are always treated as unknown unwind."""

    def expression_leaf_effect(
        self,
        expression: HirExpression,
    ) -> ExceptionEffectSummary:
        """Return the default expression leaf effect."""

        if isinstance(expression, (HirCall, HirNewExpr)):
            return ExceptionEffectSummary.dynamic_call()
        return ExceptionEffectSummary.no_effect()

    def statement_leaf_effect(self, statement: object) -> ExceptionEffectSummary:
        """Return the default statement leaf effect."""

        if isinstance(statement, HirRaise):
            if statement.expr is None:
                return ExceptionEffectSummary.exit(CatchExitEffect.RETHROW)
            return ExceptionEffectSummary.dynamic_call()
        return ExceptionEffectSummary.no_effect()

    def catches_all(self, exception_name: str) -> bool:
        """Recognize built-in language catch-all types."""

        return exception_name in {"BaseException", "Exception"}


class HirExceptionEffectAnalyzer:
    """Compose HIR exception effects according to explicit node rules."""

    _resolver: ExceptionEffectResolver

    def __init__(self, resolver: ExceptionEffectResolver | None = None) -> None:
        self._resolver = resolver or DefaultExceptionEffectResolver()

    def analyze_body(self, body: Sequence[HirStatement]) -> ExceptionEffectSummary:
        """Compose a statement body in source order."""

        return ExceptionEffectSummary.sequence(
            *(self.analyze_statement(statement) for statement in body)
        )

    def analyze_statement(self, statement: object) -> ExceptionEffectSummary:
        """Analyze a single HIR statement; fail-closed on unknown types."""

        leaf = self._resolver.statement_leaf_effect(statement)
        if isinstance(statement, HirVarDecl):
            return self._with_optional_expression(leaf, statement.initializer)
        if isinstance(statement, HirAssign):
            return ExceptionEffectSummary.sequence(
                self.analyze_expression(statement.target),
                self.analyze_expression(statement.value),
                leaf,
            )
        if isinstance(statement, HirDel):
            return ExceptionEffectSummary.sequence(
                self.analyze_expression(statement.target), leaf
            )
        if isinstance(statement, HirReturn):
            return ExceptionEffectSummary.sequence(
                self._analyze_optional_expression(statement.value),
                leaf,
                ExceptionEffectSummary.exit(CatchExitEffect.RETURN),
            )
        if isinstance(statement, HirExprStmt):
            return ExceptionEffectSummary.sequence(
                self.analyze_expression(statement.expr), leaf
            )
        if isinstance(statement, HirIf):
            branches = [self.analyze_body(statement.then_body)]
            branches.extend(
                ExceptionEffectSummary.sequence(
                    self.analyze_expression(condition),
                    self.analyze_body(body),
                )
                for condition, body in statement.elif_clauses
            )
            if statement.else_body is not None:
                branches.append(self.analyze_body(statement.else_body))
            return ExceptionEffectSummary.join(
                leaf,
                ExceptionEffectSummary.branch(
                    self.analyze_expression(statement.cond),
                    *branches,
                ),
            )
        if isinstance(statement, HirWhile):
            return ExceptionEffectSummary.join(
                leaf,
                ExceptionEffectSummary.sequence(
                    self.analyze_expression(statement.cond),
                    self.analyze_body(statement.body),
                ).within_loop(),
            )
        if isinstance(statement, HirFor):
            return ExceptionEffectSummary.join(
                leaf,
                ExceptionEffectSummary.sequence(
                    self.analyze_expression(statement.iterable),
                    self.analyze_body(statement.body),
                ).within_loop(),
            )
        if isinstance(statement, HirMatch):
            branches: list[ExceptionEffectSummary] = []
            for case in statement.cases:
                branches.append(
                    ExceptionEffectSummary.sequence(
                        self._analyze_optional_expression(case.pattern_expr),
                        self._analyze_optional_expression(case.guard),
                        self.analyze_body(case.body),
                    )
                )
            return ExceptionEffectSummary.join(
                leaf,
                ExceptionEffectSummary.branch(
                    self.analyze_expression(statement.subject),
                    *branches,
                ),
            )
        if isinstance(statement, HirBreak):
            return ExceptionEffectSummary.join(
                leaf, ExceptionEffectSummary.exit(CatchExitEffect.BREAK)
            )
        if isinstance(statement, HirContinue):
            return ExceptionEffectSummary.join(
                leaf, ExceptionEffectSummary.exit(CatchExitEffect.CONTINUE)
            )
        if isinstance(statement, (HirPass, HirNonlocal, HirGlobal, HirTypeAlias)):
            return leaf
        if isinstance(statement, HirTry):
            handlers = [
                self.analyze_body(handler_body)
                for _, _, handler_body in statement.except_clauses
            ]
            caught_names = {
                exception_name
                for exception_name, _, _ in statement.except_clauses
            }
            catches_all = any(
                self._resolver.catches_all(exception_name)
                for exception_name in caught_names
            )
            return ExceptionEffectSummary.join(
                leaf,
                ExceptionEffectSummary.try_region(
                    self.analyze_body(statement.body),
                    handlers,
                    self.analyze_body(statement.finally_body),
                    caught_names=caught_names,
                    catches_all=catches_all,
                ),
            )
        if isinstance(statement, HirRaise):
            return ExceptionEffectSummary.sequence(
                self._analyze_optional_expression(statement.expr), leaf
            )
        # Nested declarations do not execute their bodies at declaration time. Their
        # decorators/defaults are already represented by semantic metadata callbacks.
        if isinstance(statement, (HirFunction, HirClass, HirImport)):
            return leaf
        if isinstance(statement, HirStatement):
            return ExceptionEffectSummary.join(
                leaf, ExceptionEffectSummary.unknown_node(statement)
            )
        return ExceptionEffectSummary.unknown_node(statement)

    def analyze_expression(
        self,
        expression: HirExpression,
    ) -> ExceptionEffectSummary:
        """Analyze a single HIR expression; each known subclass has an explicit structural rule."""

        leaf = self._resolver.expression_leaf_effect(expression)
        if isinstance(expression, (HirLiteral, HirNameRef)):
            return leaf
        if isinstance(expression, HirArrayConsExpr):
            return self._with_expressions(leaf, expression.elements)
        if isinstance(expression, HirGenericClassConsExpr):
            resolved = expression.call_metadata.fallback or expression.resolved_call
            if isinstance(resolved, HirExpression):
                return ExceptionEffectSummary.join(
                    leaf, self.analyze_expression(resolved)
                )
            return self._with_call_arguments(
                leaf,
                expression.args,
                expression.kwargs,
                expression.kw_unpack_args,
            )
        if isinstance(expression, HirVariantConsExpr):
            return self._with_expressions(leaf, [expression.value])
        if isinstance(expression, HirBinOp):
            return self._with_expressions(leaf, [expression.left, expression.right])
        if isinstance(expression, HirUnaryOp):
            return self._with_expressions(leaf, [expression.operand])
        if isinstance(expression, HirCall):
            return self._with_call_arguments(
                self._with_expressions(leaf, [expression.callee]),
                expression.args,
                expression.kwargs,
                expression.kw_unpack_args,
            )
        if isinstance(expression, (HirStarArg, HirKwStarArg)):
            return self._with_expressions(leaf, [expression.value])
        if isinstance(expression, HirSubscript):
            return self._with_expressions(leaf, [expression.obj, expression.index])
        if isinstance(expression, HirAttr):
            return self._with_expressions(leaf, [expression.obj])
        if isinstance(expression, HirTernary):
            return ExceptionEffectSummary.join(
                leaf,
                ExceptionEffectSummary.branch(
                    self.analyze_expression(expression.cond),
                    self.analyze_expression(expression.true_val),
                    self.analyze_expression(expression.false_val),
                ),
            )
        if isinstance(expression, HirSlice):
            return self._with_optional_expressions(
                leaf, [expression.start, expression.stop, expression.step]
            )
        if isinstance(expression, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return self._with_expressions(leaf, expression.elements)
        if isinstance(expression, HirDictLiteral):
            return self._with_expressions(
                leaf,
                [item for entry in expression.entries for item in entry],
            )
        if isinstance(expression, (HirRefExpr, HirCrefExpr, HirVrefExpr)):
            return self._with_expressions(leaf, [expression.target])
        if isinstance(expression, HirCrefLoadExpr):
            return self._with_expressions(leaf, [expression.source])
        if isinstance(expression, HirUnsafeCastExpr):
            return self._with_expressions(leaf, [expression.value])
        if isinstance(expression, HirNewExpr):
            return self._with_call_arguments(
                self._with_optional_expression(leaf, expression.placement),
                expression.args,
                expression.kwargs,
                expression.kw_unpack_args,
            )
        if isinstance(expression, HirIsinstance):
            return self._with_expressions(leaf, [expression.expr])
        if isinstance(expression, HirHasattr):
            return self._with_expressions(leaf, [expression.obj])
        if isinstance(expression, HirTypeExpr):
            return self._with_expressions(leaf, [expression.expr])
        if isinstance(expression, HirGenericClassTypeObjectExpr):
            return leaf
        return ExceptionEffectSummary.join(
            leaf, ExceptionEffectSummary.unknown_node(expression)
        )

    def _with_call_arguments(
        self,
        summary: ExceptionEffectSummary,
        args: Sequence[HirExpression],
        kwargs: Mapping[str, HirExpression],
        kw_unpack_args: Sequence[HirExpression],
    ) -> ExceptionEffectSummary:
        return self._with_expressions(
            summary,
            [*args, *kwargs.values(), *kw_unpack_args],
        )

    def _with_expressions(
        self,
        summary: ExceptionEffectSummary,
        expressions: Sequence[HirExpression],
    ) -> ExceptionEffectSummary:
        return ExceptionEffectSummary.sequence(
            summary,
            *(self.analyze_expression(expression) for expression in expressions),
        )

    def _with_optional_expressions(
        self,
        summary: ExceptionEffectSummary,
        expressions: Sequence[HirExpression | None],
    ) -> ExceptionEffectSummary:
        return ExceptionEffectSummary.sequence(
            summary,
            *(self._analyze_optional_expression(item) for item in expressions),
        )

    def _with_optional_expression(
        self,
        summary: ExceptionEffectSummary,
        expression: HirExpression | None,
    ) -> ExceptionEffectSummary:
        return ExceptionEffectSummary.sequence(
            summary, self._analyze_optional_expression(expression)
        )

    def _analyze_optional_expression(
        self,
        expression: HirExpression | None,
    ) -> ExceptionEffectSummary:
        if expression is None:
            return ExceptionEffectSummary.no_effect()
        return self.analyze_expression(expression)
