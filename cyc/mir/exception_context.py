"""Shared context helpers for exception ABI migration boundaries."""

from __future__ import annotations

from cyc.hir.nodes import HirFunction
from cyc.mir.exception_abi import (
    ExceptionLoweringMode,
    function_requires_explicit_exception_state_fallback,
    hir_function_allows_explicit_exception_state_abi,
    hir_method_allows_explicit_exception_state_abi,
    uses_explicit_exception_state_abi,
)


class ExceptionAbiContextMixin:
    """Expose explicit-state ABI context without leaking MIR metadata reads."""

    def _current_function_uses_explicit_exception_state_abi(self) -> bool:
        current_func = getattr(self, "_current_func", None)
        return current_func is not None and uses_explicit_exception_state_abi(current_func)

    def _call_site_should_use_explicit_exception_abi(
        self,
        func: HirFunction | None,
        lowered_name: str,
    ) -> bool:
        if lowered_name in getattr(self, "_exception_abi_function_names", set()):
            return True
        if func is None:
            return False
        if func.name == "main":
            return False
        mode_fn = getattr(self, "_function_exception_lowering_mode", None)
        if callable(mode_fn):
            if mode_fn(func) == ExceptionLoweringMode.ZERO_COST:
                return False
        else:
            supports_zero_cost = getattr(self, "_function_supports_zero_cost_fast_path", None)
            if supports_zero_cost is None:
                return False
            if supports_zero_cost(func):
                return False
        if getattr(func, "_owner_class_name", None):
            return hir_method_allows_explicit_exception_state_abi(func)
        if func.params and func.params[0].name == "self":
            return hir_method_allows_explicit_exception_state_abi(func)
        return hir_function_allows_explicit_exception_state_abi(func)

    def _function_requires_explicit_exception_state_fallback(self, resolved) -> bool:
        supports_zero_cost = getattr(self, "_function_supports_zero_cost_fast_path", None)
        if supports_zero_cost is None:
            return False
        return function_requires_explicit_exception_state_fallback(resolved, supports_zero_cost)
