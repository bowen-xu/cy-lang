import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.compiler_gate_sources import read_gate_source
from tools.compiler_runtime_optimization_gate import (
    ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS,
    DEFAULT_CY_GLOBS,
    DEFAULT_EXTRA_IR_GUARD_OPTS,
    MAINLINE_COMPLETION_STATEMENT,
    REMAINING_MAINLINE_TRACKS,
    REMAINING_WORK_BANDS,
    REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS,
    REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS,
    REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS,
    GateCommandResult,
    build_exception_audit_command,
    build_fibonacci_command,
    callable_storage_abi_guard_summary,
    combine_gate_summary,
    destructor_policy_guard_summary,
    generated_primitive_registry_summary,
    primitive_conversion_ir_summary,
    primitive_grounding_lookup_index_summary,
    primitive_numeric_opcode_fallback_guard_summary,
    primitive_operator_gate_expected_targets,
    primitive_operator_mir_grounding_summary,
    primitive_operator_o0_inline_body_summary,
    primitive_operator_optimized_residual_summary,
    run_gate,
)


def clean_exception_summary(files: int = 1):
    return {
        "passed": True,
        "compiler_source": {
            "total": 0,
            "by_category": {},
            "uncategorized": [],
        },
        "legacy_exception_abi_api_usage": {
            "total": 0,
            "by_api": {},
            "removed_imports": list(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS),
            "removed_function_defs": list(
                REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS
            ),
            "removed_internal_symbols": list(
                REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ),
            "centralized_eligibility_apis": list(
                REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
            ),
            "violations": [],
        },
        "legacy_callable_adapter_inventory": {
            "total": len(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS),
            "by_symbol": {
                symbol: 1
                for symbol in REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS
            },
            "allowed_symbols": list(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS),
            "paths": [
                "cyc/codegen/calls.py",
                "cyc/codegen/vref_wrappers.py",
            ],
            "hits": [],
        },
        "cy_sources": {
            "totals": {
                "files": files,
                "explicit_files": 0,
                "marker_files": 0,
                "error_files": 0,
                "explicit_functions": 0,
                "legacy_shim_disabled_functions": 0,
                "marker_hits": 0,
                "legacy_callable_storage_targets": 0,
            },
            "explicit_fallback_reasons": {},
            "legacy_marker_counts": {},
            "legacy_callable_storage_target_counts": {},
        },
        "source_residual_budget": {},
        "source_residual_budget_violations": [],
        "legacy_exception_abi_boundary_policy": {
            "allowed_reasons": sorted(ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS),
        },
        "user_exception_payload_escape_guard": {
            "passed": True,
            "source_path": "cyc/mir/exceptions.py",
            "checks": {
                "persistent_storage": True,
                "helper_call_arguments": True,
                "read_only_helper_arguments": True,
                "read_only_helper_borrowed_return": True,
                "read_only_helper_borrowed_return_alias": True,
                "read_only_helper_borrowed_return_alias_chain": True,
                "read_only_helper_borrowed_return_branch": True,
                "read_only_helper_borrowed_return_call_alias": True,
                "read_only_helper_borrowed_return_chain": True,
                "read_only_helper_borrowed_return_keyword_chain": True,
                "read_only_helper_borrowed_return_method_chain": True,
                "read_only_helper_borrowed_container_return": True,
                "read_only_helper_keyword_arguments": True,
                "read_only_helper_payload_ref_containers": True,
                "read_only_method_receivers": True,
                "read_only_method_borrowed_return": True,
                "read_only_method_borrowed_container_return": True,
                "exception_record_container_read_only_helper": True,
                "local_container_mutation": True,
                "local_object_field_alias": True,
                "local_alias_groups": True,
                "statement_scoped_alias_info": True,
                "recursive_return_types": True,
                "function_level_gate": True,
            },
            "missing_patterns": {},
        },
    }


def clean_fibonacci_summary():
    ir_checks = {
        "hot_path": True,
        "hot_path_checks": {
            "has_clean_signature": True,
            "has_no_explicit_exception_state_traffic": True,
            "has_no_invoke": True,
            "has_no_throw_object_construction": True,
            "has_no_inline_primitive_residuals": True,
            "inline_primitive_residual_symbols": [],
            "has_unsigned_base_case": True,
            "has_no_signed_loop_base_case": True,
            "has_plain_recursive_call": True,
            "violations": [],
        },
        "inline_primitive_module": True,
        "inline_primitive_symbol_count": 1798,
    }
    return {
        "cpp": {
            "opt": "-O2",
            "samples": [1.0, 1.1, 1.2],
            "best_seconds": 1.0,
            "median_seconds": 1.1,
        },
        "cy": {
            "opt": "-O3",
            "samples": [0.97, 1.0, 1.1],
            "best_seconds": 0.97,
            "median_seconds": 1.0,
        },
        "ratio": {
            "passed": True,
            "cy_best_over_cpp_best": 0.97,
            "max_allowed": 1.25,
            "violation": None,
        },
        "guards": {
            "ir": {
                "opt": "-O3",
                "skipped": False,
                "skip_reason": None,
                "passed": True,
                "checks": ir_checks,
            },
            "ir_o0": {
                "opt": "-O0",
                "skipped": False,
                "skip_reason": None,
                "passed": True,
                "checks": {
                    "inline_body_module": True,
                    "inline_primitive_symbol_count": 1798,
                    "used_inline_primitive_no_invoke": True,
                    "used_inline_primitive_required_attrs": True,
                    "used_inline_primitive_symbol_count": 4,
                    "used_inline_primitive_symbols": [
                        "_add_int64_int64",
                        "_lt_int64_int64",
                        "_sub_float64_float64",
                        "_sub_int64_int64",
                    ],
                },
            },
            "ir_extra": [
                {
                    "opt": opt,
                    "skipped": False,
                    "skip_reason": None,
                    "passed": True,
                    "checks": ir_checks,
                }
                for opt in DEFAULT_EXTRA_IR_GUARD_OPTS
            ],
            "native": {
                "opt": "-O3",
                "platform": "Linux",
                "skipped": True,
                "skip_reason": "non-darwin",
                "passed": False,
            },
        },
    }


def clean_primitive_support_summary():
    operator_targets = primitive_operator_gate_expected_targets()
    operator_symbols = sorted(
        {symbol for targets in operator_targets.values() for symbol in targets}
    )
    return {
        "passed": True,
        "inline_primitive_symbol_count": 1798,
        "runtime_support_sources": [
            "support/basic_types.cpp",
            "support/basic_types.hpp",
            "support/eh.cpp",
        ],
        "inline_primitive_support_source_leaks": [],
        "native_runtime_inline_primitive_exports": [],
        "generated_primitive_registry": {
            "in_sync": True,
            "generator_path": "/repo/generate_basictype_ops.py",
            "checked_in_path": "/repo/cyc/grounding/primitive_types.py",
            "generated_bytes": 100,
            "checked_in_bytes": 100,
        },
        "primitive_grounding_lookup_index": {
            "passed": True,
            "checks": {
                "primitive_functions_are_cached": True,
                "primitive_symbol_index_is_cached": True,
                "primitive_method_signature_index_is_cached": True,
                "primitive_single_method_fallback_is_cached": True,
                "grounding_space_function_uses_index": True,
                "primitive_method_function_uses_signature_index": True,
                "all_grounded_functions_are_cached": True,
                "all_primitive_functions_returns_cached_tuple": True,
                "support_sources_are_cached": True,
                "primitive_methods_are_cached": True,
                "primitive_methods_are_read_only": True,
                "grounding_space_function_has_no_linear_primitive_scan": True,
                "primitive_method_function_has_no_linear_overload_scan": True,
            },
            "errors": [],
        },
        "primitive_operator_mir_grounding": {
            "passed": True,
            "checked_functions": {
                name: {
                    "expected_targets": sorted(targets),
                    "actual_targets": sorted(targets),
                }
                for name, targets in operator_targets.items()
            },
            "numeric_opcode_leaks": {},
            "errors": [],
        },
        "primitive_operator_o0_inline_body": {
            "passed": True,
            "expected_symbols": operator_symbols,
            "used_inline_primitive_symbols": operator_symbols,
            "missing_expected_symbols": [],
            "o0_body_checks": {
                "inline_body_module": True,
                "inline_primitive_symbol_count": 1798,
                "used_inline_primitive_no_invoke": True,
                "used_inline_primitive_required_attrs": True,
                "used_inline_primitive_symbol_count": len(operator_symbols),
                "used_inline_primitive_symbols": operator_symbols,
            },
            "errors": [],
        },
        "primitive_operator_optimized_residual": {
            "passed": True,
            "inline_primitive_symbol_count": 1798,
            "checks": [
                {"opt": "-O1", "passed": True, "error": None},
                {"opt": "-O2", "passed": True, "error": None},
                {"opt": "-O3", "passed": True, "error": None},
            ],
            "errors": [],
        },
        "primitive_conversion_ir": {
            "passed": True,
            "checks": {
                "widen_signed_uses_sext": True,
                "widen_unsigned_uses_zext": True,
                "narrow_integer_uses_trunc": True,
                "signed_to_float_uses_sitofp": True,
                "unsigned_to_float_uses_uitofp": True,
                "float_to_signed_uses_saturating_intrinsic": True,
                "float_to_unsigned_uses_saturating_intrinsic": True,
                "widen_float_uses_fpext": True,
                "narrow_float_uses_fptrunc": True,
                "optimized_residual_clean": True,
            },
            "errors": [],
        },
        "primitive_numeric_opcode_fallback_guard": {
            "passed": True,
            "checks": {
                "numeric_guard_helper_present": True,
                "numeric_guard_called_before_map_binop": True,
                "numeric_guard_reports_direct_fallback": True,
                "numeric_guard_primitive_kind_set_is_module_constant": True,
                "numeric_guard_shared_type_helper_present": True,
                "numeric_guard_shared_type_helper_excludes_str": True,
                "numeric_guard_shared_type_helper_has_no_inline_kind_set": True,
                "numeric_guard_binop_uses_shared_type_helper": True,
                "numeric_guard_covers_arithmetic_bitwise_shift_comparison": True,
                "numeric_guard_comparison_uses_operand_types": True,
                "numeric_guard_binop_has_no_inline_primitive_kind_set": True,
                "unary_numeric_guard_helper_present": True,
                "unary_numeric_guard_called_before_neg_opcode": True,
                "unary_numeric_guard_covers_positive_negative_invert": True,
                "unary_numeric_guard_excludes_logical_not": True,
                "unary_numeric_guard_uses_shared_type_helper": True,
                "unary_numeric_guard_has_no_inline_primitive_kind_set": True,
                "map_binop_unknown_operator_is_fail_fast": True,
            },
            "errors": [],
        },
        "primitive_registry_generation_errors": [],
    }


def clean_destructor_policy_summary():
    return {
        "passed": True,
        "checks": {
            "allows_direct_raise": True,
            "allows_direct_user_exception_constructor_raise": True,
            "allows_direct_exception_propagating_call": True,
            "allows_user_exception_constructor_helper_call": True,
            "allows_staticmethod_exception_propagating_call": True,
            "allows_nested_staticmethod_exception_propagating_call": True,
            "allows_self_method_exception_propagating_call": True,
            "allows_self_ref_method_exception_propagating_call": True,
            "allows_branch_local_self_ref_alias_exception_propagating_call": True,
            "allows_self_cref_method_exception_propagating_call": True,
            "allows_nested_self_method_exception_propagating_call": True,
            "allows_nested_self_ref_method_exception_propagating_call": True,
            "allows_nested_self_cref_method_exception_propagating_call": True,
            "allows_self_field_method_exception_propagating_call": True,
            "allows_nested_self_field_method_exception_propagating_call": True,
            "allows_local_constructor_method_exception_propagating_call": True,
            "allows_nested_helper_local_constructor_method_exception_propagating_call": True,
            "allows_nested_helper_local_constructor_field_method_exception_propagating_call": True,
            "allows_nested_helper_local_constructor_field_alias_exception_propagating_call": True,
            "allows_local_constructor_field_method_exception_propagating_call": True,
            "allows_local_constructor_field_alias_exception_propagating_call": True,
            "allows_local_constructor_alias_exception_propagating_call": True,
            "allows_nested_helper_local_constructor_alias_exception_propagating_call": True,
            "allows_static_no_unwind_constructor": True,
            "rejects_self_alias_exception_propagating_call": True,
            "rejects_control_flow_invalidated_self_ref_alias": True,
            "for_target_shadowing_invalidates_body_receiver_proofs": True,
            "allows_outer_receiver_after_scoped_for_target": True,
            "match_pattern_bindings_invalidate_receiver_proofs": True,
            "match_pattern_bindings_clear_flow_receiver_proofs": True,
            "rejects_for_target_shadowed_receiver": True,
            "rejects_match_pattern_binding_shadowed_receiver": True,
            "rejects_nested_helper_match_pattern_binding_shadowed_receiver": True,
            "rejects_hidden_helper_restricted_boundary": True,
            "rejects_hidden_try_finally_restricted_boundary": True,
            "rejects_hidden_manual_del_restricted_boundary": True,
            "rejects_hidden_staticmethod_restricted_boundary": True,
            "rejects_hidden_nested_staticmethod_restricted_boundary": True,
            "rejects_hidden_nested_self_method_restricted_boundary": True,
            "rejects_hidden_self_field_method_restricted_boundary": True,
            "rejects_cleanup_owning_nested_helper_local_constructor_field_alias": True,
            "rejects_cleanup_owning_constructor": True,
            "clean_no_unwind_helper": True,
        },
        "direct_raise_ir": {
            "has_invoke_destructor": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "direct_user_exception_constructor_raise_ir": {
            "has_invoke_destructor": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "direct_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "user_exception_constructor_helper_call_ir": {
            "has_invoke_destructor": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "staticmethod_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_staticmethod_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_staticmethod_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_helper_call": True,
            "has_nested_staticmethod_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "self_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "self_ref_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_ref_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "branch_local_self_ref_alias_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_branch_local_self_ref_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "self_cref_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_cref_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_self_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_method_call": True,
            "has_nested_self_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_self_ref_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_method_call": True,
            "has_nested_self_ref_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_self_cref_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_method_call": True,
            "has_nested_self_cref_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "self_field_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_field_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_self_field_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_method_call": True,
            "has_nested_self_field_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "local_constructor_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_local_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_helper_local_constructor_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_helper_call": True,
            "has_local_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_helper_local_constructor_field_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_helper_call": True,
            "has_local_field_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_helper_local_constructor_field_alias_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_helper_call": True,
            "has_local_field_alias_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "local_constructor_field_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_local_field_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "local_constructor_field_alias_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_local_field_alias_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "local_constructor_alias_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_local_alias_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "nested_helper_local_constructor_alias_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_helper_call": True,
            "has_local_alias_method_call": True,
            "has_clean_destructor_cleanup_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "static_no_unwind_constructor_ir": {
            "has_constructor_call": True,
            "has_clean_destructor_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "active_unwind_double_exception_ir": {
            "has_cleanup_landing": True,
            "calls_destructor_without_invoke": True,
            "does_not_invoke_destructor_to_local_handler": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "clean_no_unwind_helper_ir": {
            "has_helper_call": True,
            "has_clean_destructor_signature": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
        },
        "errors": [],
    }


def clean_external_lifecycle_summary():
    normal_ir = {
        "has_scope_function": True,
        "has_external_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_make": True,
        "does_not_define_external_destructor": True,
        "scope_uses_nested_dict_dtor": True,
        "scope_frees_outer_list": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_dict": True,
    }
    normal_parameter_ir = {
        "has_consume_function": True,
        "has_external_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_make": True,
        "does_not_define_external_destructor": True,
        "consume_uses_nested_dict_dtor": True,
        "consume_frees_outer_list": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_dict": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_dict_list_ir = {
        "has_scope_function": True,
        "has_external_dict_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_dict_list_make": True,
        "does_not_define_external_destructor": True,
        "scope_frees_outer_dict": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_list": True,
    }
    normal_dict_list_parameter_ir = {
        "has_consume_function": True,
        "has_external_dict_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_dict_list_make": True,
        "does_not_define_external_destructor": True,
        "consume_frees_outer_dict": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_list": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_list_tuple_parameter_ir = {
        "has_consume_function": True,
        "has_external_list_tuple_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_list_tuple_make": True,
        "does_not_define_external_destructor": True,
        "consume_uses_tuple_dtor": True,
        "consume_frees_outer_list": True,
        "module_ir_calls_external_destructor": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_list_tuple_ir = {
        "has_scope_function": True,
        "has_external_list_tuple_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_list_tuple_make": True,
        "does_not_define_external_destructor": True,
        "scope_uses_tuple_dtor": True,
        "scope_frees_outer_list": True,
        "module_ir_calls_external_destructor": True,
    }
    normal_dict_variant_list_ir = {
        "has_scope_function": True,
        "has_external_dict_variant_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_dict_variant_list_make": True,
        "does_not_define_external_destructor": True,
        "scope_frees_outer_dict": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_list": True,
    }
    normal_dict_variant_list_parameter_ir = {
        "has_consume_function": True,
        "has_external_dict_variant_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_dict_variant_list_make": True,
        "does_not_define_external_destructor": True,
        "consume_frees_outer_dict": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_list": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_tuple_set_ir = {
        "has_scope_function": True,
        "has_external_tuple_set_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_tuple_set_make": True,
        "does_not_define_external_destructor": True,
        "scope_frees_inner_set": True,
    }
    normal_tuple_set_parameter_ir = {
        "has_consume_function": True,
        "has_external_tuple_set_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_tuple_set_make": True,
        "does_not_define_external_destructor": True,
        "consume_frees_inner_set": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_tuple_dict_list_ir = {
        "has_scope_function": True,
        "has_external_tuple_dict_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_tuple_dict_list_make": True,
        "does_not_define_external_destructor": True,
        "scope_frees_inner_dict": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_list": True,
    }
    normal_tuple_dict_list_parameter_ir = {
        "has_consume_function": True,
        "has_external_tuple_dict_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_tuple_dict_list_make": True,
        "does_not_define_external_destructor": True,
        "consume_frees_inner_dict": True,
        "module_ir_calls_external_destructor": True,
        "module_ir_frees_inner_list": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_array_ir = {
        "has_scope_function": True,
        "has_external_array_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_array_make": True,
        "does_not_define_external_destructor": True,
        "scope_frees_inner_list": True,
        "module_ir_calls_external_destructor": True,
    }
    normal_array_parameter_ir = {
        "has_consume_function": True,
        "has_external_array_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_array_make": True,
        "does_not_define_external_destructor": True,
        "consume_frees_inner_list": True,
        "module_ir_calls_external_destructor": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_variant_parameter_ir = {
        "has_consume_function": True,
        "has_external_variant_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_variant_make": True,
        "does_not_define_external_destructor": True,
        "consume_calls_external_destructor": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    normal_variant_list_ir = {
        "has_scope_function": True,
        "has_external_variant_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_variant_list_make": True,
        "does_not_define_external_destructor": True,
        "scope_frees_inner_list": True,
    }
    normal_variant_list_parameter_ir = {
        "has_consume_function": True,
        "has_external_variant_list_make_declaration": True,
        "has_external_destructor_declaration": True,
        "has_external_global_declaration": True,
        "does_not_define_external_variant_list_make": True,
        "does_not_define_external_destructor": True,
        "consume_frees_inner_list": True,
        "caller_has_no_call_exception_cleanup": True,
    }
    return {
        "passed": True,
        "checks": {
            "normal_scope_exit_runs_external_nested_cleanup": True,
            "unwind_scope_exit_runs_external_nested_cleanup": True,
            "normal_dict_list_scope_exit_runs_external_cleanup": True,
            "unwind_dict_list_scope_exit_runs_external_cleanup": True,
            "normal_dict_list_by_value_parameter_runs_external_cleanup": True,
            "unwind_dict_list_by_value_parameter_runs_external_cleanup": True,
            "normal_list_tuple_by_value_parameter_runs_external_cleanup": True,
            "unwind_list_tuple_by_value_parameter_runs_external_cleanup": True,
            "normal_list_tuple_scope_exit_runs_external_cleanup": True,
            "unwind_list_tuple_scope_exit_runs_external_cleanup": True,
            "normal_dict_variant_list_scope_exit_runs_external_cleanup": True,
            "unwind_dict_variant_list_scope_exit_runs_external_cleanup": True,
            "normal_dict_variant_list_by_value_parameter_runs_external_cleanup": True,
            "unwind_dict_variant_list_by_value_parameter_runs_external_cleanup": True,
            "normal_tuple_set_scope_exit_runs_external_cleanup": True,
            "unwind_tuple_set_scope_exit_runs_external_cleanup": True,
            "normal_tuple_set_by_value_parameter_runs_external_cleanup": True,
            "unwind_tuple_set_by_value_parameter_runs_external_cleanup": True,
            "normal_tuple_dict_list_scope_exit_runs_external_cleanup": True,
            "unwind_tuple_dict_list_scope_exit_runs_external_cleanup": True,
            "normal_tuple_dict_list_by_value_parameter_runs_external_cleanup": True,
            "unwind_tuple_dict_list_by_value_parameter_runs_external_cleanup": True,
            "normal_array_scope_exit_runs_external_cleanup": True,
            "unwind_array_scope_exit_runs_external_cleanup": True,
            "normal_array_by_value_parameter_runs_external_cleanup": True,
            "unwind_array_by_value_parameter_runs_external_cleanup": True,
            "normal_variant_by_value_parameter_runs_external_cleanup": True,
            "unwind_variant_by_value_parameter_runs_external_cleanup": True,
            "normal_variant_list_scope_exit_runs_external_cleanup": True,
            "unwind_variant_list_scope_exit_runs_external_cleanup": True,
            "normal_variant_list_by_value_parameter_runs_external_cleanup": True,
            "unwind_variant_list_by_value_parameter_runs_external_cleanup": True,
            "normal_by_value_parameter_runs_external_nested_cleanup": True,
            "unwind_by_value_parameter_runs_external_nested_cleanup": True,
            "normal_ir_uses_external_declarations": True,
            "unwind_ir_uses_external_declarations": True,
            "normal_dict_list_ir_uses_external_declarations": True,
            "unwind_dict_list_ir_uses_external_declarations": True,
            "normal_dict_list_parameter_ir_uses_external_declarations": True,
            "unwind_dict_list_parameter_ir_uses_external_declarations": True,
            "normal_list_tuple_parameter_ir_uses_external_declarations": True,
            "unwind_list_tuple_parameter_ir_uses_external_declarations": True,
            "normal_list_tuple_ir_uses_external_declarations": True,
            "unwind_list_tuple_ir_uses_external_declarations": True,
            "normal_dict_variant_list_ir_uses_external_declarations": True,
            "unwind_dict_variant_list_ir_uses_external_declarations": True,
            "normal_dict_variant_list_parameter_ir_uses_external_declarations": True,
            "unwind_dict_variant_list_parameter_ir_uses_external_declarations": True,
            "normal_tuple_set_ir_uses_external_declarations": True,
            "unwind_tuple_set_ir_uses_external_declarations": True,
            "normal_tuple_set_parameter_ir_uses_external_declarations": True,
            "unwind_tuple_set_parameter_ir_uses_external_declarations": True,
            "normal_tuple_dict_list_ir_uses_external_declarations": True,
            "unwind_tuple_dict_list_ir_uses_external_declarations": True,
            "normal_tuple_dict_list_parameter_ir_uses_external_declarations": True,
            "unwind_tuple_dict_list_parameter_ir_uses_external_declarations": True,
            "normal_array_ir_uses_external_declarations": True,
            "unwind_array_ir_uses_external_declarations": True,
            "normal_array_parameter_ir_uses_external_declarations": True,
            "unwind_array_parameter_ir_uses_external_declarations": True,
            "normal_variant_parameter_ir_uses_external_declarations": True,
            "unwind_variant_parameter_ir_uses_external_declarations": True,
            "normal_variant_list_ir_uses_external_declarations": True,
            "unwind_variant_list_ir_uses_external_declarations": True,
            "normal_variant_list_parameter_ir_uses_external_declarations": True,
            "unwind_variant_list_parameter_ir_uses_external_declarations": True,
            "normal_parameter_ir_uses_external_declarations": True,
            "unwind_parameter_ir_uses_external_declarations": True,
            "normal_ir_has_no_legacy_state": True,
            "unwind_ir_has_no_legacy_state": True,
            "normal_dict_list_ir_has_no_legacy_state": True,
            "unwind_dict_list_ir_has_no_legacy_state": True,
            "normal_dict_list_parameter_ir_has_no_legacy_state": True,
            "unwind_dict_list_parameter_ir_has_no_legacy_state": True,
            "normal_list_tuple_parameter_ir_has_no_legacy_state": True,
            "unwind_list_tuple_parameter_ir_has_no_legacy_state": True,
            "normal_list_tuple_ir_has_no_legacy_state": True,
            "unwind_list_tuple_ir_has_no_legacy_state": True,
            "normal_dict_variant_list_ir_has_no_legacy_state": True,
            "unwind_dict_variant_list_ir_has_no_legacy_state": True,
            "normal_dict_variant_list_parameter_ir_has_no_legacy_state": True,
            "unwind_dict_variant_list_parameter_ir_has_no_legacy_state": True,
            "normal_tuple_set_ir_has_no_legacy_state": True,
            "unwind_tuple_set_ir_has_no_legacy_state": True,
            "normal_tuple_set_parameter_ir_has_no_legacy_state": True,
            "unwind_tuple_set_parameter_ir_has_no_legacy_state": True,
            "normal_tuple_dict_list_ir_has_no_legacy_state": True,
            "unwind_tuple_dict_list_ir_has_no_legacy_state": True,
            "normal_tuple_dict_list_parameter_ir_has_no_legacy_state": True,
            "unwind_tuple_dict_list_parameter_ir_has_no_legacy_state": True,
            "normal_array_ir_has_no_legacy_state": True,
            "unwind_array_ir_has_no_legacy_state": True,
            "normal_array_parameter_ir_has_no_legacy_state": True,
            "unwind_array_parameter_ir_has_no_legacy_state": True,
            "normal_variant_parameter_ir_has_no_legacy_state": True,
            "unwind_variant_parameter_ir_has_no_legacy_state": True,
            "normal_variant_list_ir_has_no_legacy_state": True,
            "unwind_variant_list_ir_has_no_legacy_state": True,
            "normal_variant_list_parameter_ir_has_no_legacy_state": True,
            "unwind_variant_list_parameter_ir_has_no_legacy_state": True,
            "normal_parameter_ir_has_no_legacy_state": True,
            "unwind_parameter_ir_has_no_legacy_state": True,
            "normal_ir_has_no_call_exc_flag": True,
            "unwind_ir_has_no_call_exc_flag": True,
            "normal_dict_list_ir_has_no_call_exc_flag": True,
            "unwind_dict_list_ir_has_no_call_exc_flag": True,
            "normal_dict_list_parameter_ir_has_no_call_exc_flag": True,
            "unwind_dict_list_parameter_ir_has_no_call_exc_flag": True,
            "normal_list_tuple_parameter_ir_has_no_call_exc_flag": True,
            "unwind_list_tuple_parameter_ir_has_no_call_exc_flag": True,
            "normal_list_tuple_ir_has_no_call_exc_flag": True,
            "unwind_list_tuple_ir_has_no_call_exc_flag": True,
            "normal_dict_variant_list_ir_has_no_call_exc_flag": True,
            "unwind_dict_variant_list_ir_has_no_call_exc_flag": True,
            "normal_dict_variant_list_parameter_ir_has_no_call_exc_flag": True,
            "unwind_dict_variant_list_parameter_ir_has_no_call_exc_flag": True,
            "normal_tuple_set_ir_has_no_call_exc_flag": True,
            "unwind_tuple_set_ir_has_no_call_exc_flag": True,
            "normal_tuple_set_parameter_ir_has_no_call_exc_flag": True,
            "unwind_tuple_set_parameter_ir_has_no_call_exc_flag": True,
            "normal_tuple_dict_list_ir_has_no_call_exc_flag": True,
            "unwind_tuple_dict_list_ir_has_no_call_exc_flag": True,
            "normal_tuple_dict_list_parameter_ir_has_no_call_exc_flag": True,
            "unwind_tuple_dict_list_parameter_ir_has_no_call_exc_flag": True,
            "normal_array_ir_has_no_call_exc_flag": True,
            "unwind_array_ir_has_no_call_exc_flag": True,
            "normal_array_parameter_ir_has_no_call_exc_flag": True,
            "unwind_array_parameter_ir_has_no_call_exc_flag": True,
            "normal_variant_parameter_ir_has_no_call_exc_flag": True,
            "unwind_variant_parameter_ir_has_no_call_exc_flag": True,
            "normal_variant_list_ir_has_no_call_exc_flag": True,
            "unwind_variant_list_ir_has_no_call_exc_flag": True,
            "normal_variant_list_parameter_ir_has_no_call_exc_flag": True,
            "unwind_variant_list_parameter_ir_has_no_call_exc_flag": True,
            "normal_parameter_ir_has_no_call_exc_flag": True,
            "unwind_parameter_ir_has_no_call_exc_flag": True,
            "dependency_module_global_init_runs_under_source_imports": True,
            "dependency_module_global_fini_runs_under_source_imports": True,
            "dependency_module_global_rollback_runs_under_source_imports": True,
            "dependency_module_global_container_fini_runs_under_source_imports": True,
            "dependency_module_global_container_rollback_runs_under_source_imports": True,
            "dependency_module_global_dict_list_fini_runs_under_source_imports": True,
            "dependency_module_global_dict_list_rollback_runs_under_source_imports": True,
            "dependency_module_global_variant_list_fini_runs_under_source_imports": True,
            "dependency_module_global_variant_list_rollback_runs_under_source_imports": True,
            "dependency_module_global_array_list_fini_runs_under_source_imports": True,
            "dependency_module_global_array_list_rollback_runs_under_source_imports": True,
            "dependency_module_global_tuple_set_fini_runs_under_source_imports": True,
            "dependency_module_global_tuple_set_rollback_runs_under_source_imports": True,
            "dependency_module_global_tuple_dict_list_fini_runs_under_source_imports": True,
            "dependency_module_global_tuple_dict_list_rollback_runs_under_source_imports": True,
            "dependency_module_global_lifecycle_ir_has_no_legacy_state": True,
            "dependency_module_global_lifecycle_ir_has_no_call_exc_flag": True,
            "dependency_module_global_rollback_ir_has_no_legacy_state": True,
            "dependency_module_global_rollback_ir_has_no_call_exc_flag": True,
            "dependency_module_global_container_lifecycle_ir_has_no_legacy_state": True,
            "dependency_module_global_container_lifecycle_ir_has_no_call_exc_flag": True,
            "dependency_module_global_container_rollback_ir_has_no_legacy_state": True,
            "dependency_module_global_container_rollback_ir_has_no_call_exc_flag": True,
            "dependency_module_global_dict_list_lifecycle_ir_has_no_legacy_state": True,
            "dependency_module_global_dict_list_lifecycle_ir_has_no_call_exc_flag": True,
            "dependency_module_global_dict_list_rollback_ir_has_no_legacy_state": True,
            "dependency_module_global_dict_list_rollback_ir_has_no_call_exc_flag": True,
            "dependency_module_global_variant_list_lifecycle_ir_has_no_legacy_state": True,
            "dependency_module_global_variant_list_lifecycle_ir_has_no_call_exc_flag": True,
            "dependency_module_global_variant_list_rollback_ir_has_no_legacy_state": True,
            "dependency_module_global_variant_list_rollback_ir_has_no_call_exc_flag": True,
            "dependency_module_global_array_list_lifecycle_ir_has_no_legacy_state": True,
            "dependency_module_global_array_list_lifecycle_ir_has_no_call_exc_flag": True,
            "dependency_module_global_array_list_rollback_ir_has_no_legacy_state": True,
            "dependency_module_global_array_list_rollback_ir_has_no_call_exc_flag": True,
            "dependency_module_global_tuple_set_lifecycle_ir_has_no_legacy_state": True,
            "dependency_module_global_tuple_set_lifecycle_ir_has_no_call_exc_flag": True,
            "dependency_module_global_tuple_set_rollback_ir_has_no_legacy_state": True,
            "dependency_module_global_tuple_set_rollback_ir_has_no_call_exc_flag": True,
            "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_legacy_state": True,
            "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_call_exc_flag": True,
            "dependency_module_global_tuple_dict_list_rollback_ir_has_no_legacy_state": True,
            "dependency_module_global_tuple_dict_list_rollback_ir_has_no_call_exc_flag": True,
            "external_dependency_value_type_origin_is_runtime_container_only": True,
            "external_dependency_value_type_fast_path_is_container_element_only": True,
            "external_dependency_value_type_origin_reaches_codegen_cleanup": True,
        },
        "normal_scope_exit_ir": normal_ir,
        "unwind_scope_exit_ir": {
            **normal_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_dict_list_scope_exit_ir": normal_dict_list_ir,
        "unwind_dict_list_scope_exit_ir": {
            **normal_dict_list_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_dict_list_by_value_parameter_ir": normal_dict_list_parameter_ir,
        "unwind_dict_list_by_value_parameter_ir": {
            **normal_dict_list_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_list_tuple_by_value_parameter_ir": normal_list_tuple_parameter_ir,
        "unwind_list_tuple_by_value_parameter_ir": {
            **normal_list_tuple_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_list_tuple_scope_exit_ir": normal_list_tuple_ir,
        "unwind_list_tuple_scope_exit_ir": {
            **normal_list_tuple_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_dict_variant_list_scope_exit_ir": normal_dict_variant_list_ir,
        "unwind_dict_variant_list_scope_exit_ir": {
            **normal_dict_variant_list_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_dict_variant_list_by_value_parameter_ir": normal_dict_variant_list_parameter_ir,
        "unwind_dict_variant_list_by_value_parameter_ir": {
            **normal_dict_variant_list_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_tuple_set_scope_exit_ir": normal_tuple_set_ir,
        "unwind_tuple_set_scope_exit_ir": {
            **normal_tuple_set_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_tuple_set_by_value_parameter_ir": normal_tuple_set_parameter_ir,
        "unwind_tuple_set_by_value_parameter_ir": {
            **normal_tuple_set_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_tuple_dict_list_scope_exit_ir": normal_tuple_dict_list_ir,
        "unwind_tuple_dict_list_scope_exit_ir": {
            **normal_tuple_dict_list_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_tuple_dict_list_by_value_parameter_ir": normal_tuple_dict_list_parameter_ir,
        "unwind_tuple_dict_list_by_value_parameter_ir": {
            **normal_tuple_dict_list_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_array_scope_exit_ir": normal_array_ir,
        "unwind_array_scope_exit_ir": {
            **normal_array_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_array_by_value_parameter_ir": normal_array_parameter_ir,
        "unwind_array_by_value_parameter_ir": {
            **normal_array_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_variant_by_value_parameter_ir": normal_variant_parameter_ir,
        "unwind_variant_by_value_parameter_ir": {
            **normal_variant_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_variant_list_scope_exit_ir": normal_variant_list_ir,
        "unwind_variant_list_scope_exit_ir": {
            **normal_variant_list_ir,
            "scope_invokes_throwing_helper": True,
            "scope_has_resume": True,
        },
        "normal_variant_list_by_value_parameter_ir": normal_variant_list_parameter_ir,
        "unwind_variant_list_by_value_parameter_ir": {
            **normal_variant_list_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "normal_by_value_parameter_ir": normal_parameter_ir,
        "unwind_by_value_parameter_ir": {
            **normal_parameter_ir,
            "consume_invokes_throwing_helper": True,
            "consume_has_cleanup_landing": True,
            "consume_has_resume": True,
        },
        "dependency_module_global_lifecycle_ir": {
            "has_module_init": True,
            "has_module_fini": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_global_constructor": True,
            "init_has_cleanup_landing": True,
            "init_resumes_on_unwind": True,
            "fini_calls_global_destructor": True,
            "fini_has_clean_signature": True,
        },
        "dependency_module_global_rollback_ir": {
            "has_module_init": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_first_constructor": True,
            "init_invokes_throwing_constructor": True,
            "init_has_cleanup_landing": True,
            "init_cleanup_calls_first_destructor": True,
            "init_resumes_on_unwind": True,
        },
        "dependency_module_global_container_lifecycle_ir": {
            "has_module_init": True,
            "has_module_fini": True,
            "init_has_clean_signature": True,
            "fini_has_clean_signature": True,
            "fini_calls_element_destructor": True,
            "fini_frees_global_list": True,
        },
        "dependency_module_global_container_rollback_ir": {
            "has_module_init": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_throwing_constructor": True,
            "init_has_cleanup_landing": True,
            "init_cleanup_calls_element_destructor": True,
            "init_cleanup_frees_global_list": True,
            "init_resumes_on_unwind": True,
        },
        "dependency_module_global_dict_list_lifecycle_ir": {
            "has_module_init": True,
            "has_module_fini": True,
            "init_has_clean_signature": True,
            "fini_has_clean_signature": True,
            "fini_uses_list_dtor": True,
            "fini_frees_global_dict": True,
            "module_ir_calls_element_destructor": True,
            "module_ir_frees_inner_list": True,
        },
        "dependency_module_global_dict_list_rollback_ir": {
            "has_module_init": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_throwing_constructor": True,
            "init_has_cleanup_landing": True,
            "init_cleanup_uses_list_dtor": True,
            "init_cleanup_frees_global_dict": True,
            "init_resumes_on_unwind": True,
            "module_ir_calls_element_destructor": True,
            "module_ir_frees_inner_list": True,
        },
        "dependency_module_global_variant_list_lifecycle_ir": {
            "has_module_init": True,
            "has_module_fini": True,
            "init_has_clean_signature": True,
            "fini_has_clean_signature": True,
            "fini_checks_active_member": True,
            "fini_calls_element_destructor": True,
            "fini_frees_active_list": True,
        },
        "dependency_module_global_variant_list_rollback_ir": {
            "has_module_init": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_throwing_constructor": True,
            "init_has_cleanup_landing": True,
            "init_cleanup_checks_active_member": True,
            "init_cleanup_calls_element_destructor": True,
            "init_cleanup_frees_active_list": True,
            "init_resumes_on_unwind": True,
        },
        "dependency_module_global_array_list_lifecycle_ir": {
            "has_module_init": True,
            "has_module_fini": True,
            "init_has_clean_signature": True,
            "fini_has_clean_signature": True,
            "fini_calls_element_destructor": True,
            "fini_frees_inner_list": True,
        },
        "dependency_module_global_array_list_rollback_ir": {
            "has_module_init": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_throwing_constructor": True,
            "init_has_cleanup_landing": True,
            "init_cleanup_calls_element_destructor": True,
            "init_cleanup_frees_inner_list": True,
            "init_resumes_on_unwind": True,
        },
        "dependency_module_global_tuple_set_lifecycle_ir": {
            "has_module_init": True,
            "has_module_fini": True,
            "init_has_clean_signature": True,
            "fini_has_clean_signature": True,
            "fini_frees_inner_set": True,
            "module_ir_calls_element_destructor": True,
        },
        "dependency_module_global_tuple_set_rollback_ir": {
            "has_module_init": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_throwing_constructor": True,
            "init_has_cleanup_landing": True,
            "init_cleanup_frees_inner_set": True,
            "init_resumes_on_unwind": True,
            "module_ir_calls_element_destructor": True,
        },
        "dependency_module_global_tuple_dict_list_lifecycle_ir": {
            "has_module_init": True,
            "has_module_fini": True,
            "init_has_clean_signature": True,
            "fini_has_clean_signature": True,
            "fini_frees_outer_dict": True,
            "module_ir_calls_element_destructor": True,
            "module_ir_frees_inner_list": True,
        },
        "dependency_module_global_tuple_dict_list_rollback_ir": {
            "has_module_init": True,
            "init_has_clean_signature": True,
            "init_has_personality": True,
            "init_invokes_throwing_constructor": True,
            "init_has_cleanup_landing": True,
            "init_cleanup_frees_outer_dict": True,
            "init_resumes_on_unwind": True,
            "module_ir_calls_element_destructor": True,
            "module_ir_frees_inner_list": True,
        },
        "errors": [],
    }


def clean_callable_storage_abi_summary():
    return {
        "passed": True,
        "checks": {
            "recursive_model_present": True,
            "deep_shape_exceeds_fixed_depth_adapter": True,
            "nested_dict_shape_stays_recursive_without_fixed_projection": True,
            "cref_nested_dict_shape_preserves_recursive_inner_storage_abi": True,
            "ref_deref_storage_scanner_consumes_recursive_abi": True,
            "representative_projection_fields": True,
            "tuple_ref_inner_metadata_binding_preserves_recursive_abi": True,
            "variant_model_retains_clean_children": True,
            "array_layout_consumes_recursive_element_abi": True,
            "array_storage_value_binding_preserves_recursive_abi": True,
            "array_lifecycle_lowering_consumes_recursive_abi": True,
            "array_read_lowering_projects_recursive_element_abi": True,
            "array_iterator_storage_layout_consumes_recursive_abi": True,
            "array_store_pointer_slot_skips_value_boundary": True,
            "array_ref_deref_iterator_uses_ref_inner_storage_abi": True,
            "callable_storage_matcher_accepts_clean_return_calls": True,
            "array_constructor_and_assignment_lowering_consumes_recursive_abi": True,
            "local_var_decl_initializes_recursive_storage_abi": True,
            "mir_var_layout_consumes_recursive_storage_abi": True,
            "ref_array_initializer_uses_recursive_clean_context": True,
            "new_array_result_marks_ref_inner_recursive_storage": True,
            "array_element_metadata_consumes_ref_inner_storage_abi": True,
            "class_field_ref_inner_storage_metadata_is_projected": True,
            "class_field_ref_return_marks_ref_inner_storage_abi": True,
            "vref_dynamic_ref_return_marks_ref_inner_storage_abi": True,
            "vref_dynamic_cref_return_marks_ref_inner_storage_abi": True,
            "function_array_signature_consumes_recursive_abi": True,
            "array_return_value_boundary_consumes_recursive_abi": True,
            "array_cleanup_consumes_recursive_element_abi": True,
            "array_cleanup_wrapper_consumes_recursive_element_abi": True,
            "array_scope_cleanup_lowering_consumes_recursive_abi": True,
            "dynamic_dispatch_array_param_marks_clean_callable_storage_abi": True,
            "array_callable_loop_context_preserves_clean_abi": True,
            "runtime_callable_scanner_resolved_param_type_fallback": True,
            "vref_callable_param_metadata_resolved_type_fallback": True,
            "vref_dispatch_param_retain_consumes_clean_callable_storage_abi": True,
            "call_param_type_helper_resolved_type_fallback": True,
            "call_site_expected_type_resolved_type_fallback": True,
            "method_dispatch_declared_type_resolved_type_fallback": True,
            "runtime_vref_target_scanner_resolved_member_type_fallback": True,
            "type_object_static_param_resolved_type_fallback": True,
            "type_object_constructor_param_resolved_type_fallback": True,
            "exception_clean_callable_static_binding_resolved_type_fallback": True,
            "function_param_entry_resolved_type_fallback": True,
            "vref_method_matching_resolved_type_fallback": True,
            "ref_variant_layout_consumes_recursive_abi": True,
            "tuple_variant_layout_consumes_recursive_abi": True,
            "callable_thunk_variant_member_selection_uses_hir_key": True,
            "callable_thunk_variant_return_consumes_recursive_abi": True,
            "callable_union_extract_consumes_member_recursive_abi": True,
            "union_variant_constructor_matches_recursive_storage": True,
            "union_runtime_callable_storage_detection_matches_variant_family": True,
            "codegen_value_boundary_uses_variant_family_helper": True,
            "mir_ownership_uses_variant_family_helper": True,
            "variant_family_core_helpers_use_shared_helper": True,
            "exception_scanner_clean_context_is_complete": True,
            "exception_finally_support_predicates_preserve_clean_iterator_context": True,
            "ref_literal_storage_abi_matches_recursive_model": True,
            "iterator_cleanup_payload_consumes_container_metadata": True,
            "variant_new_selected_member_infers_clean_callable_abi": True,
            "array_element_metadata_uses_shared_helper": True,
            "mir_list_dict_set_child_metadata_uses_shared_helpers": True,
            "projected_child_ref_inner_metadata_is_applied": True,
            "projected_child_ref_inner_storage_metadata_is_applied": True,
            "projected_tuple_array_ref_inner_storage_metadata_is_applied": True,
            "dict_items_preserves_value_ref_inner_metadata": True,
            "codegen_array_element_metadata_uses_shared_helper": True,
            "codegen_set_element_metadata_uses_shared_helper": True,
            "codegen_list_dict_child_metadata_uses_shared_helpers": True,
            "recursive_child_accessor_is_centralized": True,
            "recursive_child_accessor_external_indexing_removed": True,
            "mir_tuple_child_metadata_uses_shared_helper": True,
            "mir_variant_member_metadata_uses_shared_helper": True,
            "mir_ref_array_child_metadata_uses_shared_helpers": True,
            "codegen_tuple_child_metadata_uses_shared_helper": True,
            "codegen_variant_member_metadata_uses_shared_helper": True,
            "codegen_ref_array_child_metadata_uses_shared_helpers": True,
            "legacy_exception_state_type_is_private_codegen_helper": True,
            "legacy_callable_layout_clean_false_uses_are_isolated": True,
            "callable_value_uses_clean_storage_metadata": True,
            "type_object_dispatch_param_consumes_recursive_storage_abi": True,
            "callable_cleanup_helpers_require_explicit_clean": True,
            "codegen_variant_member_value_type_uses_shared_helper": True,
            "codegen_owned_cleanup_uses_metadata_helper": True,
            "codegen_set_element_type_uses_shared_helper": True,
            "codegen_dict_value_type_uses_shared_helper": True,
            "codegen_list_element_type_uses_shared_helper": True,
            "container_array_value_type_consumes_recursive_abi": True,
            "codegen_tuple_projection_metadata_uses_shared_helper": True,
            "type_object_constructor_result_consumes_recursive_abi": True,
            "type_object_constructor_call_result_binds_recursive_abi": True,
            "type_object_constructor_callable_param_preserves_clean_abi": True,
            "type_object_constructor_ref_callable_param_preserves_clean_abi": True,
            "type_object_constructor_cref_callable_param_preserves_clean_abi": True,
            "type_object_constructor_tuple_callable_param_preserves_clean_abi": True,
            "type_object_constructor_list_callable_param_preserves_clean_abi": True,
            "type_object_constructor_dict_callable_param_preserves_clean_abi": True,
            "type_object_constructor_array_callable_param_preserves_clean_abi": True,
            "type_object_constructor_ref_array_callable_param_preserves_clean_abi": True,
            "type_object_constructor_cref_array_callable_param_preserves_clean_abi": True,
            "type_object_constructor_ref_container_callable_param_preserves_clean_abi": True,
            "type_object_constructor_cref_container_callable_param_preserves_clean_abi": True,
            "type_object_static_return_consumes_recursive_abi": True,
            "type_object_static_return_isinstance_narrowing_preserves_recursive_abi": True,
            "type_object_static_return_not_isinstance_narrowing_preserves_recursive_abi": True,
            "type_object_static_return_match_binding_preserves_recursive_abi": True,
            "type_object_static_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_ref_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_cref_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_ref_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_cref_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_array_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_ref_array_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_container_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi": True,
            "type_object_static_cref_container_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_return_isinstance_narrowing_preserves_recursive_abi": True,
            "vref_dynamic_return_not_isinstance_narrowing_preserves_recursive_abi": True,
            "vref_dynamic_return_match_binding_preserves_recursive_abi": True,
            "vref_dynamic_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_ref_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_cref_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_ref_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_cref_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_ref_array_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_cref_array_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_container_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_ref_container_callable_return_immediate_call_preserves_clean_abi": True,
            "vref_dynamic_cref_container_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_return_isinstance_narrowing_preserves_recursive_abi": True,
            "variant_method_return_match_binding_preserves_recursive_abi": True,
            "variant_method_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_ref_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_cref_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_ref_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_cref_tuple_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_array_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_ref_array_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_cref_array_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_container_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_ref_container_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi": True,
            "variant_ref_member_consumes_recursive_pointee_abi": True,
            "function_variant_signature_consumes_recursive_abi": True,
            "function_union_signature_consumes_recursive_abi": True,
            "union_support_fast_path_matches_variant_family": True,
            "function_ref_variant_signature_consumes_recursive_inner_abi": True,
            "function_ref_signature_uses_recursive_inner_storage_abi": True,
            "vref_clean_wrapper_return_consumes_recursive_abi": True,
            "vref_extract_object_consumes_dest_recursive_ref_abi": True,
            "ptr_add_consumes_dest_recursive_ref_abi": True,
            "raw_alloc_consumes_dest_recursive_ref_abi": True,
            "global_variant_storage_consumes_recursive_abi": True,
            "global_array_storage_consumes_recursive_abi": True,
            "class_field_variant_storage_consumes_recursive_abi": True,
            "class_field_array_storage_consumes_recursive_abi": True,
            "inherited_class_field_offset_consumes_recursive_abi": True,
            "closure_variant_capture_consumes_recursive_abi": True,
            "closure_by_ref_variant_capture_consumes_recursive_ref_abi": True,
            "closure_variant_capture_copy_consumes_member_recursive_abi": True,
            "closure_variant_capture_release_consumes_member_recursive_abi": True,
            "variant_value_retain_consumes_member_recursive_abi": True,
            "container_value_retain_consumes_child_recursive_abi": True,
            "tuple_value_retain_consumes_child_recursive_abi": True,
            "return_copy_value_boundary_consumes_recursive_abi": True,
            "call_argument_value_boundary_consumes_recursive_abi": True,
            "invoke_argument_value_boundary_consumes_recursive_abi": True,
            "vref_dynamic_call_argument_consumes_recursive_abi": True,
            "vref_dynamic_call_return_consumes_recursive_abi": True,
            "type_object_dispatch_argument_consumes_recursive_abi": True,
            "object_lifecycle_constructor_argument_consumes_recursive_abi": True,
            "array_initializer_value_boundary_consumes_recursive_abi": True,
            "variant_new_member_value_boundary_consumes_recursive_abi": True,
            "store_source_value_boundary_consumes_recursive_abi": True,
            "store_target_value_boundary_consumes_recursive_abi": True,
            "container_cleanup_wrapper_consumes_recursive_abi": True,
            "variant_runtime_lifecycle_wrappers_consume_member_recursive_abi": True,
        },
        "exception_scanner_clean_context_omissions": [],
        "recursive_child_accessor_external_violations": [],
        "type_object_static_return_isinstance_narrowing_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_return_not_isinstance_narrowing_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_return_match_binding_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_ref_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_cref_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_ref_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_cref_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_ref_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_cref_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_ref_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_static_cref_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_type_object_static_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_ref_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_cref_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_tuple_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_list_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_dict_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_array_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_ref_array_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_cref_array_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_ref_container_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "type_object_constructor_cref_container_callable_param_ir": {
            "runs": True,
            "uses_type_object_constructor_table_call": True,
            "does_not_fallback_to_case_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_return_isinstance_narrowing_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_return_not_isinstance_narrowing_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_return_match_binding_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_ref_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_cref_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_ref_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_cref_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_ref_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_cref_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_ref_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "vref_dynamic_cref_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_vref_dispatch": True,
            "has_clean_vref_wrapper": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_return_isinstance_narrowing_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_return_match_binding_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_ref_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_cref_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_ref_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_cref_tuple_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_ref_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_cref_array_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_ref_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "variant_method_cref_container_callable_return_immediate_call_ir": {
            "runs": True,
            "uses_variant_method_dispatch": True,
            "uses_clean_callable_invoke": True,
            "has_no_legacy_state": True,
            "has_no_call_exc_flag": True,
            "has_no_legacy_callable_state": True,
        },
        "representative_shapes": {
            "array_callable": "array(callable(clean))",
            "deep": "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))",
            "ref_variant": "ref(variant(tuple(callable(clean)), list(callable(clean))))",
            "tuple_variant": "tuple(variant(tuple(callable(clean)), list(callable(clean))))",
        },
        "errors": [],
    }


class CompilerRuntimeOptimizationGateTests(unittest.TestCase):
    def _combine_with_external_lifecycle_summary(self, external_summary):
        return combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
                GateCommandResult(
                    name="external_lifecycle",
                    command=["external-lifecycle"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=external_summary,
                ),
            ]
        )

    def test_default_cy_globs_cover_recursive_examples_tree(self):
        self.assertIn("examples/**/*.cy", DEFAULT_CY_GLOBS)
        self.assertNotIn("examples/*.cy", DEFAULT_CY_GLOBS)
        self.assertNotIn("examples/overload_model/*.cy", DEFAULT_CY_GLOBS)

    def test_build_exception_audit_command_uses_summary_json_and_globs(self):
        root = Path("/repo")
        command = build_exception_audit_command(
            root=root,
            summary_path=Path("/tmp/audit.json"),
            cy_globs=["*.cy", "examples/*.cy"],
        )

        self.assertIn(str(root / "tools" / "audit_exception_abi_residuals.py"), command)
        self.assertEqual(command.count("--cy-glob"), 2)
        self.assertIn("--keep-going", command)
        self.assertIn("--summary-only", command)
        self.assertIn("--enforce-source-budget", command)
        self.assertIn("--summary-json", command)
        self.assertIn("/tmp/audit.json", command)

    def test_build_fibonacci_command_uses_ratio_gate_and_summary_json(self):
        root = Path("/repo")
        command = build_fibonacci_command(
            root=root,
            summary_path=Path("/tmp/fibonacci.json"),
            runs=3,
            cy_opt="-O3",
            ir_guard_opt="-O3",
            extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
            max_ratio=1.25,
            cpp_exe=Path("/tmp/fibonacci_cpp"),
        )

        self.assertIn(str(root / "tools" / "compare_fibonacci_perf.py"), command)
        self.assertIn("--runs", command)
        self.assertIn("3", command)
        self.assertIn("--cy-opt=-O3", command)
        self.assertIn("--ir-guard-opt=-O3", command)
        self.assertIn("--extra-ir-guard-opt=-O1", command)
        self.assertIn("--extra-ir-guard-opt=-O2", command)
        self.assertIn("--max-ratio", command)
        self.assertIn("1.25", command)
        self.assertIn("--cpp-exe", command)
        self.assertIn("/tmp/fibonacci_cpp", command)
        self.assertIn("--summary-json", command)
        self.assertIn("/tmp/fibonacci.json", command)

    def test_combine_gate_summary_requires_all_commands_to_pass(self):
        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=1,
                    stdout="",
                    stderr="ratio failed",
                    summary={
                        **clean_fibonacci_summary(),
                        "ratio": {"passed": False},
                    },
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertTrue(summary["commands"]["exception_abi"]["passed"])
        self.assertFalse(summary["commands"]["fibonacci"]["passed"])
        self.assertTrue(summary["commands"]["primitive_support"]["passed"])
        self.assertEqual(summary["commands"]["fibonacci"]["stderr"], "ratio failed")
        self.assertFalse(summary["completion_assessment"]["full_goal_complete"])
        self.assertFalse(
            summary["completion_assessment"]["mainline_regression_gate_passed"]
        )
        self.assertTrue(
            summary["completion_assessment"]["mainline_evidence"][
                "exception_audit_clean"
            ]
        )
        self.assertFalse(
            summary["completion_assessment"]["mainline_evidence"][
                "fibonacci_ratio_passed"
            ]
        )
        self.assertIn(
            "full zero-cost exception coverage for every currently unsupported language boundary",
            summary["completion_assessment"]["unproven_full_goal_requirements"],
        )
        self.assertEqual(
            summary["completion_assessment"]["mainline_status"],
            MAINLINE_COMPLETION_STATEMENT,
        )

    def test_combine_gate_summary_requires_external_lifecycle_for_full_goal_completion(
        self,
    ):
        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertTrue(summary["passed"])
        self.assertEqual(
            summary["completion_assessment"]["gate_scope"],
            "compiler/runtime mainline regression gate",
        )
        self.assertFalse(summary["completion_assessment"]["full_goal_complete"])
        self.assertTrue(
            summary["completion_assessment"]["mainline_regression_gate_passed"]
        )
        self.assertEqual(
            summary["completion_assessment"]["mainline_evidence"],
            {
                "required_commands_present": True,
                "no_duplicate_commands": True,
                "exception_audit_clean": True,
                "exception_compiler_source_clean": True,
                "exception_legacy_api_clean": True,
                "exception_source_budget_clean": True,
                "exception_cy_sources_clean": True,
                "fibonacci_ratio_passed": True,
                "fibonacci_ir_guards_passed": True,
                "fibonacci_optimized_ir_guard_passed": True,
                "fibonacci_o0_inline_body_guard_passed": True,
                "fibonacci_extra_ir_guards_passed": True,
                "primitive_support_passed": True,
                "destructor_policy_passed": True,
                "callable_storage_abi_passed": True,
            },
        )
        self.assertEqual(
            summary["completion_assessment"]["mainline_status"],
            MAINLINE_COMPLETION_STATEMENT,
        )
        self.assertEqual(
            summary["completion_assessment"]["remaining_work_bands"],
            list(REMAINING_WORK_BANDS),
        )
        self.assertEqual(
            summary["completion_assessment"]["remaining_mainline_tracks"],
            list(REMAINING_MAINLINE_TRACKS),
        )
        self.assertEqual(
            [
                item["track"]
                for item in summary["completion_assessment"][
                    "remaining_mainline_tracks"
                ]
            ],
            [
                "dynamic_dispatch_storage_abi",
                "exception_payload_ownership",
                "destructor_unwind_policy",
                "external_lifecycle_cleanup",
            ],
        )
        remaining_track_evidence = summary["completion_assessment"][
            "remaining_track_evidence"
        ]
        self.assertEqual(
            [item["track"] for item in remaining_track_evidence],
            [
                "dynamic_dispatch_storage_abi",
                "exception_payload_ownership",
                "destructor_unwind_policy",
                "external_lifecycle_cleanup",
            ],
        )
        evidence_by_track = {item["track"]: item for item in remaining_track_evidence}
        self.assertTrue(
            all(
                item["completion_blocker_count"] > 0
                for item in remaining_track_evidence
            )
        )
        self.assertTrue(
            all(item["completion_blockers"] for item in remaining_track_evidence)
        )
        self.assertTrue(
            all(item["completion_blocker_details"] for item in remaining_track_evidence)
        )
        for item in remaining_track_evidence:
            self.assertEqual(
                item["completion_blocker_count"],
                len(item["completion_blocker_details"]),
            )
            self.assertEqual(
                item["open_completion_blocker_count"],
                len(item["open_completion_blockers"]),
            )
            self.assertEqual(
                item["open_completion_blocker_count"],
                sum(
                    1
                    for blocker in item["completion_blocker_details"]
                    if blocker["status"] == "open"
                ),
            )
            for blocker in item["completion_blocker_details"]:
                self.assertIn("id", blocker)
                self.assertIn("description", blocker)
                self.assertIn("close_when", blocker)
                self.assertIn("evidence", blocker)
                self.assertIn(blocker["status"], {"open", "stage_closed"})
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"]["stage_status"],
            "mainline_sample_guarded",
        )
        self.assertGreater(
            evidence_by_track["dynamic_dispatch_storage_abi"]["evidence"][
                "check_count"
            ],
            0,
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"]["evidence"][
                "failing_checks"
            ],
            [],
        )
        self.assertTrue(
            evidence_by_track["dynamic_dispatch_storage_abi"]["evidence"][
                "matrix_complete"
            ]
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"]["evidence"][
                "matrix_uncategorized_checks"
            ],
            [],
        )
        dynamic_matrix = evidence_by_track["dynamic_dispatch_storage_abi"]["evidence"][
            "completion_matrix"
        ]
        self.assertEqual(
            sorted(dynamic_matrix),
            [
                "array_ref_storage",
                "dynamic_dispatch",
                "globals_fields_closures",
                "lowering_codegen_helpers",
                "recursive_model_core",
                "value_boundaries",
                "variant_union_storage",
            ],
        )
        self.assertTrue(all(category["passed"] for category in dynamic_matrix.values()))
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"]["stage_status"],
            "mainline_sample_guarded",
        )
        self.assertGreater(
            evidence_by_track["exception_payload_ownership"]["evidence"]["check_count"],
            0,
        )
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"]["evidence"][
                "failing_checks"
            ],
            [],
        )
        self.assertTrue(
            evidence_by_track["exception_payload_ownership"]["evidence"][
                "missing_patterns_empty"
            ]
        )
        self.assertTrue(
            evidence_by_track["exception_payload_ownership"]["evidence"][
                "matrix_complete"
            ]
        )
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"]["evidence"][
                "matrix_missing_checks"
            ],
            [],
        )
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"]["evidence"][
                "matrix_uncategorized_checks"
            ],
            [],
        )
        payload_matrix = evidence_by_track["exception_payload_ownership"]["evidence"][
            "completion_matrix"
        ]
        self.assertEqual(
            sorted(payload_matrix),
            [
                "borrowed_return_immediate_use",
                "escape_sinks",
                "function_level_enforcement",
                "local_alias_lifetime",
                "read_only_helper_inputs",
                "receiver_methods",
                "record_view_containers",
            ],
        )
        self.assertTrue(all(category["passed"] for category in payload_matrix.values()))
        self.assertEqual(
            evidence_by_track["destructor_unwind_policy"]["stage_status"],
            "mainline_sample_guarded",
        )
        self.assertGreater(
            evidence_by_track["destructor_unwind_policy"]["evidence"]["check_count"],
            0,
        )
        self.assertEqual(
            evidence_by_track["destructor_unwind_policy"]["evidence"]["failing_checks"],
            [],
        )
        self.assertTrue(
            evidence_by_track["destructor_unwind_policy"]["evidence"]["matrix_complete"]
        )
        self.assertEqual(
            evidence_by_track["destructor_unwind_policy"]["evidence"][
                "matrix_missing_checks"
            ],
            [],
        )
        self.assertEqual(
            evidence_by_track["destructor_unwind_policy"]["evidence"][
                "matrix_uncategorized_checks"
            ],
            [],
        )
        destructor_matrix = evidence_by_track["destructor_unwind_policy"]["evidence"][
            "completion_matrix"
        ]
        self.assertEqual(
            sorted(destructor_matrix),
            [
                "direct_and_static_helper_propagation",
                "local_constructor_receiver_propagation",
                "no_unwind_helpers",
                "proof_invalidation",
                "restricted_boundaries",
                "self_receiver_propagation",
            ],
        )
        self.assertTrue(
            all(category["passed"] for category in destructor_matrix.values())
        )
        self.assertEqual(
            evidence_by_track["external_lifecycle_cleanup"]["stage_status"],
            "missing_or_failing_stage_evidence",
        )
        self.assertFalse(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"][
                "external_lifecycle_gate_present"
            ]
        )
        self.assertEqual(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"]["check_count"],
            0,
        )
        self.assertTrue(
            all(
                item["full_track_complete"] is False
                for item in remaining_track_evidence
            )
        )
        self.assertIn(
            "coverage matrix",
            evidence_by_track["dynamic_dispatch_storage_abi"]["completion_blockers"][0],
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "completion_blocker_details"
            ][0]["id"],
            "recursive_storage_full_coverage_matrix",
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "completion_blocker_details"
            ][0]["stage_evidence"],
            "matrix_complete",
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "completion_blocker_details"
            ][0]["status"],
            "stage_closed",
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "completion_blocker_details"
            ][1]["status"],
            "stage_closed",
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "completion_blocker_details"
            ][1]["stage_evidence"],
            "diagnostic_inventory_clean",
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "open_completion_blocker_count"
            ],
            0,
        )
        self.assertTrue(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "completion_blocker_details"
            ][1]["evidence"]["diagnostic_inventory_clean"]
        )
        self.assertEqual(
            evidence_by_track["dynamic_dispatch_storage_abi"][
                "completion_blocker_details"
            ][1]["evidence"]["legacy_callable_storage_targets"],
            0,
        )
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"][
                "completion_blocker_details"
            ][0]["stage_evidence"],
            "completion_categories_passed",
        )
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"][
                "completion_blocker_details"
            ][0]["status"],
            "stage_closed",
        )
        self.assertTrue(
            evidence_by_track["exception_payload_ownership"][
                "completion_blocker_details"
            ][0]["evidence"]["categories_passed"]
        )
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"][
                "completion_blocker_details"
            ][1]["stage_evidence"],
            "completion_categories_passed",
        )
        self.assertEqual(
            evidence_by_track["exception_payload_ownership"][
                "completion_blocker_details"
            ][1]["status"],
            "stage_closed",
        )
        self.assertTrue(
            evidence_by_track["exception_payload_ownership"][
                "completion_blocker_details"
            ][1]["evidence"]["missing_patterns_empty"]
        )
        self.assertEqual(
            evidence_by_track["destructor_unwind_policy"][
                "open_completion_blocker_count"
            ],
            0,
        )
        self.assertTrue(
            all(
                blocker["status"] == "stage_closed"
                and blocker["stage_evidence"] == "completion_categories_passed"
                for blocker in evidence_by_track["destructor_unwind_policy"][
                    "completion_blocker_details"
                ]
            )
        )
        self.assertIn(
            "full recursive callable/vref/container storage ABI consumption across lvalue, subscript, copy, cleanup, and codegen",
            summary["completion_assessment"]["unproven_full_goal_requirements"],
        )

    def test_combine_gate_summary_rejects_schema_error_even_when_commands_succeed(self):
        fibonacci_summary = clean_fibonacci_summary()
        del fibonacci_summary["guards"]["ir"]

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=fibonacci_summary,
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["fibonacci"]["passed"])
        self.assertFalse(
            summary["completion_assessment"]["mainline_regression_gate_passed"]
        )
        self.assertIn(
            "missing object field: guards.ir", summary["commands"]["fibonacci"]["error"]
        )

    def test_combine_gate_summary_evidence_uses_schema_validated_command_status(self):
        primitive_summary = clean_primitive_support_summary()
        del primitive_summary["primitive_numeric_opcode_fallback_guard"]

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertFalse(
            summary["completion_assessment"]["mainline_evidence"][
                "primitive_support_passed"
            ]
        )
        self.assertIn(
            "missing object field: primitive_numeric_opcode_fallback_guard",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_requires_all_required_commands(self):
        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(
            summary["completion_assessment"]["mainline_regression_gate_passed"]
        )
        self.assertFalse(
            summary["completion_assessment"]["mainline_evidence"][
                "required_commands_present"
            ]
        )
        self.assertEqual(
            summary["missing_commands"],
            ["primitive_support", "callable_storage_abi", "destructor_policy"],
        )
        self.assertNotIn("primitive_support", summary["commands"])
        self.assertNotIn("callable_storage_abi", summary["commands"])
        self.assertNotIn("destructor_policy", summary["commands"])

    def test_combine_gate_summary_requires_callable_storage_abi_command(self):
        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertEqual(summary["missing_commands"], ["callable_storage_abi"])
        self.assertNotIn("callable_storage_abi", summary["commands"])

    def test_combine_gate_summary_requires_destructor_policy_command(self):
        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertEqual(summary["missing_commands"], ["destructor_policy"])
        self.assertNotIn("destructor_policy", summary["commands"])

    def test_combine_gate_summary_rejects_duplicate_commands(self):
        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="exception_abi",
                    command=["audit-again"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertEqual(summary["missing_commands"], [])
        self.assertEqual(summary["duplicate_commands"], ["exception_abi"])

    def test_combine_gate_summary_rejects_empty_runtime_support_source_list(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["runtime_support_sources"] = []

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "must report runtime support source names",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_rejects_inline_primitive_support_source_leaks(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["inline_primitive_support_source_leaks"] = [
            {"symbol": "_add_int64_int64", "support_source": "support/basic_types.cpp"}
        ]
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "inline primitives with runtime support sources",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_rejects_inline_primitives_exported_by_native_runtime(
        self,
    ):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["native_runtime_inline_primitive_exports"] = [
            "_add_int64_int64"
        ]
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "inline primitives exported by native runtime",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_rejects_generated_primitive_registry_drift(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["generated_primitive_registry"]["in_sync"] = False
        primitive_summary["generated_primitive_registry"]["generated_bytes"] = 99
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "generated primitive registry is not in sync",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_rejects_primitive_operator_mir_opcode_leaks(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_mir_grounding"] = {
            "passed": False,
            "checked_functions": {
                "arithmetic": {
                    "expected_targets": ["_add_int64_int64"],
                    "actual_targets": [],
                },
            },
            "numeric_opcode_leaks": {"arithmetic": ["ADD"]},
            "errors": [
                "arithmetic lowered user primitive operator to MIR numeric opcode(s): ADD"
            ],
        }
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "user primitive operator MIR grounding check did not pass",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_requires_all_primitive_operator_mir_functions(self):
        primitive_summary = clean_primitive_support_summary()
        del primitive_summary["primitive_operator_mir_grounding"]["checked_functions"][
            "neg_int"
        ]

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "missing required checked function(s): neg_int",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_requires_primitive_operator_mir_actual_targets(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_mir_grounding"]["checked_functions"][
            "neg_int"
        ]["actual_targets"] = []

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "missing required actual target(s) for neg_int: _neg_int64",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_rejects_primitive_operator_o0_inline_body_failures(
        self,
    ):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_o0_inline_body"] = {
            "passed": False,
            "expected_symbols": ["_add_int64_int64"],
            "used_inline_primitive_symbols": [],
            "missing_expected_symbols": ["_add_int64_int64"],
            "o0_body_checks": {
                "inline_body_module": True,
                "inline_primitive_symbol_count": 1798,
                "used_inline_primitive_no_invoke": True,
                "used_inline_primitive_required_attrs": True,
                "used_inline_primitive_symbol_count": 1,
                "used_inline_primitive_symbols": [],
            },
            "errors": [
                "representative primitive operator O0 IR did not use expected inline primitive symbol(s): _add_int64_int64"
            ],
        }
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "representative primitive operator O0 inline body check did not pass",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_requires_all_primitive_operator_o0_used_symbols(self):
        primitive_summary = clean_primitive_support_summary()
        o0_summary = primitive_summary["primitive_operator_o0_inline_body"]
        used_symbols = [
            symbol
            for symbol in o0_summary["used_inline_primitive_symbols"]
            if symbol != "_invert_bool"
        ]
        o0_summary["used_inline_primitive_symbols"] = used_symbols
        o0_summary["o0_body_checks"]["used_inline_primitive_symbols"] = used_symbols
        o0_summary["o0_body_checks"]["used_inline_primitive_symbol_count"] = len(
            used_symbols
        )

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "missing required used symbol(s): _invert_bool",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_rejects_primitive_operator_optimized_residual_failures(
        self,
    ):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_optimized_residual"] = {
            "passed": False,
            "inline_primitive_symbol_count": 1798,
            "checks": [
                {"opt": "-O1", "passed": True, "error": None},
                {
                    "opt": "-O2",
                    "passed": False,
                    "error": "-O2: RuntimeError: Inline primitive call survived O2 optimization: _add_int64_int64",
                },
                {"opt": "-O3", "passed": True, "error": None},
            ],
            "errors": [
                "-O2: RuntimeError: Inline primitive call survived O2 optimization: _add_int64_int64"
            ],
        }
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "representative primitive operator optimized residual check did not pass",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_requires_primitive_operator_o0_registry_count_consistency(
        self,
    ):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_o0_inline_body"]["o0_body_checks"][
            "inline_primitive_symbol_count"
        ] = 12

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "O0 inline body registry symbol count must match top-level symbol count",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_requires_primitive_optimized_residual_registry_count_consistency(
        self,
    ):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_optimized_residual"][
            "inline_primitive_symbol_count"
        ] = 12

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "optimized residual symbol count must match top-level symbol count",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_requires_all_primitive_operator_optimized_residual_opts(
        self,
    ):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_optimized_residual"] = {
            "passed": True,
            "inline_primitive_symbol_count": 1798,
            "checks": [
                {"opt": "-O1", "passed": True, "error": None},
                {"opt": "-O3", "passed": True, "error": None},
            ],
            "errors": [],
        }

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "missing required optimization level(s): -O2",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_generated_primitive_registry_summary_reports_current_registry(self):
        summary = generated_primitive_registry_summary(
            root=Path(__file__).resolve().parents[2]
        )

        self.assertTrue(summary["in_sync"])
        self.assertGreater(summary["generated_bytes"], 0)
        self.assertEqual(summary["generated_bytes"], summary["checked_in_bytes"])

    def test_primitive_grounding_lookup_index_summary_checks_source_boundary(self):
        summary = primitive_grounding_lookup_index_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertTrue(summary["checks"]["primitive_functions_are_cached"])
        self.assertTrue(summary["checks"]["primitive_symbol_index_is_cached"])
        self.assertTrue(summary["checks"]["primitive_method_signature_index_is_cached"])
        self.assertTrue(summary["checks"]["primitive_single_method_fallback_is_cached"])
        self.assertTrue(summary["checks"]["grounding_space_function_uses_index"])
        self.assertTrue(
            summary["checks"]["primitive_method_function_uses_signature_index"]
        )
        self.assertTrue(summary["checks"]["all_grounded_functions_are_cached"])
        self.assertTrue(
            summary["checks"]["all_primitive_functions_returns_cached_tuple"]
        )
        self.assertTrue(summary["checks"]["support_sources_are_cached"])
        self.assertTrue(summary["checks"]["primitive_methods_are_cached"])
        self.assertTrue(summary["checks"]["primitive_methods_are_read_only"])
        self.assertTrue(
            summary["checks"]["grounding_space_function_has_no_linear_primitive_scan"]
        )
        self.assertTrue(
            summary["checks"]["primitive_method_function_has_no_linear_overload_scan"]
        )

    def test_primitive_operator_mir_grounding_summary_checks_user_ops(self):
        summary = primitive_operator_mir_grounding_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertIn("arithmetic", summary["checked_functions"])
        self.assertIn(
            "_add_int64_int64",
            summary["checked_functions"]["arithmetic"]["actual_targets"],
        )
        self.assertIn("ratio", summary["checked_functions"])
        self.assertIn(
            "_div_int64_int64",
            summary["checked_functions"]["ratio"]["actual_targets"],
        )
        self.assertIn("int_cmp", summary["checked_functions"])
        self.assertIn(
            "_ge_int64_int64",
            summary["checked_functions"]["int_cmp"]["actual_targets"],
        )
        self.assertIn("bool_cmp", summary["checked_functions"])
        self.assertIn(
            "_lt_bool_bool",
            summary["checked_functions"]["bool_cmp"]["actual_targets"],
        )
        self.assertIn("neg_int", summary["checked_functions"])
        self.assertIn(
            "_neg_int64",
            summary["checked_functions"]["neg_int"]["actual_targets"],
        )
        self.assertIn("invert_bool", summary["checked_functions"])
        self.assertIn(
            "_invert_bool",
            summary["checked_functions"]["invert_bool"]["actual_targets"],
        )
        self.assertEqual({}, summary["numeric_opcode_leaks"])

    def test_primitive_operator_o0_inline_body_summary_checks_representative_ops(self):
        summary = primitive_operator_o0_inline_body_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertIn("_add_int64_int64", summary["used_inline_primitive_symbols"])
        self.assertIn("_div_int64_int64", summary["used_inline_primitive_symbols"])
        self.assertIn("_neg_int64", summary["used_inline_primitive_symbols"])
        self.assertIn("_invert_bool", summary["used_inline_primitive_symbols"])
        self.assertIn("_xor_bool_bool", summary["used_inline_primitive_symbols"])
        self.assertIn("_ge_int64_int64", summary["used_inline_primitive_symbols"])
        self.assertIn("_lt_bool_bool", summary["used_inline_primitive_symbols"])
        self.assertEqual([], summary["missing_expected_symbols"])
        self.assertTrue(summary["o0_body_checks"]["inline_body_module"])
        self.assertTrue(
            summary["o0_body_checks"]["used_inline_primitive_required_attrs"]
        )

    def test_primitive_operator_optimized_residual_summary_checks_representative_ops(
        self,
    ):
        summary = primitive_operator_optimized_residual_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertGreater(summary["inline_primitive_symbol_count"], 0)
        self.assertEqual(
            list(REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS),
            [item["opt"] for item in summary["checks"]],
        )
        self.assertTrue(all(item["passed"] for item in summary["checks"]))
        self.assertEqual([], summary["errors"])

    def test_primitive_conversion_ir_summary_checks_representative_conversions(self):
        summary = primitive_conversion_ir_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        for field in (
            "widen_signed_uses_sext",
            "widen_unsigned_uses_zext",
            "narrow_integer_uses_trunc",
            "signed_to_float_uses_sitofp",
            "unsigned_to_float_uses_uitofp",
            "float_to_signed_uses_saturating_intrinsic",
            "float_to_unsigned_uses_saturating_intrinsic",
            "widen_float_uses_fpext",
            "narrow_float_uses_fptrunc",
            "optimized_residual_clean",
        ):
            self.assertTrue(summary["checks"][field], field)
        self.assertEqual([], summary["errors"])

    def test_primitive_numeric_opcode_fallback_guard_summary_checks_source_boundary(
        self,
    ):
        summary = primitive_numeric_opcode_fallback_guard_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertTrue(summary["checks"]["numeric_guard_helper_present"])
        self.assertTrue(summary["checks"]["numeric_guard_called_before_map_binop"])
        self.assertTrue(summary["checks"]["numeric_guard_reports_direct_fallback"])
        self.assertTrue(
            summary["checks"]["numeric_guard_primitive_kind_set_is_module_constant"]
        )
        self.assertTrue(summary["checks"]["numeric_guard_shared_type_helper_present"])
        self.assertTrue(
            summary["checks"]["numeric_guard_shared_type_helper_excludes_str"]
        )
        self.assertTrue(
            summary["checks"]["numeric_guard_shared_type_helper_has_no_inline_kind_set"]
        )
        self.assertTrue(
            summary["checks"]["numeric_guard_binop_uses_shared_type_helper"]
        )
        self.assertTrue(
            summary["checks"][
                "numeric_guard_covers_arithmetic_bitwise_shift_comparison"
            ]
        )
        self.assertTrue(
            summary["checks"]["numeric_guard_comparison_uses_operand_types"]
        )
        self.assertTrue(
            summary["checks"]["numeric_guard_binop_has_no_inline_primitive_kind_set"]
        )
        self.assertTrue(summary["checks"]["unary_numeric_guard_helper_present"])
        self.assertTrue(
            summary["checks"]["unary_numeric_guard_called_before_neg_opcode"]
        )
        self.assertTrue(
            summary["checks"]["unary_numeric_guard_covers_positive_negative_invert"]
        )
        self.assertTrue(summary["checks"]["unary_numeric_guard_excludes_logical_not"])
        self.assertTrue(
            summary["checks"]["unary_numeric_guard_uses_shared_type_helper"]
        )
        self.assertTrue(
            summary["checks"]["unary_numeric_guard_has_no_inline_primitive_kind_set"]
        )
        self.assertTrue(summary["checks"]["map_binop_unknown_operator_is_fail_fast"])

    def test_combine_gate_summary_rejects_primitive_conversion_ir_failures(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_conversion_ir"]["checks"][
            "unsigned_to_float_uses_uitofp"
        ] = False
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "unsigned_to_float_uses_uitofp",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_combine_gate_summary_rejects_numeric_opcode_fallback_guard_failures(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_numeric_opcode_fallback_guard"]["checks"][
            "numeric_guard_shared_type_helper_excludes_str"
        ] = False
        primitive_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=primitive_summary,
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["primitive_support"]["passed"])
        self.assertIn(
            "numeric_guard_shared_type_helper_excludes_str",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_primitive_support_schema_rejects_future_nested_false_checks(self):
        for path, expected in (
            (
                ("primitive_grounding_lookup_index", "future_lookup_check"),
                "future_lookup_check",
            ),
            (
                ("primitive_conversion_ir", "future_conversion_check"),
                "future_conversion_check",
            ),
            (
                (
                    "primitive_numeric_opcode_fallback_guard",
                    "future_numeric_guard_check",
                ),
                "future_numeric_guard_check",
            ),
        ):
            with self.subTest(expected=expected):
                primitive_summary = clean_primitive_support_summary()
                summary_key, check_key = path
                primitive_summary[summary_key]["checks"][check_key] = False
                primitive_summary["passed"] = True

                summary = combine_gate_summary(
                    [
                        GateCommandResult(
                            name="exception_abi",
                            command=["audit"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_exception_summary(),
                        ),
                        GateCommandResult(
                            name="fibonacci",
                            command=["perf"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_fibonacci_summary(),
                        ),
                        GateCommandResult(
                            name="primitive_support",
                            command=["primitive-support"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=primitive_summary,
                        ),
                        GateCommandResult(
                            name="callable_storage_abi",
                            command=["callable-storage-abi"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_callable_storage_abi_summary(),
                        ),
                        GateCommandResult(
                            name="destructor_policy",
                            command=["destructor-policy"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_destructor_policy_summary(),
                        ),
                    ]
                )

                self.assertFalse(summary["passed"])
                self.assertFalse(summary["commands"]["primitive_support"]["passed"])
                self.assertIn(
                    expected, summary["commands"]["primitive_support"]["error"]
                )

    def test_callable_storage_abi_guard_checks_recursive_metadata(self):
        summary = callable_storage_abi_guard_summary()
        combined = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )
        dynamic_evidence = {
            item["track"]: item
            for item in combined["completion_assessment"]["remaining_track_evidence"]
        }["dynamic_dispatch_storage_abi"]

        self.assertTrue(summary["passed"], summary.get("errors"))
        self.assertEqual(
            dynamic_evidence["evidence"]["matrix_uncategorized_checks"], []
        )
        self.assertEqual(dynamic_evidence["stage_status"], "mainline_sample_guarded")
        self.assertTrue(summary["checks"]["recursive_model_present"])
        self.assertTrue(summary["checks"]["deep_shape_exceeds_fixed_depth_adapter"])
        self.assertTrue(
            summary["checks"][
                "nested_dict_shape_stays_recursive_without_fixed_projection"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "cref_nested_dict_shape_preserves_recursive_inner_storage_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["ref_deref_storage_scanner_consumes_recursive_abi"]
        )
        self.assertTrue(summary["checks"]["representative_projection_fields"])
        self.assertTrue(summary["checks"]["variant_model_retains_clean_children"])
        self.assertTrue(
            summary["checks"]["array_layout_consumes_recursive_element_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_storage_value_binding_preserves_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_lifecycle_lowering_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_read_lowering_projects_recursive_element_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_iterator_storage_layout_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_store_pointer_slot_skips_value_boundary"]
        )
        self.assertTrue(
            summary["checks"]["array_ref_deref_iterator_uses_ref_inner_storage_abi"]
        )
        self.assertTrue(
            summary["checks"]["callable_storage_matcher_accepts_clean_return_calls"]
        )
        self.assertTrue(
            summary["checks"][
                "array_constructor_and_assignment_lowering_consumes_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["function_array_signature_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_return_value_boundary_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_cleanup_consumes_recursive_element_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_cleanup_wrapper_consumes_recursive_element_abi"]
        )
        self.assertTrue(
            summary["checks"]["array_scope_cleanup_lowering_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "dynamic_dispatch_array_param_marks_clean_callable_storage_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["array_callable_loop_context_preserves_clean_abi"]
        )
        self.assertTrue(
            summary["checks"]["runtime_callable_scanner_resolved_param_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["vref_callable_param_metadata_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["vref_dynamic_cref_return_marks_ref_inner_storage_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dispatch_param_retain_consumes_clean_callable_storage_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["call_param_type_helper_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["call_site_expected_type_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["method_dispatch_declared_type_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"][
                "runtime_vref_target_scanner_resolved_member_type_fallback"
            ]
        )
        self.assertTrue(
            summary["checks"]["type_object_static_param_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["type_object_constructor_param_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"][
                "exception_clean_callable_static_binding_resolved_type_fallback"
            ]
        )
        self.assertTrue(
            summary["checks"]["function_param_entry_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["vref_method_matching_resolved_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["callable_type_helper_requires_explicit_clean_flag"]
        )
        self.assertTrue(
            summary["checks"]["generic_llvm_type_rejects_callable_fallback"]
        )
        self.assertTrue(
            summary["checks"]["legacy_exception_state_type_is_private_codegen_helper"]
        )
        self.assertTrue(
            summary["checks"]["legacy_callable_layout_clean_false_uses_are_isolated"]
        )
        self.assertTrue(summary["checks"]["callable_value_uses_clean_storage_metadata"])
        self.assertTrue(
            summary["checks"][
                "type_object_dispatch_param_consumes_recursive_storage_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["callable_cleanup_helpers_require_explicit_clean"]
        )
        self.assertTrue(
            summary["checks"]["tuple_child_storage_abi_precedes_legacy_fallback"]
        )
        self.assertTrue(
            summary["checks"]["legacy_signature_handles_variant_family_explicitly"]
        )
        self.assertTrue(
            summary["checks"]["legacy_signature_variant_precedes_generic_type_fallback"]
        )
        self.assertTrue(
            summary["checks"]["store_target_value_boundary_consumes_recursive_abi"]
        )
        self.assertTrue(summary["checks"]["ref_variant_layout_consumes_recursive_abi"])
        self.assertTrue(
            summary["checks"]["tuple_variant_layout_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["callable_thunk_variant_member_selection_uses_hir_key"]
        )
        self.assertTrue(
            summary["checks"]["callable_thunk_variant_return_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["callable_union_extract_consumes_member_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["union_variant_constructor_matches_recursive_storage"]
        )
        self.assertTrue(
            summary["checks"][
                "union_runtime_callable_storage_detection_matches_variant_family"
            ]
        )
        self.assertTrue(
            summary["checks"]["ref_literal_storage_abi_matches_recursive_model"]
        )
        self.assertTrue(
            summary["checks"]["iterator_cleanup_payload_consumes_container_metadata"]
        )
        self.assertTrue(
            summary["checks"]["variant_new_selected_member_infers_clean_callable_abi"]
        )
        self.assertTrue(
            summary["checks"]["type_object_constructor_result_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["type_object_constructor_call_result_binds_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_ref_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_cref_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_tuple_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_list_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_dict_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_array_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_ref_array_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_cref_array_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_ref_container_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_constructor_cref_container_callable_param_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["type_object_static_return_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_return_isinstance_narrowing_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_return_not_isinstance_narrowing_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_return_match_binding_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_ref_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_cref_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_ref_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_cref_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_ref_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "type_object_static_cref_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            all(summary["type_object_static_return_isinstance_narrowing_ir"].values())
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_return_not_isinstance_narrowing_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(summary["type_object_static_return_match_binding_ir"].values())
        )
        self.assertTrue(
            all(
                summary["type_object_static_callable_return_immediate_call_ir"].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_ref_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_cref_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_ref_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_cref_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_ref_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_cref_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_ref_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_static_cref_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(summary["type_object_constructor_callable_param_ir"].values())
        )
        self.assertTrue(
            all(summary["type_object_constructor_ref_callable_param_ir"].values())
        )
        self.assertTrue(
            all(summary["type_object_constructor_cref_callable_param_ir"].values())
        )
        self.assertTrue(
            all(summary["type_object_constructor_tuple_callable_param_ir"].values())
        )
        self.assertTrue(
            all(summary["type_object_constructor_list_callable_param_ir"].values())
        )
        self.assertTrue(
            all(summary["type_object_constructor_dict_callable_param_ir"].values())
        )
        self.assertTrue(
            all(summary["type_object_constructor_array_callable_param_ir"].values())
        )
        self.assertTrue(
            all(summary["type_object_constructor_ref_array_callable_param_ir"].values())
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_constructor_ref_container_callable_param_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "type_object_constructor_cref_container_callable_param_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary["type_object_constructor_cref_array_callable_param_ir"].values()
            )
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_return_isinstance_narrowing_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_return_not_isinstance_narrowing_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_return_match_binding_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_ref_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_cref_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_ref_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_cref_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_ref_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_cref_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_ref_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "vref_dynamic_cref_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            all(summary["vref_dynamic_return_isinstance_narrowing_ir"].values())
        )
        self.assertTrue(
            all(summary["vref_dynamic_return_not_isinstance_narrowing_ir"].values())
        )
        self.assertTrue(all(summary["vref_dynamic_return_match_binding_ir"].values()))
        self.assertTrue(
            all(summary["vref_dynamic_callable_return_immediate_call_ir"].values())
        )
        self.assertTrue(
            all(summary["vref_dynamic_ref_callable_return_immediate_call_ir"].values())
        )
        self.assertTrue(
            all(summary["vref_dynamic_cref_callable_return_immediate_call_ir"].values())
        )
        self.assertTrue(
            all(
                summary["vref_dynamic_tuple_callable_return_immediate_call_ir"].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "vref_dynamic_ref_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "vref_dynamic_cref_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary["vref_dynamic_array_callable_return_immediate_call_ir"].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "vref_dynamic_ref_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "vref_dynamic_cref_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "vref_dynamic_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "vref_dynamic_ref_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "vref_dynamic_cref_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_return_isinstance_narrowing_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_return_match_binding_preserves_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_ref_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_cref_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_ref_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_cref_tuple_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_ref_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_cref_array_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_ref_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi"
            ]
        )
        self.assertTrue(
            all(summary["variant_method_return_isinstance_narrowing_ir"].values())
        )
        self.assertTrue(all(summary["variant_method_return_match_binding_ir"].values()))
        self.assertTrue(
            all(summary["variant_method_callable_return_immediate_call_ir"].values())
        )
        self.assertTrue(
            all(
                summary["variant_method_ref_callable_return_immediate_call_ir"].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_cref_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_ref_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_cref_tuple_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_ref_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_cref_array_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_ref_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            all(
                summary[
                    "variant_method_cref_container_callable_return_immediate_call_ir"
                ].values()
            )
        )
        self.assertTrue(
            summary["checks"]["variant_ref_member_consumes_recursive_pointee_abi"]
        )
        self.assertTrue(
            summary["checks"]["function_variant_signature_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["function_union_signature_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["union_support_fast_path_matches_variant_family"]
        )
        self.assertTrue(
            summary["checks"]["plain_dict_view_and_iterator_support_fast_path"]
        )
        self.assertTrue(
            summary["checks"][
                "function_ref_variant_signature_consumes_recursive_inner_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["function_ref_signature_uses_recursive_inner_storage_abi"]
        )
        self.assertTrue(
            summary["checks"]["vref_clean_wrapper_return_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["vref_extract_object_consumes_dest_recursive_ref_abi"]
        )
        self.assertTrue(summary["checks"]["ptr_add_consumes_dest_recursive_ref_abi"])
        self.assertTrue(summary["checks"]["raw_alloc_consumes_dest_recursive_ref_abi"])
        self.assertTrue(
            summary["checks"]["global_variant_storage_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["global_array_storage_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["class_field_variant_storage_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["class_field_array_storage_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["inherited_class_field_offset_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["closure_variant_capture_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "closure_by_ref_variant_capture_consumes_recursive_ref_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "closure_variant_capture_copy_consumes_member_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "closure_variant_capture_release_consumes_member_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["variant_value_retain_consumes_member_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["container_value_retain_consumes_child_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["tuple_value_retain_consumes_child_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["return_copy_value_boundary_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["call_argument_value_boundary_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["invoke_argument_value_boundary_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["vref_dynamic_call_argument_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["vref_dynamic_call_return_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["type_object_dispatch_argument_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "object_lifecycle_constructor_argument_consumes_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["array_initializer_value_boundary_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "variant_new_member_value_boundary_consumes_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["store_source_value_boundary_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["container_cleanup_wrapper_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"][
                "variant_runtime_lifecycle_wrappers_consume_member_recursive_abi"
            ]
        )
        self.assertTrue(
            summary["checks"]["mir_list_dict_set_child_metadata_uses_shared_helpers"]
        )
        self.assertTrue(
            summary["checks"]["projected_child_ref_inner_metadata_is_applied"]
        )
        self.assertTrue(
            summary["checks"]["projected_child_ref_inner_storage_metadata_is_applied"]
        )
        self.assertTrue(
            summary["checks"][
                "projected_tuple_array_ref_inner_storage_metadata_is_applied"
            ]
        )
        self.assertTrue(
            summary["checks"]["dict_items_preserves_value_ref_inner_metadata"]
        )
        self.assertTrue(
            summary["checks"]["codegen_set_element_metadata_uses_shared_helper"]
        )
        self.assertTrue(
            summary["checks"]["codegen_list_dict_child_metadata_uses_shared_helpers"]
        )
        self.assertTrue(summary["checks"]["recursive_child_accessor_is_centralized"])
        self.assertTrue(
            summary["checks"]["recursive_child_accessor_external_indexing_removed"]
        )
        self.assertEqual(summary["recursive_child_accessor_external_violations"], [])
        self.assertTrue(
            summary["checks"]["mir_tuple_child_metadata_uses_shared_helper"]
        )
        self.assertTrue(
            summary["checks"]["mir_variant_member_metadata_uses_shared_helper"]
        )
        self.assertTrue(
            summary["checks"]["mir_ref_array_child_metadata_uses_shared_helpers"]
        )
        self.assertTrue(
            summary["checks"]["codegen_tuple_child_metadata_uses_shared_helper"]
        )
        self.assertTrue(
            summary["checks"]["codegen_variant_member_metadata_uses_shared_helper"]
        )
        self.assertTrue(
            summary["checks"]["codegen_ref_array_child_metadata_uses_shared_helpers"]
        )
        self.assertTrue(
            summary["checks"]["codegen_variant_member_value_type_uses_shared_helper"]
        )
        self.assertTrue(summary["checks"]["codegen_owned_cleanup_uses_metadata_helper"])
        self.assertTrue(
            summary["checks"]["codegen_set_element_type_uses_shared_helper"]
        )
        self.assertTrue(summary["checks"]["codegen_dict_value_type_uses_shared_helper"])
        self.assertTrue(
            summary["checks"]["codegen_list_element_type_uses_shared_helper"]
        )
        self.assertTrue(
            summary["checks"]["container_array_value_type_consumes_recursive_abi"]
        )
        self.assertTrue(
            summary["checks"]["codegen_tuple_projection_metadata_uses_shared_helper"]
        )
        self.assertEqual(
            summary["representative_shapes"]["deep"],
            "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))",
        )
        self.assertEqual(
            summary["representative_shapes"]["ref_variant"],
            "ref(variant(tuple(callable(clean)), list(callable(clean))))",
        )
        self.assertEqual(
            summary["representative_shapes"]["cref_dict_dict"],
            "ref(dict_value(dict_value(callable(clean))))",
        )
        self.assertEqual(
            summary["representative_shapes"]["tuple_variant"],
            "tuple(variant(tuple(callable(clean)), list(callable(clean))))",
        )

    def test_callable_storage_child_accessor_scanner_rejects_getattr_children_bypass(
        self,
    ):
        source = Path("tools/compiler_runtime_optimization_gate.py").read_text(
            encoding="utf-8"
        )
        self.assertIn(r"\.children\b|getattr\([^)]*,\s*[\"']children[\"']", source)

    def test_gate_source_reader_tracks_public_codegen_families(self) -> None:
        """验证 runtime gate 聚合公开 memory 与 LLVM type 实现模块。"""

        type_source = read_gate_source(Path.cwd(), "cyc/codegen/types.py")
        memory_source = read_gate_source(Path.cwd(), "cyc/codegen/memory.py")
        cleanup_source = read_gate_source(Path.cwd(), "cyc/mir/cleanup.py")
        public_reader = Path("tools/compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        runtime_reader = Path("tools/compiler_runtime_optimization_gate.py").read_text(
            encoding="utf-8",
        )
        reader_source = public_reader + runtime_reader

        self.assertIn("def _llvm_type_for_mir_var(", type_source)
        self.assertIn("def _llvm_tuple_type_for_abi(", type_source)
        self.assertNotIn("class LLVMTypeCodegenContext", type_source)
        self.assertIn("def _retain_store_source(", memory_source)
        self.assertIn("source_variable.is_address_value", memory_source)
        self.assertIn("consume_callable_environment_ownership()", memory_source)
        self.assertIn("def _emit_pending_destructors(", cleanup_source)
        self.assertNotIn("class CleanupLoweringContext", cleanup_source)
        self.assertIn('"cyc/codegen/types.py": "llvm_type_*.py"', reader_source)
        self.assertIn('path.name != "llvm_type_contracts.py"', reader_source)
        self.assertIn('"cyc/codegen/memory.py": "memory_*.py"', reader_source)
        self.assertIn('"cyc/mir/cleanup.py": "cleanup_*.py"', reader_source)
        self.assertIn(
            'path.name not in {"cleanup_contract.py", "cleanup_host.py"}',
            reader_source,
        )
        self.assertNotIn("_llvm_type_codegen_", reader_source)
        self.assertNotIn("_memory_codegen_", reader_source)
        self.assertNotIn("_cleanup_lowering_", reader_source)

    def test_gate_source_reader_tracks_new_public_responsibility_families(
        self,
    ) -> None:
        """验证 gate 对本轮公开 MIR/codegen 职责采用单一权威清单。"""

        expected_methods = {
            "cyc/codegen/container_dict.py": "def _emit_dict_container_instr(",
            "cyc/codegen/eh.py": "def _emit_invoke_terminator(",
            "cyc/codegen/functions.py": "def _generate_function(",
            "cyc/mir/expression_constructors.py": ("def _adjust_reference_base_addr("),
            "cyc/mir/expr_utils.py": "def _mark_callable_result_storage_abi(",
            "cyc/mir/expressions.py": "def _lower_binop_expr(",
            "cyc/mir/variants.py": "def _emit_variant_method_dispatch(",
        }
        for relative_path, method in expected_methods.items():
            with self.subTest(relative_path=relative_path):
                self.assertIn(method, read_gate_source(Path.cwd(), relative_path))

        runtime_reader = Path("tools/compiler_runtime_optimization_gate.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("return read_gate_source(root, relative_path)", runtime_reader)
        self.assertNotIn("_constructor_expression_lowering_*.py", runtime_reader)
        self.assertNotIn("_expression_helper_*.py", runtime_reader)
        self.assertNotIn("_variant_lowering_*.py", runtime_reader)
        self.assertNotIn("_expression_lowering_*.py", runtime_reader)

    def test_gate_source_reader_tracks_public_call_responsibilities(self) -> None:
        """验证 runtime gate 精确聚合公开 call 实现并排除静态契约。"""

        call_source = read_gate_source(
            Path.cwd(),
            "cyc/hir/semantic_analysis/call_expressions.py",
        )
        public_reader = Path("tools/compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        runtime_reader = Path("tools/compiler_runtime_optimization_gate.py").read_text(
            encoding="utf-8"
        )
        reader_source = public_reader + runtime_reader

        self.assertIn("def _infer_call_expr(", call_source)
        self.assertIn("def _infer_constructor_call_expr(", call_source)
        self.assertIn("def _destructor_expr_may_unwind(", call_source)
        self.assertNotIn("type GenericClassInstanceKey =", call_source)
        self.assertNotIn("class CallExpressionInferenceMixinBase:", call_source)
        self.assertNotIn("_call_expression_inference_*.py", reader_source)
        self.assertIn('"call_argument_dispatch.py"', reader_source)
        self.assertIn('"call_target_resolution.py"', reader_source)
        self.assertNotIn('"call_contract.py"', reader_source)
        self.assertNotIn('"call_expression_host.py"', reader_source)
        self.assertNotIn('"call_expression_host.pyi"', reader_source)

    def test_gate_source_reader_tracks_public_function_responsibilities(self) -> None:
        """验证 runtime gate 聚合公开 function 实现并排除静态契约。"""

        function_source = read_gate_source(Path.cwd(), "cyc/mir/functions.py")
        public_reader = Path("tools/compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        runtime_reader = Path("tools/compiler_runtime_optimization_gate.py").read_text(
            encoding="utf-8"
        )
        reader_source = public_reader + runtime_reader

        self.assertIn("def _lower_function(", function_source)
        self.assertIn("def _runtime_vref_requirement_method(", function_source)
        self.assertNotIn("class FunctionLoweringHost:", function_source)
        self.assertIn('"cyc/mir/functions.py": "function_*.py"', reader_source)
        self.assertNotIn("_function_lowering_*.py", reader_source)
        self.assertIn('"function_contract.py"', reader_source)
        self.assertIn('"function_host.py"', reader_source)
        self.assertIn('"function_params.py"', reader_source)

    def test_gate_source_reader_tracks_public_exception_unwind_responsibilities(
        self,
    ) -> None:
        """验证 runtime gate 聚合公开 exception unwind 实现模块。"""

        exception_source = read_gate_source(Path.cwd(), "cyc/mir/exceptions.py")
        public_reader = Path("tools/compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        runtime_reader = Path("tools/compiler_runtime_optimization_gate.py").read_text(
            encoding="utf-8"
        )
        reader_source = public_reader + runtime_reader

        self.assertIn("def _stmt_call_unwind_exception_names(", exception_source)
        self.assertIn("def _raise_expr_unwind_exception_names(", exception_source)
        self.assertIn('"exception_raise_unwind_analysis.py"', reader_source)
        self.assertIn('"exception_unwind_call_analysis.py"', reader_source)
        self.assertIn('"exception_unwind_callable_dispatch.py"', reader_source)
        self.assertIn('"exception_unwind_target_analysis.py"', reader_source)
        self.assertIn('"exception_body_unwind_analysis.py"', reader_source)
        self.assertIn('"exception_nested_try_unwind_analysis.py"', reader_source)
        self.assertIn('"exception_statement_unwind_analysis.py"', reader_source)
        self.assertIn('"exception_try_except_unwind_analysis.py"', reader_source)
        self.assertIn('"exception_try_finally_unwind_analysis.py"', reader_source)
        self.assertIn('"exception_unwind_traversal.py"', reader_source)
        self.assertIn('"exception_payload_borrow_analysis.py"', reader_source)
        self.assertIn('"exception_payload_alias_queries.py"', reader_source)
        self.assertIn('"exception_payload_borrow_solver.py"', reader_source)
        self.assertIn('"exception_record_queries.py"', reader_source)
        self.assertIn('"exception_catch_binding_analysis.py"', reader_source)
        self.assertIn('"exception_payload_guard_analyzer.py"', reader_source)
        self.assertIn('"exception_record_alias_queries.py"', reader_source)
        self.assertIn('"exception_record_base_queries.py"', reader_source)
        self.assertIn('"exception_record_flow_analyzer.py"', reader_source)
        self.assertIn('"exception_catch_payload_cleanup.py"', reader_source)
        self.assertIn('"exception_catch_body_analysis.py"', reader_source)
        self.assertIn('"exception_catch_statement_analysis.py"', reader_source)
        self.assertIn('"exception_finally_cleanup_lowering.py"', reader_source)
        self.assertIn('"exception_finally_cleanup_regions.py"', reader_source)
        self.assertIn('"exception_finally_body_analysis.py"', reader_source)
        self.assertIn('"exception_finally_loop_analysis.py"', reader_source)
        self.assertIn('"exception_finally_nested_analysis.py"', reader_source)
        self.assertIn('"exception_finally_return_analysis.py"', reader_source)
        self.assertIn('"exception_finally_shape_analysis.py"', reader_source)
        self.assertIn('"exception_finally_unwind_analysis.py"', reader_source)
        self.assertIn('"exception_payload_cleanup.py"', reader_source)
        self.assertIn('"exception_raise_callable_context.py"', reader_source)
        self.assertIn('"exception_raise_constructor_cleanup.py"', reader_source)
        self.assertIn('"exception_raise_dispatch.py"', reader_source)
        self.assertIn('"exception_raise_fast_path_primitives.py"', reader_source)
        self.assertIn('"exception_raise_object_construction.py"', reader_source)
        self.assertIn('"exception_raise_zero_cost_support.py"', reader_source)
        self.assertIn('"exception_reraise_transfer.py"', reader_source)
        self.assertIn('"exception_try_catch_lowering.py"', reader_source)
        self.assertIn('"exception_try_finally_fast_path.py"', reader_source)
        self.assertIn('"exception_try_finally_shape_analysis.py"', reader_source)
        self.assertIn('"exception_try_orchestration.py"', reader_source)
        self.assertIn('"exception_try_shape_analysis.py"', reader_source)
        self.assertIn('"exception_zero_cost_call_analysis.py"', reader_source)
        self.assertIn('"exception_zero_cost_statement_support.py"', reader_source)
        self.assertNotIn("_exception_lowering_*.py", reader_source)
        self.assertNotIn('"exception_flow_contract.py"', reader_source)
        self.assertNotIn('"exception_finally_contract.py"', reader_source)
        self.assertNotIn('"exception_finally_host.py"', reader_source)
        self.assertNotIn('"exception_finally_host.pyi"', reader_source)
        self.assertNotIn('"exception_lowering_contract.py"', reader_source)
        self.assertNotIn('"exception_lowering_host.py"', reader_source)
        self.assertNotIn('"exception_lowering_host.pyi"', reader_source)
        self.assertNotIn('"exception_payload_borrow_contract.py"', reader_source)
        self.assertNotIn('"exception_payload_borrow_host.py"', reader_source)
        self.assertNotIn('"exception_unwind_host.py"', reader_source)
        self.assertNotIn('"exception_unwind_host.pyi"', reader_source)

    def test_combine_gate_summary_rejects_callable_storage_abi_failures(self):
        for field in (
            "variant_ref_member_consumes_recursive_pointee_abi",
            "cref_nested_dict_shape_preserves_recursive_inner_storage_abi",
        ):
            with self.subTest(field=field):
                callable_summary = clean_callable_storage_abi_summary()
                callable_summary["checks"][field] = False
                callable_summary["passed"] = True

                summary = combine_gate_summary(
                    [
                        GateCommandResult(
                            name="exception_abi",
                            command=["audit"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_exception_summary(),
                        ),
                        GateCommandResult(
                            name="fibonacci",
                            command=["perf"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_fibonacci_summary(),
                        ),
                        GateCommandResult(
                            name="primitive_support",
                            command=["primitive-support"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_primitive_support_summary(),
                        ),
                        GateCommandResult(
                            name="callable_storage_abi",
                            command=["callable-storage-abi"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=callable_summary,
                        ),
                        GateCommandResult(
                            name="destructor_policy",
                            command=["destructor-policy"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_destructor_policy_summary(),
                        ),
                    ]
                )

                self.assertFalse(summary["passed"])
                self.assertFalse(summary["commands"]["callable_storage_abi"]["passed"])
                self.assertIn(
                    field, summary["commands"]["callable_storage_abi"]["error"]
                )

    def test_callable_storage_abi_schema_rejects_future_unlisted_false_check(self):
        callable_summary = clean_callable_storage_abi_summary()
        callable_summary["checks"]["future_recursive_storage_check"] = False
        callable_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=callable_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["callable_storage_abi"]["passed"])
        self.assertIn(
            "future_recursive_storage_check",
            summary["commands"]["callable_storage_abi"]["error"],
        )

    def test_callable_storage_completion_matrix_reports_uncategorized_true_checks(self):
        callable_summary = clean_callable_storage_abi_summary()
        callable_summary["checks"]["future_recursive_storage_check"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=callable_summary,
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertTrue(summary["passed"])
        evidence_by_track = {
            item["track"]: item
            for item in summary["completion_assessment"]["remaining_track_evidence"]
        }
        dynamic_evidence = evidence_by_track["dynamic_dispatch_storage_abi"]
        self.assertEqual(
            dynamic_evidence["stage_status"], "missing_or_failing_stage_evidence"
        )
        self.assertEqual(
            dynamic_evidence["evidence"]["matrix_uncategorized_checks"],
            ["future_recursive_storage_check"],
        )
        self.assertFalse(dynamic_evidence["evidence"]["matrix_complete"])
        self.assertFalse(dynamic_evidence["full_track_complete"])

    def test_combine_gate_summary_rejects_callable_storage_child_accessor_violation_schema(
        self,
    ):
        for mutate, expected in (
            (
                lambda callable_summary: callable_summary.pop(
                    "recursive_child_accessor_external_violations"
                ),
                "recursive_child_accessor_external_violations",
            ),
            (
                lambda callable_summary: callable_summary.update(
                    {
                        "recursive_child_accessor_external_violations": [
                            "cyc/codegen/variant.py"
                        ]
                    }
                ),
                "recursive child accessor external violations",
            ),
        ):
            with self.subTest(expected=expected):
                callable_summary = clean_callable_storage_abi_summary()
                mutate(callable_summary)

                summary = combine_gate_summary(
                    [
                        GateCommandResult(
                            name="exception_abi",
                            command=["audit"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_exception_summary(),
                        ),
                        GateCommandResult(
                            name="fibonacci",
                            command=["perf"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_fibonacci_summary(),
                        ),
                        GateCommandResult(
                            name="primitive_support",
                            command=["primitive-support"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_primitive_support_summary(),
                        ),
                        GateCommandResult(
                            name="callable_storage_abi",
                            command=["callable-storage-abi"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=callable_summary,
                        ),
                        GateCommandResult(
                            name="destructor_policy",
                            command=["destructor-policy"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_destructor_policy_summary(),
                        ),
                    ]
                )

                self.assertFalse(summary["passed"])
                self.assertFalse(summary["commands"]["callable_storage_abi"]["passed"])
                self.assertIn(
                    expected, summary["commands"]["callable_storage_abi"]["error"]
                )

    def test_destructor_policy_guard_checks_destructor_exception_boundary(self):
        summary = destructor_policy_guard_summary()

        self.assertTrue(summary["passed"], summary.get("errors"))
        self.assertTrue(summary["checks"]["allows_direct_raise"])
        self.assertTrue(
            summary["checks"]["allows_direct_user_exception_constructor_raise"]
        )
        self.assertTrue(summary["checks"]["allows_direct_exception_propagating_call"])
        self.assertTrue(
            summary["checks"]["allows_user_exception_constructor_helper_call"]
        )
        self.assertTrue(
            summary["checks"]["allows_staticmethod_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"]["allows_nested_staticmethod_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"]["allows_self_method_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"]["allows_self_ref_method_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"][
                "allows_branch_local_self_ref_alias_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"]["allows_self_cref_method_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"]["allows_nested_self_method_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"][
                "allows_nested_self_ref_method_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_nested_self_cref_method_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"]["allows_self_field_method_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"][
                "allows_nested_self_field_method_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_local_constructor_method_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_nested_helper_local_constructor_method_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_nested_helper_local_constructor_field_method_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_nested_helper_local_constructor_field_alias_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_local_constructor_field_method_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_local_constructor_field_alias_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_local_constructor_alias_exception_propagating_call"
            ]
        )
        self.assertTrue(
            summary["checks"][
                "allows_nested_helper_local_constructor_alias_exception_propagating_call"
            ]
        )
        self.assertTrue(summary["checks"]["allows_static_no_unwind_constructor"])
        self.assertTrue(
            summary["checks"]["rejects_self_alias_exception_propagating_call"]
        )
        self.assertTrue(
            summary["checks"]["rejects_control_flow_invalidated_self_ref_alias"]
        )
        self.assertTrue(
            summary["checks"]["for_target_shadowing_invalidates_body_receiver_proofs"]
        )
        self.assertTrue(
            summary["checks"]["allows_outer_receiver_after_scoped_for_target"]
        )
        self.assertTrue(
            summary["checks"]["match_pattern_bindings_invalidate_receiver_proofs"]
        )
        self.assertTrue(
            summary["checks"]["match_pattern_bindings_clear_flow_receiver_proofs"]
        )
        self.assertTrue(summary["checks"]["rejects_for_target_shadowed_receiver"])
        self.assertTrue(
            summary["checks"]["rejects_match_pattern_binding_shadowed_receiver"]
        )
        self.assertTrue(
            summary["checks"][
                "rejects_nested_helper_match_pattern_binding_shadowed_receiver"
            ]
        )
        self.assertTrue(summary["checks"]["rejects_hidden_helper_restricted_boundary"])
        self.assertTrue(
            summary["checks"]["rejects_hidden_try_finally_restricted_boundary"]
        )
        self.assertTrue(
            summary["checks"]["rejects_hidden_manual_del_restricted_boundary"]
        )
        self.assertTrue(
            summary["checks"]["rejects_hidden_staticmethod_restricted_boundary"]
        )
        self.assertTrue(
            summary["checks"]["rejects_hidden_nested_staticmethod_restricted_boundary"]
        )
        self.assertTrue(
            summary["checks"]["rejects_hidden_nested_self_method_restricted_boundary"]
        )
        self.assertTrue(
            summary["checks"]["rejects_hidden_self_field_method_restricted_boundary"]
        )
        self.assertTrue(
            summary["checks"][
                "rejects_cleanup_owning_nested_helper_local_constructor_field_alias"
            ]
        )
        self.assertTrue(summary["checks"]["rejects_cleanup_owning_constructor"])
        self.assertTrue(summary["checks"]["clean_no_unwind_helper"])
        self.assertTrue(summary["direct_raise_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["direct_raise_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["direct_raise_ir"]["has_no_call_exc_flag"])
        self.assertTrue(
            summary["direct_user_exception_constructor_raise_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["direct_user_exception_constructor_raise_ir"]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary["direct_user_exception_constructor_raise_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["direct_exception_propagating_call_ir"]["has_invoke_destructor"]
        )
        self.assertTrue(
            summary["direct_exception_propagating_call_ir"]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary["direct_exception_propagating_call_ir"]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary["user_exception_constructor_helper_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["user_exception_constructor_helper_call_ir"]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary["user_exception_constructor_helper_call_ir"]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary["staticmethod_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["staticmethod_exception_propagating_call_ir"][
                "has_staticmethod_call"
            ]
        )
        self.assertTrue(
            summary["staticmethod_exception_propagating_call_ir"]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary["staticmethod_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["nested_staticmethod_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["nested_staticmethod_exception_propagating_call_ir"][
                "has_helper_call"
            ]
        )
        self.assertTrue(
            summary["nested_staticmethod_exception_propagating_call_ir"][
                "has_nested_staticmethod_call"
            ]
        )
        self.assertTrue(
            summary["nested_staticmethod_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["nested_staticmethod_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["self_method_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["self_method_exception_propagating_call_ir"]["has_self_method_call"]
        )
        self.assertTrue(
            summary["self_method_exception_propagating_call_ir"]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary["self_method_exception_propagating_call_ir"]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary["self_ref_method_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["self_ref_method_exception_propagating_call_ir"][
                "has_self_ref_method_call"
            ]
        )
        self.assertTrue(
            summary["self_ref_method_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["self_ref_method_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["branch_local_self_ref_alias_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["branch_local_self_ref_alias_exception_propagating_call_ir"][
                "has_branch_local_self_ref_method_call"
            ]
        )
        self.assertTrue(
            summary["branch_local_self_ref_alias_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["branch_local_self_ref_alias_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["nested_self_method_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["nested_self_method_exception_propagating_call_ir"][
                "has_self_method_call"
            ]
        )
        self.assertTrue(
            summary["nested_self_method_exception_propagating_call_ir"][
                "has_nested_self_method_call"
            ]
        )
        self.assertTrue(
            summary["nested_self_method_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["nested_self_method_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["self_field_method_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["self_field_method_exception_propagating_call_ir"][
                "has_self_field_method_call"
            ]
        )
        self.assertTrue(
            summary["self_field_method_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["self_field_method_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["nested_self_field_method_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["nested_self_field_method_exception_propagating_call_ir"][
                "has_self_method_call"
            ]
        )
        self.assertTrue(
            summary["nested_self_field_method_exception_propagating_call_ir"][
                "has_nested_self_field_method_call"
            ]
        )
        self.assertTrue(
            summary["nested_self_field_method_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["nested_self_field_method_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["local_constructor_method_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["local_constructor_method_exception_propagating_call_ir"][
                "has_local_method_call"
            ]
        )
        self.assertTrue(
            summary["local_constructor_method_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["local_constructor_method_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_method_exception_propagating_call_ir"
            ]["has_invoke_destructor"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_method_exception_propagating_call_ir"
            ]["has_helper_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_method_exception_propagating_call_ir"
            ]["has_local_method_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_method_exception_propagating_call_ir"
            ]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_method_exception_propagating_call_ir"
            ]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
            ]["has_invoke_destructor"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
            ]["has_helper_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
            ]["has_local_field_method_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
            ]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
            ]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
            ]["has_invoke_destructor"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
            ]["has_helper_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
            ]["has_local_field_alias_method_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
            ]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
            ]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary["local_constructor_field_method_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["local_constructor_field_method_exception_propagating_call_ir"][
                "has_local_field_method_call"
            ]
        )
        self.assertTrue(
            summary["local_constructor_field_method_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["local_constructor_field_method_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["local_constructor_field_alias_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["local_constructor_field_alias_exception_propagating_call_ir"][
                "has_local_field_alias_method_call"
            ]
        )
        self.assertTrue(
            summary["local_constructor_field_alias_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["local_constructor_field_alias_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary["local_constructor_alias_exception_propagating_call_ir"][
                "has_invoke_destructor"
            ]
        )
        self.assertTrue(
            summary["local_constructor_alias_exception_propagating_call_ir"][
                "has_local_alias_method_call"
            ]
        )
        self.assertTrue(
            summary["local_constructor_alias_exception_propagating_call_ir"][
                "has_no_legacy_state"
            ]
        )
        self.assertTrue(
            summary["local_constructor_alias_exception_propagating_call_ir"][
                "has_no_call_exc_flag"
            ]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_alias_exception_propagating_call_ir"
            ]["has_invoke_destructor"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_alias_exception_propagating_call_ir"
            ]["has_helper_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_alias_exception_propagating_call_ir"
            ]["has_local_alias_method_call"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_alias_exception_propagating_call_ir"
            ]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary[
                "nested_helper_local_constructor_alias_exception_propagating_call_ir"
            ]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary["static_no_unwind_constructor_ir"]["has_constructor_call"]
        )
        self.assertTrue(
            summary["static_no_unwind_constructor_ir"]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary["static_no_unwind_constructor_ir"]["has_no_call_exc_flag"]
        )
        self.assertTrue(
            summary["active_unwind_double_exception_ir"]["has_cleanup_landing"]
        )
        self.assertTrue(
            summary["active_unwind_double_exception_ir"][
                "calls_destructor_without_invoke"
            ]
        )
        self.assertTrue(
            summary["active_unwind_double_exception_ir"][
                "does_not_invoke_destructor_to_local_handler"
            ]
        )
        self.assertTrue(
            summary["active_unwind_double_exception_ir"]["has_no_legacy_state"]
        )
        self.assertTrue(
            summary["active_unwind_double_exception_ir"]["has_no_call_exc_flag"]
        )
        self.assertTrue(summary["clean_no_unwind_helper_ir"]["has_helper_call"])
        self.assertTrue(summary["clean_no_unwind_helper_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["clean_no_unwind_helper_ir"]["has_no_call_exc_flag"])

    def test_combine_gate_summary_rejects_destructor_policy_failures(self):
        for mutate, expected in (
            (
                lambda destructor_summary: destructor_summary["checks"].update(
                    {"allows_direct_raise": False}
                ),
                "allows_direct_raise",
            ),
            (
                lambda destructor_summary: destructor_summary["checks"].update(
                    {"future_destructor_policy_check": False}
                ),
                "future_destructor_policy_check",
            ),
            (
                lambda destructor_summary: destructor_summary[
                    "clean_no_unwind_helper_ir"
                ].update({"future_destructor_ir_check": False}),
                "future_destructor_ir_check",
            ),
        ):
            with self.subTest(expected=expected):
                destructor_summary = clean_destructor_policy_summary()
                mutate(destructor_summary)
                destructor_summary["passed"] = True

                summary = combine_gate_summary(
                    [
                        GateCommandResult(
                            name="exception_abi",
                            command=["audit"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_exception_summary(),
                        ),
                        GateCommandResult(
                            name="fibonacci",
                            command=["perf"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_fibonacci_summary(),
                        ),
                        GateCommandResult(
                            name="primitive_support",
                            command=["primitive-support"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_primitive_support_summary(),
                        ),
                        GateCommandResult(
                            name="callable_storage_abi",
                            command=["callable-storage-abi"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_callable_storage_abi_summary(),
                        ),
                        GateCommandResult(
                            name="destructor_policy",
                            command=["destructor-policy"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=destructor_summary,
                        ),
                    ]
                )

                self.assertFalse(summary["passed"])
                self.assertFalse(summary["commands"]["destructor_policy"]["passed"])
                self.assertIn(
                    expected, summary["commands"]["destructor_policy"]["error"]
                )

    def test_combine_gate_summary_rejects_destructor_throwing_helper_call_failures(
        self,
    ):
        destructor_summary = clean_destructor_policy_summary()
        destructor_summary["checks"]["allows_direct_exception_propagating_call"] = False
        destructor_summary["passed"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=destructor_summary,
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["destructor_policy"]["passed"])
        self.assertIn(
            "allows_direct_exception_propagating_call",
            summary["commands"]["destructor_policy"]["error"],
        )

    def test_combine_gate_summary_rejects_external_lifecycle_failures(self):
        cases = []
        external_summary = clean_external_lifecycle_summary()
        external_summary["checks"]["unwind_scope_exit_runs_external_nested_cleanup"] = (
            False
        )
        external_summary["passed"] = True
        cases.append(
            (external_summary, "unwind_scope_exit_runs_external_nested_cleanup")
        )

        external_summary = clean_external_lifecycle_summary()
        external_summary["normal_array_scope_exit_ir"]["scope_frees_inner_list"] = False
        external_summary["passed"] = True
        cases.append((external_summary, "scope_frees_inner_list"))

        for external_summary, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                summary = self._combine_with_external_lifecycle_summary(
                    external_summary
                )

                self.assertFalse(summary["passed"])
                self.assertFalse(summary["commands"]["external_lifecycle"]["passed"])
                self.assertIn(
                    expected_error, summary["commands"]["external_lifecycle"]["error"]
                )
                self.assertFalse(
                    summary["completion_assessment"]["mainline_evidence"][
                        "external_lifecycle_passed"
                    ]
                )

    def test_external_lifecycle_schema_requires_every_fixture_check(self):
        baseline = clean_external_lifecycle_summary()

        for field in baseline["checks"]:
            external_summary = json.loads(json.dumps(baseline))
            external_summary["checks"][field] = False
            external_summary["passed"] = True

            with self.subTest(check=field):
                summary = self._combine_with_external_lifecycle_summary(
                    external_summary
                )

                self.assertFalse(summary["passed"])
                self.assertFalse(summary["commands"]["external_lifecycle"]["passed"])
                self.assertIn(field, summary["commands"]["external_lifecycle"]["error"])

        for summary_field, object_value in baseline.items():
            if summary_field in {"checks", "errors"} or not isinstance(
                object_value, dict
            ):
                continue
            for field, value in object_value.items():
                if value is not True:
                    continue
                external_summary = json.loads(json.dumps(baseline))
                external_summary[summary_field][field] = False
                external_summary["passed"] = True

                with self.subTest(summary_field=summary_field, field=field):
                    summary = self._combine_with_external_lifecycle_summary(
                        external_summary
                    )

                    self.assertFalse(summary["passed"])
                    self.assertFalse(
                        summary["commands"]["external_lifecycle"]["passed"]
                    )
                    self.assertIn(
                        field, summary["commands"]["external_lifecycle"]["error"]
                    )

    def test_external_lifecycle_schema_rejects_future_unlisted_false_fields(self):
        external_summary = clean_external_lifecycle_summary()
        external_summary["checks"]["future_external_lifecycle_check"] = False
        external_summary["normal_array_scope_exit_ir"]["future_array_ir_check"] = False
        external_summary["passed"] = True

        summary = self._combine_with_external_lifecycle_summary(external_summary)

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["external_lifecycle"]["passed"])
        self.assertIn(
            "future_external_lifecycle_check",
            summary["commands"]["external_lifecycle"]["error"],
        )

        external_summary = clean_external_lifecycle_summary()
        external_summary["normal_array_scope_exit_ir"]["future_array_ir_check"] = False
        external_summary["passed"] = True

        summary = self._combine_with_external_lifecycle_summary(external_summary)

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["external_lifecycle"]["passed"])
        self.assertIn(
            "future_array_ir_check", summary["commands"]["external_lifecycle"]["error"]
        )

    def test_run_gate_combines_child_json_outputs(self):
        calls: list[list[str]] = []

        def fake_run(command, *, cwd, text, capture_output, check):
            calls.append(command)
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()),
                    encoding="utf-8",
                )
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertTrue(summary["passed"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(summary["exception_abi"]["cy_sources"]["totals"]["files"], 1)
        self.assertEqual(summary["fibonacci"]["ratio"]["cy_best_over_cpp_best"], 0.97)
        self.assertTrue(summary["callable_storage_abi"]["passed"])
        self.assertTrue(summary["destructor_policy"]["passed"])

    def test_run_gate_includes_external_lifecycle_guard_when_driver_exists(self):
        calls: list[list[str]] = []

        def fake_run(command, *, cwd, text, capture_output, check):
            calls.append(command)
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "cy").write_text("# fake driver\n", encoding="utf-8")
            (root / "tools").mkdir()
            with (
                mock.patch(
                    "tools.compiler_runtime_optimization_gate.subprocess.run",
                    side_effect=fake_run,
                ),
                mock.patch(
                    "tools.compiler_runtime_optimization_gate.external_lifecycle_guard_summary",
                    return_value=clean_external_lifecycle_summary(),
                ) as external_guard,
            ):
                summary = run_gate(
                    root=root,
                    runs=3,
                    cy_opt="-O3",
                    ir_guard_opt="-O3",
                    extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                    max_ratio=1.25,
                    cy_globs=["*.cy"],
                )

        self.assertTrue(summary["passed"])
        self.assertEqual(len(calls), 2)
        external_guard.assert_called_once_with(root=root)
        self.assertTrue(summary["external_lifecycle"]["passed"])
        self.assertTrue(summary["commands"]["external_lifecycle"]["passed"])
        self.assertTrue(
            summary["completion_assessment"]["mainline_evidence"][
                "external_lifecycle_passed"
            ]
        )
        evidence_by_track = {
            item["track"]: item
            for item in summary["completion_assessment"]["remaining_track_evidence"]
        }
        self.assertEqual(
            evidence_by_track["external_lifecycle_cleanup"]["stage_status"],
            "mainline_sample_guarded",
        )
        self.assertTrue(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"][
                "external_lifecycle_gate_present"
            ]
        )
        self.assertTrue(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"][
                "external_lifecycle_gate_passed"
            ]
        )
        self.assertGreater(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"]["check_count"],
            0,
        )
        self.assertEqual(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"][
                "failing_checks"
            ],
            [],
        )
        external_matrix = evidence_by_track["external_lifecycle_cleanup"]["evidence"][
            "completion_matrix"
        ]
        self.assertEqual(
            sorted(external_matrix),
            [
                "module_global_lifecycle",
                "module_global_rollback",
                "normal_by_value_parameter",
                "normal_scope_exit",
                "unwind_by_value_parameter",
                "unwind_scope_exit",
            ],
        )
        self.assertTrue(
            all(category["passed"] for category in external_matrix.values())
        )
        self.assertEqual(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"][
                "matrix_uncategorized_fields"
            ],
            [],
        )
        self.assertTrue(
            evidence_by_track["external_lifecycle_cleanup"]["evidence"][
                "matrix_complete"
            ]
        )
        self.assertGreater(
            evidence_by_track["external_lifecycle_cleanup"]["completion_blocker_count"],
            0,
        )
        self.assertIn(
            "lifecycle ownership matrix",
            evidence_by_track["external_lifecycle_cleanup"]["completion_blockers"][0],
        )
        self.assertTrue(
            evidence_by_track["external_lifecycle_cleanup"][
                "completion_blocker_details"
            ][0]["evidence"]["matrix_complete"]
        )
        self.assertTrue(
            evidence_by_track["external_lifecycle_cleanup"][
                "completion_blocker_details"
            ][1]["evidence"]["checks_all_true"]
        )
        self.assertTrue(
            evidence_by_track["external_lifecycle_cleanup"]["full_track_complete"]
        )
        self.assertTrue(summary["completion_assessment"]["full_goal_complete"])
        self.assertEqual(
            summary["completion_assessment"]["unproven_full_goal_requirements"], []
        )
        self.assertTrue(
            all(
                item["full_track_complete"]
                for item in summary["completion_assessment"]["remaining_track_evidence"]
            )
        )

    def test_external_lifecycle_completion_matrix_reports_uncategorized_true_ir_fields(
        self,
    ):
        external_summary = clean_external_lifecycle_summary()
        external_summary["future_external_lifecycle_ir"] = {"future_check": True}

        summary = self._combine_with_external_lifecycle_summary(external_summary)

        self.assertTrue(summary["passed"])
        evidence_by_track = {
            item["track"]: item
            for item in summary["completion_assessment"]["remaining_track_evidence"]
        }
        external_evidence = evidence_by_track["external_lifecycle_cleanup"]
        self.assertEqual(
            external_evidence["stage_status"], "missing_or_failing_stage_evidence"
        )
        self.assertEqual(
            external_evidence["evidence"]["matrix_uncategorized_fields"],
            ["future_external_lifecycle_ir"],
        )
        self.assertFalse(external_evidence["evidence"]["matrix_complete"])
        self.assertFalse(external_evidence["full_track_complete"])

    def test_run_gate_fails_when_child_summary_is_missing(self):
        def fake_run(command, *, cwd, text, capture_output, check):
            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "summary JSON was not written",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_exception_summary_lacks_passed_field(self):
        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps({"cy_sources": {"totals": {}}}), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "missing boolean field: passed",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_exception_summary_reports_compiler_source_residuals(
        self,
    ):
        exception_summary = clean_exception_summary()
        exception_summary["compiler_source"]["total"] = 1
        exception_summary["compiler_source"]["by_category"] = {
            "central_abi_definition": 1
        }

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "compiler source residuals", summary["commands"]["exception_abi"]["error"]
        )
        evidence = summary["completion_assessment"]["mainline_evidence"]
        self.assertFalse(evidence["exception_audit_clean"])
        self.assertFalse(evidence["exception_compiler_source_clean"])

    def test_run_gate_fails_when_exception_summary_reports_legacy_api_usage(self):
        exception_summary = clean_exception_summary()
        exception_summary["legacy_exception_abi_api_usage"] = {
            "total": 1,
            "by_api": {"hidden_exception_param_vars": 1},
            "removed_imports": list(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS),
            "removed_function_defs": list(
                REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS
            ),
            "removed_internal_symbols": list(
                REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ),
            "centralized_eligibility_apis": list(
                REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
            ),
            "violations": [
                {
                    "path": "cyc/mir/expression_calls.py",
                    "line": 1,
                    "column": 1,
                    "api": "hidden_exception_param_vars",
                    "usage": "call",
                    "allowed_paths": ["cyc/mir/functions.py"],
                }
            ],
        }

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "legacy API usage violations", summary["commands"]["exception_abi"]["error"]
        )

    def test_run_gate_fails_when_exception_summary_omits_removed_legacy_api_inventory(
        self,
    ):
        for field, value, expected in (
            ("removed_imports", [], "removed legacy imports"),
            ("removed_function_defs", [], "removed legacy function defs"),
            ("removed_internal_symbols", [], "removed legacy internal symbols"),
            ("centralized_eligibility_apis", [], "centralized legacy eligibility APIs"),
        ):
            with self.subTest(field=field):
                exception_summary = clean_exception_summary()
                exception_summary["legacy_exception_abi_api_usage"][field] = value

                def fake_run(command, *, cwd, text, capture_output, check):
                    summary_path = Path(command[command.index("--summary-json") + 1])
                    if "audit_exception_abi_residuals.py" in command[1]:
                        summary_path.write_text(
                            json.dumps(exception_summary), encoding="utf-8"
                        )
                    else:
                        summary_path.write_text(
                            json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                        )

                    class Result:
                        returncode = 0
                        stdout = ""
                        stderr = ""

                    return Result()

                with mock.patch(
                    "tools.compiler_runtime_optimization_gate.subprocess.run",
                    side_effect=fake_run,
                ):
                    summary = run_gate(
                        root=Path("/repo"),
                        runs=3,
                        cy_opt="-O3",
                        ir_guard_opt="-O3",
                        extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                        max_ratio=1.25,
                        cy_globs=["*.cy"],
                    )

                self.assertFalse(summary["passed"])
                self.assertIn(expected, summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_exception_summary_omits_legacy_callable_adapter_inventory(
        self,
    ):
        exception_summary = clean_exception_summary()
        exception_summary.pop("legacy_callable_adapter_inventory")

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "legacy_callable_adapter_inventory",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_legacy_callable_adapter_inventory_reports_retired_hits(
        self,
    ):
        exception_summary = clean_exception_summary()
        exception_summary["legacy_callable_adapter_inventory"]["total"] = 1
        exception_summary["legacy_callable_adapter_inventory"]["by_symbol"] = {
            "_emit_legacy_callable_to_clean_callable_value": 1,
        }

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "active retired legacy callable adapter inventory",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_legacy_boundary_policy_is_widened(self):
        exception_summary = clean_exception_summary()
        exception_summary["legacy_exception_abi_boundary_policy"]["allowed_reasons"] = [
            "legacy_callable_storage_target",
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "unexpected allowed legacy boundary reasons",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_user_exception_payload_escape_guard_is_missing_or_failing(
        self,
    ):
        for mutate, expected in (
            (
                lambda exception_summary: exception_summary.pop(
                    "user_exception_payload_escape_guard"
                ),
                "user_exception_payload_escape_guard",
            ),
            (
                lambda exception_summary: (
                    exception_summary["user_exception_payload_escape_guard"][
                        "checks"
                    ].update({"helper_call_arguments": False}),
                    exception_summary["user_exception_payload_escape_guard"].update(
                        {
                            "passed": False,
                            "missing_patterns": {
                                "helper_call_arguments": ["node.kwargs"]
                            },
                        }
                    ),
                ),
                "incomplete user exception payload escape guard",
            ),
            (
                lambda exception_summary: exception_summary[
                    "user_exception_payload_escape_guard"
                ]["checks"].update({"future_payload_escape_check": False}),
                "future_payload_escape_check",
            ),
        ):
            with self.subTest(expected=expected):
                exception_summary = clean_exception_summary()
                mutate(exception_summary)

                def fake_run(command, *, cwd, text, capture_output, check):
                    summary_path = Path(command[command.index("--summary-json") + 1])
                    if "audit_exception_abi_residuals.py" in command[1]:
                        summary_path.write_text(
                            json.dumps(exception_summary), encoding="utf-8"
                        )
                    else:
                        summary_path.write_text(
                            json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                        )

                    class Result:
                        returncode = 0
                        stdout = ""
                        stderr = ""

                    return Result()

                with mock.patch(
                    "tools.compiler_runtime_optimization_gate.subprocess.run",
                    side_effect=fake_run,
                ):
                    summary = run_gate(
                        root=Path("/repo"),
                        runs=3,
                        cy_opt="-O3",
                        ir_guard_opt="-O3",
                        extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                        max_ratio=1.25,
                        cy_globs=["*.cy"],
                    )

                self.assertFalse(summary["passed"])
                self.assertIn(expected, summary["commands"]["exception_abi"]["error"])

    def test_payload_completion_matrix_reports_uncategorized_true_checks(self):
        exception_summary = clean_exception_summary()
        exception_summary["user_exception_payload_escape_guard"]["checks"][
            "future_payload_escape_check"
        ] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=exception_summary,
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertTrue(summary["passed"])
        evidence_by_track = {
            item["track"]: item
            for item in summary["completion_assessment"]["remaining_track_evidence"]
        }
        payload_evidence = evidence_by_track["exception_payload_ownership"]
        self.assertEqual(
            payload_evidence["stage_status"], "missing_or_failing_stage_evidence"
        )
        self.assertEqual(
            payload_evidence["evidence"]["matrix_uncategorized_checks"],
            ["future_payload_escape_check"],
        )
        self.assertFalse(payload_evidence["evidence"]["matrix_complete"])
        self.assertFalse(payload_evidence["full_track_complete"])

    def test_destructor_completion_matrix_reports_uncategorized_true_checks(self):
        destructor_summary = clean_destructor_policy_summary()
        destructor_summary["checks"]["future_destructor_policy_check"] = True

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_fibonacci_summary(),
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage-abi"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=destructor_summary,
                ),
            ]
        )

        self.assertTrue(summary["passed"])
        evidence_by_track = {
            item["track"]: item
            for item in summary["completion_assessment"]["remaining_track_evidence"]
        }
        destructor_evidence = evidence_by_track["destructor_unwind_policy"]
        self.assertEqual(
            destructor_evidence["stage_status"], "missing_or_failing_stage_evidence"
        )
        self.assertEqual(
            destructor_evidence["evidence"]["matrix_uncategorized_checks"],
            ["future_destructor_policy_check"],
        )
        self.assertFalse(destructor_evidence["evidence"]["matrix_complete"])
        self.assertFalse(destructor_evidence["full_track_complete"])

    def test_run_gate_fails_when_exception_summary_reports_source_budget_violations(
        self,
    ):
        exception_summary = clean_exception_summary()
        exception_summary["source_residual_budget_violations"] = [
            {"category": "central_abi_definition", "count": 1, "budget": 0}
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "source residual budget violations",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_clean_exception_totals_have_fallback_reasons_or_markers(
        self,
    ):
        for field, value, expected in (
            (
                "explicit_fallback_reasons",
                {"unsupported_body_or_dynamic_abi_boundary": 1},
                "explicit fallback reasons",
            ),
            ("legacy_marker_counts", {"call_exc_flag": 1}, "legacy marker counts"),
            (
                "legacy_callable_storage_target_counts",
                {"legacy_target": 1},
                "legacy callable storage target counts",
            ),
        ):
            with self.subTest(field=field):
                exception_summary = clean_exception_summary()
                exception_summary["cy_sources"][field] = value

                def fake_run(command, *, cwd, text, capture_output, check):
                    summary_path = Path(command[command.index("--summary-json") + 1])
                    if "audit_exception_abi_residuals.py" in command[1]:
                        summary_path.write_text(
                            json.dumps(exception_summary), encoding="utf-8"
                        )
                    else:
                        summary_path.write_text(
                            json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                        )

                    class Result:
                        returncode = 0
                        stdout = ""
                        stderr = ""

                    return Result()

                with mock.patch(
                    "tools.compiler_runtime_optimization_gate.subprocess.run",
                    side_effect=fake_run,
                ):
                    summary = run_gate(
                        root=Path("/repo"),
                        runs=3,
                        cy_opt="-O3",
                        ir_guard_opt="-O3",
                        extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                        max_ratio=1.25,
                        cy_globs=["*.cy"],
                    )

                self.assertFalse(summary["passed"])
                self.assertIn(expected, summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_clean_exception_totals_have_legacy_callable_targets(
        self,
    ):
        exception_summary = clean_exception_summary()
        exception_summary["cy_sources"]["totals"]["legacy_callable_storage_targets"] = 1

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "legacy_callable_storage_targets=1",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_exception_totals_have_disabled_legacy_shims(self):
        exception_summary = clean_exception_summary()
        exception_summary["cy_sources"]["totals"]["legacy_shim_disabled_functions"] = 1

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "legacy_shim_disabled_functions=1",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_run_gate_fails_when_fibonacci_summary_lacks_ratio_passed_field(self):
        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(
                        {
                            **clean_fibonacci_summary(),
                            "ratio": {"cy_best_over_cpp_best": 0.97},
                        }
                    ),
                    encoding="utf-8",
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "missing boolean field: ratio.passed",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_combine_gate_summary_rejects_invalid_fibonacci_timing_evidence(self):
        cases = [
            (
                "empty_cpp_samples",
                lambda summary: summary["cpp"].update({"samples": []}),
                "non-empty timing samples",
            ),
            (
                "wrong_cy_best",
                lambda summary: summary["cy"].update({"best_seconds": 0.5}),
                "best_seconds does not match",
            ),
            (
                "wrong_cpp_median",
                lambda summary: summary["cpp"].update({"median_seconds": 1.0}),
                "median_seconds does not match",
            ),
            (
                "mismatched_sample_counts",
                lambda summary: summary["cy"].update(
                    {"samples": [0.97, 1.03], "median_seconds": 1.0}
                ),
                "sample counts must match",
            ),
            (
                "wrong_ratio",
                lambda summary: summary["ratio"].update({"cy_best_over_cpp_best": 0.5}),
                "ratio does not match",
            ),
            (
                "passed_with_violation",
                lambda summary: summary["ratio"].update({"violation": "too slow"}),
                "passed ratio with a violation",
            ),
            (
                "failed_without_violation",
                lambda summary: summary["ratio"].update(
                    {"passed": False, "violation": None}
                ),
                "failed ratio without a violation",
            ),
        ]

        for name, mutate, expected_error in cases:
            with self.subTest(name=name):
                fibonacci_summary = clean_fibonacci_summary()
                mutate(fibonacci_summary)
                summary = combine_gate_summary(
                    [
                        GateCommandResult(
                            name="exception_abi",
                            command=["audit"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_exception_summary(),
                        ),
                        GateCommandResult(
                            name="fibonacci",
                            command=["perf"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=fibonacci_summary,
                        ),
                        GateCommandResult(
                            name="primitive_support",
                            command=["primitive-support"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_primitive_support_summary(),
                        ),
                    ]
                )

                self.assertFalse(summary["passed"])
                self.assertIn(expected_error, summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_fibonacci_ir_guard_is_missing(self):
        missing_ir_summary = clean_fibonacci_summary()
        del missing_ir_summary["guards"]["ir"]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(missing_ir_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "missing object field: guards.ir", summary["commands"]["fibonacci"]["error"]
        )

    def test_run_gate_fails_when_fibonacci_ir_guard_is_skipped(self):
        skipped_summary = clean_fibonacci_summary()
        skipped_summary["guards"]["ir"] = {
            "opt": "-O3",
            "skipped": True,
            "skip_reason": "disabled",
            "passed": False,
        }

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(json.dumps(skipped_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn("IR guard must run", summary["commands"]["fibonacci"]["error"])

    def test_combine_gate_summary_rejects_fibonacci_hot_path_detail_failures(self):
        fibonacci_summary = clean_fibonacci_summary()
        fibonacci_summary["guards"]["ir"]["checks"]["hot_path_checks"][
            "has_no_invoke"
        ] = False
        fibonacci_summary["guards"]["ir"]["checks"]["hot_path_checks"]["violations"] = [
            "fibonacci hot path still contains invoke"
        ]

        summary = combine_gate_summary(
            [
                GateCommandResult(
                    name="exception_abi",
                    command=["audit"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_exception_summary(),
                ),
                GateCommandResult(
                    name="fibonacci",
                    command=["perf"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=fibonacci_summary,
                ),
                GateCommandResult(
                    name="primitive_support",
                    command=["primitive-support"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_primitive_support_summary(),
                ),
                GateCommandResult(
                    name="callable_storage_abi",
                    command=["callable-storage"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_callable_storage_abi_summary(),
                ),
                GateCommandResult(
                    name="destructor_policy",
                    command=["destructor-policy"],
                    returncode=0,
                    stdout="",
                    stderr="",
                    summary=clean_destructor_policy_summary(),
                ),
            ]
        )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["commands"]["fibonacci"]["passed"])
        evidence = summary["completion_assessment"]["mainline_evidence"]
        self.assertFalse(evidence["fibonacci_ir_guards_passed"])
        self.assertFalse(evidence["fibonacci_optimized_ir_guard_passed"])
        self.assertTrue(evidence["fibonacci_o0_inline_body_guard_passed"])
        self.assertFalse(evidence["fibonacci_extra_ir_guards_passed"])
        self.assertIn(
            "hot-path IR detailed check did not pass",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_combine_gate_summary_rejects_future_fibonacci_ir_bool_check_failures(self):
        cases = (
            (
                ("guards", "ir", "checks", "future_ir_check"),
                "future_ir_check",
            ),
            (
                ("guards", "ir", "checks", "hot_path_checks", "future_hot_path_check"),
                "future_hot_path_check",
            ),
            (
                ("guards", "ir_extra", 0, "checks", "future_extra_ir_check"),
                "future_extra_ir_check",
            ),
            (
                ("guards", "ir_o0", "checks", "future_o0_inline_body_check"),
                "future_o0_inline_body_check",
            ),
        )

        for path, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                fibonacci_summary = clean_fibonacci_summary()
                target = fibonacci_summary
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = False

                summary = combine_gate_summary(
                    [
                        GateCommandResult(
                            name="exception_abi",
                            command=["audit"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_exception_summary(),
                        ),
                        GateCommandResult(
                            name="fibonacci",
                            command=["perf"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=fibonacci_summary,
                        ),
                        GateCommandResult(
                            name="primitive_support",
                            command=["primitive-support"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_primitive_support_summary(),
                        ),
                        GateCommandResult(
                            name="callable_storage_abi",
                            command=["callable-storage"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_callable_storage_abi_summary(),
                        ),
                        GateCommandResult(
                            name="destructor_policy",
                            command=["destructor-policy"],
                            returncode=0,
                            stdout="",
                            stderr="",
                            summary=clean_destructor_policy_summary(),
                        ),
                    ]
                )

                self.assertFalse(summary["passed"])
                self.assertFalse(summary["commands"]["fibonacci"]["passed"])
                self.assertIn(expected_error, summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_guard_is_missing(self):
        missing_o0_summary = clean_fibonacci_summary()
        del missing_o0_summary["guards"]["ir_o0"]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(missing_o0_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "missing object field: guards.ir_o0",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_o0_inline_body_symbol_count_is_empty(self):
        empty_o0_summary = clean_fibonacci_summary()
        empty_o0_summary["guards"]["ir_o0"]["checks"][
            "used_inline_primitive_symbol_count"
        ] = 0

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(json.dumps(empty_o0_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "positive used symbol count", summary["commands"]["fibonacci"]["error"]
        )

    def test_run_gate_fails_when_o0_inline_body_required_attrs_missing(self):
        missing_attrs_summary = clean_fibonacci_summary()
        missing_attrs_summary["guards"]["ir_o0"]["checks"][
            "used_inline_primitive_required_attrs"
        ] = False

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(missing_attrs_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn("required attrs", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_uses_invoke(self):
        invoke_summary = clean_fibonacci_summary()
        invoke_summary["guards"]["ir_o0"]["checks"][
            "used_inline_primitive_no_invoke"
        ] = False

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(json.dumps(invoke_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn("no invoke edges", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_registry_symbol_count_is_empty(self):
        empty_registry_summary = clean_fibonacci_summary()
        empty_registry_summary["guards"]["ir_o0"]["checks"][
            "inline_primitive_symbol_count"
        ] = 0

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(empty_registry_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "positive registry symbol count", summary["commands"]["fibonacci"]["error"]
        )

    def test_run_gate_fails_when_o0_inline_body_symbol_count_mismatches_names(self):
        mismatched_o0_summary = clean_fibonacci_summary()
        mismatched_o0_summary["guards"]["ir_o0"]["checks"][
            "used_inline_primitive_symbol_count"
        ] = 5

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(mismatched_o0_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "count does not match names", summary["commands"]["fibonacci"]["error"]
        )

    def test_run_gate_fails_when_o0_inline_body_used_count_exceeds_registry_count(self):
        impossible_o0_summary = clean_fibonacci_summary()
        impossible_o0_summary["guards"]["ir_o0"]["checks"][
            "inline_primitive_symbol_count"
        ] = 3

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(impossible_o0_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "used symbol count exceeds registry symbol count",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_o0_inline_body_symbol_names_are_not_sorted_unique(
        self,
    ):
        unordered_o0_summary = clean_fibonacci_summary()
        unordered_o0_summary["guards"]["ir_o0"]["checks"][
            "used_inline_primitive_symbols"
        ] = [
            "_sub_int64_int64",
            "_sub_int64_int64",
            "_add_int64_int64",
            "_lt_int64_int64",
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(unordered_o0_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn("sorted and unique", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_required_extra_ir_guard_is_missing(self):
        missing_extra_summary = clean_fibonacci_summary()
        missing_extra_summary["guards"]["ir_extra"] = [
            guard
            for guard in missing_extra_summary["guards"]["ir_extra"]
            if guard["opt"] != "-O2"
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(missing_extra_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "missing required extra optimization levels: -O2",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_extra_ir_guard_opt_is_duplicated(self):
        duplicated_extra_summary = clean_fibonacci_summary()
        duplicated_extra_summary["guards"]["ir_extra"].append(
            {
                **duplicated_extra_summary["guards"]["ir_extra"][0],
                "checks": dict(
                    duplicated_extra_summary["guards"]["ir_extra"][0]["checks"]
                ),
            }
        )

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(duplicated_extra_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "extra guard optimization levels must be unique",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_extra_ir_guard_reports_unexpected_opt(self):
        unexpected_extra_summary = clean_fibonacci_summary()
        unexpected_extra_summary["guards"]["ir_extra"].append(
            {
                **unexpected_extra_summary["guards"]["ir_extra"][0],
                "opt": "-Oz",
                "checks": dict(
                    unexpected_extra_summary["guards"]["ir_extra"][0]["checks"]
                ),
            }
        )

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(unexpected_extra_summary), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "unexpected extra optimization levels: -Oz",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_inline_primitive_module_check_is_missing(self):
        summary_without_module_check = clean_fibonacci_summary()
        del summary_without_module_check["guards"]["ir"]["checks"][
            "inline_primitive_module"
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(summary_without_module_check), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "inline primitive module residual check",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_inline_primitive_symbol_count_is_empty(self):
        summary_without_symbols = clean_fibonacci_summary()
        summary_without_symbols["guards"]["ir"]["checks"][
            "inline_primitive_symbol_count"
        ] = 0

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(
                    json.dumps(summary_without_symbols), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "positive symbol count", summary["commands"]["fibonacci"]["error"]
        )

    def test_run_gate_fails_when_native_guard_is_manually_skipped(self):
        skipped_summary = clean_fibonacci_summary()
        skipped_summary["guards"]["native"] = {
            "opt": "-O3",
            "platform": "Darwin",
            "skipped": True,
            "skip_reason": "disabled",
            "passed": False,
        }

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(
                    json.dumps(clean_exception_summary()), encoding="utf-8"
                )
            else:
                summary_path.write_text(json.dumps(skipped_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "native guard may only be skipped",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_exception_summary_lacks_clean_totals(self):
        exception_summary = clean_exception_summary()
        exception_summary["cy_sources"]["totals"]["explicit_files"] = 1
        exception_summary["cy_sources"]["totals"]["explicit_functions"] = 1

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(
                    json.dumps(clean_fibonacci_summary()), encoding="utf-8"
                )

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch(
            "tools.compiler_runtime_optimization_gate.subprocess.run",
            side_effect=fake_run,
        ):
            summary = run_gate(
                root=Path("/repo"),
                runs=3,
                cy_opt="-O3",
                ir_guard_opt="-O3",
                extra_ir_guard_opts=list(DEFAULT_EXTRA_IR_GUARD_OPTS),
                max_ratio=1.25,
                cy_globs=["*.cy"],
            )

        self.assertFalse(summary["passed"])
        self.assertIn(
            "non-clean Cy source total: explicit_files=1",
            summary["commands"]["exception_abi"]["error"],
        )

    def test_destructor_policy_workspaces_use_explicit_probe_contracts(self) -> None:
        steps_dir = Path(__file__).resolve().parents[2] / "tools/compiler_gate_steps"
        for workspace_path in sorted(
            steps_dir.glob("destructor_policy_workspace_*.py")
        ):
            with self.subTest(workspace=workspace_path.name):
                tree = ast.parse(workspace_path.read_text(encoding="utf-8"))
                contract_imports = {
                    alias.asname or alias.name
                    for node in tree.body
                    if isinstance(node, ast.ImportFrom)
                    and node.module == "tools.compiler_gate_probe_contract"
                    for alias in node.names
                }
                self.assertIn("compile_gate_file", contract_imports)
                self.assertIn("compile_error_type", contract_imports)
                self.assertIn("compiler_gate_probe_errors", contract_imports)
                self.assertFalse(
                    any(
                        isinstance(node, ast.Attribute)
                        and isinstance(node.value, ast.Name)
                        and node.value.id == "state"
                        and node.attr in {"CompileError", "compile_file"}
                        for node in ast.walk(tree)
                    )
                )
                self.assertFalse(
                    any(
                        isinstance(node, ast.ExceptHandler)
                        and isinstance(node.type, ast.Name)
                        and node.type.id == "Exception"
                        for node in ast.walk(tree)
                    )
                )
                self.assertFalse(
                    any(
                        isinstance(node, ast.Name)
                        and isinstance(node.ctx, ast.Load)
                        and node.id == "ROOT"
                        for node in ast.walk(tree)
                    )
                )

    def test_callable_storage_steps_do_not_depend_on_facade_globals(self) -> None:
        steps_dir = Path(__file__).resolve().parents[2] / "tools/compiler_gate_steps"
        for step_path in sorted(steps_dir.glob("callable_storage_*.py")):
            with self.subTest(step=step_path.name):
                tree = ast.parse(step_path.read_text(encoding="utf-8"))
                self.assertFalse(
                    any(
                        isinstance(node, ast.ExceptHandler)
                        and isinstance(node.type, ast.Name)
                        and node.type.id == "Exception"
                        for node in ast.walk(tree)
                    )
                )
                self.assertFalse(
                    any(
                        isinstance(node, ast.Attribute)
                        and isinstance(node.value, ast.Name)
                        and node.value.id == "state"
                        and node.attr == "compile_file"
                        for node in ast.walk(tree)
                    )
                )
                self.assertFalse(
                    any(
                        isinstance(node, ast.Name)
                        and isinstance(node.ctx, ast.Load)
                        and node.id in {"ROOT", "_read_gate_source"}
                        for node in ast.walk(tree)
                    )
                )
                self.assertFalse(
                    any(
                        isinstance(node, (ast.For, ast.comprehension))
                        and isinstance(node.target, ast.Attribute)
                        and isinstance(node.target.value, ast.Name)
                        and node.target.value.id == "state"
                        for node in ast.walk(tree)
                    )
                )

    def testcompiler_gate_steps_use_explicit_module_dependencies(self) -> None:
        root = Path(__file__).resolve().parents[2]
        facade_tree = ast.parse(
            (root / "tools/compiler_runtime_optimization_gate.py").read_text(
                encoding="utf-8"
            )
        )
        self.assertFalse(
            any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "setattr"
                and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "module"
                for node in ast.walk(facade_tree)
            )
        )
        steps_dir = root / "tools/compiler_gate_steps"
        for step_path in sorted(steps_dir.glob("external_lifecycle_*.py")):
            with self.subTest(step=step_path.name):
                tree = ast.parse(step_path.read_text(encoding="utf-8"))
                self.assertFalse(
                    any(
                        isinstance(node, ast.Name)
                        and isinstance(node.ctx, ast.Load)
                        and node.id in {"ROOT", "_read_gate_source"}
                        for node in ast.walk(tree)
                    )
                )

    def test_primitive_gate_probes_only_catch_expected_failures(self) -> None:
        root = Path(__file__).resolve().parents[2]
        for relative_path in (
            "tools/compiler_gate_primitive_support.py",
            "tools/compiler_gate_primitives.py",
        ):
            with self.subTest(module=relative_path):
                tree = ast.parse((root / relative_path).read_text(encoding="utf-8"))
                self.assertFalse(
                    any(
                        isinstance(handler, ast.ExceptHandler)
                        and isinstance(handler.type, ast.Name)
                        and handler.type.id == "Exception"
                        for handler in (
                            node
                            for node in ast.walk(tree)
                            if isinstance(node, ast.ExceptHandler)
                        )
                    )
                )

    def testcompiler_gate_schema_modules_use_explicit_dependencies(self) -> None:
        root = Path(__file__).resolve().parents[2]
        runtime_tree = ast.parse(
            (root / "tools/compiler_gate_schema_runtime.py").read_text(
                encoding="utf-8"
            )
        )
        self.assertFalse(
            any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "setattr"
                for node in ast.walk(runtime_tree)
            )
        )
        for schema_path in sorted((root / "tools/compiler_gate_schema").glob("*.py")):
            with self.subTest(schema=schema_path.name):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "ruff",
                        "check",
                        str(schema_path),
                        "--select",
                        "F821",
                    ],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
