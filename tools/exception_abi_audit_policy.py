"""Pinned exception ABI residual symbols, categories, and budgets."""

from __future__ import annotations

from tools.exception_abi_audit_models import ResidualCategory

__all__: list[str] = []


TOKENS: tuple[str, ...] = (
    "ExceptionState",
    "__cy_exc_state",
    "call_exc_flag",
    "EXPLICIT_STATE",
    "uses_exception_abi",
)

IR_LEGACY_MARKERS: tuple[str, ...] = (
    "__cy_exc_state",
    "__cy_legacy_exc_state",
    "call_exc_flag",
    "legacy_callable_exc_state",
    "legacy_call_exc_state",
    "cy_call_legacy_callable_bridge",
)


CATEGORIES: tuple[ResidualCategory, ...] = (
    ResidualCategory(
        name="central_abi_definition",
        paths=frozenset({"cyc/mir/exception_abi.py"}),
        reason=(
            "uncategorized central explicit exception ABI definitions; split before "
            "accepting growth"
        ),
    ),
    ResidualCategory(
        name="central_hidden_state_param",
        paths=frozenset(),
        reason=(
            "central hidden explicit-state parameter name and hidden parameter helper definitions"
        ),
    ),
    ResidualCategory(
        name="central_exception_state_layout",
        paths=frozenset(),
        reason="central migration-period ExceptionState layout and slot projection definitions",
    ),
    ResidualCategory(
        name="central_explicit_mode_policy",
        paths=frozenset(),
        reason="central lowering-mode policy references to the explicit-state ABI mode",
    ),
    ResidualCategory(
        name="central_exception_state_bridge_args",
        paths=frozenset(),
        reason="central explicit-state bridge argument append/type-check helper",
    ),
    ResidualCategory(
        name="mir_metadata",
        paths=frozenset({"cyc/mir/ir.py"}),
        reason="MIR metadata used to identify legacy explicit-state functions",
    ),
    ResidualCategory(
        name="lowering_policy",
        paths=frozenset({"cyc/mir/functions.py"}),
        reason="function and module-lifecycle lowering policy gates",
    ),
    ResidualCategory(
        name="legacy_bridge_call_sites",
        paths=frozenset(
            {
                "cyc/mir/call_attr.py",
                "cyc/mir/class_assign.py",
                "cyc/mir/constructors.py",
                "cyc/mir/expression_calls.py",
                "cyc/mir/expressions.py",
                "cyc/mir/sequence_loops.py",
                "cyc/mir/variants.py",
            }
        ),
        reason="clean-to-legacy bridge and explicit caller dispatch points",
    ),
    ResidualCategory(
        name="mixed_abi_bridge_helpers",
        paths=frozenset(),
        reason="removed migration-period mixed ABI bridge helpers; this category must remain empty",
    ),
    ResidualCategory(
        name="exception_lowering_helpers",
        paths=frozenset({"cyc/mir/exceptions.py"}),
        reason="shared exception lowering, bridge cleanup, and legacy fallback helpers",
    ),
    ResidualCategory(
        name="exception_state_ops",
        paths=frozenset({"cyc/mir/exception_state_ops.py"}),
        reason="centralized migration-period explicit exception state load/store operations",
    ),
    ResidualCategory(
        name="iterator_local_state",
        paths=frozenset(
            {
                "cyc/mir/iterator_loops.py",
            }
        ),
        reason="zero-cost iterator EH layout and legacy iterator-local state rejection boundary",
    ),
    ResidualCategory(
        name="codegen_legacy_layout_boundary",
        paths=frozenset(
            {
                "cyc/codegen/container_utils.py",
                "cyc/codegen/objects.py",
                "cyc/codegen/vref.py",
            }
        ),
        reason="LLVM lowering for legacy state/layout bridge boundaries",
    ),
    ResidualCategory(
        name="transitional_docstring",
        paths=frozenset({"cyc/mir/eh.py"}),
        reason="non-lowering module note about the legacy explicit ABI",
    ),
)


CATEGORY_BY_PATH: dict[str, ResidualCategory] = {
    path: category for category in CATEGORIES for path in category.paths
}
CATEGORY_BY_NAME: dict[str, ResidualCategory] = {category.name: category for category in CATEGORIES}

DEFAULT_SOURCE_RESIDUAL_BUDGET: dict[str, int] = {category.name: 0 for category in CATEGORIES}

REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS: frozenset[str] = frozenset(
    {
        "append_exception_state_args",
        "append_hidden_exception_params",
        "except_binding_state",
        "except_binding_state_slot",
        "exception_lowering_mode_for_zero_cost_support",
        "exception_state_object_slots",
        "exception_state_field",
        "exception_state_field_index",
        "exception_state_field_type",
        "exception_state_param_type",
        "exception_state_slots",
        "exception_state_slot",
        "exception_state_value_type",
        "exception_state_value_slot",
        "EXCEPTION_STATE_FIELDS",
        "EXCEPTION_STATE_TYPE_NAME",
        "function_requires_explicit_exception_state_fallback",
        "hir_function_allows_explicit_exception_state_abi",
        "hir_method_allows_explicit_exception_state_abi",
        "hir_function_uses_explicit_exception_abi_for_mode",
        "hidden_exception_param_vars",
        "legacy_exception_state_arg_slots",
        "set_except_binding_state",
        "set_explicit_exception_state_abi_marker",
        "uses_explicit_exception_state_abi",
    }
)

REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS: frozenset[str] = (
    REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS
    | frozenset(
        {
            "_call_site_should_use_explicit_exception_abi",
            "_collect_legacy_callable_exception_abi_function_names",
            "_function_exception_lowering_mode",
            "_function_requires_explicit_exception_state_fallback",
            "_set_explicit_exception_state_abi_marker",
            "hir_function_allows_explicit_exception_state_abi",
            "hir_method_allows_explicit_exception_state_abi",
            "hir_function_uses_explicit_exception_abi_for_mode",
        }
    )
)

REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS: frozenset[str] = frozenset(
    {
        "_legacy_callable_exception_abi_function_names",
        "_collect_legacy_callable_exception_abi_function_names",
        "_call_arg_needs_legacy_to_clean_callable_adapter",
        "_adapt_clean_callable_to_legacy_slot_if_needed",
        "_clean_callable_adapter_copy_fn",
        "_clean_callable_adapter_env_type",
        "_clean_callable_adapter_release_fn",
        "_clean_callable_legacy_adapter_fn",
        "_emit_legacy_callable_adapter_exception_check",
        "_emit_legacy_callable_to_clean_callable_value",
        "_emit_clean_callable_to_legacy_callable_intrinsic",
        "_emit_clean_callable_to_legacy_callable_value",
        "hir_function_allows_explicit_exception_state_abi",
        "hir_method_allows_explicit_exception_state_abi",
        "hir_function_uses_explicit_exception_abi_for_mode",
        "_function_exception_lowering_mode",
        "_lower_explicit_state_try",
        "_bind_exception_state_param_slots",
        "_bind_exception_state_field_slots",
        "_load_exception_state_type_id",
        "_load_exception_state_message",
        "_exception_state_payload_class_name",
        "_emit_except_dispatch",
        "_bind_except_as_name",
        "_bind_user_exception_as_name",
        "_bind_exception_record_as_name",
        "_emit_explicit_exception_state_check_after_call",
        "_alloc_exception_state",
        "_exception_state_object_value",
        "ExceptionBindingStateSlots",
        "LegacyExplicitStateSlots",
        "EXCEPTION_STATE_FIELDS",
        "_llvm_direct_function_type",
        "_llvm_function_type",
        "_llvm_callable_type",
        "_mir_function_uses_explicit_exception_state_abi",
        "_mir_function_uses_authorized_legacy_exception_state_shim",
        "_hidden_exception_param_vars",
        "HiddenLegacyExplicitStateParam",
        "EXC_STATE_PARAM",
        "EXCEPTION_STATE_TYPE_NAME",
        "allow_legacy_exception_state_shim",
        "_current_function_uses_explicit_exception_state_abi",
        "_legacy_exception_state_for_current_function",
        "_alloc_local_exception_state",
        "_trap_if_hash_callback_raised",
        "_emit_vref_clean_wrapper_legacy_actual_exception_check",
        "_emit_vref_clean_wrapper_bridge_exception_check",
        "_emit_vref_legacy_slot_clean_target_adapter",
        "_emit_vref_legacy_wrapper_clean_target_bridge",
        "_vref_legacy_slot_function_type",
        "_vref_legacy_slot_unsupported_stub",
        "_vref_legacy_wrapper_or_unsupported_stub",
        "_vref_wrapper_function_type",
        "_vref_legacy_slot_needs_retired_callable_adapter",
        "_vref_legacy_slot_type_needs_retired_callable_adapter",
        "_vref_wrapper",
        "_legacy_callable_adapter_copy_fn",
        "_legacy_callable_adapter_env_type",
        "_legacy_callable_adapter_release_fn",
        "_legacy_callable_clean_adapter_fn",
        "_set_explicit_exception_state_abi_marker",
        "__cy_legacy_callable_adapter_copy_",
        "__cy_legacy_callable_adapter_release_",
        "__cy_legacy_callable_clean_adapter_",
        "__cy_unimplemented_",
        "__cy_clean_callable_adapter_copy_",
        "__cy_clean_callable_adapter_release_",
        "__cy_clean_callable_legacy_adapter_",
        "__cy_vref_wrap_",
        "bridge_exception_slots",
        "clean_callable_legacy_adapter",
        "clean_callable_legacy_adapter_caught",
        "clean_callable_legacy_adapter_landing",
        "clean_callable_legacy_adapter_lp",
        "clean_callable_legacy_adapter_ok",
        "_clean_callable_to_legacy_callable",
        "legacy_callable_adapter_exc_flag",
        "legacy_callable_adapter_exception_object",
        "legacy_callable_adapter_has_exception",
        "legacy_callable_adapter_ok",
        "legacy_callable_adapter_throw",
        "legacy_callable_bridge",
        "legacy_callable_exception_abi_names",
        "legacy_state_for_clean_target",
        "hash_cb_exc_state",
        "hash_cb_exc_value",
        "hash_cb_has_exc",
        "eq_cb_exc_value",
        "eq_cb_has_exc",
        "legacy_actual_exception_slots",
        "legacy_slot_state_for_clean_target",
        "vref_bridge_exc_flag",
        "vref_bridge_exception_object",
        "vref_bridge_has_exception",
        "vref_bridge_ok",
        "vref_bridge_throw",
        "vref_legacy_bridge",
        "vref_legacy_bridge_caught",
        "vref_legacy_bridge_landing",
        "vref_legacy_bridge_lp",
        "vref_legacy_bridge_ok",
        "vref_legacy_bridge_result",
        "vref_legacy_actual_adapter_exc_flag",
        "vref_legacy_actual_adapter_exception_object",
        "vref_legacy_actual_adapter_has_exception",
        "vref_legacy_actual_adapter_ok",
        "vref_legacy_actual_adapter_throw",
        "vref_legacy_slot_adapter",
        "vref_legacy_slot_adapter_caught",
        "vref_legacy_slot_adapter_landing",
        "vref_legacy_slot_adapter_lp",
        "vref_legacy_slot_adapter_ok",
        "vref_legacy_slot_adapter_result",
    }
)

CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS: frozenset[str] = frozenset(
    {
        "_current_function_uses_zero_cost_call_cleanup",
        "_mir_function_uses_zero_cost_exception_abi",
        "_current_function_uses_zero_cost_exception_abi",
    }
)

CENTRALIZED_LEGACY_EXCEPTION_ABI_CONTEXT_METHOD_APIS: frozenset[str] = frozenset(
    {
        "_current_function_uses_zero_cost_call_cleanup",
        "_mir_function_uses_zero_cost_exception_abi",
        "_current_function_uses_zero_cost_exception_abi",
    }
)

REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS: frozenset[str] = frozenset()
LEGACY_EXCEPTION_STATE_PARAM_NAME = "%__cy_legacy_exc_state"
