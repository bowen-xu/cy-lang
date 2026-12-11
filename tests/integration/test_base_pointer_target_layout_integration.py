"""Verify that multiple-inheritance base-views use the target LLVM field layout."""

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


def _verify(source: str, dependency: str, *, base_module: str | None = None) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        entry = directory / "main.cy"
        _ = entry.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        _ = (directory / "dep.cy").write_text(
            textwrap.dedent(dependency).lstrip(), encoding="utf-8"
        )
        if base_module is not None:
            _ = (directory / "base.cy").write_text(
                textwrap.dedent(base_module).lstrip(), encoding="utf-8"
            )
        ir = compile_file(str(entry), search_paths=[str(directory), str(_ROOT)])
        for level in (0, 2):
            result = run_linked_main_result_isolated(
                ir, module_name=f"base_target_layout_o{level}", opt_level=level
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


def test_padded_secondary_base_across_module_and_dynamic_call() -> None:
    _verify(
        """
        from dep import Derived, Formatter, Impl
        def main() -> int64:
            formatter = Impl()
            item = Derived()
            return vref[Formatter](formatter).format(item)
        """,
        """
        class Left:
            flag: bool
        class Base:
            value: int64
            @const
            def read(self) -> int64:
                return self.value
        class Derived(Left, Base):
            def __init__(self):
                self.flag = True
                self.value = 40
        class Formatter(Protocol):
            @interface
            def format(self, x: cref[Base]) -> int64: ...
        class Impl(Formatter):
            def __init__(self):
                pass
            def format(self, x: cref[Base]) -> int64:
                return x.read() + 2
        """,
    )


def test_fieldless_trailing_base_view() -> None:
    _verify(
        """
        from dep import Derived, Formatter, Impl
        def main() -> int64:
            formatter = Impl()
            item = Derived()
            return vref[Formatter](formatter).format(item)
        """,
        """
        class Left:
            value: int64
        class Empty:
            @const
            def answer(self) -> int64:
                return 42
        class Derived(Left, Empty):
            def __init__(self):
                self.value = 1
        class Formatter(Protocol):
            @interface
            def format(self, x: cref[Empty]) -> int64: ...
        class Impl(Formatter):
            def __init__(self):
                pass
            def format(self, x: cref[Empty]) -> int64:
                return x.answer()
        """,
    )


def test_transitively_imported_secondary_base() -> None:
    _verify(
        """
        from dep import Derived, Formatter, Impl
        def main() -> int64:
            formatter = Impl()
            item = Derived()
            return vref[Formatter](formatter).format(item)
        """,
        """
        from base import Left, Base
        class Derived(Left, Base):
            def __init__(self):
                self.flag = True
                self.value = 40
        class Formatter(Protocol):
            @interface
            def format(self, x: cref[Base]) -> int64: ...
        class Impl(Formatter):
            def __init__(self):
                pass
            def format(self, x: cref[Base]) -> int64:
                return x.read() + 2
        """,
        base_module="""
        class Left:
            flag: bool
        class Base:
            value: int64
            @const
            def read(self) -> int64:
                return self.value
        """,
    )
