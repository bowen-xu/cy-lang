import ast
import json
from collections import Counter
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from tools.audit_exception_abi_residuals import (
    CyFileExceptionAbiAudit,
    IrLegacyMarkerFunction,
    LegacyApiUsageHit,
    MirExceptionAbiFunction,
    ResidualHit,
    category_counts,
    cy_file_exception_abi_batch_summary_dict,
    format_cy_file_exception_abi_batch_summary,
    format_ir_legacy_exception_marker_summary,
    format_legacy_api_usage_violations,
    format_mir_exception_abi_summary,
    format_residual_details,
    format_residual_summary,
    ir_legacy_exception_marker_counts,
    ir_legacy_exception_marker_functions,
    legacy_api_usage_summary_dict,
    mir_exception_abi_functions,
    parse_source_residual_budget,
    residual_summary_dict,
    scan_exception_abi_residuals,
    scan_legacy_exception_abi_api_usage,
    source_residual_budget_violations,
    uncategorized_residuals,
)
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.ir import MirFunction, MirModule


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
    "diagnostic_metadata": 0,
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

    def test_legacy_api_usage_summary_dict_reports_violations(self):
        data = legacy_api_usage_summary_dict(
            [
                LegacyApiUsageHit(
                    path="cyc/mir/example.py",
                    line=12,
                    column=5,
                    api="append_exception_state_args",
                    usage="import",
                    allowed_paths=("cyc/mir/exception_bridges.py",),
                )
            ]
        )

        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_api"], {"append_exception_state_args": 1})
        self.assertEqual(data["violations"][0]["path"], "cyc/mir/example.py")
        self.assertEqual(data["violations"][0]["allowed_paths"], ["cyc/mir/exception_bridges.py"])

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
                    uses_explicit_exception_state_abi=True,
                    explicit_exception_abi_reason="unsupported_param_type:f",
                ),
                MirFunction(
                    name="local_state_main",
                    exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
                    uses_explicit_exception_state_abi=False,
                ),
            ],
        )

        inventory = mir_exception_abi_functions(mir)
        summary = format_mir_exception_abi_summary(mir)

        self.assertEqual([item.name for item in inventory], ["clean", "legacy", "local_state_main"])
        self.assertIn("- zero_cost: 1", summary)
        self.assertIn("- explicit_state: 2", summary)
        self.assertIn("- legacy: explicit_state (hidden-state-param, reason=unsupported_param_type:f)", summary)
        self.assertIn("- local_state_main: explicit_state", summary)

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

        self.assertIn("- clean.cy: clean (functions=2, explicit=0, markers=0)", summary)
        self.assertIn("- legacy.cy: legacy (functions=3, explicit=1, markers=1)", summary)
        self.assertIn(
            "  explicit: legacy: explicit_state hidden-state-param reason=unsupported_body_or_dynamic_abi_boundary",
            summary,
        )
        self.assertIn("  marker: legacy: call_exc_flag=1", summary)
        self.assertIn("- bad.cy: error: Type error", summary)
        self.assertIn(
            "Totals: files=3, explicit_files=1, marker_files=1, error_files=1, explicit_functions=1, marker_hits=1",
            summary,
        )
        self.assertIn("Explicit-state fallback reasons:", summary)
        self.assertIn("- unsupported_body_or_dynamic_abi_boundary: 1", summary)
        self.assertIn("Legacy marker counts:", summary)
        self.assertIn("- call_exc_flag: 1", summary)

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
            ),
        ]

        summary = format_cy_file_exception_abi_batch_summary(audits, root=root, include_files=False)

        self.assertNotIn("clean.cy", summary)
        self.assertNotIn("legacy.cy", summary)
        self.assertIn(
            "Totals: files=2, explicit_files=1, marker_files=1, error_files=0, explicit_functions=1, marker_hits=1",
            summary,
        )
        self.assertIn("Explicit-state fallback reasons:", summary)
        self.assertIn("- unsupported_body_or_dynamic_abi_boundary: 1", summary)
        self.assertIn("Legacy marker counts:", summary)
        self.assertIn("- call_exc_flag: 1", summary)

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
            ),
        ]

        data = cy_file_exception_abi_batch_summary_dict(audits, root=root)

        self.assertEqual(data["totals"]["files"], 2)
        self.assertEqual(data["totals"]["explicit_files"], 1)
        self.assertEqual(data["totals"]["marker_files"], 1)
        self.assertEqual(data["explicit_fallback_reasons"]["unsupported_body_or_dynamic_abi_boundary"], 1)
        self.assertEqual(data["legacy_marker_counts"]["call_exc_flag"], 1)
        self.assertEqual(data["files"][0]["status"], "clean")
        self.assertEqual(data["files"][1]["status"], "legacy")
        self.assertEqual(data["files"][1]["explicit_functions"][0]["name"], "legacy")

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
            "Totals: files=1, explicit_files=0, marker_files=0, error_files=0, explicit_functions=0, marker_hits=0",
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
                    class Item:
                        def __del__(self):
                            raise RuntimeError("bad")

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
        self.assertIn("__del__ cannot raise exceptions", result.stdout)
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

    def test_explicit_state_arg_append_is_bridge_scoped(self):
        root = Path(__file__).resolve().parents[2]
        allowed = {
            "cyc/mir/exception_abi.py",
            "cyc/mir/exception_bridges.py",
        }
        leaked = []
        for path in (root / "cyc" / "mir").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            if rel in allowed:
                continue
            text = path.read_text(encoding="utf-8")
            if "append_exception_state_args" in text:
                leaked.append(rel)

        self.assertEqual(leaked, [])

    def test_explicit_state_metadata_query_is_policy_scoped(self):
        root = Path(__file__).resolve().parents[2]
        allowed = {
            "cyc/mir/exception_context.py",
            "cyc/mir/functions.py",
            "cyc/profiler.py",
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
                if any(alias.name == "uses_explicit_exception_state_abi" for alias in node.names):
                    if rel not in allowed:
                        leaked.append(rel)

        self.assertEqual(leaked, [])

    def test_call_site_explicit_state_policy_is_context_scoped(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "_call_site_should_use_explicit_exception_abi":
                    if rel != "cyc/mir/exception_context.py":
                        leaked.append(rel)

        self.assertEqual(leaked, [])

    def test_function_explicit_state_fallback_policy_is_context_scoped(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for path in (root / "cyc").rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.FunctionDef)
                    and node.name == "_function_requires_explicit_exception_state_fallback"
                    and rel != "cyc/mir/exception_context.py"
                ):
                    leaked.append(rel)

        self.assertEqual(leaked, [])

    def test_iterator_lowering_keeps_exception_state_opaque(self):
        root = Path(__file__).resolve().parents[2]
        leaked = []
        for rel in (
            "cyc/mir/iterator_exceptions.py",
            "cyc/mir/iterator_loops.py",
        ):
            path = root / rel
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "cyc.mir.exception_abi":
                    leaked.append(rel)

        self.assertEqual(leaked, [])

    def test_mixed_abi_bridge_keeps_exception_state_opaque(self):
        root = Path(__file__).resolve().parents[2]
        path = root / "cyc" / "mir" / "exception_bridges.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        leaked = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module != "cyc.mir.exception_abi":
                continue
            if any(alias.name == "LegacyExplicitStateSlots" for alias in node.names):
                leaked.append("cyc/mir/exception_bridges.py")

        self.assertEqual(leaked, [])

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
