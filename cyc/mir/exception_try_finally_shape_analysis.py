"""Analyze combined try/except/finally structures and cleanup temporaries."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirNewExpr,
    HirStatement,
    HirTry,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.lowering_session_facade import MirLoweringSessionFacade
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionTryFinallyShapeAnalysisMixin"]


def _direct_expression_children(expression: HirExpression) -> list[HirExpression]:
    """Return the immediate child expressions visited by MIR expression walks."""

    children: list[HirExpression] = []
    if isinstance(expression, HirGenericClassConsExpr):
        resolved_cons = (
            expression.call_metadata.fallback or expression.resolved_call
        )
        if isinstance(resolved_cons, HirExpression):
            children.append(resolved_cons)
    children.extend(
        child
        for child in direct_hir_children(expression)
        if isinstance(child, HirExpression)
    )
    return children


def _node_directly_creates_cleanup_temporary(
    host: ExceptionFinallyHost,
    node: HirExpression,
) -> bool:
    """Report whether ``node`` itself materializes an owned temporary requiring cleanup."""

    if isinstance(node, HirNewExpr):
        return True
    return isinstance(node, HirCall) and host._type_needs_cleanup(
        node.resolved_type
    )


def _subexpr_creates_cleanup_temporary(
    host: ExceptionFinallyHost,
    root: HirExpression,
    memo: dict[int, bool],
) -> bool:
    """Evaluate and memoize cleanup-temporary creation bottom-up across an expression DAG."""

    cached = memo.get(id(root))
    if cached is not None:
        return cached
    stack: list[tuple[HirExpression, bool]] = [(root, False)]
    active: set[int] = set()
    while stack:
        node, children_evaluated = stack.pop()
        node_id = id(node)
        if node_id in memo:
            continue
        if not children_evaluated:
            if _node_directly_creates_cleanup_temporary(host, node):
                memo[node_id] = True
                continue
            if node_id in active:
                continue
            active.add(node_id)
            stack.append((node, True))
            for child in _direct_expression_children(node):
                child_id = id(child)
                if child_id not in memo and child_id not in active:
                    stack.append((child, False))
            continue
        active.discard(node_id)
        memo[node_id] = any(
            memo.get(id(child), False)
            for child in _direct_expression_children(node)
        )
    return memo.get(id(root), False)


class ExceptionTryFinallyShapeAnalysisMixin:
    """Provide structural normalization and cleanup checks for combined try/finally."""

    @remembered_analysis
    def _try_except_finally_supports_zero_cost_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if not stmt.except_clauses or not stmt.finally_body:
            return False
        current_func = current_func or self._current_hir_func
        if current_func is not None and not self._uses_zero_cost_exceptions(
            current_func
        ):
            return False
        return self._try_supports_zero_cost_fast_path(
            self._desugar_try_except_finally(stmt),
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )

    def _desugar_try_except_finally(self: ExceptionFinallyHost, stmt: HirTry) -> HirTry:
        inner = HirTry(
            body=stmt.body,
            except_clauses=stmt.except_clauses,
            finally_body=[],
        )
        inner.except_decls = stmt.except_decls
        return HirTry(
            body=[inner],
            except_clauses=[],
            finally_body=stmt.finally_body,
        )

    def _stmt_has_unwind_call_with_cleanup_temporary(
        self: ExceptionFinallyHost,
        stmt: HirStatement,
        current_func: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        memo: dict[int, bool] = {}
        owner: object = self
        uses_default_probe = isinstance(owner, MirLoweringSessionFacade)
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                targets = self._call_target_functions(node)
                if not targets:
                    continue
                for resolved in targets:
                    if current_func is not None and resolved is current_func:
                        return True
                    if not self._function_exception_effect_summary(
                        resolved,
                        visiting,
                    ).may_unwind:
                        continue
                    args = list(node.args)
                    kwargs = node.kwargs or {}
                    args.extend(kwargs.values())
                    has_cleanup_arg = (
                        any(
                            _subexpr_creates_cleanup_temporary(self, arg, memo)
                            for arg in args
                        )
                        if uses_default_probe
                        else any(
                            self._expr_creates_cleanup_temporary(arg)
                            for arg in args
                        )
                    )
                    if (
                        has_cleanup_arg
                        and not self._unwind_call_with_cleanup_temporary_is_supported(
                            node, resolved, current_func
                        )
                    ):
                        return True
        return False

    def _unwind_call_with_cleanup_temporary_is_supported(
        self: ExceptionFinallyHost,
        _call: HirCall,
        resolved: HirFunction,
        current_func: HirFunction | None,
    ) -> bool:
        if current_func is not None and resolved is current_func:
            return False
        supports_zero_cost = self._function_supports_zero_cost_fast_path
        is_unsupported_boundary = self._function_is_unsupported_exception_abi_boundary
        if is_unsupported_boundary(resolved):
            return False
        return supports_zero_cost(resolved)

    def _expr_creates_cleanup_temporary(
        self: ExceptionFinallyHost,
        expr: HirExpression,
    ) -> bool:
        for node in self._walk_expressions(expr):
            if isinstance(node, HirNewExpr):
                return True
            if isinstance(node, HirCall) and self._type_needs_cleanup(
                node.resolved_type
            ):
                return True
        return False
