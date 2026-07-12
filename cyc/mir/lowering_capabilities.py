"""MIR lowering 组合根的必需 capability 契约。"""

from __future__ import annotations

from typing import Final

__all__: list[str] = [
    "MirLoweringCapabilityError",
    "validate_mir_lowering_capabilities",
]


_REQUIRED_CAPABILITIES: Final[tuple[str, ...]] = (
    "_active_zero_cost_catch_cleanup_label",
    "_active_zero_cost_region_handles_scope_cleanup",
    "_assignment_targets_with_resolved_setitem",
    "_callable_storage_abi_for_clean_signature",
    "_call_has_runtime_kwargs_unpack",
    "_canonical_type",
    "_complete_call_args",
    "_cleanup_range_has_effect",
    "_expr_is_legacy_callable_boundary_source",
    "_expr_lowers_to_clean_callable",
    "_function_is_unsupported_exception_abi_boundary",
    "_function_may_unwind_in_zero_cost_context",
    "_function_supports_zero_cost_fast_path",
    "_lowered_function_name",
    "_type_needs_cleanup",
    "_type_object_constructor_call_needs_owned_arg_cleanup",
    "_uses_zero_cost_exceptions",
    "_zero_cost_function_needs_cleanup",
    "_zero_cost_remaining_cleanup_unwind_label",
)


class MirLoweringCapabilityError(RuntimeError):
    """表示 MIR lowering 组合缺少 ownership、ABI 或 unwind 必需能力。"""


def validate_mir_lowering_capabilities(lowerer: object) -> None:
    """在 lowering 启动前验证所有安全关键 capability 均可调用。"""

    missing = tuple(
        name
        for name in _REQUIRED_CAPABILITIES
        if not callable(getattr(lowerer, name, None))
    )
    if missing:
        names = ", ".join(missing)
        raise MirLoweringCapabilityError(
            f"MIR lowerer is missing required capabilities: {names}"
        )
