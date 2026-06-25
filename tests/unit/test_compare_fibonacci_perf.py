import io
import contextlib
import json
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from tools.compare_fibonacci_perf import (
    assert_clean_fibonacci_hot_path,
    assert_clean_fibonacci_ir_module,
    assert_direct_native_fibonacci_assembly,
    build_performance_summary,
    extract_ir_function,
    extract_assembly_function,
    fibonacci_base_case_shape_violations,
    fibonacci_hot_path_check_summary,
    fibonacci_hot_path_violations,
    fibonacci_ir_guard_summary,
    inline_primitive_o0_body_summary,
    inline_primitive_residual_symbols,
    main as compare_fibonacci_main,
    ratio_limit_violation,
    run_fibonacci_guards,
)


class CompareFibonacciPerfTests(unittest.TestCase):
    def _fake_cpp_exe(self, tmp: str | Path) -> Path:
        path = Path(tmp) / "fibonacci_cpp"
        path.write_text("# fake executable for mocked benchmark samples\n", encoding="utf-8")
        return path

    def test_extract_ir_function_isolates_requested_body(self):
        ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
              %next = sub i64 %n, 1
              %call = tail call i64 @fibonacci(i64 %next)
              ret i64 %call
            }

            define i64 @main() personality ptr @__cy_personality_v0 {
            entry:
              %value = invoke i64 @print(i64 1)
                  to label %ok unwind label %landing
            ok:
              ret i64 0
            landing:
              resume { ptr, i32 } zeroinitializer
            }
        """)

        function_ir = extract_ir_function(ir, "fibonacci")

        self.assertIn("define i64 @fibonacci", function_ir)
        self.assertIn("tail call i64 @fibonacci", function_ir)
        self.assertNotIn("personality", function_ir)
        self.assertNotIn("invoke", function_ir)

    def test_clean_fibonacci_hot_path_accepts_plain_recursive_call(self):
        ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp ult i64 %n, 2
              %next = sub i64 %n, 1
              %call = tail call i64 @fibonacci(i64 %next)
              ret i64 %call
            }
        """)

        assert_clean_fibonacci_hot_path(ir)

    def test_clean_fibonacci_ir_module_rejects_module_level_inline_primitive_residual(self):
        ir = textwrap.dedent("""
            ; ModuleID = "fibonacci-residual"
            target triple = "arm64-apple-darwin"

            declare i64 @"_add_int64_int64"(i64, i64)

            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
              %call = tail call i64 @fibonacci(i64 %n)
              ret i64 %call
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "Inline primitive declaration survived.*_add_int64_int64"):
            assert_clean_fibonacci_ir_module(ir, 3)

    def test_clean_fibonacci_ir_module_allows_clean_module(self):
        ir = textwrap.dedent("""
            ; ModuleID = "fibonacci-clean"
            target triple = "arm64-apple-darwin"

            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
              %call = tail call i64 @fibonacci(i64 %n)
              ret i64 %call
            }
        """)

        assert_clean_fibonacci_ir_module(ir, 3)

    def test_fibonacci_ir_guard_summary_reports_hot_path_and_primitive_checks(self):
        ir = textwrap.dedent("""
            ; ModuleID = "fibonacci-clean"
            target triple = "arm64-apple-darwin"

            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
              %call = tail call i64 @fibonacci(i64 %n)
              ret i64 %call
            }
        """)

        with mock.patch("tools.compare_fibonacci_perf.inline_primitive_symbols", return_value=frozenset({"_add_int64_int64"})):
            summary = fibonacci_ir_guard_summary(ir, 3)

        self.assertEqual(
            summary,
            {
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
                "inline_primitive_symbol_count": 1,
            },
        )

    def test_inline_primitive_o0_body_summary_requires_internal_alwaysinline_body(self):
        ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %next = call i64 @"_sub_int64_int64"(i64 %n, i64 1)
              ret i64 %next
            }

            define internal i64 @"_sub_int64_int64"(i64 %lhs, i64 %rhs) alwaysinline nounwind readnone {
            entry:
              %result = sub i64 %lhs, %rhs
              ret i64 %result
            }
        """)

        summary = inline_primitive_o0_body_summary(ir, frozenset({"_sub_int64_int64"}))

        self.assertEqual(
            summary,
            {
                "inline_body_module": True,
                "inline_primitive_symbol_count": 1,
                "used_inline_primitive_no_invoke": True,
                "used_inline_primitive_required_attrs": True,
                "used_inline_primitive_symbol_count": 1,
                "used_inline_primitive_symbols": ["_sub_int64_int64"],
            },
        )

    def test_inline_primitive_o0_body_summary_rejects_invoke_callsite(self):
        ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) personality i8* null {
            entry:
              %next = invoke i64 @"_sub_int64_int64"(i64 %n, i64 1)
                      to label %ok unwind label %bad
            ok:
              ret i64 %next
            bad:
              unreachable
            }

            define internal i64 @"_sub_int64_int64"(i64 %lhs, i64 %rhs) alwaysinline nounwind readnone {
            entry:
              %result = sub i64 %lhs, %rhs
              ret i64 %result
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "used invoke instead of direct call.*_sub_int64_int64"):
            inline_primitive_o0_body_summary(ir, frozenset({"_sub_int64_int64"}))

    def test_inline_primitive_o0_body_summary_requires_nounwind_readnone_attrs(self):
        ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %next = call i64 @"_sub_int64_int64"(i64 %n, i64 1)
              ret i64 %next
            }

            define internal i64 @"_sub_int64_int64"(i64 %lhs, i64 %rhs) alwaysinline {
            entry:
              %result = sub i64 %lhs, %rhs
              ret i64 %result
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "missing required attrs.*_sub_int64_int64"):
            inline_primitive_o0_body_summary(ir, frozenset({"_sub_int64_int64"}))

    def test_inline_primitive_o0_body_summary_rejects_external_declaration(self):
        ir = textwrap.dedent("""
            declare i64 @"_sub_int64_int64"(i64, i64)

            define i64 @fibonacci(i64 %n) {
            entry:
              %next = call i64 @"_sub_int64_int64"(i64 %n, i64 1)
              ret i64 %next
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "external declaration survived O0 IR"):
            inline_primitive_o0_body_summary(ir, frozenset({"_sub_int64_int64"}))

    def test_hot_path_violations_report_exception_and_primitive_residuals(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n, ptr %__cy_legacy_exc_state) {
            entry:
              %left = invoke i64 @fibonacci(i64 %n, ptr %__cy_legacy_exc_state)
                  to label %ok unwind label %landing
            ok:
              %flag = call i1 @call_exc_flag(ptr %__cy_legacy_exc_state)
              %sum = call i64 @"_add_int64_int64"(i64 %left, i64 1)
              %old_base = icmp slt i64 %n.tr9, 2
              call void @cy_throw(ptr %throw_exc_obj)
              ret i64 %sum
            landing:
              resume { ptr, i32 } zeroinitializer
            }
        """)

        violations = fibonacci_hot_path_violations(
            function_ir,
            primitive_symbols=frozenset({"_add_int64_int64"}),
        )

        self.assertTrue(any("__cy_legacy_exc_state" in item for item in violations))
        self.assertTrue(any("exception-state" in item for item in violations))
        self.assertTrue(any("invoke" in item for item in violations))
        self.assertTrue(any("throw object" in item for item in violations))
        self.assertTrue(any("primitive residual" in item for item in violations))
        self.assertTrue(any("unsigned n < 2" in item for item in violations))
        self.assertTrue(any("signed n.tr < 2" in item for item in violations))
        self.assertTrue(any("plain call/tail call" in item for item in violations))

    def test_hot_path_check_summary_reports_structured_details(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n, ptr %__cy_legacy_exc_state) {
            entry:
              %left = invoke i64 @fibonacci(i64 %n, ptr %__cy_legacy_exc_state)
                  to label %ok unwind label %landing
            ok:
              %flag = call i1 @call_exc_flag(ptr %__cy_legacy_exc_state)
              %sum = call i64 @"_add_int64_int64"(i64 %left, i64 1)
              %old_base = icmp slt i64 %n.tr9, 2
              call void @cy_throw(ptr %throw_exc_obj)
              ret i64 %sum
            landing:
              resume { ptr, i32 } zeroinitializer
            }
        """)

        summary = fibonacci_hot_path_check_summary(
            function_ir,
            primitive_symbols=frozenset({"_add_int64_int64"}),
        )

        self.assertFalse(summary["has_clean_signature"])
        self.assertFalse(summary["has_no_explicit_exception_state_traffic"])
        self.assertFalse(summary["has_no_invoke"])
        self.assertFalse(summary["has_no_throw_object_construction"])
        self.assertFalse(summary["has_no_inline_primitive_residuals"])
        self.assertEqual(["_add_int64_int64"], summary["inline_primitive_residual_symbols"])
        self.assertFalse(summary["has_unsigned_base_case"])
        self.assertFalse(summary["has_no_signed_loop_base_case"])
        self.assertFalse(summary["has_plain_recursive_call"])

    def test_fibonacci_base_case_shape_accepts_unsigned_exit(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
              %call = tail call i64 @fibonacci(i64 %n)
              ret i64 %call
            }
        """)

        self.assertEqual(fibonacci_base_case_shape_violations(function_ir), [])

    def test_fibonacci_base_case_shape_rejects_missing_unsigned_exit(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp eq i64 %n, 0
              %call = tail call i64 @fibonacci(i64 %n)
              ret i64 %call
            }
        """)

        violations = fibonacci_base_case_shape_violations(function_ir)

        self.assertEqual(violations, ["fibonacci optimized base case is not an unsigned n < 2 exit"])

    def test_fibonacci_base_case_shape_rejects_signed_loop_compare(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
            loop:
              %old_base = icmp slt i64 %n.tr9, 2
              %call = tail call i64 @fibonacci(i64 %n)
              ret i64 %call
            }
        """)

        violations = fibonacci_base_case_shape_violations(function_ir)

        self.assertEqual(violations, ["fibonacci loop still contains signed n.tr < 2 base-case compare"])

    def test_inline_primitive_residual_scan_uses_registry_symbols(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
              %next = call i64 @"_xor_uint64_uint8"(i64 %n, i8 1)
              %call = tail call i64 @fibonacci(i64 %next)
              ret i64 %call
            }
        """)

        leaked = inline_primitive_residual_symbols(
            function_ir,
            frozenset({"_add_int64_int64", "_xor_uint64_uint8"}),
        )

        self.assertEqual(leaked, ["_xor_uint64_uint8"])

    def test_inline_primitive_residual_scan_handles_quoted_global_names(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
              %base = icmp samesign ult i64 %n, 2
              %next = call i64 @"_xor.uint64.uint8"(i64 %n, i8 1)
              %call = tail call i64 @fibonacci(i64 %next)
              ret i64 %call
            }
        """)

        leaked = inline_primitive_residual_symbols(
            function_ir,
            frozenset({"_xor.uint64.uint8"}),
        )

        self.assertEqual(leaked, ["_xor.uint64.uint8"])

    def test_ratio_limit_violation_reports_threshold_failure(self):
        self.assertIsNone(ratio_limit_violation(1.05, None))
        self.assertIsNone(ratio_limit_violation(1.05, 1.10))

        violation = ratio_limit_violation(1.25, 1.10)

        self.assertEqual(violation, "Cy/C++ best ratio 1.250x exceeds max allowed 1.100x")

    def test_ratio_limit_requires_positive_threshold(self):
        with self.assertRaisesRegex(ValueError, "--max-ratio must be positive"):
            ratio_limit_violation(1.0, 0)

    def test_build_performance_summary_reports_gate_state(self):
        summary = build_performance_summary(
            cpp_samples=[1.0, 1.2, 1.4],
            cy_samples=[1.1, 1.5, 1.7],
            cy_opt="-O3",
            max_ratio=1.15,
        )

        self.assertEqual(summary["cpp"]["opt"], "-O2")
        self.assertEqual(summary["cy"]["opt"], "-O3")
        self.assertEqual(summary["cpp"]["best_seconds"], 1.0)
        self.assertEqual(summary["cy"]["best_seconds"], 1.1)
        self.assertEqual(summary["cpp"]["median_seconds"], 1.2)
        self.assertEqual(summary["cy"]["median_seconds"], 1.5)
        self.assertEqual(summary["ratio"]["cy_best_over_cpp_best"], 1.1)
        self.assertTrue(summary["ratio"]["passed"])
        self.assertIsNone(summary["ratio"]["violation"])
        self.assertEqual(summary["guards"], {})

    def test_build_performance_summary_includes_guard_status(self):
        guards = {
            "ir": {
                "opt": "-O3",
                "skipped": False,
                "skip_reason": None,
                "passed": True,
                "checks": {
                    "hot_path": True,
                    "inline_primitive_module": True,
                    "inline_primitive_symbol_count": 1798,
                },
            },
            "native": {
                "opt": "-O3",
                "platform": "Linux",
                "skipped": True,
                "skip_reason": "non-darwin",
                "passed": False,
            },
        }

        summary = build_performance_summary(
            cpp_samples=[1.0],
            cy_samples=[0.9],
            cy_opt="-O3",
            max_ratio=1.25,
            guards=guards,
        )

        self.assertEqual(summary["guards"], guards)

    def test_run_fibonacci_guards_runs_ir_and_skips_native_on_non_darwin(self):
        with (
            mock.patch("tools.compare_fibonacci_perf.platform.system", return_value="Linux"),
            mock.patch("tools.compare_fibonacci_perf._run_o0_inline_body_guard") as run_o0_guard,
            mock.patch("tools.compare_fibonacci_perf._run_ir_guard") as run_ir_guard,
            mock.patch("tools.compare_fibonacci_perf._run_native_guard") as run_native_guard,
        ):
            guards = run_fibonacci_guards(
                ir_guard_opt="-O3",
                extra_ir_guard_opts=["-O1", "-O2"],
                skip_ir_guard=False,
                skip_native_guard=False,
            )

        run_o0_guard.assert_called_once_with()
        self.assertEqual(run_ir_guard.call_args_list, [mock.call("-O3"), mock.call("-O1"), mock.call("-O2")])
        run_native_guard.assert_not_called()
        self.assertEqual(
            guards["ir_o0"],
            {
                "opt": "-O0",
                "skipped": False,
                "skip_reason": None,
                "passed": True,
                "checks": run_o0_guard.return_value,
            },
        )
        self.assertEqual(
            guards["ir"],
            {
                "opt": "-O3",
                "skipped": False,
                "skip_reason": None,
                "passed": True,
                "checks": run_ir_guard.return_value,
            },
        )
        self.assertEqual(
            guards["ir_extra"],
            [
                {
                    "opt": "-O1",
                    "skipped": False,
                    "skip_reason": None,
                    "passed": True,
                    "checks": run_ir_guard.return_value,
                },
                {
                    "opt": "-O2",
                    "skipped": False,
                    "skip_reason": None,
                    "passed": True,
                    "checks": run_ir_guard.return_value,
                },
            ],
        )
        self.assertEqual(guards["native"]["skip_reason"], "non-darwin")

    def test_run_fibonacci_guards_records_disabled_ir_guard(self):
        with (
            mock.patch("tools.compare_fibonacci_perf.platform.system", return_value="Darwin"),
            mock.patch("tools.compare_fibonacci_perf._run_o0_inline_body_guard") as run_o0_guard,
            mock.patch("tools.compare_fibonacci_perf._run_ir_guard") as run_ir_guard,
            mock.patch("tools.compare_fibonacci_perf._run_native_guard") as run_native_guard,
        ):
            guards = run_fibonacci_guards(
                ir_guard_opt="-O3",
                extra_ir_guard_opts=["-O1"],
                skip_ir_guard=True,
                skip_native_guard=True,
            )

        run_o0_guard.assert_not_called()
        run_ir_guard.assert_not_called()
        run_native_guard.assert_not_called()
        self.assertEqual(
            guards["ir_o0"],
            {
                "opt": "-O0",
                "skipped": True,
                "skip_reason": "disabled",
                "passed": False,
                "checks": {},
            },
        )
        self.assertEqual(
            guards["ir"],
            {
                "opt": "-O3",
                "skipped": True,
                "skip_reason": "disabled",
                "passed": False,
                "checks": {},
            },
        )
        self.assertEqual(guards["ir_extra"], [])
        self.assertEqual(guards["native"]["skip_reason"], "disabled")

    def test_cli_max_ratio_returns_nonzero_when_threshold_is_exceeded(self):
        with tempfile.TemporaryDirectory(prefix="cy-fibonacci-cpp-test-") as tmp:
            cpp_exe = self._fake_cpp_exe(tmp)
            argv = [
                "compare_fibonacci_perf.py",
                "--runs",
                "1",
                "--skip-ir-guard",
                "--skip-native-guard",
                "--max-ratio",
                "1.10",
                "--cpp-exe",
                str(cpp_exe),
            ]
            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                mock.patch("sys.argv", argv),
                mock.patch("tools.compare_fibonacci_perf._run"),
                mock.patch(
                    "tools.compare_fibonacci_perf._samples",
                    side_effect=([1.0], [1.25]),
                ),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                exit_code = compare_fibonacci_main()

        self.assertEqual(exit_code, 1)
        self.assertIn("Cy/C++ best ratio: 1.250x", stdout.getvalue())
        self.assertIn("Cy/C++ best ratio 1.250x exceeds max allowed 1.100x", stderr.getvalue())

    def test_cli_writes_summary_json_even_when_ratio_gate_fails(self):
        with tempfile.TemporaryDirectory(prefix="cy-fibonacci-summary-test-") as tmp:
            summary_path = Path(tmp) / "summary.json"
            cpp_exe = self._fake_cpp_exe(tmp)
            argv = [
                "compare_fibonacci_perf.py",
                "--runs",
                "1",
                "--skip-ir-guard",
                "--skip-native-guard",
                "--max-ratio",
                "1.10",
                "--cpp-exe",
                str(cpp_exe),
                "--summary-json",
                str(summary_path),
            ]
            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                mock.patch("sys.argv", argv),
                mock.patch("tools.compare_fibonacci_perf._run"),
                mock.patch(
                    "tools.compare_fibonacci_perf._samples",
                    side_effect=([1.0], [1.25]),
                ),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                exit_code = compare_fibonacci_main()

            data = json.loads(summary_path.read_text(encoding="utf-8"))

        self.assertEqual(exit_code, 1)
        self.assertEqual(data["cpp"]["samples"], [1.0])
        self.assertEqual(data["cy"]["samples"], [1.25])
        self.assertEqual(data["ratio"]["cy_best_over_cpp_best"], 1.25)
        self.assertFalse(data["ratio"]["passed"])
        self.assertEqual(
            data["ratio"]["violation"],
            "Cy/C++ best ratio 1.250x exceeds max allowed 1.100x",
        )
        self.assertTrue(data["guards"]["ir"]["skipped"])
        self.assertEqual(data["guards"]["ir"]["skip_reason"], "disabled")

    def test_extract_assembly_function_isolates_requested_body(self):
        assembly = textwrap.dedent("""
            _fibonacci:
            0000000100000000\tbl\t_fibonacci
            0000000100000004\tret
            _main:
            0000000100000008\tblr\tx8
            000000010000000c\tret
        """)

        function_asm = extract_assembly_function(assembly, "fibonacci")

        self.assertIn("bl\t_fibonacci", function_asm)
        self.assertNotIn("_main:", function_asm)
        self.assertNotIn("blr", function_asm)

    def test_native_fibonacci_assembly_accepts_arm_direct_call(self):
        function_asm = textwrap.dedent("""
            _fibonacci:
            0000000100000000\tbl\t_fibonacci
            0000000100000004\tret
        """)

        assert_direct_native_fibonacci_assembly(function_asm)

    def test_native_fibonacci_assembly_accepts_x86_direct_call(self):
        function_asm = textwrap.dedent("""
            _fibonacci:
            0000000100000000\tcallq\t_fibonacci
            0000000100000005\tretq
        """)

        assert_direct_native_fibonacci_assembly(function_asm)

    def test_native_fibonacci_assembly_rejects_indirect_arm_call(self):
        function_asm = textwrap.dedent("""
            _fibonacci:
            0000000100000000\tblr\tx8
            0000000100000004\tret
        """)

        with self.assertRaisesRegex(RuntimeError, "does not contain direct recursive call"):
            assert_direct_native_fibonacci_assembly(function_asm)

    def test_native_fibonacci_assembly_rejects_indirect_x86_call(self):
        function_asm = textwrap.dedent("""
            _fibonacci:
            0000000100000000\tcallq\t*%rax
            0000000100000002\tretq
        """)

        with self.assertRaisesRegex(RuntimeError, "does not contain direct recursive call"):
            assert_direct_native_fibonacci_assembly(function_asm)


if __name__ == "__main__":
    unittest.main()
