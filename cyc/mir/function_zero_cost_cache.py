"""函数 zero-cost EH 缓存。"""

from __future__ import annotations

from dataclasses import replace

__all__: list[str] = ["FunctionZeroCostCacheMixin"]

from cyc.hir.exception_effects import PayloadBorrowEffect
from cyc.hir.nodes import HirFunction
from cyc.hir.symbol_identity import FunctionCapability
from cyc.mir.function_host import FunctionLoweringHost


class FunctionZeroCostCacheMixin:
    """封装 declaration_lowering 相关的 MIR lowering 行为。"""

    def _function_supports_zero_cost_fast_path_uncached(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        if self._is_legacy_callable_storage_target(func):
            return False
        if func.provenance.builtin_module:
            return True
        if (
            self._lowered_function_name(func)
            in (self).function_runtime_vref_method_names
        ):
            return False
        owner_class_name = func.symbol_identity.owner_name
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(
                func, owner_class_name
            )
        ):
            return False
        if (
            func.symbol_identity.has(FunctionCapability.ENTRYPOINT)
            and self._function_contains_try(func)
            and self._needs_module_lifecycle_functions()
            and not self._module_lifecycle_is_zero_cost_main_safe()
        ):
            return False
        if (
            self._is_generic_function_template(func)
            or not self._captured_values_support_zero_cost_fast_path(
                func, allow_by_ref=True
            )
            or not self._function_decorators_support_zero_cost_fast_path(func)
        ):
            return False
        if self._is_varargs_template(func) or self._is_kwargs_template(func):
            return False
        for param in func.params:
            param_type = param.type_annotation or (param).resolved_type
            if (
                not self._type_supports_zero_cost_fast_path(param_type)
                and not self._type_can_use_clean_callable_storage_context(param_type)
                and not self._type_is_top_level_vref_list(param_type)
                and not self._type_is_top_level_vref_dict_value(param_type)
                and not self._type_is_top_level_vref_tuple(param_type)
                and not self._type_is_clean_vref_storage_container(param_type)
            ):
                return False
        if (
            not self._type_supports_zero_cost_fast_path(func.return_type)
            and not self._type_can_use_clean_callable_storage_context(func.return_type)
            and not self._function_returns_clean_callable_list_value(func)
            and not self._function_returns_clean_callable_dict_value(func)
            and not self._function_returns_clean_callable_set_value(func)
            and not self._function_returns_clean_callable_tuple_value(func)
            and not self._type_is_top_level_vref_list(func.return_type)
            and not self._type_is_top_level_vref_dict_value(func.return_type)
            and not self._type_is_top_level_vref_tuple(func.return_type)
            and not self._type_is_clean_vref_storage_container(func.return_type)
        ):
            return False
        if self._function_has_unsupported_catch_binding_payload_access(func):
            return False
        payload_effect = self._function_payload_borrow_effect_summary(func)
        if PayloadBorrowEffect.ESCAPE in payload_effect.payload_borrow_effects:
            return False
        if self._function_is_exception_record_identity_helper(func):
            return True
        saved_state = self.capture_function_execution_state()
        self.apply_function_execution_state(
            replace(saved_state, current_hir_function=func)
        )
        try:
            visiting: set[int] = set()
            zero_cost_try_raise_ids = self._zero_cost_try_nested_raise_ids(
                func.body, func, visiting
            )
            clean_context = self._zero_cost_support_clean_context_from_function(func)
            return self._function_body_supports_zero_cost_fast_path(
                func.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            )
        finally:
            self.apply_function_execution_state(saved_state)
