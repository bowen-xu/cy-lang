import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

from cyc.compiler import compile_file
from cyc.optimization import optimize_ir, parse_optimization_level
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

    def test_primitive_integer_arithmetic_lowers_to_llvm_ops(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def math(x: int64, y: int64) -> int64:
                        return (x + y) * (x - y)

                    def main() -> int64:
                        return math(5, 3)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)

        math_ir = ir_function(ir, "math")
        self.assertIn(" add i64 ", math_ir)
        self.assertIn(" sub i64 ", math_ir)
        self.assertIn(" mul i64 ", math_ir)
        self.assertNotIn("_add_int64_int64", math_ir)
        self.assertNotIn("_sub_int64_int64", math_ir)
        self.assertNotIn("_mul_int64_int64", math_ir)

    def test_primitive_integer_division_lowers_to_float_div(self):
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

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)

        div_ir = ir_function(ir, "div")
        self.assertIn("fdiv double", div_ir)
        self.assertNotIn("_div_int64_int64", div_ir)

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
