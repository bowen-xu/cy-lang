import ast
import json
from collections import Counter
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.mir.exception_abi_reason import (
    ExceptionAbiFallbackCode,
    ExceptionAbiFallbackReason,
)

from tools.audit_exception_abi_residuals import (
    CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS,
    CyFileExceptionAbiAudit,
    IrLegacyMarkerFunction,
    LegacyCallableAdapterInventoryHit,
    LegacyApiUsageHit,
    MirExceptionAbiFunction,
    REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS,
    ResidualHit,
    category_counts,
    cy_file_exception_abi_batch_summary_dict,
    format_cy_file_exception_abi_batch_summary,
    format_ir_legacy_exception_marker_summary,
    format_legacy_callable_adapter_inventory,
    format_legacy_api_usage_violations,
    format_mir_exception_abi_summary,
    legacy_exception_abi_boundary_policy_summary_dict,
    format_residual_details,
    format_residual_summary,
    ir_legacy_exception_marker_counts,
    ir_legacy_exception_marker_functions,
    legacy_callable_adapter_inventory_summary_dict,
    legacy_api_usage_summary_dict,
    mir_exception_abi_functions,
    parse_source_residual_budget,
    residual_summary_dict,
    scan_exception_abi_residuals,
    scan_legacy_exception_abi_api_usage,
    scan_remaining_legacy_callable_adapter_inventory,
    source_residual_budget_violations,
    uncategorized_residuals,
    user_exception_payload_escape_guard_summary,
)
from cyc.mir.exception_abi import ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS, ExceptionLoweringMode
from cyc.mir.ir import MirFunction, MirModule, MirVar


MAX_RESIDUALS_BY_CATEGORY = {
    "central_abi_definition": 0,
    "central_hidden_state_param": 0,
    "central_exception_state_layout": 0,
    "central_explicit_mode_policy": 0,
    "central_exception_state_bridge_args": 0,
    "mir_metadata": 0,
    "lowering_policy": 0,
    "legacy_bridge_call_sites": 0,
    "mixed_abi_bridge_helpers": 0,
    "exception_lowering_helpers": 0,
    "exception_state_ops": 0,
    "iterator_local_state": 0,
    "codegen_legacy_layout_boundary": 0,
    "transitional_docstring": 0,
}
MAX_TOTAL_RESIDUALS = sum(MAX_RESIDUALS_BY_CATEGORY.values())


class ExceptionAbiResidualAuditTests(unittest.TestCase):
    def test_current_exception_abi_residuals_are_categorized(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_exception_abi_residuals(root)
        unknown = uncategorized_residuals(hits)

        if unknown:
            details = "\n".join(
                f"{hit.path}:{hit.line}:{hit.column}: {hit.token}: {hit.text}"
                for hit in unknown[:20]
            )
            self.fail(f"Uncategorized explicit exception ABI residuals:\n{details}")
        self.assertEqual(len(hits), 0)
        counts = category_counts(hits)
        self.assertEqual(counts["central_abi_definition"], 0)
        self.assertEqual(counts["central_hidden_state_param"], 0)
        self.assertEqual(counts["central_exception_state_layout"], 0)
        self.assertEqual(counts["central_explicit_mode_policy"], 0)
        self.assertEqual(counts["central_exception_state_bridge_args"], 0)
        self.assertEqual(counts["legacy_bridge_call_sites"], 0)
        self.assertEqual(counts["mixed_abi_bridge_helpers"], 0)
        self.assertEqual(counts["exception_lowering_helpers"], 0)
        self.assertEqual(counts["exception_state_ops"], 0)
        self.assertNotIn("uncategorized", counts)

    def test_exception_abi_residual_count_does_not_regress(self):
        root = Path(__file__).resolve().parents[2]

        counts = category_counts(scan_exception_abi_residuals(root))
        total = sum(counts.values())

        self.assertLessEqual(total, MAX_TOTAL_RESIDUALS)
        for category, max_count in MAX_RESIDUALS_BY_CATEGORY.items():
            self.assertLessEqual(counts[category], max_count, category)
        unexpected = set(counts) - set(MAX_RESIDUALS_BY_CATEGORY)
        self.assertEqual(unexpected, set())

    def test_summary_mentions_total(self):
        root = Path(__file__).resolve().parents[2]

        summary = format_residual_summary(scan_exception_abi_residuals(root))

        self.assertIn("Exception ABI residual summary:", summary)
        self.assertIn("Total:", summary)

    def test_residual_summary_dict_reports_counts_and_uncategorized_hits(self):
        root = Path(__file__).resolve().parents[2]

        data = residual_summary_dict(scan_exception_abi_residuals(root))

        self.assertEqual(data["total"], 0)
        self.assertEqual(data["by_category"].get("central_abi_definition", 0), 0)
        self.assertEqual(data["by_category"].get("central_hidden_state_param", 0), 0)
        self.assertEqual(data["by_category"].get("central_exception_state_layout", 0), 0)
        self.assertEqual(data["uncategorized"], [])

    def test_source_residual_budget_accepts_current_compiler_source(self):
        root = Path(__file__).resolve().parents[2]

        violations = source_residual_budget_violations(scan_exception_abi_residuals(root))

        self.assertEqual(violations, [])

    def test_legacy_exception_abi_api_usage_is_scoped(self):
        root = Path(__file__).resolve().parents[2]

        violations = scan_legacy_exception_abi_api_usage(root)

        self.assertEqual(violations, [])

    def test_legacy_exception_abi_api_usage_rejects_removed_api_reintroduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "cyc" / "mir"
            source_dir.mkdir(parents=True)
            (source_dir / "bad.py").write_text(
                textwrap.dedent(
                    """
                    from cyc.mir.exception_abi import exception_state_slots
                    from cyc.mir.exception_abi import hir_function_allows_explicit_exception_state_abi

                    def _call_site_should_use_explicit_exception_abi(self, func, name):
                        return False

                    def uses_scattered_eligibility(func):
                        return hir_function_allows_explicit_exception_state_abi(func)

                    def _legacy_exception_state_for_current_function(self, state):
                        return state

                    def _current_function_uses_zero_cost_call_cleanup(self):
                        return self._uses_zero_cost_exceptions()

                    def _current_function_uses_explicit_exception_state_abi(self):
                        return False

                    def _mir_function_uses_explicit_exception_state_abi(self, func):
                        return False

                    def _mir_function_uses_authorized_legacy_exception_state_shim(self, func):
                        return False

                    def _hidden_exception_param_vars(self):
                        return HiddenLegacyExplicitStateParam()

                    def _llvm_function_type(self, hir_type):
                        return hir_type

                    def _llvm_callable_type(self, hir_type):
                        return hir_type

                    def _mir_function_uses_zero_cost_exception_abi(self, func):
                        return True

                    def _current_function_uses_zero_cost_exception_abi(self):
                        return True

                    def _collect_legacy_callable_exception_abi_function_names(self, module):
                        self._legacy_callable_exception_abi_function_names = set()
                        return getattr(self, "_legacy_callable_exception_abi_function_names")

                    def _function_exception_lowering_mode(self, func):
                        return "ZERO_COST"

                    def _call_arg_needs_legacy_to_clean_callable_adapter(self, arg, target_type):
                        return False

                    def _set_explicit_exception_state_abi_marker(self, mir_func, hir_func, mode):
                        mir_func.uses_explicit_exception_state_abi = True

                    def uses_old_callable_bridge_metadata(legacy_callable_bridge):
                        self.legacy_callable_bridge = legacy_callable_bridge
                        return getattr(self, "legacy_callable_bridge")

                    def _emit_vref_legacy_wrapper_clean_target_bridge(self):
                        legacy_state_for_clean_target = "vref_legacy_bridge_ok"
                        return legacy_state_for_clean_target

                    def _emit_vref_clean_wrapper_bridge_exception_check(self):
                        bridge_exception_slots = "vref_bridge_exc_flag"
                        return bridge_exception_slots

                    def _emit_legacy_callable_to_clean_callable_value(self):
                        legacy_callable_adapter_exc_flag = "__cy_legacy_callable_clean_adapter_"
                        return legacy_callable_adapter_exc_flag

                    def _legacy_callable_clean_adapter_fn(self):
                        return "_legacy_callable_adapter_env_type"
                    """
                ),
                encoding="utf-8",
            )

            violations = scan_legacy_exception_abi_api_usage(root)

        by_api_usage = {(hit.api, hit.usage) for hit in violations}
        self.assertIn(("exception_state_slots", "import"), by_api_usage)
        self.assertIn(("hir_function_allows_explicit_exception_state_abi", "import"), by_api_usage)
        self.assertIn(("hir_function_allows_explicit_exception_state_abi", "name"), by_api_usage)
        self.assertIn(("_current_function_uses_zero_cost_call_cleanup", "centralized_function_def"), by_api_usage)
        self.assertIn(("_mir_function_uses_zero_cost_exception_abi", "centralized_function_def"), by_api_usage)
        self.assertIn(("_current_function_uses_zero_cost_exception_abi", "centralized_function_def"), by_api_usage)
        self.assertIn(("_call_site_should_use_explicit_exception_abi", "function_def"), by_api_usage)
        self.assertIn(("_collect_legacy_callable_exception_abi_function_names", "function_def"), by_api_usage)
        self.assertIn(("_function_exception_lowering_mode", "function_def"), by_api_usage)
        self.assertIn(("_call_arg_needs_legacy_to_clean_callable_adapter", "function_def"), by_api_usage)
        self.assertIn(("_set_explicit_exception_state_abi_marker", "function_def"), by_api_usage)
        self.assertIn(("legacy_callable_bridge", "argument"), by_api_usage)
        self.assertIn(("legacy_callable_bridge", "attribute"), by_api_usage)
        self.assertIn(("legacy_callable_bridge", "string"), by_api_usage)
        self.assertIn(("_emit_vref_legacy_wrapper_clean_target_bridge", "function_def"), by_api_usage)
        self.assertIn(("legacy_state_for_clean_target", "name"), by_api_usage)
        self.assertIn(("vref_legacy_bridge_ok", "string"), by_api_usage)
        self.assertIn(("_emit_vref_clean_wrapper_bridge_exception_check", "function_def"), by_api_usage)
        self.assertIn(("bridge_exception_slots", "name"), by_api_usage)
        self.assertIn(("vref_bridge_exc_flag", "string"), by_api_usage)
        self.assertIn(("_emit_legacy_callable_to_clean_callable_value", "function_def"), by_api_usage)
        self.assertIn(("legacy_callable_adapter_exc_flag", "name"), by_api_usage)
        self.assertIn(("__cy_legacy_callable_clean_adapter_", "string"), by_api_usage)
        self.assertIn(("_legacy_callable_clean_adapter_fn", "function_def"), by_api_usage)
        self.assertIn(("_current_function_uses_explicit_exception_state_abi", "function_def"), by_api_usage)
        self.assertIn(("_mir_function_uses_explicit_exception_state_abi", "function_def"), by_api_usage)
        self.assertIn(("_mir_function_uses_authorized_legacy_exception_state_shim", "function_def"), by_api_usage)
        self.assertIn(("_hidden_exception_param_vars", "function_def"), by_api_usage)
        self.assertIn(("_llvm_function_type", "function_def"), by_api_usage)
        self.assertIn(("_llvm_callable_type", "function_def"), by_api_usage)
        self.assertIn(("HiddenLegacyExplicitStateParam", "name"), by_api_usage)
        self.assertIn(("_legacy_exception_state_for_current_function", "function_def"), by_api_usage)
        self.assertIn(("_legacy_callable_adapter_env_type", "string"), by_api_usage)
        self.assertIn(("_legacy_callable_exception_abi_function_names", "attribute"), by_api_usage)
        self.assertIn(("_legacy_callable_exception_abi_function_names", "string"), by_api_usage)
        self.assertTrue(
            all(
                hit.allowed_paths == ()
                for hit in violations
                if hit.api not in CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
            )
        )
        centralized_hits = [
            hit
            for hit in violations
            if hit.api in CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
        ]
        self.assertTrue(centralized_hits)
        self.assertTrue(
            all("cyc/mir/exception_context.py" in hit.allowed_paths for hit in centralized_hits)
        )

    def test_legacy_api_usage_summary_dict_reports_violations(self):
        data = legacy_api_usage_summary_dict(
            [
                LegacyApiUsageHit(
                    path="cyc/mir/example.py",
                    line=12,
                    column=5,
                    api="hidden_exception_param_vars",
                    usage="import",
                    allowed_paths=("cyc/mir/functions.py",),
                )
            ]
        )

        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_api"], {"hidden_exception_param_vars": 1})
        self.assertIn("except_binding_state", data["removed_imports"])
        self.assertIn("except_binding_state_slot", data["removed_imports"])
        self.assertIn("hidden_exception_param_vars", data["removed_imports"])
        self.assertIn("exception_state_field", data["removed_imports"])
        self.assertIn("exception_state_field_index", data["removed_imports"])
        self.assertIn("exception_state_field_type", data["removed_imports"])
        self.assertIn("exception_state_param_type", data["removed_imports"])
        self.assertIn("exception_state_slot", data["removed_imports"])
        self.assertIn("exception_state_value_type", data["removed_imports"])
        self.assertIn("EXCEPTION_STATE_FIELDS", data["removed_imports"])
        self.assertIn("EXCEPTION_STATE_TYPE_NAME", data["removed_imports"])
        self.assertIn("hir_function_allows_explicit_exception_state_abi", data["removed_imports"])
        self.assertIn("hir_method_allows_explicit_exception_state_abi", data["removed_imports"])
        self.assertIn("hir_function_uses_explicit_exception_abi_for_mode", data["removed_imports"])
        self.assertIn("set_except_binding_state", data["removed_imports"])
        self.assertIn("_call_site_should_use_explicit_exception_abi", data["removed_function_defs"])
        self.assertIn("exception_state_param_type", data["removed_function_defs"])
        self.assertIn("exception_state_value_type", data["removed_function_defs"])
        self.assertIn("hir_function_allows_explicit_exception_state_abi", data["removed_function_defs"])
        self.assertIn("hir_method_allows_explicit_exception_state_abi", data["removed_function_defs"])
        self.assertIn("hir_function_uses_explicit_exception_abi_for_mode", data["removed_function_defs"])
        self.assertIn("set_except_binding_state", data["removed_function_defs"])
        self.assertIn("_legacy_callable_exception_abi_function_names", data["removed_internal_symbols"])
        self.assertIn("EXC_STATE_PARAM", data["removed_internal_symbols"])
        self.assertIn("EXCEPTION_STATE_FIELDS", data["removed_internal_symbols"])
        self.assertIn("EXCEPTION_STATE_TYPE_NAME", data["removed_internal_symbols"])
        self.assertIn("ExceptionBindingStateSlots", data["removed_internal_symbols"])
        self.assertIn("LegacyExplicitStateSlots", data["removed_internal_symbols"])
        self.assertIn("hir_function_allows_explicit_exception_state_abi", data["removed_internal_symbols"])
        self.assertIn("hir_method_allows_explicit_exception_state_abi", data["removed_internal_symbols"])
        self.assertIn("hir_function_uses_explicit_exception_abi_for_mode", data["removed_internal_symbols"])
        self.assertIn("_function_exception_lowering_mode", data["removed_internal_symbols"])
        self.assertIn("_lower_explicit_state_try", data["removed_internal_symbols"])
        self.assertIn("_bind_exception_state_param_slots", data["removed_internal_symbols"])
        self.assertIn("_bind_exception_state_field_slots", data["removed_internal_symbols"])
        self.assertIn("_load_exception_state_type_id", data["removed_internal_symbols"])
        self.assertIn("_load_exception_state_message", data["removed_internal_symbols"])
        self.assertIn("_exception_state_payload_class_name", data["removed_internal_symbols"])
        self.assertIn("_emit_except_dispatch", data["removed_internal_symbols"])
        self.assertIn("_bind_except_as_name", data["removed_internal_symbols"])
        self.assertIn("_bind_user_exception_as_name", data["removed_internal_symbols"])
        self.assertIn("_bind_exception_record_as_name", data["removed_internal_symbols"])
        self.assertIn("_emit_explicit_exception_state_check_after_call", data["removed_internal_symbols"])
        self.assertIn("_alloc_exception_state", data["removed_internal_symbols"])
        self.assertIn("_exception_state_object_value", data["removed_internal_symbols"])
        self.assertIn("_llvm_direct_function_type", data["removed_internal_symbols"])
        self.assertIn("_llvm_function_type", data["removed_internal_symbols"])
        self.assertIn("_llvm_callable_type", data["removed_internal_symbols"])
        self.assertIn("_mir_function_uses_explicit_exception_state_abi", data["removed_internal_symbols"])
        self.assertIn("_mir_function_uses_authorized_legacy_exception_state_shim", data["removed_internal_symbols"])
        self.assertIn("_hidden_exception_param_vars", data["removed_internal_symbols"])
        self.assertIn("HiddenLegacyExplicitStateParam", data["removed_internal_symbols"])
        self.assertIn("allow_legacy_exception_state_shim", data["removed_internal_symbols"])
        self.assertIn("_alloc_local_exception_state", data["removed_internal_symbols"])
        self.assertIn("_trap_if_hash_callback_raised", data["removed_internal_symbols"])
        self.assertIn("_call_arg_needs_legacy_to_clean_callable_adapter", data["removed_internal_symbols"])
        self.assertIn("_set_explicit_exception_state_abi_marker", data["removed_internal_symbols"])
        self.assertIn("_emit_vref_legacy_wrapper_clean_target_bridge", data["removed_internal_symbols"])
        self.assertIn("_emit_vref_clean_wrapper_bridge_exception_check", data["removed_internal_symbols"])
        self.assertIn("_emit_vref_clean_wrapper_legacy_actual_exception_check", data["removed_internal_symbols"])
        self.assertIn("_emit_vref_legacy_slot_clean_target_adapter", data["removed_internal_symbols"])
        self.assertIn("_vref_legacy_slot_function_type", data["removed_internal_symbols"])
        self.assertIn("_vref_legacy_slot_unsupported_stub", data["removed_internal_symbols"])
        self.assertIn("_vref_legacy_wrapper_or_unsupported_stub", data["removed_internal_symbols"])
        self.assertIn("_vref_wrapper_function_type", data["removed_internal_symbols"])
        self.assertIn("_vref_wrapper", data["removed_internal_symbols"])
        self.assertIn("__cy_vref_wrap_", data["removed_internal_symbols"])
        self.assertIn("__cy_unimplemented_", data["removed_internal_symbols"])
        self.assertIn("legacy_callable_bridge", data["removed_internal_symbols"])
        self.assertIn("hash_cb_exc_state", data["removed_internal_symbols"])
        self.assertIn("hash_cb_has_exc", data["removed_internal_symbols"])
        self.assertIn("vref_legacy_bridge_ok", data["removed_internal_symbols"])
        self.assertIn("vref_bridge_exc_flag", data["removed_internal_symbols"])
        self.assertIn("vref_legacy_actual_adapter_exc_flag", data["removed_internal_symbols"])
        self.assertIn("vref_legacy_slot_adapter_ok", data["removed_internal_symbols"])
        self.assertIn("_emit_legacy_callable_to_clean_callable_value", data["removed_internal_symbols"])
        self.assertIn("_legacy_callable_clean_adapter_fn", data["removed_internal_symbols"])
        self.assertIn("__cy_legacy_callable_clean_adapter_", data["removed_internal_symbols"])
        self.assertIn("legacy_callable_adapter_exc_flag", data["removed_internal_symbols"])
        self.assertIn("_adapt_clean_callable_to_legacy_slot_if_needed", data["removed_internal_symbols"])
        self.assertIn("_emit_clean_callable_to_legacy_callable_intrinsic", data["removed_internal_symbols"])
        self.assertIn("_clean_callable_legacy_adapter_fn", data["removed_internal_symbols"])
        self.assertIn("__cy_clean_callable_legacy_adapter_", data["removed_internal_symbols"])
        self.assertEqual(
            data["centralized_eligibility_apis"],
            sorted(CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS),
        )
        self.assertEqual(data["violations"][0]["path"], "cyc/mir/example.py")
        self.assertEqual(data["violations"][0]["allowed_paths"], ["cyc/mir/functions.py"])

    def test_remaining_legacy_callable_adapter_inventory_is_empty_after_boundary_removal(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_remaining_legacy_callable_adapter_inventory(root)
        data = legacy_callable_adapter_inventory_summary_dict(hits)

        self.assertEqual(data["total"], 0)
        self.assertEqual(data["allowed_symbols"], sorted(REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS))
        self.assertEqual(data["by_symbol"], {})
        self.assertEqual(data["paths"], [])

    def test_legacy_callable_adapter_inventory_summary_dict_reports_hits(self):
        data = legacy_callable_adapter_inventory_summary_dict(
            [
                LegacyCallableAdapterInventoryHit(
                    path="cyc/codegen/example.py",
                    line=12,
                    column=5,
                    symbol="_emit_legacy_callable_to_clean_callable_value",
                    text="self._emit_legacy_callable_to_clean_callable_value(value, ty, name)",
                )
            ]
        )

        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_symbol"], {"_emit_legacy_callable_to_clean_callable_value": 1})
        self.assertEqual(data["paths"], ["cyc/codegen/example.py"])
        self.assertEqual(data["allowed_symbols"], [])
        self.assertEqual(data["hits"][0]["path"], "cyc/codegen/example.py")

    def test_format_legacy_callable_adapter_inventory_reports_total(self):
        formatted = format_legacy_callable_adapter_inventory(
            [
                LegacyCallableAdapterInventoryHit(
                    path="cyc/codegen/example.py",
                    line=12,
                    column=5,
                    symbol="_legacy_callable_clean_adapter_fn",
                    text="def _legacy_callable_clean_adapter_fn(self):",
                )
            ]
        )

        self.assertIn("Remaining legacy callable adapter inventory:", formatted)
        self.assertIn("_legacy_callable_clean_adapter_fn: 1", formatted)
        self.assertIn("Total: 1", formatted)

    def test_legacy_exception_abi_boundary_policy_summary_reports_allowed_reasons(self):
        data = legacy_exception_abi_boundary_policy_summary_dict()

        self.assertEqual(
            data["allowed_reasons"],
            sorted(ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS),
        )
        self.assertEqual(data["allowed_reasons"], [])

    def test_user_exception_payload_escape_guard_reports_current_scanner_shape(self):
        root = Path(__file__).resolve().parents[2]

        data = user_exception_payload_escape_guard_summary(root)

        self.assertTrue(data["passed"])
        self.assertEqual(data["source_path"], "cyc/mir/exceptions.py")
        for check in (
            "persistent_storage",
            "helper_call_arguments",
            "read_only_helper_arguments",
            "read_only_helper_borrowed_return",
            "read_only_helper_borrowed_return_alias",
            "read_only_helper_borrowed_return_alias_chain",
            "read_only_helper_borrowed_return_branch",
            "read_only_helper_borrowed_return_call_alias",
            "read_only_helper_borrowed_return_chain",
            "read_only_helper_borrowed_return_keyword_chain",
            "read_only_helper_borrowed_return_method_chain",
            "read_only_helper_keyword_arguments",
            "read_only_method_receivers",
            "exception_record_container_read_only_helper",
            "local_container_mutation",
            "local_alias_groups",
            "recursive_return_types",
            "function_level_gate",
        ):
            self.assertIs(data["checks"][check], True)
        self.assertEqual(data["missing_patterns"], {})

    def test_format_legacy_api_usage_violations(self):
        formatted = format_legacy_api_usage_violations(
            [
                LegacyApiUsageHit(
                    path="cyc/mir/example.py",
                    line=12,
                    column=5,
                    api="uses_explicit_exception_state_abi",
                    usage="import",
                    allowed_paths=("cyc/mir/exception_context.py", "cyc/mir/functions.py"),
                )
            ]
        )

        self.assertIn("Legacy exception ABI API usage violations:", formatted)
        self.assertIn("cyc/mir/example.py:12:5", formatted)
        self.assertIn("uses_explicit_exception_state_abi", formatted)

    def test_source_residual_budget_reports_category_regression(self):
        hits = [
            ResidualHit(
                path="cyc/mir/exception_abi.py",
                line=18,
                column=20,
                token="__cy_exc_state",
                text='EXC_STATE_PARAM = "__cy_exc_state"',
                category="central_hidden_state_param",
            )
        ]

        violations = source_residual_budget_violations(
            hits,
            budget={"central_hidden_state_param": 0},
        )

        self.assertTrue(any("central_hidden_state_param" in violation for violation in violations))

    def test_parse_source_residual_budget_overrides_categories(self):
        budget = parse_source_residual_budget(
            [
                "central_hidden_state_param=5",
                "legacy_bridge_call_sites=2",
            ]
        )

        self.assertEqual(budget["central_hidden_state_param"], 5)
        self.assertEqual(budget["legacy_bridge_call_sites"], 2)
        self.assertEqual(budget["exception_lowering_helpers"], 0)

    def test_parse_source_residual_budget_rejects_unknown_category(self):
        with self.assertRaisesRegex(ValueError, "Unknown source residual budget category"):
            parse_source_residual_budget(["unknown=1"])

    def test_cli_source_budget_override_can_tighten_gate(self):
        root = Path(__file__).resolve().parents[2]

        result = subprocess.run(
            [
                sys.executable,
                str(root / "tools" / "audit_exception_abi_residuals.py"),
                "--enforce-source-budget",
                "--source-budget",
                "central_hidden_state_param=0",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=20,
        )

        self.assertEqual(result.returncode, 0)
        self.assertNotIn("Source residual budget violations:", result.stdout)

    def test_residual_details_include_category_reason_and_source_location(self):
        root = Path(__file__).resolve().parents[2]

        details = format_residual_details(scan_exception_abi_residuals(root))

        self.assertEqual(details, "Exception ABI residual details:\n- none")
        self.assertNotIn("central_exception_state_layout", details)
        self.assertNotIn("central_explicit_mode_policy", details)
        self.assertNotIn("central_exception_state_bridge_args", details)

    def test_cli_can_list_categorized_residual_details(self):
        root = Path(__file__).resolve().parents[2]

        result = subprocess.run(
            [
                sys.executable,
                str(root / "tools" / "audit_exception_abi_residuals.py"),
                "--list-residuals",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )

        self.assertIn("Exception ABI residual summary:", result.stdout)
        self.assertIn("Exception ABI residual details:", result.stdout)
        self.assertIn("- none", result.stdout)
        self.assertNotIn("central_explicit_mode_policy", result.stdout)
        self.assertNotIn("cyc/mir/exception_abi.py:", result.stdout)

    def test_mir_exception_abi_inventory_reports_explicit_state_functions(self):
        mir = MirModule(
            name="case",
            functions=[
                MirFunction(name="clean", exception_lowering_mode=ExceptionLoweringMode.ZERO_COST),
                MirFunction(
                    name="legacy",
                    exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
                    params=[MirVar(name="%__cy_legacy_exc_state")],
                    explicit_exception_abi_reason=ExceptionAbiFallbackReason(
                        ExceptionAbiFallbackCode.UNSUPPORTED_PARAM_TYPE,
                        parameter_name="f",
                    ),
                ),
                MirFunction(
                    name="local_state_main",
                    exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
                    params=[MirVar(name="%__cy_legacy_exc_state")],
                ),
            ],
        )

        inventory = mir_exception_abi_functions(mir)
        summary = format_mir_exception_abi_summary(mir)

        self.assertEqual([item.name for item in inventory], ["clean", "legacy", "local_state_main"])
        self.assertIn("- zero_cost: 1", summary)
        self.assertIn("- explicit_state: 2", summary)
        self.assertIn("- legacy: explicit_state (hidden-state-param, reason=unsupported_param_type:f)", summary)
        self.assertIn("- local_state_main: explicit_state (hidden-state-param)", summary)

    def test_mir_exception_abi_inventory_marks_unallowed_legacy_mode(self):
        mir = MirModule(
            name="case",
            functions=[
                MirFunction(
                    name="unallowed",
                    exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
                ),
            ],
        )

        inventory = mir_exception_abi_functions(mir)
        summary = format_mir_exception_abi_summary(mir)

        self.assertEqual([item.name for item in inventory], ["unallowed"])
        self.assertFalse(inventory[0].uses_explicit_state)
        self.assertIn("- unallowed: explicit_state (legacy-shim-disabled)", summary)

    def test_ir_legacy_exception_marker_inventory_reports_bridge_residuals(self):
        ir = """
        define i64 @"main"(i64 %x) {
          %"legacy_callable_exc_state" = alloca {i64, i8*}
          %"call_exc_flag" = load i64, i64* null
          call void @"cy_call_legacy_callable_bridge"()
          ret i64 0
        }
        """

        counts = ir_legacy_exception_marker_counts(ir)
        summary = format_ir_legacy_exception_marker_summary(ir)

        self.assertEqual(counts["legacy_callable_exc_state"], 1)
        self.assertEqual(counts["call_exc_flag"], 1)
        self.assertEqual(counts["cy_call_legacy_callable_bridge"], 1)
        self.assertIn("- legacy_callable_exc_state: 1", summary)
        self.assertIn("Total marker hits: 3", summary)
        self.assertIn("- main: call_exc_flag=1, cy_call_legacy_callable_bridge=1, legacy_callable_exc_state=1", summary)

    def test_ir_legacy_exception_marker_inventory_splits_functions(self):
        ir = """
        define i64 @"clean"() {
          ret i64 0
        }

        define i64 @"legacy"() {
          %"legacy_call_exc_state" = alloca {i64, i8*}
          ret i64 0
        }

        define i64 @plain_symbol() {
          %"call_exc_flag" = load i64, i64* null
          ret i64 0
        }
        """

        functions = ir_legacy_exception_marker_functions(ir)

        self.assertEqual([item.name for item in functions], ["legacy", "plain_symbol"])
        self.assertEqual(functions[0].counts["legacy_call_exc_state"], 1)
        self.assertEqual(functions[1].counts["call_exc_flag"], 1)

    def test_cy_file_batch_summary_reports_clean_legacy_markers_and_errors(self):
        root = Path("/repo")
        audits = [
            CyFileExceptionAbiAudit(
                path=root / "clean.cy",
                total_functions=2,
                explicit_functions=(),
                marker_functions=(),
            ),
            CyFileExceptionAbiAudit(
                path=root / "legacy.cy",
                total_functions=3,
                explicit_functions=(
                    MirExceptionAbiFunction(
                        name="legacy",
                        mode="explicit_state",
                        uses_explicit_state=True,
                        external=False,
                        fallback_reason="unsupported_body_or_dynamic_abi_boundary",
                    ),
                ),
                marker_functions=(
                    IrLegacyMarkerFunction(
                        name="legacy",
                        counts=Counter({"call_exc_flag": 1}),
                    ),
                ),
                legacy_callable_storage_targets=("legacy_target",),
            ),
            CyFileExceptionAbiAudit(
                path=root / "bad.cy",
                total_functions=0,
                explicit_functions=(),
                marker_functions=(),
                error="Type error",
            ),
        ]

        summary = format_cy_file_exception_abi_batch_summary(audits, root=root)

        self.assertIn("- clean.cy: clean (functions=2, explicit=0, markers=0, legacy_callable_targets=0)", summary)
        self.assertIn("- legacy.cy: legacy (functions=3, explicit=1, markers=1, legacy_callable_targets=1)", summary)
        self.assertIn("  legacy-callable-target: legacy_target", summary)
        self.assertIn(
            "  explicit: legacy: explicit_state hidden-state-param reason=unsupported_body_or_dynamic_abi_boundary",
            summary,
        )
        self.assertIn("  marker: legacy: call_exc_flag=1", summary)
        self.assertIn("- bad.cy: error: Type error", summary)
        self.assertIn(
            "Totals: files=3, explicit_files=1, marker_files=1, error_files=1, "
            "explicit_functions=1, legacy_shim_disabled_functions=0, "
            "marker_hits=1, legacy_callable_storage_targets=1",
            summary,
        )
        self.assertIn("Explicit-state fallback reasons:", summary)
        self.assertIn("- unsupported_body_or_dynamic_abi_boundary: 1", summary)
        self.assertIn("Legacy marker counts:", summary)
        self.assertIn("- call_exc_flag: 1", summary)
        self.assertIn("Legacy callable storage targets:", summary)
        self.assertIn("- legacy_target: 1", summary)

    def test_cy_file_batch_summary_can_omit_per_file_details(self):
        root = Path("/repo")
        audits = [
            CyFileExceptionAbiAudit(
                path=root / "clean.cy",
                total_functions=2,
                explicit_functions=(),
                marker_functions=(),
            ),
            CyFileExceptionAbiAudit(
                path=root / "legacy.cy",
                total_functions=3,
                explicit_functions=(
                    MirExceptionAbiFunction(
                        name="legacy",
                        mode="explicit_state",
                        uses_explicit_state=True,
                        external=False,
                        fallback_reason="unsupported_body_or_dynamic_abi_boundary",
                    ),
                ),
                marker_functions=(
                    IrLegacyMarkerFunction(
                        name="legacy",
                        counts=Counter({"call_exc_flag": 1}),
                    ),
                ),
                legacy_callable_storage_targets=("legacy_target",),
            ),
        ]

        summary = format_cy_file_exception_abi_batch_summary(audits, root=root, include_files=False)

        self.assertNotIn("clean.cy", summary)
        self.assertNotIn("legacy.cy", summary)
        self.assertIn(
            "Totals: files=2, explicit_files=1, marker_files=1, error_files=0, "
            "explicit_functions=1, legacy_shim_disabled_functions=0, "
            "marker_hits=1, legacy_callable_storage_targets=1",
            summary,
        )
        self.assertIn("Explicit-state fallback reasons:", summary)
        self.assertIn("- unsupported_body_or_dynamic_abi_boundary: 1", summary)
        self.assertIn("Legacy marker counts:", summary)
        self.assertIn("- call_exc_flag: 1", summary)
        self.assertIn("Legacy callable storage targets:", summary)
        self.assertIn("- legacy_target: 1", summary)

    def test_cy_file_batch_summary_dict_reports_gate_totals(self):
        root = Path("/repo")
        audits = [
            CyFileExceptionAbiAudit(
                path=root / "clean.cy",
                total_functions=2,
                explicit_functions=(),
                marker_functions=(),
            ),
            CyFileExceptionAbiAudit(
                path=root / "legacy.cy",
                total_functions=3,
                explicit_functions=(
                    MirExceptionAbiFunction(
                        name="legacy",
                        mode="explicit_state",
                        uses_explicit_state=True,
                        external=False,
                        fallback_reason="unsupported_body_or_dynamic_abi_boundary",
                    ),
                ),
                marker_functions=(
                    IrLegacyMarkerFunction(
                        name="legacy",
                        counts=Counter({"call_exc_flag": 1}),
                    ),
                ),
                legacy_callable_storage_targets=("legacy_target",),
            ),
        ]

        data = cy_file_exception_abi_batch_summary_dict(audits, root=root)

        self.assertEqual(data["totals"]["files"], 2)
        self.assertEqual(data["totals"]["explicit_files"], 1)
        self.assertEqual(data["totals"]["marker_files"], 1)
        self.assertEqual(data["totals"]["legacy_shim_disabled_functions"], 0)
        self.assertEqual(data["totals"]["legacy_callable_storage_targets"], 1)
        self.assertEqual(data["explicit_fallback_reasons"]["unsupported_body_or_dynamic_abi_boundary"], 1)
        self.assertEqual(data["legacy_marker_counts"]["call_exc_flag"], 1)
        self.assertEqual(data["legacy_callable_storage_target_counts"]["legacy_target"], 1)
        self.assertEqual(data["files"][0]["status"], "clean")
        self.assertEqual(data["files"][1]["legacy_callable_storage_targets"], ["legacy_target"])
        self.assertEqual(data["files"][1]["status"], "legacy")
        self.assertEqual(data["files"][1]["explicit_functions"][0]["name"], "legacy")

    def test_cy_file_batch_summary_reports_disabled_legacy_shim_total(self):
        root = Path("/repo")
        audits = [
            CyFileExceptionAbiAudit(
                path=root / "disabled.cy",
                total_functions=1,
                explicit_functions=(
                    MirExceptionAbiFunction(
                        name="disabled",
                        mode="explicit_state",
                        uses_explicit_state=False,
                        external=False,
                    ),
                ),
                marker_functions=(),
            ),
        ]

        summary = format_cy_file_exception_abi_batch_summary(audits, root=root)
        data = cy_file_exception_abi_batch_summary_dict(audits, root=root)

        self.assertIn("legacy_shim_disabled_functions=1", summary)
        self.assertEqual(data["totals"]["legacy_shim_disabled_functions"], 1)
        self.assertFalse(data["files"][0]["explicit_functions"][0]["uses_explicit_state"])

    def test_cli_summary_only_applies_to_single_cy_file(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "case.cy"
            summary_path = Path(tmpdir) / "audit.json"
            path.write_text(
                textwrap.dedent(
                    """
                    def main() -> int64:
                        return 0
                    """
                ).lstrip(),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(root / "tools" / "audit_exception_abi_residuals.py"),
                    "--cy-file",
                    str(path),
                    "--summary-only",
                ],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )

        self.assertIn("Cy source exception ABI summary:", result.stdout)
        self.assertIn(
            "Totals: files=1, explicit_files=0, marker_files=0, error_files=0, "
            "explicit_functions=0, legacy_shim_disabled_functions=0, marker_hits=0",
            result.stdout,
        )
        self.assertNotIn("MIR exception ABI summary:", result.stdout)
        self.assertNotIn("LLVM IR legacy exception ABI marker summary:", result.stdout)

    def test_cli_writes_summary_json_for_single_cy_file(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "case.cy"
            summary_path = Path(tmpdir) / "audit.json"
            path.write_text(
                textwrap.dedent(
                    """
                    def main() -> int64:
                        return 0
                    """
                ).lstrip(),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(root / "tools" / "audit_exception_abi_residuals.py"),
                    "--cy-file",
                    str(path),
                    "--summary-only",
                    "--enforce-source-budget",
                    "--summary-json",
                    str(summary_path),
                ],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )
            data = json.loads(summary_path.read_text(encoding="utf-8"))

        self.assertIn("Cy source exception ABI summary:", result.stdout)
        self.assertTrue(data["passed"])
        self.assertEqual(data["compiler_source"]["total"], 0)
        self.assertEqual(data["compiler_source"]["by_category"], {})
        self.assertEqual(data["compiler_source"]["uncategorized"], [])
        self.assertEqual(data["legacy_exception_abi_api_usage"]["total"], 0)
        self.assertEqual(data["legacy_exception_abi_api_usage"]["violations"], [])
        self.assertTrue(data["user_exception_payload_escape_guard"]["passed"])
        self.assertEqual(data["user_exception_payload_escape_guard"]["missing_patterns"], {})
        self.assertEqual(data["source_residual_budget_violations"], [])
        self.assertEqual(data["cy_sources"]["totals"]["files"], 1)
        self.assertEqual(data["cy_sources"]["totals"]["explicit_files"], 0)
        self.assertEqual(data["cy_sources"]["totals"]["marker_files"], 0)
        self.assertEqual(data["cy_sources"]["files"][0]["status"], "clean")

    def test_cli_reports_unsupported_payload_access_as_source_error(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "case.cy"
            summary_path = Path(tmpdir) / "audit.json"
            path.write_text(
                textwrap.dedent(
                    """
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_user(code: int64) -> int64:
                        raise MyError(code)
                        return 0

                    def read_payload(e: ExceptionRecord) -> int64:
                        p = ref[MyError].unsafe_cast(e.payload)
                        return p().code

                    def handled(f: callable[[int64], int64]) -> int64:
                        try:
                            f(37)
                        except Exception as e:
                            items = {1: e}
                            return read_payload(items[1])
                        return 0

                    def main() -> int64:
                        return handled(fail_user)
                    """
                ).lstrip(),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(root / "tools" / "audit_exception_abi_residuals.py"),
                    "--cy-file",
                    str(path),
                    "--summary-only",
                    "--summary-json",
                    str(summary_path),
                ],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=20,
            )
            data = json.loads(summary_path.read_text(encoding="utf-8"))

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("explicit_files=0", result.stdout)
        self.assertIn("error_files=1", result.stdout)
        self.assertNotIn("Explicit-state fallback reasons:", result.stdout)
        self.assertFalse(data["passed"])
        self.assertEqual(data["cy_sources"]["totals"]["explicit_files"], 0)
        self.assertEqual(data["cy_sources"]["totals"]["error_files"], 1)
        self.assertEqual(data["cy_sources"]["explicit_fallback_reasons"], {})
        self.assertEqual(data["cy_sources"]["files"][0]["status"], "error")
        self.assertIn("unsupported ExceptionRecord payload access", data["cy_sources"]["files"][0]["error"])

    def test_cli_single_cy_file_compile_error_reports_summary_without_traceback(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "case.cy"
            path.write_text(
                textwrap.dedent(
                    """
                    def helper() -> int64:
                        return helper()

                    class Item:
                        def __del__(self):
                            helper()

                    def main() -> int64:
                        item = Item()
                        return 0
                    """
                ).lstrip(),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(root / "tools" / "audit_exception_abi_residuals.py"),
                    "--cy-file",
                    str(path),
                ],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=20,
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Cy source exception ABI summary:", result.stdout)
        self.assertIn("error_files=1", result.stdout)
        self.assertIn("__del__ cannot call exception-propagating function helper", result.stdout)
        self.assertNotIn("Traceback", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_hidden_arg_patch_pass_is_removed(self):
        root = Path(__file__).resolve().parents[2]
        needles = (
            "patch_exception_abi_calls",
            "_patch_exception_abi_calls",
            "exception_state_param_from_hidden_params",
            "is_hidden_exception_param_set",
        )

        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for needle in needles:
                if needle in text:
                    leaked.append(f"{path.relative_to(root).as_posix()}: {needle}")

        self.assertEqual(leaked, [])

    def test_explicit_state_call_flag_check_uses_precise_name(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "_emit_exception_check_after_call" in text:
                leaked.append(path.relative_to(root).as_posix())

        self.assertEqual(leaked, [])

    def test_legacy_exception_state_arg_append_public_helper_is_removed(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc" / "mir").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            text = path.read_text(encoding="utf-8")
            if "append_exception_state_args" in text:
                leaked.append(rel)

        self.assertEqual(leaked, [])

    def test_exception_abi_public_migration_helpers_are_removed(self):
        root = Path(__file__).resolve().parents[2]
        removed_names = {
            "exception_state_slots",
            "exception_state_param_type",
            "exception_state_value_type",
            "exception_lowering_mode_for_zero_cost_support",
            "function_requires_explicit_exception_state_fallback",
            "hidden_exception_param_vars",
            "legacy_exception_state_arg_slots",
            "set_explicit_exception_state_abi_marker",
            "uses_explicit_exception_state_abi",
        }
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "cyc.mir.exception_abi":
                    continue
                imported_removed = sorted(alias.name for alias in node.names if alias.name in removed_names)
                if imported_removed:
                    leaked.append(f"{rel}:{','.join(imported_removed)}")

        self.assertEqual(leaked, [])

    def test_call_site_legacy_exception_policy_helper_is_removed(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "_call_site_uses_legacy_exception_abi":
                    leaked.append(rel)
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr == "_call_site_uses_legacy_exception_abi":
                        leaked.append(rel)

        self.assertEqual(sorted(set(leaked)), [])

    def test_call_site_clean_value_param_policy_is_context_scoped(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "_call_site_uses_clean_value_param_abi":
                    if rel != "cyc/mir/exception_context.py":
                        leaked.append(rel)

        self.assertEqual(leaked, [])

    def test_function_exception_boundary_policy_helpers_are_context_scoped(self):
        root = Path(__file__).resolve().parents[2]
        policy_names = {
            "_function_is_unsupported_exception_abi_boundary",
            "_current_function_can_use_clean_dynamic_dispatch",
            "_current_function_uses_zero_cost_call_cleanup",
            "_mir_function_uses_zero_cost_exception_abi",
            "_current_function_uses_zero_cost_exception_abi",
        }
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.FunctionDef)
                    and node.name in policy_names
                    and rel != "cyc/mir/exception_context.py"
                ):
                    # Protocol 中的 `...` 只是能力声明，不是重复的策略实现。
                    is_contract_stub = (
                        len(node.body) == 1
                        and isinstance(node.body[0], ast.Expr)
                        and isinstance(node.body[0].value, ast.Constant)
                        and node.body[0].value.value is Ellipsis
                    )
                    if is_contract_stub:
                        continue
                    leaked.append((rel, node.name))

        self.assertEqual(leaked, [])

    def test_legacy_iterator_exception_dispatch_mixin_is_removed(self):
        root = Path(__file__).resolve().parents[2]
        self.assertFalse((root / "cyc" / "mir" / "iterator_exceptions.py").exists())
        leaked = []
        path = root / "cyc" / "mir" / "iterator_loops.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "cyc.mir.exception_abi":
                leaked.append("cyc/mir/iterator_loops.py")

        self.assertEqual(leaked, [])

    def test_mixed_abi_bridge_mixin_is_removed(self):
        root = Path(__file__).resolve().parents[2]
        self.assertFalse((root / "cyc" / "mir" / "exception_bridges.py").exists())

    def test_explicit_state_clean_bridge_helpers_are_removed(self):
        root = Path(__file__).resolve().parents[2]
        names = {
            "ExceptionBridgeLoweringMixin",
            "_append_legacy_exception_state_arg",
            "_prepare_explicit_state_clean_call_bridge",
            "_emit_call_with_explicit_state_clean_bridge",
            "_iterator_next_needs_explicit_state_clean_bridge",
            "_emit_explicit_state_clean_iterator_next",
            "_new_clean_bridge_landing",
            "_emit_clean_bridge_landing_to_state",
            "_append_exception_abi_args_for_call",
            "_should_use_exception_abi_for_call",
            "_constructor_exception_meta",
            "_append_constructor_exception_args",
            "_emit_array_ctor_exception_edge",
            "_llvm_direct_function_type",
            "_emit_explicit_exception_state_check_after_call",
            "_alloc_exception_state",
            "_exception_state_object_value",
            "exception_state_slot",
            "ctor_exception",
            "elem_ctor_exception",
            "_local_exception_state_args",
            "_alloc_local_exception_state",
            "_trap_if_hash_callback_raised",
            "hash_cb_exc_state",
            "hash_cb_has_exc",
            "eq_cb_has_exc",
            "vref_exc_state",
            "entry_exc_state",
            "_emit_callable_legacy_thunk_clean_target_bridge",
            "_bind_exception_state_param_slots",
            "_bind_exception_state_field_slots",
            "_load_exception_state_type_id",
            "_load_exception_state_message",
            "_exception_state_payload_class_name",
            "_emit_except_dispatch",
            "_bind_except_as_name",
            "_bind_user_exception_as_name",
            "_bind_exception_record_as_name",
        }
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in names:
                    leaked.append(rel)
                if isinstance(node, ast.FunctionDef) and node.name in names:
                    leaked.append(rel)
                if isinstance(node, ast.ImportFrom) and node.module == "cyc.mir.exception_bridges":
                    leaked.append(rel)
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr in names:
                        leaked.append(rel)
                if isinstance(node, ast.Attribute) and node.attr in names:
                    leaked.append(rel)
                if isinstance(node, ast.Constant) and node.value in names:
                    leaked.append(rel)

        self.assertEqual(sorted(set(leaked)), [])

    def test_direct_legacy_call_bridge_prepare_helper_is_removed(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc" / "mir").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "_prepare_zero_cost_legacy_call_bridge":
                    leaked.append(rel)
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr == "_prepare_zero_cost_legacy_call_bridge":
                        leaked.append(rel)

        self.assertEqual(sorted(set(leaked)), [])

    def test_generic_zero_cost_legacy_call_bridge_names_are_removed(self):
        root = Path(__file__).resolve().parents[2]
        removed_names = {
            "_emit_call_with_zero_cost_legacy_bridge",
            "_emit_zero_cost_legacy_call_exception_bridge",
            "_static_function_can_use_zero_cost_legacy_bridge",
            "_static_call_can_use_zero_cost_legacy_bridge",
        }
        leaked = []
        for path in (root / "cyc" / "mir").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name in removed_names:
                    leaked.append(rel)
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr in removed_names:
                        leaked.append(rel)

        self.assertEqual(sorted(set(leaked)), [])

    def test_runtime_callable_legacy_bridge_helpers_are_removed(self):
        root = Path(__file__).resolve().parents[2]
        removed_names = {
            "_prepare_zero_cost_runtime_callable_legacy_bridge",
            "_emit_runtime_callable_with_zero_cost_legacy_bridge",
            "_emit_zero_cost_runtime_callable_exception_bridge",
        }
        leaked = []
        for path in (root / "cyc" / "mir").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name in removed_names:
                    leaked.append(rel)
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr in removed_names:
                        leaked.append(rel)

        self.assertEqual(sorted(set(leaked)), [])

    def test_legacy_callable_bridge_metadata_name_is_removed(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc" / "mir").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            text = path.read_text(encoding="utf-8")
            if "legacy_callable_bridge" in text:
                leaked.append(rel)

        self.assertEqual(sorted(set(leaked)), [])

    def test_exception_lowering_uses_state_ops_for_state_layout_reads(self):
        root = Path(__file__).resolve().parents[2]
        path = root / "cyc" / "mir" / "exceptions.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        banned = {
            "LegacyExplicitStateSlots",
            "ExceptionStateValues",
            "exception_state_object_slots",
            "exception_state_value_slot",
        }
        leaked = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module != "cyc.mir.exception_abi":
                continue
            for alias in node.names:
                if alias.name in banned:
                    leaked.append(alias.name)

        self.assertEqual(leaked, [])


if __name__ == "__main__":
    unittest.main()
