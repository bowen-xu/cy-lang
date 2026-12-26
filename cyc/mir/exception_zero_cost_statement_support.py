"""Analyze zero-cost EH fast-path support for statements and try/finally."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirRaise,
    HirTry,
    HirTupleType,
    HirVarDecl,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionZeroCostStatementSupportMixin"]


class ExceptionZeroCostStatementSupportMixin:
    """Provide fast-path checks for raise, declarations, and normal-only finally."""

    def _zero_cost_raise_supported_in_user_exception_ctor(
        self: ExceptionFinallyHost,
        stmt: HirRaise,
        ctor: HirFunction | None,
        visiting: set[int],
        *,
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
        dict_view_iterator_names = clean_callable_dict_view_iterator_names
        if self._zero_cost_builtin_raise_supported_in_user_exception_ctor(
            stmt,
            ctor,
            visiting,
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
            clean_callable_dict_view_iterator_names=dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return True
        if not self._is_user_exception_raise(stmt):
            return False
        expr = stmt.expr
        if isinstance(expr, HirCall) and (
            expr.runtime_kwarg_sources or expr.kw_unpack_args
        ):
            return False
        if isinstance(expr, HirCall):
            for arg in [*expr.args, *(expr.kwargs or {}).values()]:
                if self._expr_uses_dynamic_exception_abi_call(
                    arg,
                    current_func=ctor,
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
                    clean_callable_dict_view_iterator_names=dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return False
                if (
                    ctor is not None
                    and self._expr_calls_explicit_exception_abi_function(
                        arg,
                        ctor,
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
                        clean_callable_dict_view_iterator_names=dict_view_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
                    )
                ):
                    return False
        return self._raise_supports_zero_cost_fast_path(stmt, visiting=visiting)

    def _zero_cost_expr_is_call_free(
        self: ExceptionFinallyHost,
        expr: HirExpression,
    ) -> bool:
        return not any(
            isinstance(node, HirCall) for node in self._walk_expressions(expr)
        )

    def _var_decl_supports_zero_cost_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirVarDecl,
        current_func: HirFunction | None,
        *,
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
        _ = legacy_callable_boundary_names
        typ = stmt.type_annotation or stmt.resolved_type
        if not isinstance(current_func, HirFunction):
            return False
        typ = self._canonical_type(typ)
        clean_callable_names = clean_callable_names or self._clean_callable_param_names(
            current_func
        )
        if isinstance(typ, HirFuncType):
            if stmt.initializer is None:
                return True
            if self._callable_decl_has_later_legacy_redefinition(stmt) and (
                self._expr_is_legacy_callable_boundary_source(stmt.initializer)
                or self._expr_is_clean_callable_value_or_storage_element(
                    stmt.initializer,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                )
                or (
                    isinstance(stmt.function_alias_target, HirFunction)
                    and self._callable_target_can_use_clean_abi(
                        stmt.function_alias_target
                    )
                )
            ):
                return True
            if (
                stmt.name not in clean_callable_names
                and self._expr_is_legacy_callable_boundary_source(stmt.initializer)
            ):
                return True
            return self._expr_is_clean_callable_value_or_storage_element(
                stmt.initializer,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
            )
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        if self._local_exact_class_value_decl_supports_zero_cost_fast_path(stmt, typ):
            return True
        if isinstance(
            typ, HirTupleType
        ) and self._tuple_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_callable_tuple_names,
        ):
            return True
        if isinstance(
            typ, HirArrayType
        ) and self._array_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_callable_array_names,
        ):
            return True
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
            clean_callable_dict_names,
            clean_callable_tuple_names,
        ):
            return True
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._tuple_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            return True
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_array_names,
            clean_callable_array_iterator_names,
        ):
            return True
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        if not any(
            std_container_type_args(typ, self._classes, name) is not None
            for name in ("list", "dict", "set")
        ):
            return False
        if (
            self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_list_names,
                clean_callable_tuple_names,
            )
            or self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_list_names=clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._set_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_set_names,
            )
        ):
            return self._function_signature_supports_no_unwind_container_fast_path(
                current_func
            )
        if self._type_contains_explicit_dynamic_exception_abi(typ):
            return False
        return self._function_signature_supports_no_unwind_container_fast_path(
            current_func
        )

    @remembered_analysis
    def _try_finally_supports_zero_cost_normal_only(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        current_func = current_func or self._current_hir_func
        if current_func is not None and not self._uses_zero_cost_exceptions(
            current_func
        ):
            return False
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if stmt.except_clauses or not stmt.finally_body:
            return False
        # A normal-only try cannot exit early from its body; finally return can terminate the path directly.
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_return=True,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
            allow_nested_non_unwinding_try=True,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context[
                "clean_callable_list_iterator_names"
            ],
            clean_callable_set_iterator_names=clean_context[
                "clean_callable_set_iterator_names"
            ],
            clean_callable_tuple_iterator_names=clean_context[
                "clean_callable_tuple_iterator_names"
            ],
            clean_callable_array_iterator_names=clean_context[
                "clean_callable_array_iterator_names"
            ],
            clean_callable_dict_view_iterator_names=clean_context[
                "clean_callable_dict_view_iterator_names"
            ],
            legacy_callable_boundary_names=clean_context[
                "legacy_callable_boundary_names"
            ],
        ):
            return False
        return self._try_finally_normal_only_try_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
            clean_context=clean_context,
        )
