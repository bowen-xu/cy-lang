"""Regression tests verifying that LLVM optimizations handle Fibonacci base branches."""

from __future__ import annotations

import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tools.compare_fibonacci_perf import (
    extract_ir_function,
    fibonacci_hot_path_violations,
)


ROOT = Path(__file__).resolve().parents[2]


class FibonacciBackendOptimizationTests(unittest.TestCase):
    """Verify that a stable hot path is produced without HIR source-form rewrites."""

    def test_llvm_optimization_forms_unsigned_base_case_at_all_gate_levels(
        self,
    ) -> None:
        source = ROOT / "benchmarks" / "fibonacci" / "fibonacci.cy"

        for opt_level in (1, 2, 3):
            with self.subTest(opt_level=opt_level):
                ir = compile_file(
                    str(source),
                    search_paths=[str(ROOT)],
                    compiled={},
                    opt_level=opt_level,
                )
                function_ir = extract_ir_function(ir, "fibonacci")

                self.assertEqual(
                    fibonacci_hot_path_violations(function_ir),
                    [],
                )


if __name__ == "__main__":
    unittest.main()
