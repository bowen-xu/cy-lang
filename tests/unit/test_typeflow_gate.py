import contextlib
import io
import json
import sys
import unittest

from tools import typeflow_gate


class TypeFlowGateTests(unittest.TestCase):
    def test_default_gate_inventory_includes_core_and_integration_chunks(self):
        gates = typeflow_gate.default_gates()
        names = {gate.name for gate in gates}

        self.assertIn("unit-core", names)
        self.assertIn("hir-coverage", names)
        self.assertIn("integration-chunk-0", names)
        self.assertIn("integration-chunk-1200", names)
        self.assertIn("report-integration-container-corpus", names)
        self.assertIn("report-integration-exception-corpus", names)
        self.assertIn("report-integration-scope-semantics-corpus", names)
        self.assertIn("report-integration-vref-corpus", names)
        self.assertIn("enforce-integration-chunk-0", names)
        self.assertIn("enforce-integration-chunk-200", names)
        self.assertIn("enforce-integration-chunk-1200", names)
        self.assertNotIn("enforce-integration-chunk-600", names)
        self.assertNotIn("enforce-integration-chunk-1000", names)
        self.assertIn("apply-validate-integration-chunk-400", names)
        self.assertIn("apply-validate-integration-chunk-600", names)
        self.assertIn("apply-validate-integration-chunk-900", names)
        self.assertIn("apply-validate-integration-chunk-1000", names)
        self.assertIn("apply-validate-integration-chunk-1100", names)
        self.assertNotIn("integration-chunk-1300", names)

    def test_github_workflow_defaults_to_smoke_plus_for_push_and_pull_request(self):
        workflow_path = f"{typeflow_gate.ROOT}/.github/workflows/typeflow.yml"
        with open(workflow_path, encoding="utf-8") as handle:
            workflow = handle.read()

        self.assertIn('preset="smoke-plus"', workflow)
        self.assertIn("- smoke", workflow)
        self.assertIn("- smoke-plus", workflow)
        self.assertIn("- integration-corpus", workflow)
        self.assertIn("- integration-enforce", workflow)
        self.assertIn("- integration-apply", workflow)

    def test_select_gates_by_name_and_category_without_duplicates(self):
        gates = (
            typeflow_gate.TypeFlowGate("a", "one", "A", ("python", "-V")),
            typeflow_gate.TypeFlowGate("b", "two", "B", ("python", "-V")),
            typeflow_gate.TypeFlowGate("c", "two", "C", ("python", "-V")),
        )

        selected = typeflow_gate.select_gates(names=("b",), categories=("two",), gates=gates)

        self.assertEqual(tuple(gate.name for gate in selected), ("b", "c"))

    def test_select_gates_by_preset(self):
        selected = typeflow_gate.select_gates(names=(), categories=(), presets=("smoke",))

        self.assertEqual(
            tuple(gate.name for gate in selected),
            ("hir-coverage", "unit-core", "report-builtins", "report-root-cy"),
        )

    def test_select_gates_by_smoke_plus_preset(self):
        selected = typeflow_gate.select_gates(names=(), categories=(), presets=("smoke-plus",))

        self.assertEqual(
            tuple(gate.name for gate in selected),
            (
                "hir-coverage",
                "unit-core",
                "report-builtins",
                "report-root-cy",
                "report-optimization-cli-corpus",
                "integration-chunk-0",
                "integration-chunk-100",
                "integration-chunk-200",
                "integration-chunk-300",
                "integration-chunk-400",
                "integration-chunk-500",
                "integration-chunk-600",
                "integration-chunk-700",
                "integration-chunk-800",
                "integration-chunk-900",
                "integration-chunk-1000",
                "integration-chunk-1100",
                "integration-chunk-1200",
            ),
        )

    def test_select_gates_by_integration_enforce_preset(self):
        selected = typeflow_gate.select_gates(names=(), categories=(), presets=("integration-enforce",))

        self.assertEqual(
            tuple(gate.name for gate in selected),
            (
                "enforce-integration-chunk-0",
                "enforce-integration-chunk-100",
                "enforce-integration-chunk-200",
                "enforce-integration-chunk-300",
                "enforce-integration-chunk-500",
                "enforce-integration-chunk-700",
                "enforce-integration-chunk-800",
                "enforce-integration-chunk-1200",
            ),
        )

    def test_select_gates_by_integration_apply_preset(self):
        selected = typeflow_gate.select_gates(names=(), categories=(), presets=("integration-apply",))

        self.assertEqual(
            tuple(gate.name for gate in selected),
            (
                "apply-validate-integration-chunk-400",
                "apply-validate-integration-chunk-600",
                "apply-validate-integration-chunk-900",
                "apply-validate-integration-chunk-1000",
                "apply-validate-integration-chunk-1100",
            ),
        )

    def test_select_gates_by_integration_corpus_preset(self):
        selected = typeflow_gate.select_gates(names=(), categories=(), presets=("integration-corpus",))

        self.assertEqual(
            tuple(gate.name for gate in selected),
            (
                "report-integration-class-assign-corpus",
                "report-integration-container-corpus",
                "report-integration-cref-corpus",
                "report-integration-exception-corpus",
                "report-integration-heap-lifecycle-corpus",
                "report-integration-operator-overload-corpus",
                "report-integration-reflection-corpus",
                "report-integration-ref-uref-corpus",
                "report-integration-scope-semantics-corpus",
                "report-integration-sequence-iterator-corpus",
                "report-integration-string-corpus",
                "report-integration-vref-corpus",
            ),
        )

    def test_ci_preset_includes_apply_validation_gates(self):
        selected = typeflow_gate.select_gates(names=(), categories=(), presets=("ci",))
        selected_names = tuple(gate.name for gate in selected)

        self.assertIn("report-integration-container-corpus", selected_names)
        self.assertIn("report-integration-vref-corpus", selected_names)
        self.assertIn("apply-validate-integration-chunk-400", selected_names)
        self.assertIn("apply-validate-integration-chunk-600", selected_names)
        self.assertIn("apply-validate-integration-chunk-900", selected_names)
        self.assertIn("apply-validate-integration-chunk-1000", selected_names)
        self.assertIn("apply-validate-integration-chunk-1100", selected_names)
        self.assertGreater(
            selected_names.index("apply-validate-integration-chunk-400"),
            selected_names.index("enforce-integration-chunk-1200"),
        )

    def test_select_gates_by_preset_name_and_category_without_duplicates(self):
        selected = typeflow_gate.select_gates(
            names=("unit-core",),
            categories=("source-report",),
            presets=("smoke",),
        )

        selected_names = tuple(gate.name for gate in selected)
        self.assertEqual(selected_names[:4], ("hir-coverage", "unit-core", "report-builtins", "report-root-cy"))
        self.assertEqual(selected_names.count("unit-core"), 1)
        self.assertEqual(selected_names.count("hir-coverage"), 1)
        self.assertIn("report-examples", selected_names)

    def test_select_gates_rejects_unknown_name(self):
        with self.assertRaisesRegex(ValueError, "unknown TypeFlow gate 'missing'"):
            typeflow_gate.select_gates(names=("missing",), categories=(), gates=())

    def test_select_gates_rejects_unknown_preset(self):
        with self.assertRaisesRegex(ValueError, "unknown TypeFlow preset 'missing'"):
            typeflow_gate.select_gates(names=(), categories=(), presets=("missing",), gates=())

    def test_root_cy_gate_expands_paths_without_shell_glob(self):
        gate = typeflow_gate.gate_map()["report-root-cy"]

        self.assertNotIn("*.cy", gate.command)
        self.assertTrue(any(part.endswith(".cy") for part in gate.command))

    def test_authoritative_annotation_gates_cover_all_return_sites(self):
        gates = typeflow_gate.gate_map()

        self.assertIn("--all-return-sites", gates["suggest-root-cy"].command)
        self.assertIn("--all-return-sites", gates["enforce-root-cy"].command)

    def test_strict_integration_report_gates_skip_unsafe_python_tests(self):
        gates = typeflow_gate.gate_map()

        self.assertIn("--skip-unsafe-python-tests", gates["integration-chunk-600"].command)
        self.assertIn("--skip-unsafe-python-tests", gates["report-integration-container-corpus"].command)
        self.assertIn("--skip-unsafe-python-tests", gates["enforce-integration-chunk-500"].command)
        self.assertIn("--skip-unsafe-python-tests", gates["apply-validate-integration-chunk-600"].command)
        self.assertNotIn("--skip-unsafe-python-tests", gates["report-optimization-cli-corpus"].command)

    def test_list_presets_includes_ci_inventory(self):
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            typeflow_gate.list_presets(typeflow_gate.default_presets())

        output = stdout.getvalue()
        self.assertIn("smoke\thir-coverage,unit-core,report-builtins,report-root-cy", output)
        self.assertIn(
            "smoke-plus\thir-coverage,unit-core,report-builtins,report-root-cy,report-optimization-cli-corpus,"
            "integration-chunk-0,integration-chunk-100,integration-chunk-200,integration-chunk-300,"
            "integration-chunk-400,integration-chunk-500,integration-chunk-600,integration-chunk-700,"
            "integration-chunk-800,integration-chunk-900,integration-chunk-1000,integration-chunk-1100,"
            "integration-chunk-1200",
            output,
        )
        self.assertIn(
            "integration-enforce\tenforce-integration-chunk-0,enforce-integration-chunk-100,"
            "enforce-integration-chunk-200,enforce-integration-chunk-300,enforce-integration-chunk-500,"
            "enforce-integration-chunk-700,enforce-integration-chunk-800,enforce-integration-chunk-1200",
            output,
        )
        self.assertIn(
            "integration-apply\tapply-validate-integration-chunk-400,apply-validate-integration-chunk-600,"
            "apply-validate-integration-chunk-900,apply-validate-integration-chunk-1000,"
            "apply-validate-integration-chunk-1100",
            output,
        )
        self.assertIn(
            "integration-corpus\treport-integration-class-assign-corpus,"
            "report-integration-container-corpus,report-integration-cref-corpus,"
            "report-integration-exception-corpus,report-integration-heap-lifecycle-corpus,"
            "report-integration-operator-overload-corpus,report-integration-reflection-corpus,"
            "report-integration-ref-uref-corpus,report-integration-scope-semantics-corpus,"
            "report-integration-sequence-iterator-corpus,report-integration-string-corpus,"
            "report-integration-vref-corpus",
            output,
        )
        self.assertIn("ci\tunit-core,hir-coverage", output)
        self.assertIn(
            "apply-validate-integration-chunk-400,apply-validate-integration-chunk-600,"
            "apply-validate-integration-chunk-900,apply-validate-integration-chunk-1000,"
            "apply-validate-integration-chunk-1100",
            output,
        )

    def test_dry_run_prints_commands_without_subprocess(self):
        gate = typeflow_gate.TypeFlowGate("sample", "unit", "Sample", ("python", "-V"))
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            status = typeflow_gate.run_gates((gate,), dry_run=True, keep_going=False)

        self.assertEqual(status, 0)
        self.assertIn("== sample [unit]", stdout.getvalue())
        self.assertIn("python -V", stdout.getvalue())

    def test_json_dry_run_reports_selected_commands(self):
        gate = typeflow_gate.TypeFlowGate("sample", "unit", "Sample", ("python", "-V"))
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            status = typeflow_gate.run_gates_json((gate,), dry_run=True, keep_going=False)

        payload = json.loads(stdout.getvalue())
        self.assertEqual(status, 0)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["gates"][0]["name"], "sample")
        self.assertIsNone(payload["gates"][0]["returncode"])
        self.assertTrue(payload["gates"][0]["skipped"])

    def test_json_run_captures_subprocess_output(self):
        gate = typeflow_gate.TypeFlowGate(
            "sample",
            "unit",
            "Sample",
            (sys.executable, "-c", "print('gate-ok')"),
        )
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            status = typeflow_gate.run_gates_json((gate,), dry_run=False, keep_going=False)

        payload = json.loads(stdout.getvalue())
        self.assertEqual(status, 0)
        self.assertEqual(payload["gates"][0]["returncode"], 0)
        self.assertIn("gate-ok", payload["gates"][0]["stdout"])

    def test_json_run_stops_on_failure_unless_keep_going(self):
        failing = typeflow_gate.TypeFlowGate("fail", "unit", "Fail", (sys.executable, "-c", "raise SystemExit(7)"))
        later = typeflow_gate.TypeFlowGate("later", "unit", "Later", (sys.executable, "-c", "print('later')"))
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            status = typeflow_gate.run_gates_json((failing, later), dry_run=False, keep_going=False)

        payload = json.loads(stdout.getvalue())
        self.assertEqual(status, 7)
        self.assertFalse(payload["ok"])
        self.assertEqual([gate["name"] for gate in payload["gates"]], ["fail"])

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            status = typeflow_gate.run_gates_json((failing, later), dry_run=False, keep_going=True)

        payload = json.loads(stdout.getvalue())
        self.assertEqual(status, 7)
        self.assertEqual([gate["name"] for gate in payload["gates"]], ["fail", "later"])


if __name__ == "__main__":
    unittest.main()
