import json
import unittest
from pathlib import Path
from unittest import mock

from tools.compiler_runtime_optimization_gate import (
    ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS,
    DEFAULT_CY_GLOBS,
    DEFAULT_EXTRA_IR_GUARD_OPTS,
    GateCommandResult,
    MAINLINE_COMPLETION_STATEMENT,
    REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS,
    REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS,
    REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS,
    REMAINING_WORK_BANDS,
    build_exception_audit_command,
    build_fibonacci_command,
    callable_storage_abi_guard_summary,
    combine_gate_summary,
    destructor_policy_guard_summary,
    generated_primitive_registry_summary,
    inline_primitive_support_ir_references,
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
            "removed_function_defs": list(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS),
            "removed_internal_symbols": list(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS),
            "centralized_eligibility_apis": list(REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS),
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
    operator_symbols = sorted({symbol for targets in operator_targets.values() for symbol in targets})
    return {
        "passed": True,
        "inline_primitive_symbol_count": 1798,
        "runtime_support_sources": [
            "support/basic_types.cpp",
            "support/basic_types.hpp",
            "support/eh.cpp",
        ],
        "inline_primitive_support_source_leaks": [],
        "support_ir_path": "/repo/support/support.ll",
        "support_ir_inline_primitive_references": [],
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
                "numeric_guard_excludes_str": True,
                "numeric_guard_covers_arithmetic_bitwise_shift": True,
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
            "allows_self_method_exception_propagating_call": True,
            "allows_self_field_method_exception_propagating_call": True,
            "allows_local_constructor_method_exception_propagating_call": True,
            "allows_local_constructor_field_method_exception_propagating_call": True,
            "allows_static_no_unwind_constructor": True,
            "rejects_self_alias_exception_propagating_call": True,
            "rejects_local_constructor_alias_exception_propagating_call": True,
            "rejects_hidden_helper_restricted_boundary": True,
            "rejects_hidden_staticmethod_restricted_boundary": True,
            "rejects_hidden_self_field_method_restricted_boundary": True,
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
        "self_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_self_method_call": True,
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
        "local_constructor_method_exception_propagating_call_ir": {
            "has_invoke_destructor": True,
            "has_local_method_call": True,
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


def clean_callable_storage_abi_summary():
    return {
        "passed": True,
        "checks": {
            "recursive_model_present": True,
            "deep_shape_exceeds_fixed_depth_adapter": True,
            "representative_projection_fields": True,
            "tuple_ref_inner_metadata_binding_preserves_recursive_abi": True,
            "variant_model_retains_clean_children": True,
            "array_layout_consumes_recursive_element_abi": True,
            "array_storage_value_binding_preserves_recursive_abi": True,
            "array_lifecycle_lowering_consumes_recursive_abi": True,
            "array_read_lowering_projects_recursive_element_abi": True,
            "array_iterator_storage_layout_consumes_recursive_abi": True,
            "array_constructor_and_assignment_lowering_consumes_recursive_abi": True,
            "function_array_signature_consumes_recursive_abi": True,
            "array_return_value_boundary_consumes_recursive_abi": True,
            "array_cleanup_consumes_recursive_element_abi": True,
            "array_cleanup_wrapper_consumes_recursive_element_abi": True,
            "array_scope_cleanup_lowering_consumes_recursive_abi": True,
            "dynamic_dispatch_array_param_marks_clean_callable_storage_abi": True,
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
            "array_element_metadata_uses_shared_helper": True,
            "mir_list_dict_set_child_metadata_uses_shared_helpers": True,
            "projected_child_ref_inner_metadata_is_applied": True,
            "dict_items_preserves_value_ref_inner_metadata": True,
            "codegen_array_element_metadata_uses_shared_helper": True,
            "codegen_set_element_metadata_uses_shared_helper": True,
            "codegen_list_dict_child_metadata_uses_shared_helpers": True,
            "codegen_tuple_projection_metadata_uses_shared_helper": True,
            "type_object_constructor_result_consumes_recursive_abi": True,
            "type_object_static_return_consumes_recursive_abi": True,
            "variant_ref_member_consumes_recursive_pointee_abi": True,
            "function_variant_signature_consumes_recursive_abi": True,
            "function_union_signature_consumes_recursive_abi": True,
            "union_support_fast_path_matches_variant_family": True,
            "function_ref_variant_signature_consumes_recursive_inner_abi": True,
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
            "call_argument_value_boundary_consumes_recursive_abi": True,
            "invoke_argument_value_boundary_consumes_recursive_abi": True,
            "vref_dynamic_call_argument_consumes_recursive_abi": True,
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
        "representative_shapes": {
            "array_callable": "array(callable(clean))",
            "deep": "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))",
            "ref_variant": "ref(variant(tuple(callable(clean)), list(callable(clean))))",
            "tuple_variant": "tuple(variant(tuple(callable(clean)), list(callable(clean))))",
        },
        "errors": [],
    }


class CompilerRuntimeOptimizationGateTests(unittest.TestCase):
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
        self.assertIn(
            "full zero-cost exception coverage for every currently unsupported language boundary",
            summary["completion_assessment"]["unproven_full_goal_requirements"],
        )
        self.assertEqual(
            summary["completion_assessment"]["mainline_status"],
            MAINLINE_COMPLETION_STATEMENT,
        )

    def test_combine_gate_summary_never_claims_full_goal_completion(self):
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
        self.assertEqual(
            summary["completion_assessment"]["mainline_status"],
            MAINLINE_COMPLETION_STATEMENT,
        )
        self.assertEqual(
            summary["completion_assessment"]["remaining_work_bands"],
            list(REMAINING_WORK_BANDS),
        )
        self.assertIn(
            "full recursive callable/vref/container storage ABI consumption across lvalue, subscript, copy, cleanup, and codegen",
            summary["completion_assessment"]["unproven_full_goal_requirements"],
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

    def test_combine_gate_summary_rejects_inline_primitive_support_ir_references(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["support_ir_inline_primitive_references"] = ["_add_int64_int64"]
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
            "inline primitive references in support IR",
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
        del primitive_summary["primitive_operator_mir_grounding"]["checked_functions"]["neg_int"]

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
        primitive_summary["primitive_operator_mir_grounding"]["checked_functions"]["neg_int"][
            "actual_targets"
        ] = []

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

    def test_combine_gate_summary_rejects_primitive_operator_o0_inline_body_failures(self):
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
            symbol for symbol in o0_summary["used_inline_primitive_symbols"] if symbol != "_invert_bool"
        ]
        o0_summary["used_inline_primitive_symbols"] = used_symbols
        o0_summary["o0_body_checks"]["used_inline_primitive_symbols"] = used_symbols
        o0_summary["o0_body_checks"]["used_inline_primitive_symbol_count"] = len(used_symbols)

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

    def test_combine_gate_summary_rejects_primitive_operator_optimized_residual_failures(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_operator_optimized_residual"] = {
            "passed": False,
            "inline_primitive_symbol_count": 1798,
            "checks": [
                {"opt": "-O1", "passed": True, "error": None},
                {"opt": "-O2", "passed": False, "error": "-O2: RuntimeError: Inline primitive call survived O2 optimization: _add_int64_int64"},
                {"opt": "-O3", "passed": True, "error": None},
            ],
            "errors": ["-O2: RuntimeError: Inline primitive call survived O2 optimization: _add_int64_int64"],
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

    def test_combine_gate_summary_requires_all_primitive_operator_optimized_residual_opts(self):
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
        summary = generated_primitive_registry_summary(root=Path(__file__).resolve().parents[2])

        self.assertTrue(summary["in_sync"])
        self.assertGreater(summary["generated_bytes"], 0)
        self.assertEqual(summary["generated_bytes"], summary["checked_in_bytes"])

    def test_inline_primitive_support_ir_references_are_registry_derived(self):
        support_ir = """
        declare i64 @_add_int64_int64(i64, i64)
        define i64 @_sub_int64_int64(i64 %left, i64 %right) {
          %out = call i64 @_add_int64_int64(i64 %left, i64 %right)
          ret i64 %out
        }
        """

        refs = inline_primitive_support_ir_references(
            support_ir,
            frozenset({"_add_int64_int64", "_sub_int64_int64"}),
        )

        self.assertEqual(["_add_int64_int64", "_sub_int64_int64"], refs)

    def test_primitive_grounding_lookup_index_summary_checks_source_boundary(self):
        summary = primitive_grounding_lookup_index_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertTrue(summary["checks"]["primitive_functions_are_cached"])
        self.assertTrue(summary["checks"]["primitive_symbol_index_is_cached"])
        self.assertTrue(summary["checks"]["primitive_method_signature_index_is_cached"])
        self.assertTrue(summary["checks"]["primitive_single_method_fallback_is_cached"])
        self.assertTrue(summary["checks"]["grounding_space_function_uses_index"])
        self.assertTrue(summary["checks"]["primitive_method_function_uses_signature_index"])
        self.assertTrue(summary["checks"]["all_grounded_functions_are_cached"])
        self.assertTrue(summary["checks"]["all_primitive_functions_returns_cached_tuple"])
        self.assertTrue(summary["checks"]["support_sources_are_cached"])
        self.assertTrue(summary["checks"]["primitive_methods_are_cached"])
        self.assertTrue(summary["checks"]["primitive_methods_are_read_only"])
        self.assertTrue(summary["checks"]["grounding_space_function_has_no_linear_primitive_scan"])
        self.assertTrue(summary["checks"]["primitive_method_function_has_no_linear_overload_scan"])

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
        self.assertTrue(summary["o0_body_checks"]["used_inline_primitive_required_attrs"])

    def test_primitive_operator_optimized_residual_summary_checks_representative_ops(self):
        summary = primitive_operator_optimized_residual_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertGreater(summary["inline_primitive_symbol_count"], 0)
        self.assertEqual(list(REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS), [item["opt"] for item in summary["checks"]])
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

    def test_primitive_numeric_opcode_fallback_guard_summary_checks_source_boundary(self):
        summary = primitive_numeric_opcode_fallback_guard_summary()

        self.assertTrue(summary["passed"], summary["errors"])
        self.assertTrue(summary["checks"]["numeric_guard_helper_present"])
        self.assertTrue(summary["checks"]["numeric_guard_called_before_map_binop"])
        self.assertTrue(summary["checks"]["numeric_guard_reports_direct_fallback"])
        self.assertTrue(summary["checks"]["numeric_guard_excludes_str"])
        self.assertTrue(summary["checks"]["numeric_guard_covers_arithmetic_bitwise_shift"])
        self.assertTrue(summary["checks"]["map_binop_unknown_operator_is_fail_fast"])

    def test_combine_gate_summary_rejects_primitive_conversion_ir_failures(self):
        primitive_summary = clean_primitive_support_summary()
        primitive_summary["primitive_conversion_ir"]["checks"]["unsigned_to_float_uses_uitofp"] = False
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
        primitive_summary["primitive_numeric_opcode_fallback_guard"]["checks"]["numeric_guard_excludes_str"] = False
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
            "numeric_guard_excludes_str",
            summary["commands"]["primitive_support"]["error"],
        )

    def test_callable_storage_abi_guard_checks_recursive_metadata(self):
        summary = callable_storage_abi_guard_summary()

        self.assertTrue(summary["passed"], summary.get("errors"))
        self.assertTrue(summary["checks"]["recursive_model_present"])
        self.assertTrue(summary["checks"]["deep_shape_exceeds_fixed_depth_adapter"])
        self.assertTrue(summary["checks"]["representative_projection_fields"])
        self.assertTrue(summary["checks"]["variant_model_retains_clean_children"])
        self.assertTrue(summary["checks"]["array_layout_consumes_recursive_element_abi"])
        self.assertTrue(summary["checks"]["array_storage_value_binding_preserves_recursive_abi"])
        self.assertTrue(summary["checks"]["array_lifecycle_lowering_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["array_read_lowering_projects_recursive_element_abi"])
        self.assertTrue(summary["checks"]["array_iterator_storage_layout_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["array_constructor_and_assignment_lowering_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["function_array_signature_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["array_return_value_boundary_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["array_cleanup_consumes_recursive_element_abi"])
        self.assertTrue(summary["checks"]["array_cleanup_wrapper_consumes_recursive_element_abi"])
        self.assertTrue(summary["checks"]["array_scope_cleanup_lowering_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["dynamic_dispatch_array_param_marks_clean_callable_storage_abi"])
        self.assertTrue(summary["checks"]["callable_type_helper_requires_explicit_clean_flag"])
        self.assertTrue(summary["checks"]["generic_llvm_type_rejects_callable_fallback"])
        self.assertTrue(summary["checks"]["tuple_child_storage_abi_precedes_legacy_fallback"])
        self.assertTrue(summary["checks"]["legacy_signature_handles_variant_family_explicitly"])
        self.assertTrue(summary["checks"]["legacy_signature_variant_precedes_generic_type_fallback"])
        self.assertTrue(summary["checks"]["store_target_value_boundary_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["ref_variant_layout_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["tuple_variant_layout_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["callable_thunk_variant_member_selection_uses_hir_key"])
        self.assertTrue(summary["checks"]["callable_thunk_variant_return_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["callable_union_extract_consumes_member_recursive_abi"])
        self.assertTrue(summary["checks"]["union_variant_constructor_matches_recursive_storage"])
        self.assertTrue(summary["checks"]["union_runtime_callable_storage_detection_matches_variant_family"])
        self.assertTrue(summary["checks"]["type_object_constructor_result_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["type_object_static_return_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["variant_ref_member_consumes_recursive_pointee_abi"])
        self.assertTrue(summary["checks"]["function_variant_signature_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["function_union_signature_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["union_support_fast_path_matches_variant_family"])
        self.assertTrue(summary["checks"]["function_ref_variant_signature_consumes_recursive_inner_abi"])
        self.assertTrue(summary["checks"]["vref_clean_wrapper_return_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["vref_extract_object_consumes_dest_recursive_ref_abi"])
        self.assertTrue(summary["checks"]["ptr_add_consumes_dest_recursive_ref_abi"])
        self.assertTrue(summary["checks"]["raw_alloc_consumes_dest_recursive_ref_abi"])
        self.assertTrue(summary["checks"]["global_variant_storage_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["global_array_storage_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["class_field_variant_storage_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["class_field_array_storage_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["inherited_class_field_offset_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["closure_variant_capture_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["closure_by_ref_variant_capture_consumes_recursive_ref_abi"])
        self.assertTrue(summary["checks"]["closure_variant_capture_copy_consumes_member_recursive_abi"])
        self.assertTrue(summary["checks"]["closure_variant_capture_release_consumes_member_recursive_abi"])
        self.assertTrue(summary["checks"]["variant_value_retain_consumes_member_recursive_abi"])
        self.assertTrue(summary["checks"]["container_value_retain_consumes_child_recursive_abi"])
        self.assertTrue(summary["checks"]["tuple_value_retain_consumes_child_recursive_abi"])
        self.assertTrue(summary["checks"]["call_argument_value_boundary_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["invoke_argument_value_boundary_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["vref_dynamic_call_argument_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["type_object_dispatch_argument_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["object_lifecycle_constructor_argument_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["array_initializer_value_boundary_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["variant_new_member_value_boundary_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["store_source_value_boundary_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["container_cleanup_wrapper_consumes_recursive_abi"])
        self.assertTrue(summary["checks"]["variant_runtime_lifecycle_wrappers_consume_member_recursive_abi"])
        self.assertTrue(summary["checks"]["mir_list_dict_set_child_metadata_uses_shared_helpers"])
        self.assertTrue(summary["checks"]["projected_child_ref_inner_metadata_is_applied"])
        self.assertTrue(summary["checks"]["dict_items_preserves_value_ref_inner_metadata"])
        self.assertTrue(summary["checks"]["codegen_set_element_metadata_uses_shared_helper"])
        self.assertTrue(summary["checks"]["codegen_list_dict_child_metadata_uses_shared_helpers"])
        self.assertTrue(summary["checks"]["codegen_tuple_projection_metadata_uses_shared_helper"])
        self.assertEqual(
            summary["representative_shapes"]["deep"],
            "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))",
        )
        self.assertEqual(
            summary["representative_shapes"]["ref_variant"],
            "ref(variant(tuple(callable(clean)), list(callable(clean))))",
        )
        self.assertEqual(
            summary["representative_shapes"]["tuple_variant"],
            "tuple(variant(tuple(callable(clean)), list(callable(clean))))",
        )

    def test_combine_gate_summary_rejects_callable_storage_abi_failures(self):
        callable_summary = clean_callable_storage_abi_summary()
        callable_summary["checks"]["variant_ref_member_consumes_recursive_pointee_abi"] = False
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
            "variant_ref_member_consumes_recursive_pointee_abi",
            summary["commands"]["callable_storage_abi"]["error"],
        )

    def test_destructor_policy_guard_checks_destructor_exception_boundary(self):
        summary = destructor_policy_guard_summary()

        self.assertTrue(summary["passed"], summary.get("errors"))
        self.assertTrue(summary["checks"]["allows_direct_raise"])
        self.assertTrue(summary["checks"]["allows_direct_user_exception_constructor_raise"])
        self.assertTrue(summary["checks"]["allows_direct_exception_propagating_call"])
        self.assertTrue(summary["checks"]["allows_user_exception_constructor_helper_call"])
        self.assertTrue(summary["checks"]["allows_staticmethod_exception_propagating_call"])
        self.assertTrue(summary["checks"]["allows_self_method_exception_propagating_call"])
        self.assertTrue(summary["checks"]["allows_self_field_method_exception_propagating_call"])
        self.assertTrue(summary["checks"]["allows_local_constructor_method_exception_propagating_call"])
        self.assertTrue(summary["checks"]["allows_local_constructor_field_method_exception_propagating_call"])
        self.assertTrue(summary["checks"]["allows_static_no_unwind_constructor"])
        self.assertTrue(summary["checks"]["rejects_self_alias_exception_propagating_call"])
        self.assertTrue(summary["checks"]["rejects_local_constructor_alias_exception_propagating_call"])
        self.assertTrue(summary["checks"]["rejects_hidden_helper_restricted_boundary"])
        self.assertTrue(summary["checks"]["rejects_hidden_staticmethod_restricted_boundary"])
        self.assertTrue(summary["checks"]["rejects_hidden_self_field_method_restricted_boundary"])
        self.assertTrue(summary["checks"]["rejects_cleanup_owning_constructor"])
        self.assertTrue(summary["checks"]["clean_no_unwind_helper"])
        self.assertTrue(summary["direct_raise_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["direct_raise_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["direct_raise_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["direct_user_exception_constructor_raise_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["direct_user_exception_constructor_raise_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["direct_user_exception_constructor_raise_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["direct_exception_propagating_call_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["direct_exception_propagating_call_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["direct_exception_propagating_call_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["user_exception_constructor_helper_call_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["user_exception_constructor_helper_call_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["user_exception_constructor_helper_call_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["staticmethod_exception_propagating_call_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["staticmethod_exception_propagating_call_ir"]["has_staticmethod_call"])
        self.assertTrue(summary["staticmethod_exception_propagating_call_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["staticmethod_exception_propagating_call_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["self_method_exception_propagating_call_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["self_method_exception_propagating_call_ir"]["has_self_method_call"])
        self.assertTrue(summary["self_method_exception_propagating_call_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["self_method_exception_propagating_call_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["self_field_method_exception_propagating_call_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["self_field_method_exception_propagating_call_ir"]["has_self_field_method_call"])
        self.assertTrue(summary["self_field_method_exception_propagating_call_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["self_field_method_exception_propagating_call_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["local_constructor_method_exception_propagating_call_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["local_constructor_method_exception_propagating_call_ir"]["has_local_method_call"])
        self.assertTrue(summary["local_constructor_method_exception_propagating_call_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["local_constructor_method_exception_propagating_call_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["local_constructor_field_method_exception_propagating_call_ir"]["has_invoke_destructor"])
        self.assertTrue(summary["local_constructor_field_method_exception_propagating_call_ir"]["has_local_field_method_call"])
        self.assertTrue(summary["local_constructor_field_method_exception_propagating_call_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["local_constructor_field_method_exception_propagating_call_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["static_no_unwind_constructor_ir"]["has_constructor_call"])
        self.assertTrue(summary["static_no_unwind_constructor_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["static_no_unwind_constructor_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["active_unwind_double_exception_ir"]["has_cleanup_landing"])
        self.assertTrue(summary["active_unwind_double_exception_ir"]["calls_destructor_without_invoke"])
        self.assertTrue(summary["active_unwind_double_exception_ir"]["does_not_invoke_destructor_to_local_handler"])
        self.assertTrue(summary["active_unwind_double_exception_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["active_unwind_double_exception_ir"]["has_no_call_exc_flag"])
        self.assertTrue(summary["clean_no_unwind_helper_ir"]["has_helper_call"])
        self.assertTrue(summary["clean_no_unwind_helper_ir"]["has_no_legacy_state"])
        self.assertTrue(summary["clean_no_unwind_helper_ir"]["has_no_call_exc_flag"])

    def test_combine_gate_summary_rejects_destructor_policy_failures(self):
        destructor_summary = clean_destructor_policy_summary()
        destructor_summary["checks"]["allows_direct_raise"] = False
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
        self.assertIn("allows_direct_raise", summary["commands"]["destructor_policy"]["error"])

    def test_combine_gate_summary_rejects_destructor_throwing_helper_call_failures(self):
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
        self.assertIn("allows_direct_exception_propagating_call", summary["commands"]["destructor_policy"]["error"])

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
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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

    def test_run_gate_fails_when_child_summary_is_missing(self):
        def fake_run(command, *, cwd, text, capture_output, check):
            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("summary JSON was not written", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_exception_summary_lacks_passed_field(self):
        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps({"cy_sources": {"totals": {}}}), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("missing boolean field: passed", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_exception_summary_reports_compiler_source_residuals(self):
        exception_summary = clean_exception_summary()
        exception_summary["compiler_source"]["total"] = 1
        exception_summary["compiler_source"]["by_category"] = {"central_abi_definition": 1}

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("compiler source residuals", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_exception_summary_reports_legacy_api_usage(self):
        exception_summary = clean_exception_summary()
        exception_summary["legacy_exception_abi_api_usage"] = {
            "total": 1,
            "by_api": {"hidden_exception_param_vars": 1},
            "removed_imports": list(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS),
            "removed_function_defs": list(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS),
            "removed_internal_symbols": list(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS),
            "centralized_eligibility_apis": list(REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS),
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
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("legacy API usage violations", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_exception_summary_omits_removed_legacy_api_inventory(self):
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
                        summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
                    else:
                        summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

                    class Result:
                        returncode = 0
                        stdout = ""
                        stderr = ""

                    return Result()

                with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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

    def test_run_gate_fails_when_exception_summary_omits_legacy_callable_adapter_inventory(self):
        exception_summary = clean_exception_summary()
        exception_summary.pop("legacy_callable_adapter_inventory")

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("legacy_callable_adapter_inventory", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_legacy_callable_adapter_inventory_reports_retired_hits(self):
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
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("unexpected allowed legacy boundary reasons", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_exception_summary_reports_source_budget_violations(self):
        exception_summary = clean_exception_summary()
        exception_summary["source_residual_budget_violations"] = [
            {"category": "central_abi_definition", "count": 1, "budget": 0}
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("source residual budget violations", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_clean_exception_totals_have_fallback_reasons_or_markers(self):
        for field, value, expected in (
            ("explicit_fallback_reasons", {"unsupported_body_or_dynamic_abi_boundary": 1}, "explicit fallback reasons"),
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
                        summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
                    else:
                        summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

                    class Result:
                        returncode = 0
                        stdout = ""
                        stderr = ""

                    return Result()

                with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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

    def test_run_gate_fails_when_clean_exception_totals_have_legacy_callable_targets(self):
        exception_summary = clean_exception_summary()
        exception_summary["cy_sources"]["totals"]["legacy_callable_storage_targets"] = 1

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("legacy_callable_storage_targets=1", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_exception_totals_have_disabled_legacy_shims(self):
        exception_summary = clean_exception_summary()
        exception_summary["cy_sources"]["totals"]["legacy_shim_disabled_functions"] = 1

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("legacy_shim_disabled_functions=1", summary["commands"]["exception_abi"]["error"])

    def test_run_gate_fails_when_fibonacci_summary_lacks_ratio_passed_field(self):
        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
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

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("missing boolean field: ratio.passed", summary["commands"]["fibonacci"]["error"])

    def test_combine_gate_summary_rejects_invalid_fibonacci_timing_evidence(self):
        cases = [
            ("empty_cpp_samples", lambda summary: summary["cpp"].update({"samples": []}), "non-empty timing samples"),
            ("wrong_cy_best", lambda summary: summary["cy"].update({"best_seconds": 0.5}), "best_seconds does not match"),
            ("wrong_cpp_median", lambda summary: summary["cpp"].update({"median_seconds": 1.0}), "median_seconds does not match"),
            (
                "mismatched_sample_counts",
                lambda summary: summary["cy"].update({"samples": [0.97, 1.03], "median_seconds": 1.0}),
                "sample counts must match",
            ),
            ("wrong_ratio", lambda summary: summary["ratio"].update({"cy_best_over_cpp_best": 0.5}), "ratio does not match"),
            ("passed_with_violation", lambda summary: summary["ratio"].update({"violation": "too slow"}), "passed ratio with a violation"),
            (
                "failed_without_violation",
                lambda summary: summary["ratio"].update({"passed": False, "violation": None}),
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
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(missing_ir_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("missing object field: guards.ir", summary["commands"]["fibonacci"]["error"])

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
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(skipped_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        fibonacci_summary["guards"]["ir"]["checks"]["hot_path_checks"]["has_no_invoke"] = False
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
        self.assertIn(
            "hot-path IR detailed check did not pass",
            summary["commands"]["fibonacci"]["error"],
        )

    def test_run_gate_fails_when_o0_inline_body_guard_is_missing(self):
        missing_o0_summary = clean_fibonacci_summary()
        del missing_o0_summary["guards"]["ir_o0"]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(missing_o0_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("missing object field: guards.ir_o0", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_symbol_count_is_empty(self):
        empty_o0_summary = clean_fibonacci_summary()
        empty_o0_summary["guards"]["ir_o0"]["checks"]["used_inline_primitive_symbol_count"] = 0

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(empty_o0_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("positive used symbol count", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_required_attrs_missing(self):
        missing_attrs_summary = clean_fibonacci_summary()
        missing_attrs_summary["guards"]["ir_o0"]["checks"]["used_inline_primitive_required_attrs"] = False

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(missing_attrs_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        invoke_summary["guards"]["ir_o0"]["checks"]["used_inline_primitive_no_invoke"] = False

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(invoke_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        empty_registry_summary["guards"]["ir_o0"]["checks"]["inline_primitive_symbol_count"] = 0

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(empty_registry_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("positive registry symbol count", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_symbol_count_mismatches_names(self):
        mismatched_o0_summary = clean_fibonacci_summary()
        mismatched_o0_summary["guards"]["ir_o0"]["checks"]["used_inline_primitive_symbol_count"] = 5

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(mismatched_o0_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("count does not match names", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_used_count_exceeds_registry_count(self):
        impossible_o0_summary = clean_fibonacci_summary()
        impossible_o0_summary["guards"]["ir_o0"]["checks"]["inline_primitive_symbol_count"] = 3

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(impossible_o0_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("used symbol count exceeds registry symbol count", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_o0_inline_body_symbol_names_are_not_sorted_unique(self):
        unordered_o0_summary = clean_fibonacci_summary()
        unordered_o0_summary["guards"]["ir_o0"]["checks"]["used_inline_primitive_symbols"] = [
            "_sub_int64_int64",
            "_sub_int64_int64",
            "_add_int64_int64",
            "_lt_int64_int64",
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(unordered_o0_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
            guard for guard in missing_extra_summary["guards"]["ir_extra"] if guard["opt"] != "-O2"
        ]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(missing_extra_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("missing required extra optimization levels: -O2", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_extra_ir_guard_opt_is_duplicated(self):
        duplicated_extra_summary = clean_fibonacci_summary()
        duplicated_extra_summary["guards"]["ir_extra"].append(
            {
                **duplicated_extra_summary["guards"]["ir_extra"][0],
                "checks": dict(duplicated_extra_summary["guards"]["ir_extra"][0]["checks"]),
            }
        )

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(duplicated_extra_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("extra guard optimization levels must be unique", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_extra_ir_guard_reports_unexpected_opt(self):
        unexpected_extra_summary = clean_fibonacci_summary()
        unexpected_extra_summary["guards"]["ir_extra"].append(
            {
                **unexpected_extra_summary["guards"]["ir_extra"][0],
                "opt": "-Oz",
                "checks": dict(unexpected_extra_summary["guards"]["ir_extra"][0]["checks"]),
            }
        )

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(unexpected_extra_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("unexpected extra optimization levels: -Oz", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_inline_primitive_module_check_is_missing(self):
        summary_without_module_check = clean_fibonacci_summary()
        del summary_without_module_check["guards"]["ir"]["checks"]["inline_primitive_module"]

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(summary_without_module_check), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("inline primitive module residual check", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_inline_primitive_symbol_count_is_empty(self):
        summary_without_symbols = clean_fibonacci_summary()
        summary_without_symbols["guards"]["ir"]["checks"]["inline_primitive_symbol_count"] = 0

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(summary_without_symbols), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("positive symbol count", summary["commands"]["fibonacci"]["error"])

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
                summary_path.write_text(json.dumps(clean_exception_summary()), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(skipped_summary), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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
        self.assertIn("native guard may only be skipped", summary["commands"]["fibonacci"]["error"])

    def test_run_gate_fails_when_exception_summary_lacks_clean_totals(self):
        exception_summary = clean_exception_summary()
        exception_summary["cy_sources"]["totals"]["explicit_files"] = 1
        exception_summary["cy_sources"]["totals"]["explicit_functions"] = 1

        def fake_run(command, *, cwd, text, capture_output, check):
            summary_path = Path(command[command.index("--summary-json") + 1])
            if "audit_exception_abi_residuals.py" in command[1]:
                summary_path.write_text(json.dumps(exception_summary), encoding="utf-8")
            else:
                summary_path.write_text(json.dumps(clean_fibonacci_summary()), encoding="utf-8")

            class Result:
                returncode = 0
                stdout = ""
                stderr = ""

            return Result()

        with mock.patch("tools.compiler_runtime_optimization_gate.subprocess.run", side_effect=fake_run):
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


if __name__ == "__main__":
    unittest.main()
