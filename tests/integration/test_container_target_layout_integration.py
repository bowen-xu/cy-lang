"""Verify that container elements are stored and copied using their actual target ABI stride."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]


def _verify_program(source: str, *, dependency: str | None = None) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        entry = directory / "main.cy"
        _ = entry.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        if dependency is not None:
            _ = (directory / "dep.cy").write_text(
                textwrap.dedent(dependency).lstrip(), encoding="utf-8"
            )
        ir = compile_file(str(entry), search_paths=[str(directory), str(_ROOT)])
        for level in (0, 2):
            result = run_linked_main_result_isolated(
                ir, module_name=f"container_target_layout_o{level}", opt_level=level
            )
            assert result.returncode == 42, result.stderr
            if not check_in_process_linker_capabilities().available:
                continue
            executable = directory / f"program_o{level}"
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
            assert build.returncode == 0, build.stderr
            native = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            assert native.returncode == 42, native.stderr


def test_nested_list_return_copy_slice_and_concat() -> None:
    _verify_program(
        """
        from dep import values
        def main() -> int64:
            items = values()
            copied = items
            sliced = copied[1:2]
            joined = sliced + copied
            if items[0][1][1] != 42 or joined[0][1][1] != 21:
                return 1
            if joined[1][1][1] != 42 or joined[2][1][1] != 21:
                return 2
            return 42
        """,
        dependency="""
        def values() -> list[tuple[bool, tuple[bool, int64]]]:
            return [(True, (False, 42)), (False, (True, 21))]
        """,
    )


def test_dictionary_padded_values_copy_independently() -> None:
    _verify_program("""
        def main() -> int64:
            values: dict[int64, tuple[bool, int64]] = {1: (True, 42), 2: (False, 21)}
            copied = values
            copied[1] = (False, 99)
            if values[1][1] != 42 or values[2][1] != 21:
                return 1
            if copied[1][1] != 99 or copied[2][1] != 21:
                return 2
            return 42
    """)


def test_dictionary_and_set_padded_class_keys() -> None:
    _verify_program("""
        class Key:
            flag: bool
            value: int64
            def __init__(self, flag: bool, value: int64):
                self.flag = flag
                self.value = value
            def __hash__(self) -> int64:
                return self.value
            def __eq__(self, other: cref[Key]) -> bool:
                return self.flag == other.flag and self.value == other.value
        def main() -> int64:
            items: dict[Key, int64] = {Key(True, 10): 3, Key(False, 20): 4}
            seen: set[Key] = {Key(True, 10), Key(False, 20)}
            copied_items = items
            copied_seen = seen
            if copied_items[Key(True, 10)] != 3 or copied_items[Key(False, 20)] != 4:
                return 1
            if Key(True, 10) not in copied_seen or Key(False, 20) not in copied_seen:
                return 2
            return 42
    """)
