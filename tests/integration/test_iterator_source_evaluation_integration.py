"""Single-evaluation and borrowing contracts for array and tuple iterator sources."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import CompileError, compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

CASES: dict[str, str] = {
    "rvalue": """
count: int64 = 0
def build() -> array[int64, 2]:
    global count
    count = count + 1
    return array[int64, 2]([20, 21])
def main() -> int64:
    global count
    it = iter(build())
    value = count
    for item in it:
        value = value + item
    return value
""",
    "lvalue_index": """
count: int64 = 0
def choose() -> int64:
    global count
    count = count + 1
    return 0
def main() -> int64:
    global count
    values: array[array[int64, 1], 1] = array[array[int64, 1], 1]([array[int64, 1]([1])])
    it = iter(values[choose()])
    values[0][0] = 41
    result = count
    for item in it:
        result = result + item
    return result
""",
    "ref": """
count: int64 = 0
def choose(values: ref[array[int64, 1]]) -> ref[array[int64, 1]]:
    global count
    count = count + 1
    return values
def main() -> int64:
    global count
    values: array[int64, 1] = array[int64, 1]([1])
    it = iter(choose(ref(values))())
    values[0] = 41
    result = count
    for item in it:
        result = result + item
    return result
""",
    "cref": """
count: int64 = 0
def choose(values: cref[array[int64, 1]]) -> cref[array[int64, 1]]:
    global count
    count = count + 1
    return values
def run(values: cref[array[int64, 1]]) -> int64:
    global count
    it = iter(choose(values))
    total = count
    for value in it:
        total = total + value
    return total
def main() -> int64:
    a: array[int64, 1] = array[int64, 1]([41])
    return run(a)
""",
    "conditional_exception": """
count: int64 = 0
def build() -> array[int64, 1]:
    global count
    count = count + 1
    if count > 1:
        raise ValueError
    return array[int64, 1]([41])
def main() -> int64:
    global count
    try:
        it = iter(build())
        result = count
        for item in it:
            result = result + item
        return result
    except ValueError:
        return 7
""",
    "first_exception": """
count: int64 = 0
def build() -> array[int64, 1]:
    global count
    count = count + 1
    raise ValueError
    return array[int64, 1]([41])
def main() -> int64:
    global count
    try:
        it = iter(build())
    except ValueError:
        return 41 + count
    return 9
""",
    "tuple": """
count: int64 = 0
def build() -> tuple[int64, int64]:
    global count
    count = count + 1
    return (20, 21)
def main() -> int64:
    global count
    it = iter(build())
    value = count
    for item in it:
        value = value + item
    return value
""",
    "callable": """
count: int64 = 0
def inc(x: int64) -> int64:
    return x + 1
def build() -> array[callable[[int64], int64], 1]:
    global count
    count = count + 1
    return array[callable[[int64], int64], 1]([inc])
def main() -> int64:
    global count
    it = iter(build())
    value = count
    for f in it:
        value = value + f(40)
    return value
""",
    "closure": """
def main() -> int64:
    base = 2
    values: array[callable[[int64], int64], 1] = array[callable[[int64], int64], 1]([lambda (x: int64): x + base])
    it = iter(values)
    result = 0
    for f in it:
        result = result + f(40)
    return result
""",
    "loop": """
count: int64 = 0
def build() -> array[int64, 1]:
    global count
    count = count + 1
    return array[int64, 1]([20])
def main() -> int64:
    global count
    total = 0
    for index in range(2):
        it = iter(build())
        for item in it:
            total = total + item
    return total + count
""",
    "exception_cleanup": """
count: int64 = 0
events: int64 = 0
class Guard:
    def __del__(self):
        global events
        events = events + 10
def build() -> array[int64, 1]:
    global count
    count = count + 1
    raise ValueError
    return array[int64, 1]([41])
def work() -> int64:
    global count
    guard = Guard()
    try:
        it = iter(build())
    except ValueError:
        return count
    return 9
def main() -> int64:
    global events
    result = work()
    return result + events + 31
""",
}


class IteratorSourceEvaluationIntegrationTests(unittest.TestCase):
    """Verify actual runtime execution of source side effects, exceptions, borrows, and temporaries."""

    def test_non_iterable_sources_remain_rejected(self) -> None:
        """Prevent plain scalars or scalar references from entering array iterator lowering."""
        statements = (
            "it = iter(42)",
            "value = 42\n    it = iter(ref(value)())",
            "value = 3.0\n    it = iter(value)",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "invalid.cy"
            for statement in statements:
                with self.subTest(statement=statement):
                    source = f"def main() -> int64:\n    {statement}\n    return 0\n"
                    _ = path.write_text(source, encoding="utf-8")
                    with self.assertRaisesRegex(
                        CompileError, "iter currently supports"
                    ):
                        _ = compile_file(str(path), search_paths=[tmpdir])

    def test_jit_and_native(self) -> None:
        """Each source is evaluated once, and stored iterators preserve existing pointer semantics."""
        with tempfile.TemporaryDirectory() as tmpdir:
            directory = Path(tmpdir)
            for name, source in CASES.items():
                with self.subTest(case=name):
                    path = directory / f"{name}.cy"
                    _ = path.write_text(source.lstrip(), encoding="utf-8")
                    ir = compile_file(
                        str(path),
                        search_paths=[tmpdir],
                    )
                    for level in (0, 2):
                        with self.subTest(backend="jit", level=level):
                            result = run_linked_main_result_isolated(
                                ir,
                                module_name=f"iterator_{name}_{level}",
                                opt_level=level,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)
                    if not check_in_process_linker_capabilities().available:
                        continue
                    ir_path = directory / f"{name}.ll"
                    _ = ir_path.write_text(ir, encoding="utf-8")
                    for level in (0, 2):
                        with self.subTest(backend="native", level=level):
                            obj = directory / f"{name}_{level}.o"
                            exe = directory / f"{name}_{level}"
                            script = """
import sys
from pathlib import Path
from cyc.support import emit_object, link_exe, link_support_into_module
level = int(sys.argv[4])
linked = link_support_into_module(Path(sys.argv[1]).read_text(encoding="utf-8"), opt_level=level)
emit_object(linked, sys.argv[2], opt_level=level)
link_exe(sys.argv[2], sys.argv[3])
"""
                            build = subprocess.run(
                                [
                                    sys.executable,
                                    "-c",
                                    script,
                                    str(ir_path),
                                    str(obj),
                                    str(exe),
                                    str(level),
                                ],
                                capture_output=True,
                                text=True,
                                check=False,
                            )
                            self.assertEqual(build.returncode, 0, build.stderr)
                            result = subprocess.run(
                                [str(exe)], capture_output=True, text=True, check=False
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)
