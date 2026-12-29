"""Verify runtime cleanup integrity when throwing container hooks unwind past nothrow inits."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Final

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_SUCCESS: Final[int] = 42


class NothrowContainerOpsIntegrationTests(unittest.TestCase):
    """Verify throwing user hooks unwind properly alongside nothrow empty container inits."""

    def test_nothrow_empty_containers_clean_up_when_later_hooks_throw(self) -> None:
        source = """
key_inits: int64 = 0
key_copies: int64 = 0
key_destroys: int64 = 0

class TrackedKey:
    val: int64
    def __init__(self, v: int64):
        global key_inits
        if v < 0:
            raise ValueError("ctor throw")
        self.val = v
        key_inits = key_inits + 1
    def __assign__(self, other: cref[TrackedKey]):
        global key_copies
        if other().val == 99:
            raise ValueError("assign throw")
        self.val = other().val
        key_copies = key_copies + 1
    def __hash__(self) -> int64:
        if self.val == 88:
            raise ValueError("hash throw")
        return self.val % 10
    def __eq__(self, other: cref[TrackedKey]) -> bool:
        if self.val == 77 or other().val == 77:
            raise ValueError("eq throw")
        return self.val == other().val
    def __del__(self):
        global key_destroys
        key_destroys = key_destroys + 1

def run_throwing_sequence(mode: int64) -> int64:
    empty_l: list[TrackedKey] = []
    empty_d: dict[TrackedKey, int64] = {}
    empty_s: set[TrackedKey] = set[TrackedKey]()
    empty_str: str = str()

    empty_l.append(TrackedKey(1))
    empty_d[TrackedKey(2)] = 20
    empty_s.add(TrackedKey(3))

    if mode == 1:
        bad = TrackedKey(-1)
        return bad.val
    if mode == 2:
        k99 = TrackedKey(10)
        k99.val = 99
        empty_l.append(k99)
    if mode == 3:
        k88 = TrackedKey(88)
        empty_d[k88] = 1
    if mode == 4:
        base = TrackedKey(7)
        empty_s.add(base)
        probe = TrackedKey(7)
        probe.val = 77
        if empty_s.contains(probe):
            return 99
    return len(empty_l) + len(empty_d) + len(empty_s) + len(empty_str)

def main() -> int64:
    global key_inits, key_copies, key_destroys
    ok = run_throwing_sequence(0)
    if ok != 3 or key_inits + key_copies != key_destroys:
        return 1

    m: int64 = 1
    while m <= 4:
        key_inits = 0
        key_copies = 0
        key_destroys = 0
        caught: int64 = 0
        unused: int64 = 0
        try:
            unused = run_throwing_sequence(m)
        except ValueError:
            caught = 1
        if caught != 1 or key_inits + key_copies != key_destroys or unused != 0:
            return 10 + m
        m = m + 1

    return 42
"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            src_path = tmp_path / "nothrow_container_unwind.cy"
            _ = src_path.write_text(source, encoding="utf-8")

            for opt_level in (0, 2):
                with self.subTest(backend="lljit", opt_level=opt_level):
                    ir = compile_file(
                        str(src_path),
                        search_paths=[tmp_dir, str(_REPO_ROOT)],
                        compiled={},
                        opt_level=opt_level,
                    )
                    result = run_linked_main_result_isolated(
                        ir,
                        module_name=f"nothrow_container_unwind_o{opt_level}",
                        opt_level=opt_level,
                    )
                    self.assertEqual(result.returncode, _SUCCESS, result.stderr)

            if not check_in_process_linker_capabilities().available:
                return

            for opt_level in (0, 2):
                with self.subTest(backend="native", opt_level=opt_level):
                    bin_path = tmp_path / f"nothrow_container_unwind_o{opt_level}"
                    build = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "cyc.main",
                            "build",
                            "--force-build",
                            f"-O{opt_level}",
                            str(src_path),
                            "-o",
                            str(bin_path),
                        ],
                        cwd=_REPO_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(build.returncode, 0, build.stderr or build.stdout)
                    run = subprocess.run(
                        [str(bin_path)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(run.returncode, _SUCCESS, run.stderr)


if __name__ == "__main__":
    _ = unittest.main()
