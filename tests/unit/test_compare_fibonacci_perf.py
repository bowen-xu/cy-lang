import textwrap
import unittest

from tools.compare_fibonacci_perf import (
    assert_clean_fibonacci_hot_path,
    assert_direct_native_fibonacci_assembly,
    extract_ir_function,
    extract_assembly_function,
    fibonacci_hot_path_violations,
    inline_primitive_residual_symbols,
    ratio_limit_violation,
)


class CompareFibonacciPerfTests(unittest.TestCase):
    def test_extract_ir_function_isolates_requested_body(self):
        ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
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
              %next = sub i64 %n, 1
              %call = tail call i64 @fibonacci(i64 %next)
              ret i64 %call
            }
        """)

        assert_clean_fibonacci_hot_path(ir)

    def test_hot_path_violations_report_exception_and_primitive_residuals(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n, ptr %__cy_exc_state) {
            entry:
              %left = invoke i64 @fibonacci(i64 %n, ptr %__cy_exc_state)
                  to label %ok unwind label %landing
            ok:
              %flag = call i1 @call_exc_flag(ptr %__cy_exc_state)
              %sum = call i64 @"_add_int64_int64"(i64 %left, i64 1)
              ret i64 %sum
            landing:
              resume { ptr, i32 } zeroinitializer
            }
        """)

        violations = fibonacci_hot_path_violations(
            function_ir,
            primitive_symbols=frozenset({"_add_int64_int64"}),
        )

        self.assertTrue(any("__cy_exc_state" in item for item in violations))
        self.assertTrue(any("exception-state" in item for item in violations))
        self.assertTrue(any("invoke" in item for item in violations))
        self.assertTrue(any("primitive residual" in item for item in violations))
        self.assertTrue(any("plain call/tail call" in item for item in violations))

    def test_inline_primitive_residual_scan_uses_registry_symbols(self):
        function_ir = textwrap.dedent("""
            define i64 @fibonacci(i64 %n) {
            entry:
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
