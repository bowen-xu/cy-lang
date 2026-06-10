import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

from cyc.compiler import compile_file
from cyc.optimization import assert_no_inline_primitive_calls, optimize_ir, parse_optimization_level
from tests.integration.ref_model_helpers import ir_function


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CY = os.path.join(ROOT, "cy")


class OptimizationCliTests(unittest.TestCase):
    def test_parse_optimization_levels(self):
        self.assertEqual(parse_optimization_level(None), 0)
        self.assertEqual(parse_optimization_level("-O0"), 0)
        self.assertEqual(parse_optimization_level("O1"), 1)
        self.assertEqual(parse_optimization_level("2"), 2)
        self.assertEqual(parse_optimization_level(3), 3)
        with self.assertRaises(ValueError):
            parse_optimization_level("-O9")

    def test_optimize_ir_runs_llvm_passes(self):
        ir = textwrap.dedent("""
            ; ModuleID = "opt"
            target triple = "arm64-apple-darwin"

            define i64 @main() {
            entry:
              %value = add i64 1, 2
              ret i64 %value
            }
        """)

        optimized = optimize_ir(ir, 3)

        self.assertIn("ret i64 3", optimized)
        self.assertNotIn("add i64 1, 2", optimized)

    def test_inline_primitive_call_checker_rejects_optimized_leak(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-leak"
            target triple = "arm64-apple-darwin"

            define i64 @main() {
            entry:
              %value = call i64 @"_add_int64_int64"(i64 1, i64 2)
              ret i64 %value
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "_add_int64_int64"):
            assert_no_inline_primitive_calls(ir, 3)

        assert_no_inline_primitive_calls(ir, 0)

    def test_compile_file_optimization_level_changes_ir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def add() -> int64:
                        return 1 + 2

                    def main() -> int64:
                        return add()
                """).lstrip())

            o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertNotEqual(o0, o3)
        self.assertIn("local_unnamed_addr", o3)

    def test_primitive_integer_arithmetic_uses_inline_grounded_builtins(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def math(x: int64, y: int64) -> int64:
                        return (x + y) * (x - y)

                    def main() -> int64:
                        return math(5, 3)
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i64 @"_add_int64_int64"', ir_o0)
        self.assertIn("alwaysinline", ir_o0)
        math_o0 = ir_function(ir_o0, "math")
        self.assertIn('call i64 @"_add_int64_int64"', math_o0)
        self.assertIn('call i64 @"_sub_int64_int64"', math_o0)
        self.assertIn('call i64 @"_mul_int64_int64"', math_o0)

        math_o3 = ir_function(ir_o3, "math")
        self.assertIn(" add i64 ", math_o3)
        self.assertIn(" sub i64 ", math_o3)
        self.assertIn(" mul i64 ", math_o3)
        self.assertNotIn("_add_int64_int64", math_o3)
        self.assertNotIn("_sub_int64_int64", math_o3)
        self.assertNotIn("_mul_int64_int64", math_o3)

    def test_primitive_integer_division_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def div(x: int64, y: int64) -> float64:
                        return x / y

                    def main() -> int64:
                        value: float64 = div(7, 2)
                        if value > 3.4 and value < 3.6:
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal double @"_div_int64_int64"', ir_o0)
        div_o0 = ir_function(ir_o0, "div")
        self.assertIn('call double @"_div_int64_int64"', div_o0)

        div_o3 = ir_function(ir_o3, "div")
        self.assertIn("fdiv double", div_o3)
        self.assertNotIn("_div_int64_int64", div_o3)

    def test_float_arithmetic_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def elapsed(start: float64, end: float64) -> float64:
                        return end - start

                    def main() -> int64:
                        value: float64 = elapsed(1.25, 3.5)
                        if value > 2.0 and value < 3.0:
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal double @"_sub_float64_float64"', ir_o0)
        elapsed_o0 = ir_function(ir_o0, "elapsed")
        self.assertIn('call double @"_sub_float64_float64"', elapsed_o0)

        elapsed_o3 = ir_function(ir_o3, "elapsed")
        self.assertIn("fsub double", elapsed_o3)
        self.assertNotIn("_sub_float64_float64", elapsed_o3)

    def test_integer_modulo_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def rem(x: int64, y: int64) -> int64:
                        return x % y

                    def urem(x: uint64, y: uint64) -> uint64:
                        return x % y

                    def main() -> int64:
                        print(rem(17, 5))
                        return 0
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i64 @"_mod_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_mod_uint64_uint64"', ir_o0)
        rem_o0 = ir_function(ir_o0, "rem")
        urem_o0 = ir_function(ir_o0, "urem")
        self.assertIn('call i64 @"_mod_int64_int64"', rem_o0)
        self.assertIn('call i64 @"_mod_uint64_uint64"', urem_o0)

        rem_o3 = ir_function(ir_o3, "rem")
        urem_o3 = ir_function(ir_o3, "urem")
        self.assertIn("srem i64", rem_o3)
        self.assertIn("urem i64", urem_o3)
        self.assertNotIn("_mod_int64_int64", rem_o3)
        self.assertNotIn("_mod_uint64_uint64", urem_o3)

    def test_primitive_comparison_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def less(x: int64, y: int64) -> bool:
                        return x < y

                    def unsigned_ge(x: uint64, y: uint64) -> bool:
                        return x >= y

                    def float_ne(x: float64, y: float64) -> bool:
                        return x != y

                    def main() -> int64:
                        if less(1, 2) and unsigned_ge(3, 2) and float_ne(1.0, 2.0):
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i1 @"_lt_int64_int64"', ir_o0)
        self.assertIn('define internal i1 @"_ge_uint64_uint64"', ir_o0)
        self.assertIn('define internal i1 @"_ne_float64_float64"', ir_o0)

        less_o0 = ir_function(ir_o0, "less")
        unsigned_ge_o0 = ir_function(ir_o0, "unsigned_ge")
        float_ne_o0 = ir_function(ir_o0, "float_ne")
        self.assertIn('call i1 @"_lt_int64_int64"', less_o0)
        self.assertIn('call i1 @"_ge_uint64_uint64"', unsigned_ge_o0)
        self.assertIn('call i1 @"_ne_float64_float64"', float_ne_o0)

        less_o3 = ir_function(ir_o3, "less")
        unsigned_ge_o3 = ir_function(ir_o3, "unsigned_ge")
        float_ne_o3 = ir_function(ir_o3, "float_ne")
        self.assertIn("icmp slt i64", less_o3)
        self.assertIn("icmp uge i64", unsigned_ge_o3)
        self.assertIn("fcmp one double", float_ne_o3)
        self.assertNotIn("_lt_int64_int64", less_o3)
        self.assertNotIn("_ge_uint64_uint64", unsigned_ge_o3)
        self.assertNotIn("_ne_float64_float64", float_ne_o3)

    def test_primitive_bitwise_and_shift_use_inline_grounded_builtins(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def mask(x: int64, y: int64) -> int64:
                        return (x & y) | (x ^ y)

                    def shifted(x: uint64, n: uint64) -> uint64:
                        return (x << n) >> n

                    def main() -> int64:
                        if mask(6, 3) == 7 and shifted(8, 1) == 8:
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i64 @"_and_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_or_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_xor_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_shl_uint64_uint64"', ir_o0)
        self.assertIn('define internal i64 @"_shr_uint64_uint64"', ir_o0)

        mask_o0 = ir_function(ir_o0, "mask")
        shifted_o0 = ir_function(ir_o0, "shifted")
        self.assertIn('call i64 @"_and_int64_int64"', mask_o0)
        self.assertIn('call i64 @"_or_int64_int64"', mask_o0)
        self.assertIn('call i64 @"_xor_int64_int64"', mask_o0)
        self.assertIn('call i64 @"_shl_uint64_uint64"', shifted_o0)
        self.assertIn('call i64 @"_shr_uint64_uint64"', shifted_o0)

        mask_o3 = ir_function(ir_o3, "mask")
        shifted_o3 = ir_function(ir_o3, "shifted")
        self.assertIn("or i64", mask_o3)
        self.assertIn("lshr i64", shifted_o3)
        self.assertNotIn("_and_int64_int64", mask_o3)
        self.assertNotIn("_or_int64_int64", mask_o3)
        self.assertNotIn("_xor_int64_int64", mask_o3)
        self.assertNotIn("_shl_uint64_uint64", shifted_o3)
        self.assertNotIn("_shr_uint64_uint64", shifted_o3)

    def test_primitive_conversions_emit_signedness_correct_llvm_ops(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def widen_signed(x: int8) -> int64:
                        y: int64 = x
                        return y

                    def widen_unsigned(x: uint8) -> uint64:
                        y: uint64 = x
                        return y

                    def signed_to_float(x: int32) -> float64:
                        y: float64 = x
                        return y

                    def widen_float(x: float32) -> float64:
                        y: float64 = x
                        return y

                    def main() -> int64:
                        return widen_signed(-1)
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        widen_signed_o0 = ir_function(ir_o0, "widen_signed")
        widen_unsigned_o0 = ir_function(ir_o0, "widen_unsigned")
        signed_to_float_o0 = ir_function(ir_o0, "signed_to_float")
        widen_float_o0 = ir_function(ir_o0, "widen_float")

        self.assertIn("sext i8", widen_signed_o0)
        self.assertIn("zext i8", widen_unsigned_o0)
        self.assertIn("sitofp i32", signed_to_float_o0)
        self.assertNotIn("uitofp i32", signed_to_float_o0)
        self.assertIn("fpext float", widen_float_o0)
        assert_no_inline_primitive_calls(ir_o3, 3)

    def test_cli_accepts_optimization_for_run_ir_and_build(self):
        source = textwrap.dedent("""
            def main() -> int64:
                print(42)
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)

            run_result = subprocess.run(
                [CY, "run", "-O3", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            ir_result = subprocess.run(
                [CY, "ir", "-O3", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            build_result = subprocess.run(
                [CY, "build", "-O3", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            exe_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertIn("42", run_result.stdout)
        self.assertIn("define", ir_result.stdout)
        self.assertIn("Built:", build_result.stdout)
        self.assertIn("42", exe_result.stdout)


if __name__ == "__main__":
    unittest.main()
