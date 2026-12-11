"""Function zero-cost EH cache."""

from __future__ import annotations

from dataclasses import dataclass, replace

__all__: list[str] = [
    "FunctionZeroCostCacheMixin",
    "FunctionZeroCostCacheOrchestrator",
]

from cyc.hir.exception_effects import PayloadBorrowEffect
from cyc.hir.nodes import HirFunction
from cyc.hir.symbol_identity import FunctionCapability
from cyc.mir.function_host import FunctionLoweringHost


@dataclass(slots=True)
class FunctionZeroCostCacheOrchestrator:
    """Own uncached queries for function zero-cost eligibility."""

    host: FunctionLoweringHost

    def function_supports_zero_cost_fast_path_uncached(
        self,
        func: HirFunction,
    ) -> bool:
        """Compute whether a function qualifies for the zero-cost EH fast path.

        Args:
            func: HIR function to check.

        Returns:
            ``True`` if the function can safely use the zero-cost ABI.
        """

        host = self.host
        if host._is_legacy_callable_storage_target(func):
            return False
        if func.provenance.builtin_module:
            return True
        if (
            host._lowered_function_name(func)
            in host.function_runtime_vref_method_names
        ):
            return False
        owner_class_name = func.symbol_identity.owner_name
        if (
            owner_class_name is not None
            and host._method_binds_receiver(func)
            and not host._method_owner_supports_zero_cost_fast_path(
                func, owner_class_name
            )
        ):
            return False
        if (
            func.symbol_identity.has(FunctionCapability.ENTRYPOINT)
            and host._function_contains_try(func)
            and host._needs_module_lifecycle_functions()
            and not host._module_lifecycle_is_zero_cost_main_safe()
        ):
            return False
        if (
            host._is_generic_function_template(func)
            or not host._captured_values_support_zero_cost_fast_path(
                func, allow_by_ref=True
            )
            or not host._function_decorators_support_zero_cost_fast_path(func)
        ):
            return False
        if host._is_varargs_template(func) or host._is_kwargs_template(func):
            return False
        for param in func.params:
            param_type = param.type_annotation or (param).resolved_type
            if (
                not host._type_supports_zero_cost_fast_path(param_type)
                and not host._type_can_use_clean_callable_storage_context(param_type)
                and not host._type_is_top_level_vref_list(param_type)
                and not host._type_is_top_level_vref_dict_value(param_type)
                and not host._type_is_top_level_vref_tuple(param_type)
                and not host._type_is_clean_vref_storage_container(param_type)
            ):
                return False
        if (
            not host._type_supports_zero_cost_fast_path(func.return_type)
            and not host._type_can_use_clean_callable_storage_context(func.return_type)
            and not host._function_returns_clean_callable_list_value(func)
            and not host._function_returns_clean_callable_dict_value(func)
            and not host._function_returns_clean_callable_set_value(func)
            and not host._function_returns_clean_callable_tuple_value(func)
            and not host._type_is_top_level_vref_list(func.return_type)
            and not host._type_is_top_level_vref_dict_value(func.return_type)
            and not host._type_is_top_level_vref_tuple(func.return_type)
            and not host._type_is_clean_vref_storage_container(func.return_type)
        ):
            return False
        if host._function_has_unsupported_catch_binding_payload_access(func):
            return False
        payload_effect = host._function_payload_borrow_effect_summary(func)
        if PayloadBorrowEffect.ESCAPE in payload_effect.payload_borrow_effects:
            return False
        if host._function_is_exception_record_identity_helper(func):
            return True
        saved_state = host.capture_function_execution_state()
        host.apply_function_execution_state(
            replace(saved_state, current_hir_function=func)
        )
        try:
            visiting: set[int] = set()
            zero_cost_try_raise_ids = host._zero_cost_try_nested_raise_ids(
                func.body, func, visiting
            )
            clean_context = host._zero_cost_support_clean_context_from_function(func)
            return host._function_body_supports_zero_cost_fast_path(
                func.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            )
        finally:
            host.apply_function_execution_state(saved_state)

class FunctionZeroCostCacheMixin:
    """Compatibility facade delegating to the zero-cost eligibility cache collaborator."""

    def _function_supports_zero_cost_fast_path_uncached(
        self: FunctionLoweringHost,
        func: HirFunction,
    ) -> bool:
        return FunctionZeroCostCacheOrchestrator(
            self
        ).function_supports_zero_cost_fast_path_uncached(func)
