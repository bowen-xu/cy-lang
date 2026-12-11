"""Verify that dependency objects retain exportable globals and module lifecycle hooks before optimization."""

from __future__ import annotations

import pickle
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file, compile_prepared_dependency_ir
from cyc.profiler import CompilerProfileConfig, CompilerProfiler
from tests.llvm_ir_assertions import extract_ir_function

_ROOT = Path(__file__).resolve().parents[2]


class DependencyPreoptimizationIntegrationTests(unittest.TestCase):
    """Determine linkage visibility for globals and lifecycle hooks before optimizing dependencies."""

    def test_optimized_dependency_exports_global_and_preserves_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            _ = (directory / "dep.cy").write_text(
                """\
unused: int64 = 10
counter: int64 = 0
class Record:
    def __init__(self):
        global counter
        counter = counter + 20
    def __del__(self):
        global counter
        counter = counter + 100
record: Record = Record()
def bump() -> int64:
    global counter
    counter = counter + 2
    return counter
""",
                encoding="utf-8",
            )
            entry = directory / "main.cy"
            _ = entry.write_text(
                """\
from dep import unused, counter, bump
def main() -> int64:
    if counter != 20:
        return 1
    if bump() != 22 or counter != 22:
        return 2
    return unused + counter + 10
""",
                encoding="utf-8",
            )
            for level in range(4):
                if not check_in_process_linker_capabilities().available:
                    self.skipTest("缺少进程内链接能力")
                with self.subTest(level=level, backend="native"):
                    executable = directory / f"program-{level}"
                    build = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "cyc.main",
                            "build",
                            f"-O{level}",
                            "--dependency-source-imports",
                            str(entry),
                            "-o",
                            str(executable),
                        ],
                        cwd=_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(build.returncode, 0, build.stderr)
                    execution = subprocess.run(
                        [str(executable)], capture_output=True, text=True, check=False
                    )
                    self.assertEqual(execution.returncode, 42, execution.stderr)

    def test_prepared_ir_is_optimized_at_requested_level(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            entry = directory / "main.cy"
            _ = entry.write_text(
                "def main() -> int64:\n    return 42\n", encoding="utf-8"
            )
            profiler = CompilerProfiler(
                command="compile",
                filepath=str(entry),
                opt_level=2,
                config=CompilerProfileConfig(
                    enabled=True, output_dir=str(directory / "profile"), snapshots="off"
                ),
            )

            def prepare(ir: str) -> str:
                return (
                    ir
                    + "\ndefine i64 @prepared(i64 %x) { %v = add i64 %x, 0\n ret i64 %v }\n"
                )

            result = compile_prepared_dependency_ir(
                str(entry),
                opt_level=2,
                profiler=profiler,
                prepare_ir_for_optimization=prepare,
            )
            self.assertNotIn("add i64", extract_ir_function(result, "prepared"))
            names = [stage["name"] for stage in profiler.stages]
            self.assertLess(names.index("llvm.prepare"), names.index("llvm.optimize"))
            optimized = next(
                stage for stage in profiler.stages if stage["name"] == "llvm.optimize"
            )
            self.assertEqual(optimized["meta"], {"opt_level": 2})
            self.assertTrue(
                any(
                    event["name"] == "compile.cache_bypass" for event in profiler.events
                )
            )

    def test_preparation_failure_does_not_mutate_shared_compilation_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            _ = (directory / "dep.cy").write_text(
                "def value() -> int64:\n    return 21\n", encoding="utf-8"
            )
            entry = directory / "main.cy"
            _ = entry.write_text(
                "import dep as first\nfrom dep import value\n"
                + "def main() -> int64:\n    return first.value() + value()\n",
                encoding="utf-8",
            )
            compiled: dict[str, object] = {}
            search_paths = [temporary, str(_ROOT)]
            ordinary = compile_file(
                str(entry), search_paths=search_paths, compiled=compiled, opt_level=2
            )
            before = {key: pickle.dumps(value) for key, value in compiled.items()}

            def fail(_ir: str) -> str:
                raise RuntimeError("preparation failed")

            with self.assertRaisesRegex(RuntimeError, "preparation failed"):
                _ = compile_prepared_dependency_ir(
                    str(entry),
                    search_paths=search_paths,
                    opt_level=2,
                    prepare_ir_for_optimization=fail,
                )
            self.assertEqual(
                {key: pickle.dumps(value) for key, value in compiled.items()}, before
            )
            again = compile_file(
                str(entry), search_paths=search_paths, compiled=compiled, opt_level=2
            )
            self.assertEqual(again, ordinary)

            first = compile_prepared_dependency_ir(
                str(entry),
                search_paths=search_paths,
                opt_level=2,
                prepare_ir_for_optimization=lambda ir: (
                    ir + "\n@first_marker = global i64 1\n"
                ),
            )
            second = compile_prepared_dependency_ir(
                str(entry),
                search_paths=search_paths,
                opt_level=2,
                prepare_ir_for_optimization=lambda ir: (
                    ir + "\n@second_marker = global i64 2\n"
                ),
            )
            self.assertIn("first_marker", first)
            self.assertNotIn("second_marker", first)
            self.assertIn("second_marker", second)
            self.assertNotIn("first_marker", second)
            self.assertEqual(
                {key: pickle.dumps(value) for key, value in compiled.items()}, before
            )
