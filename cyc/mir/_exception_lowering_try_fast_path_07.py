"""Exception lowering 的 try_fast_path 职责分片 7。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    BUILTIN_EXCEPTIONS,
    HirCall,
    HirExpression,
    HirFunction,
    HirNewExpr,
    HirTry,
    _ExceptBindingUseKind,
    exception_matches,
)

class _ExceptionLoweringTryFastPath07:
    """封装 try_fast_path 相关的 zero-cost EH 行为。"""

    def _try_except_finally_supports_zero_cost_fast_path(
        self,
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
        if not stmt.except_clauses or not getattr(stmt, "finally_body", None):
            return False
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if current_func is not None and not self._uses_zero_cost_exceptions(current_func):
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

    def _desugar_try_except_finally(self, stmt: HirTry) -> HirTry:
        inner = HirTry(
            body=stmt.body,
            except_clauses=stmt.except_clauses,
            finally_body=[],
        )
        if hasattr(stmt, "_except_decls"):
            inner._except_decls = getattr(stmt, "_except_decls")
        return HirTry(
            body=[inner],
            except_clauses=[],
            finally_body=stmt.finally_body,
        )

    def _stmt_has_unwind_call_with_cleanup_temporary(
        self,
        stmt,
        current_func: HirFunction | None,
        visiting: set[int],
    ) -> bool:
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
                    args = list(getattr(node, "args", []) or [])
                    kwargs = getattr(node, "kwargs", None) or {}
                    args.extend(kwargs.values())
                    if (
                        any(self._expr_creates_cleanup_temporary(arg) for arg in args)
                        and not self._unwind_call_with_cleanup_temporary_is_supported(node, resolved, current_func)
                    ):
                        return True
        return False

    def _unwind_call_with_cleanup_temporary_is_supported(
        self,
        call: HirCall,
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

    def _expr_creates_cleanup_temporary(self, expr: HirExpression) -> bool:
        for node in self._walk_expressions(expr):
            if isinstance(node, HirNewExpr):
                return True
            if isinstance(node, HirCall) and self._type_needs_cleanup(getattr(node, "resolved_type", None)):
                return True
        return False

    def _zero_cost_catch_binding_needs_dynamic_payload(
        self,
        caught_name: str | None,
        as_name: str | None,
        body,
        thrown_names: set[str] | None = None,
    ) -> bool:
        if not as_name:
            return False
        use_kind = self._except_binding_use_kind(as_name, body, caught_name, thrown_names)
        if use_kind is _ExceptBindingUseKind.UNUSED:
            return False
        if self._zero_cost_catch_payload_class_name(caught_name) is not None:
            return False
        if not self._thrown_names_may_include_user_payload(caught_name, thrown_names):
            return False
        if use_kind is _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW:
            return False
        if use_kind is _ExceptBindingUseKind.PAYLOAD_FIELD:
            return False
        return self._thrown_names_may_include_user_payload(caught_name, thrown_names)

    def _zero_cost_payload_field_allowed_for_catch_binding(
        self,
        caught_name: str | None,
        as_name: str | None,
        body,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._zero_cost_payload_field_has_unique_user_exception(caught_name, thrown_names):
            return True
        if not as_name:
            return False
        return self._except_binding_payload_field_uses_are_type_guarded(
            as_name,
            body,
            thrown_names,
        )

    def _caught_name_can_match_user_exception(self, caught_name: str | None) -> bool:
        if caught_name is None:
            return True
        if caught_name in getattr(self, "_class_fields", {}):
            return True
        return caught_name in BUILTIN_EXCEPTIONS and exception_matches("Exception", caught_name)

    def _thrown_names_have_unknown_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        return (
            thrown_names is None
            or "BaseException" in thrown_names
        ) and self._caught_name_can_match_user_exception(caught_name)

    def _thrown_names_may_include_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return True
        return any(
            self._exception_class_matches(exact_name, caught_name)
            for exact_name in (thrown_names or set())
            if exact_name in getattr(self, "_class_fields", {})
        )
