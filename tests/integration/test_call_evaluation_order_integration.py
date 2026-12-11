"""Verify evaluation order of the call target, explicit arguments, unpacking snapshots, dynamic ``**dict``, and default values."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from cyc.hir.module_load_errors import ModuleLoadError
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_lljit_and_native(
    test: unittest.TestCase,
    source: str,
    *,
    name: str,
    expected: int,
    check_native: bool = False,
) -> None:
    """Verify call evaluation order under LLJIT (O0/O2) and optional native executables (O0/O2)."""

    _, ir = compile_source(source)
    for opt_level in (0, 2):
        result = run_linked_main_result_isolated(
            ir, module_name=f"{name}_o{opt_level}", opt_level=opt_level
        )
        test.assertFalse(result.stderr, f"LLJIT O{opt_level}: {result.stderr}")
        test.assertEqual(
            result.returncode,
            expected,
            f"LLJIT O{opt_level} returncode mismatch",
        )
    if not check_native:
        return
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{_REPO_ROOT}:{_REPO_ROOT / 'lljit' / 'src'}"
    with tempfile.TemporaryDirectory(prefix=f"cy_{name}_") as tmp_dir:
        src_path = Path(tmp_dir) / f"{name}.cy"
        src_path.write_text(source, encoding="utf-8")
        for opt_level in (0, 2):
            exe_path = Path(tmp_dir) / f"{name}_O{opt_level}"
            build = subprocess.run(
                [
                    str(_REPO_ROOT / "cy"),
                    "build",
                    str(src_path),
                    "-o",
                    str(exe_path),
                    f"-O{opt_level}",
                ],
                cwd=str(_REPO_ROOT),
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            test.assertEqual(
                build.returncode,
                0,
                f"native build O{opt_level} failed: {build.stdout}\n{build.stderr}",
            )
            proc = subprocess.run(
                [str(exe_path)],
                check=False,
                capture_output=True,
                text=True,
            )
            test.assertFalse(proc.stderr, f"native O{opt_level} stderr: {proc.stderr}")
            test.assertEqual(
                proc.returncode,
                expected,
                f"native O{opt_level} returncode mismatch",
            )


class CallEvaluationOrderIntegrationTests(unittest.TestCase):
    """Systematically cover call targets, arguments, * / ** unpacking snapshots, default values, and dynamic keyword validation."""

    def test_callee_evaluated_before_star_unpack(self) -> None:
        source = """
trace: int64 = 0

def add(a: int64, b: int64) -> int64:
    return a + b

def make_target() -> callable[[int64, int64], int64]:
    global trace
    trace = trace * 10 + 1
    return add

def make_args() -> tuple[int64, int64]:
    global trace
    trace = trace * 10 + 2
    return (3, 4)

def main() -> int64:
    s = make_target()(*make_args())
    if s == 7:
        return trace
    return 0
"""
        _run_lljit_and_native(
            self,
            source,
            name="callee_before_star_unpack",
            expected=12,
            check_native=True,
        )

    def test_interleaved_positional_star_and_empty_unpack_order(self) -> None:
        source = """
trace: int64 = 0

def mark(tag: int64) -> int64:
    global trace
    trace = trace * 10 + tag
    return tag

def duo() -> tuple[int64, int64]:
    global trace
    trace = trace * 10 + 2
    return (20, 21)

def empty():
    global trace
    trace = trace * 10 + 4
    return ()

def collect(a: int64, b: int64, c: int64, d: int64) -> int64:
    return a + b + c + d

def main() -> int64:
    total = collect(mark(1), *duo(), *empty(), mark(3))
    # Source order: mark(1)=1, duo()=2, empty()=4, mark(3)=3 -> trace == 1243
    if total == 45 and trace == 1243:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="interleaved_star_and_empty",
            expected=42,
            check_native=True,
        )

    def test_reverse_keywords_and_post_explicit_defaults(self) -> None:
        source = """
trace: int64 = 0

def mark(tag: int64) -> int64:
    global trace
    trace = trace * 10 + tag
    return tag

def compute(a: int64 = mark(1), b: int64 = mark(3), c: int64 = mark(4)) -> int64:
    return a * 100 + b * 10 + c

def main() -> int64:
    global trace
    r1 = compute(c=mark(6), b=mark(5), a=mark(2))
    t1 = trace
    trace = 0
    # Only b is passed explicitly -> mark(2) first, then omitted defaults a=mark(1), c=mark(4)
    r2 = compute(b=mark(2))
    t2 = trace
    if r1 == 256 and t1 == 652 and r2 == 124 and t2 == 214:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="reverse_kw_and_defaults",
            expected=42,
            check_native=True,
        )

    def test_keyword_before_star_unpack_preserves_source_order(self) -> None:
        source = """
trace: int64 = 0

def mark(tag: int64) -> int64:
    global trace
    trace = trace * 10 + tag
    return tag

def pair() -> tuple[int64]:
    global trace
    trace = trace * 10 + 1
    return (10,)

def target(a: int64, b: int64) -> int64:
    return a + b

def main() -> int64:
    res = target(b=mark(2), *pair())
    if res == 12 and trace == 21:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="kw_before_star_unpack",
            expected=42,
            check_native=True,
        )

    def test_dict_variable_kw_unpack_uses_runtime_snapshot_not_initializer(self) -> None:
        source = """
marks: int64 = 0

def mark(v: int64) -> int64:
    global marks
    marks = marks + 1
    return v

def consume(value: int64) -> int64:
    return value

def main() -> int64:
    options: dict[str, int64] = {"value": mark(42)}
    options["value"] = 99
    got = consume(**options)
    # mark(42) must run only once at options initialization; got must see updated 99
    if marks == 1 and got == 99:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="dict_var_kw_snapshot",
            expected=42,
            check_native=True,
        )

    def test_single_literal_duplicate_keys_evaluate_in_order_last_wins(self) -> None:
        source = """
trace: int64 = 0

def mark(tag: int64) -> int64:
    global trace
    trace = trace * 10 + tag
    return tag

def take(value: int64) -> int64:
    return value

def main() -> int64:
    got = take(**{"value": mark(1), "value": mark(4)})
    if got == 4 and trace == 14:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="single_literal_dup_keys",
            expected=42,
            check_native=True,
        )

    def test_cross_source_static_duplicate_keyword_is_rejected(self) -> None:
        with self.assertRaises(ModuleLoadError):
            compile_source("""
def take(value: int64) -> int64:
    return value

def main() -> int64:
    return take(value=1, **{"value": 2})
""")

    def test_dynamic_dict_unpack_evaluated_once_binds_defaults_and_empty(self) -> None:
        source = """
trace: int64 = 0

def mark(tag: int64) -> int64:
    global trace
    trace = trace * 10 + tag
    return tag

def make_pair() -> dict[str, int64]:
    global trace
    trace = trace * 10 + 1
    return {"a": 10, "b": 20}

def make_empty() -> dict[str, int64]:
    global trace
    trace = trace * 10 + 2
    return {}

def make_partial() -> dict[str, int64]:
    global trace
    trace = trace * 10 + 3
    return {"a": 7}

def zero() -> int64:
    return 5

def pair_fn(a: int64, b: int64) -> int64:
    return a + b

def with_defaults(a: int64 = mark(8), b: int64 = mark(9)) -> int64:
    return a * 10 + b

def main() -> int64:
    global trace
    r1 = pair_fn(**make_pair())
    t1 = trace
    trace = 0
    r2 = zero(**make_empty())
    t2 = trace
    trace = 0
    r3 = with_defaults(**make_partial())
    t3 = trace
    trace = 0
    r4 = with_defaults(**make_empty())
    t4 = trace
    # r1: make_pair runs once (t1==1), r1==30
    # r2: make_empty runs once (t2==2), r2==5
    # r3: make_partial runs once (3), a=7 skips mark(8), b evaluates mark(9) -> t3==39, r3==79
    # r4: make_empty runs once (2), a=mark(8), b=mark(9) -> t4==289, r4==89
    if (
        r1 == 30 and t1 == 1
        and r2 == 5 and t2 == 2
        and r3 == 79 and t3 == 39
        and r4 == 89 and t4 == 289
    ):
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="dynamic_dict_once_and_defaults",
            expected=42,
            check_native=True,
        )

    def test_dynamic_dict_unpack_raises_type_error_on_unknown_dup_or_missing(
        self,
    ) -> None:
        source = """
def target(a: int64, b: int64 = 10) -> int64:
    return a + b

def zero() -> int64:
    return 0

def main() -> int64:
    caught: int64 = 0
    d_unknown: dict[str, int64] = {"a": 1, "extra": 2}
    try:
        target(**d_unknown)
    except TypeError:
        caught = caught + 1

    d_zero_unknown: dict[str, int64] = {"extra": 2}
    try:
        zero(**d_zero_unknown)
    except TypeError:
        caught = caught + 1

    d_dup_explicit: dict[str, int64] = {"a": 2}
    try:
        target(a=1, **d_dup_explicit)
    except TypeError:
        caught = caught + 1

    d_missing: dict[str, int64] = {"b": 5}
    try:
        target(**d_missing)
    except TypeError:
        caught = caught + 1

    d1: dict[str, int64] = {"a": 1}
    d2: dict[str, int64] = {"a": 2}
    try:
        target(**d1, **d2)
    except TypeError:
        caught = caught + 1

    if caught == 5:
        return 42
    return caught
"""
        _run_lljit_and_native(
            self,
            source,
            name="dynamic_dict_type_errors",
            expected=42,
            check_native=True,
        )

    def test_method_receiver_and_constructor_argument_order(self) -> None:
        source = """
trace: int64 = 0

def mark(tag: int64) -> int64:
    global trace
    trace = trace * 10 + tag
    return tag

class Calc:
    base: int64
    def __init__(self, a: int64 = mark(1), b: int64 = mark(2)):
        self.base = a * 10 + b
    def combine(self, x: int64 = mark(5), y: int64 = mark(6)) -> int64:
        return self.base + x + y

def make_calc() -> Calc:
    global trace
    trace = trace * 10 + 3
    return Calc(b=mark(4))

def main() -> int64:
    # make_calc(): mark 3, then explicit b=mark(4), then default a=mark(1) -> base=14, trace=341
    # then .combine(y=mark(7)): explicit y=mark(7), then default x=mark(5) -> trace=34175, res=14+5+7=26
    res = make_calc().combine(y=mark(7))
    if res == 26 and trace == 34175:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="method_and_ctor_arg_order",
            expected=42,
            check_native=True,
        )


if __name__ == "__main__":
    unittest.main()
