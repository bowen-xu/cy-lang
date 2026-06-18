import ast
from collections import Counter
import unittest
from pathlib import Path

from tools.audit_exception_abi_residuals import (
    CyFileExceptionAbiAudit,
    IrLegacyMarkerFunction,
    MirExceptionAbiFunction,
    category_counts,
    format_cy_file_exception_abi_batch_summary,
    format_ir_legacy_exception_marker_summary,
    format_mir_exception_abi_summary,
    format_residual_summary,
    ir_legacy_exception_marker_counts,
    ir_legacy_exception_marker_functions,
    mir_exception_abi_functions,
    scan_exception_abi_residuals,
    uncategorized_residuals,
)
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.ir import MirFunction, MirModule


MAX_RESIDUALS_BY_CATEGORY = {
    "central_abi_definition": 19,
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
        self.assertGreater(len(hits), 0)
        counts = category_counts(hits)
        self.assertGreater(counts["central_abi_definition"], 0)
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

    def test_mir_exception_abi_inventory_reports_explicit_state_functions(self):
        mir = MirModule(
            name="case",
            functions=[
                MirFunction(name="clean", exception_lowering_mode=ExceptionLoweringMode.ZERO_COST),
                MirFunction(
                    name="legacy",
                    exception_lowering_mode=ExceptionLoweringMode.EXPLICIT_STATE,
                    uses_explicit_exception_state_abi=True,
                ),
                MirFunction(
                    name="local_state_main",
                    exception_lowering_mode=ExceptionLoweringMode.EXPLICIT_STATE,
                    uses_explicit_exception_state_abi=False,
                ),
            ],
        )

        inventory = mir_exception_abi_functions(mir)
        summary = format_mir_exception_abi_summary(mir)

        self.assertEqual([item.name for item in inventory], ["clean", "legacy", "local_state_main"])
        self.assertIn("- zero_cost: 1", summary)
        self.assertIn("- explicit_state: 2", summary)
        self.assertIn("- legacy: explicit_state (hidden-state-param)", summary)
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
        self.assertIn("  explicit: legacy: explicit_state hidden-state-param", summary)
        self.assertIn("  marker: legacy: call_exc_flag=1", summary)
        self.assertIn("- bad.cy: error: Type error", summary)
        self.assertIn(
            "Totals: files=3, explicit_files=1, marker_files=1, error_files=1, explicit_functions=1, marker_hits=1",
            summary,
        )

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
            if any(alias.name == "ExceptionStateSlots" for alias in node.names):
                leaked.append("cyc/mir/exception_bridges.py")

        self.assertEqual(leaked, [])

    def test_exception_lowering_uses_state_ops_for_state_layout_reads(self):
        root = Path(__file__).resolve().parents[2]
        path = root / "cyc" / "mir" / "exceptions.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        banned = {
            "ExceptionStateSlots",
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
