"""Pinned scope, completion matrices, and migration policy for the compiler gate."""

from __future__ import annotations

from pathlib import Path

__all__: list[str] = [
    "DEFAULT_CY_GLOBS",
    "DEFAULT_EXTRA_IR_GUARD_OPTS",
    "DESTRUCTOR_POLICY_COMPLETION_MATRIX",
    "MAINLINE_COMPLETION_STATEMENT",
    "PAYLOAD_OWNERSHIP_COMPLETION_MATRIX",
    "REMAINING_MAINLINE_TRACKS",
    "REMAINING_TRACK_COMPLETION_BLOCKERS",
    "REMAINING_WORK_BANDS",
    "REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS",
    "REQUIRED_GATE_COMMANDS",
    "REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS",
    "REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS",
    "REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS",
    "REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS",
    "REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS",
    "ROOT",
    "UNPROVEN_FULL_GOAL_REQUIREMENTS",
]

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_CY_GLOBS = (
    "*.cy",
    "builtins/*.cy",
    "examples/**/*.cy",
    "web/examples/**/*.cy",
)
DEFAULT_EXTRA_IR_GUARD_OPTS = ("-O1", "-O2")
REQUIRED_GATE_COMMANDS = (
    "exception_abi",
    "fibonacci",
    "primitive_support",
    "callable_storage_abi",
    "destructor_policy",
)
REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS = ("-O1", "-O2", "-O3")
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS = (
    "append_exception_state_args",
    "except_binding_state",
    "except_binding_state_slot",
    "exception_lowering_mode_for_zero_cost_support",
    "exception_state_field",
    "exception_state_field_index",
    "exception_state_field_type",
    "exception_state_param_type",
    "exception_state_slots",
    "exception_state_slot",
    "exception_state_value_type",
    "EXCEPTION_STATE_FIELDS",
    "EXCEPTION_STATE_TYPE_NAME",
    "hir_function_allows_explicit_exception_state_abi",
    "hir_method_allows_explicit_exception_state_abi",
    "hir_function_uses_explicit_exception_abi_for_mode",
    "hidden_exception_param_vars",
    "set_except_binding_state",
    "uses_explicit_exception_state_abi",
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS = (
    "_collect_legacy_callable_exception_abi_function_names",
    "_call_site_should_use_explicit_exception_abi",
    "_function_exception_lowering_mode",
    "_function_requires_explicit_exception_state_fallback",
    "_set_explicit_exception_state_abi_marker",
    "exception_state_param_type",
    "exception_state_value_type",
    "hir_function_allows_explicit_exception_state_abi",
    "hir_method_allows_explicit_exception_state_abi",
    "hir_function_uses_explicit_exception_abi_for_mode",
    "set_except_binding_state",
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS = (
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
    "__cy_unimplemented_",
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
    "_legacy_callable_adapter_copy_fn",
    "_legacy_callable_adapter_env_type",
    "_legacy_callable_adapter_release_fn",
    "_legacy_callable_clean_adapter_fn",
    "_set_explicit_exception_state_abi_marker",
    "__cy_legacy_callable_adapter_copy_",
    "__cy_legacy_callable_adapter_release_",
    "__cy_legacy_callable_clean_adapter_",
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
)
REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS = (
    "_current_function_uses_zero_cost_call_cleanup",
    "_mir_function_uses_zero_cost_exception_abi",
    "_current_function_uses_zero_cost_exception_abi",
)
REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS: tuple[str, ...] = ()
UNPROVEN_FULL_GOAL_REQUIREMENTS = (
    "full zero-cost exception coverage for every currently unsupported language boundary",
    "complete user exception payload ownership, ref-escape, and cleanup semantics",
    "complete destructor exception propagation beyond the current direct-helper slice",
    (
        "full recursive callable/vref/container storage ABI consumption across "
        "lvalue, subscript, copy, cleanup, and codegen"
    ),
    (
        "complete externalized dependency and module lifecycle ownership cleanup "
        "matrix outside the audited sample set"
    ),
)
MAINLINE_COMPLETION_STATEMENT = (
    "Audited compiler/runtime mainline is clean for the tracked corpus: ordinary "
    "functions, direct calls, basic raise/try/except/finally slices, Fibonacci hot "
    "path, and registry-derived inline primitives are guarded. Remaining work is "
    "long-tail language-boundary migration and semantic completion, not the old "
    "hidden-state "
    "ABI as a default hot-path fallback."
)
REMAINING_WORK_BANDS = (
    {
        "band": "S",
        "scope": "tightening gates and removing small dead legacy inventory",
        "estimate": "hours to 1 day per slice",
    },
    {
        "band": "M",
        "scope": "one unsupported language boundary with executable and IR coverage",
        "estimate": "1-3 days per boundary",
    },
    {
        "band": "L",
        "scope": (
            "full semantic model changes such as payload ownership transfer, "
            "destructor unwinding, or broad recursive storage migration"
        ),
        "estimate": "1-2+ weeks per subsystem",
    },
)
REMAINING_MAINLINE_TRACKS = (
    {
        "track": "dynamic_dispatch_storage_abi",
        "goal": "make callable/vref/container storage use recursive clean metadata end to end",
        "next_slice_shape": (
            "pick one storage projection or cleanup boundary, prove clean IR, then "
            "add it to the callable_storage_abi gate"
        ),
        "avoid": (
            "adding another fixed-depth metadata field unless recursive metadata "
            "cannot represent the case yet"
        ),
    },
    {
        "track": "exception_payload_ownership",
        "goal": (
            "complete user exception payload lifetime, record-view aliasing, and "
            "ref-escape rules"
        ),
        "next_slice_shape": (
            "open one payload access pattern with executable tests and a negative "
            "escape test"
        ),
        "avoid": "turning ambiguous payload aliases into implicit legacy-state fallbacks",
    },
    {
        "track": "destructor_unwind_policy",
        "goal": (
            "define and implement destructor exception propagation beyond the "
            "current statically proven helper slice"
        ),
        "next_slice_shape": (
            "only widen a destructor boundary when ownership and cleanup ordering "
            "are explicit"
        ),
        "avoid": (
            "treating arbitrary dynamic calls from __del__ as supported before the "
            "unwind policy is settled"
        ),
    },
    {
        "track": "external_lifecycle_cleanup",
        "goal": (
            "prove imported module, module-global, and dependency cleanup matrices "
            "without hidden exception state"
        ),
        "next_slice_shape": (
            "add one lifecycle ownership matrix case and lock both normal and "
            "unwind cleanup IR"
        ),
        "avoid": "using externalized dependency handling as a back door for broad fallback logic",
    },
)
REMAINING_TRACK_COMPLETION_BLOCKERS = {
    "dynamic_dispatch_storage_abi": (
        {
            "id": "recursive_storage_full_coverage_matrix",
            "description": (
                "replace representative recursive storage samples with an explicit "
                "lvalue/subscript/copy/cleanup/codegen coverage matrix"
            ),
            "close_when": (
                "the matrix enumerates final recursive storage requirements and "
                "every required cell is proved by gate evidence"
            ),
        },
        {
            "id": "legacy_storage_diagnostic_boundaries",
            "description": (
                "prove unsupported legacy callable/vref storage boundaries are "
                "diagnostics, not hidden-state fallback paths"
            ),
            "close_when": (
                "legacy callable/vref storage boundaries are covered by diagnostics "
                "or migration tests and cannot generate hidden-state ABI"
            ),
        },
    ),
    "exception_payload_ownership": (
        {
            "id": "borrowed_payload_ref_ownership_model",
            "description": (
                "define the final borrowed payload ref ownership model, including "
                "allowed read-only use and rejected escapes"
            ),
            "close_when": (
                "allowed payload reads and rejected escapes are specified, tested, "
                "and represented in the payload matrix"
            ),
        },
        {
            "id": "payload_cleanup_alias_lifetime",
            "description": (
                "prove payload cleanup and alias lifetime rules for every supported "
                "catch binding shape"
            ),
            "close_when": (
                "cleanup and alias lifetime behavior is verified for supported catch "
                "bindings and ambiguous escapes remain diagnostic boundaries"
            ),
        },
    ),
    "destructor_unwind_policy": (
        {
            "id": "complete_destructor_exception_policy",
            "description": (
                "define the complete destructor exception propagation policy, "
                "including nested cleanup and terminate boundaries"
            ),
            "close_when": (
                "destructor propagation, nested cleanup, active-unwind "
                "double-exception, and terminate boundaries are specified and tested"
            ),
        },
        {
            "id": "destructor_dynamic_and_alias_boundaries",
            "description": (
                "separate supported static helper propagation from dynamic calls and "
                "ownership-ambiguous receiver aliases"
            ),
            "close_when": (
                "dynamic calls and ownership-ambiguous aliases are either supported "
                "with cleanup ordering evidence or rejected by diagnostics"
            ),
        },
    ),
    "external_lifecycle_cleanup": (
        {
            "id": "external_lifecycle_full_ownership_matrix",
            "description": (
                "turn imported dependency/module-global cleanup samples into an "
                "explicit lifecycle ownership matrix"
            ),
            "close_when": (
                "the matrix enumerates final external lifecycle ownership "
                "requirements and every required cell is proved by gate evidence"
            ),
        },
        {
            "id": "external_lifecycle_no_hidden_state_entries",
            "description": (
                "prove normal, rollback, scope-exit, by-value parameter, and unwind "
                "cleanup entries without hidden state"
            ),
            "close_when": (
                "all external lifecycle entry classes are verified to use clean "
                "signatures, cleanup IR, and no hidden-state fallback"
            ),
        },
    ),
}
PAYLOAD_OWNERSHIP_COMPLETION_MATRIX = {
    "escape_sinks": (
        "persistent_storage",
        "helper_call_arguments",
        "recursive_return_types",
    ),
    "read_only_helper_inputs": (
        "read_only_helper_arguments",
        "read_only_helper_keyword_arguments",
        "read_only_helper_payload_ref_containers",
    ),
    "borrowed_return_immediate_use": (
        "read_only_helper_borrowed_return",
        "read_only_helper_borrowed_return_alias",
        "read_only_helper_borrowed_return_alias_chain",
        "read_only_helper_borrowed_return_branch",
        "read_only_helper_borrowed_return_call_alias",
        "read_only_helper_borrowed_return_chain",
        "read_only_helper_borrowed_return_keyword_chain",
        "read_only_helper_borrowed_return_method_chain",
        "read_only_helper_borrowed_container_return",
    ),
    "receiver_methods": (
        "read_only_method_receivers",
        "read_only_method_borrowed_return",
        "read_only_method_borrowed_container_return",
    ),
    "record_view_containers": ("exception_record_container_read_only_helper",),
    "local_alias_lifetime": (
        "local_container_mutation",
        "local_object_field_alias",
        "local_alias_groups",
        "statement_scoped_alias_info",
    ),
    "function_level_enforcement": ("function_level_gate",),
}
DESTRUCTOR_POLICY_COMPLETION_MATRIX = {
    "direct_and_static_helper_propagation": (
        "allows_direct_raise",
        "allows_direct_user_exception_constructor_raise",
        "allows_direct_exception_propagating_call",
        "allows_user_exception_constructor_helper_call",
        "allows_staticmethod_exception_propagating_call",
        "allows_nested_staticmethod_exception_propagating_call",
    ),
    "self_receiver_propagation": (
        "allows_self_method_exception_propagating_call",
        "allows_self_ref_method_exception_propagating_call",
        "allows_branch_local_self_ref_alias_exception_propagating_call",
        "allows_self_cref_method_exception_propagating_call",
        "allows_nested_self_method_exception_propagating_call",
        "allows_nested_self_ref_method_exception_propagating_call",
        "allows_nested_self_cref_method_exception_propagating_call",
        "allows_self_field_method_exception_propagating_call",
        "allows_nested_self_field_method_exception_propagating_call",
    ),
    "local_constructor_receiver_propagation": (
        "allows_local_constructor_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_field_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_field_alias_exception_propagating_call",
        "allows_local_constructor_field_method_exception_propagating_call",
        "allows_local_constructor_field_alias_exception_propagating_call",
        "allows_local_constructor_alias_exception_propagating_call",
        "allows_nested_helper_local_constructor_alias_exception_propagating_call",
    ),
    "proof_invalidation": (
        "rejects_control_flow_invalidated_self_ref_alias",
        "for_target_shadowing_invalidates_body_receiver_proofs",
        "allows_outer_receiver_after_scoped_for_target",
        "match_pattern_bindings_invalidate_receiver_proofs",
        "match_pattern_bindings_clear_flow_receiver_proofs",
        "rejects_for_target_shadowed_receiver",
        "rejects_match_pattern_binding_shadowed_receiver",
        "rejects_nested_helper_match_pattern_binding_shadowed_receiver",
    ),
    "restricted_boundaries": (
        "rejects_self_alias_exception_propagating_call",
        "rejects_hidden_helper_restricted_boundary",
        "rejects_hidden_try_finally_restricted_boundary",
        "rejects_hidden_manual_del_restricted_boundary",
        "rejects_hidden_staticmethod_restricted_boundary",
        "rejects_hidden_nested_staticmethod_restricted_boundary",
        "rejects_hidden_nested_self_method_restricted_boundary",
        "rejects_hidden_self_field_method_restricted_boundary",
        "rejects_cleanup_owning_nested_helper_local_constructor_field_alias",
        "rejects_cleanup_owning_constructor",
    ),
    "no_unwind_helpers": (
        "allows_static_no_unwind_constructor",
        "clean_no_unwind_helper",
    ),
}
