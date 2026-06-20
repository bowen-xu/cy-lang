"""Shared context helpers for exception ABI migration boundaries."""

from __future__ import annotations

from cyc.hir.nodes import HirFunction
from cyc.mir.exception_abi import ExceptionLoweringMode


class ExceptionAbiContextMixin:
    """Expose exception ABI policy without leaking raw MIR metadata reads."""

    def _mir_function_uses_zero_cost_exception_abi(self, func) -> bool:
        mode = getattr(func, "exception_lowering_mode", ExceptionLoweringMode.ZERO_COST)
        if mode is None:
            mode = ExceptionLoweringMode.ZERO_COST
        return mode == ExceptionLoweringMode.ZERO_COST

    def _current_function_uses_zero_cost_exception_abi(self) -> bool:
        current_func = getattr(self, "_current_func", None)
        return current_func is not None and self._mir_function_uses_zero_cost_exception_abi(current_func)

    def _current_function_can_use_clean_dynamic_dispatch(self) -> bool:
        return self._current_function_uses_zero_cost_exception_abi()

    def _current_function_uses_zero_cost_call_cleanup(self) -> bool:
        uses_zero_cost = getattr(self, "_uses_zero_cost_exceptions", None)
        if not callable(uses_zero_cost) or not uses_zero_cost():
            return False
        return self._current_function_uses_zero_cost_exception_abi()

    def _call_site_uses_clean_value_param_abi(self, func: HirFunction | None) -> bool:
        if func is None:
            return True
        lowered_name = self._lowered_function_name(func)
        return not self._is_legacy_callable_storage_target_name(lowered_name)

    def _is_legacy_callable_storage_target_name(self, lowered_name: str) -> bool:
        return lowered_name in getattr(self, "_legacy_callable_storage_target_names", set())

    def _is_legacy_callable_storage_target(self, func: HirFunction) -> bool:
        lowered_name_fn = getattr(self, "_lowered_function_name", None)
        lowered_name = lowered_name_fn(func) if callable(lowered_name_fn) else func.name
        return self._is_legacy_callable_storage_target_name(lowered_name)

    def _function_is_unsupported_exception_abi_boundary(self, resolved) -> bool:
        supports_zero_cost = getattr(self, "_function_supports_zero_cost_fast_path", None)
        if supports_zero_cost is None or not isinstance(resolved, HirFunction):
            return False
        if resolved.name == "main":
            return False
        return not supports_zero_cost(resolved)
