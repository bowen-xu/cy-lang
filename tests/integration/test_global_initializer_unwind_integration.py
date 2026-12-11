"""Verify exception cleanup during actual evaluation of module global initializers."""

from __future__ import annotations

import re
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Protocol, cast

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.lljit_loader import load_lljit
from cyc.main_dependencies import (
    _prepare_dependency_source_for_optimization,  # pyright: ignore[reportPrivateUsage] # Exercise the production dependency module preparation path.
)

_ROOT = Path(__file__).resolve().parents[2]
_PREFIX = """\
order: int64 = 0
hits: int64 = 0
entered: int64 = 0
class Guard:
    def __init__(self, value: int64):
        self.value = value
    def __del__(self):
        global order
        order = order * 10 + self.value
def explode() -> int64:
    global hits
    hits = hits + 1
    raise ValueError("failed")
class Box:
    def __init__(self, value: int64 = explode()):
        global entered
        entered = entered + 1
        self.value = value
    def __del__(self):
        global order
        order = 99
first: Guard = Guard(1)
second: Guard = Guard(2)
"""
_OBSERVER = """\
def probe_stub():
    raise ValueError("stub")
def test_init() -> int64:
    try:
        probe_stub()
    except ValueError:
        if hits == 1 and entered == EXPECTED_ENTERED:
            return order
        return 98
    return SUCCESS_RESULT
def main() -> int64:
    return 0
"""
_NATIVE_CHILD = """\
import sys
from pathlib import Path
from cyc.support import compile_to_exe
ir = Path(sys.argv[2]).read_text(encoding="utf-8")
compile_to_exe(sys.argv[1], sys.argv[3], main_ir=ir, opt_level=int(sys.argv[4]))
"""
_CHILD = """\
import sys
from pathlib import Path
from cyc.lljit_loader import load_lljit
from cyc.support import link_support_into_module
ir = Path(sys.argv[1]).read_text(encoding="utf-8")
level = int(sys.argv[2])
linked = link_support_into_module(ir, opt_level=level)
result = load_lljit().run_ir(linked, opt_level=level, module_name="global_initializer_cleanup", entry_symbol="test_init", require_eh=True)
raise SystemExit(int(result) % 256)
"""


class _IrLinker(Protocol):
    def link_ir_modules(
        self,
        main_ir: str,
        dependency_irs: list[str],
        *,
        opt_level: int,
        module_name: str,
    ) -> str: ...


class GlobalInitializerUnwindTests(unittest.TestCase):
    """Clean up already-initialized globals in reverse order when a subsequent initializer raises."""

    def test_throwing_default_argument_cleans_prior_globals(self) -> None:
        source = _PREFIX + "third: Box = Box()\n" + _OBSERVER
        self._check_program(source.replace("EXPECTED_ENTERED", "0"), expected=21)

    def test_throwing_explicit_argument_cleans_prior_globals(self) -> None:
        source = _PREFIX + "third: Box = Box(explode())\n" + _OBSERVER
        self._check_program(source.replace("EXPECTED_ENTERED", "0"), expected=21)

    def test_failed_global_assignment_does_not_destroy_incomplete_value(self) -> None:
        prefix = _PREFIX.replace(
            "        order = 99\n", "        order = order * 10 + 2\n"
        ).replace(
            "first: Guard = Guard(1)\nsecond: Guard = Guard(2)\n",
            "    def __assign__(self, other: cref[Box]):\n"
            + "        global hits\n        hits = hits + 1\n"
            + '        raise ValueError("assign")\n'
            + "first: Guard = Guard(1)\na: Box = Box(2)\nb: Box = a\n",
        )
        source = prefix + _OBSERVER
        self._check_program(source.replace("EXPECTED_ENTERED", "1"), expected=21)

    def test_temporary_argument_is_cleaned_before_globals(self) -> None:
        prefix = _PREFIX.replace(
            "class Box:\n",
            "class Temp:\n"
            + "    def __init__(self):\n        pass\n"
            + "    def __del__(self):\n        global order\n"
            + "        order = order * 10 + 3\nclass Box:\n",
        ).replace(
            "def __init__(self, value: int64 = explode()):",
            "def __init__(self, item: Temp, value: int64 = explode()):",
        )
        observer = _OBSERVER.replace(
            "            return order",
            "            if order == 321:\n                return 42",
        )
        source = prefix + "third: Box = Box(Temp())\n" + observer
        self._check_program(source.replace("EXPECTED_ENTERED", "0"), expected=42)

    def test_constructor_failure_cleans_only_completed_globals(self) -> None:
        source = _PREFIX.replace('    raise ValueError("failed")', "    return 40")
        source = source.replace(
            "        self.value = value\n    def __del__(self):\n        global order\n        order = 99",
            '        self.value = value\n        raise ValueError("ctor")\n'
            + "    def __del__(self):\n        global order\n        order = 99",
        )
        source += "third: Box = Box()\n" + _OBSERVER
        self._check_program(source.replace("EXPECTED_ENTERED", "1"), expected=21)

    def test_explicit_literal_skips_default_and_initializes_normally(self) -> None:
        observer = _OBSERVER.replace(
            "    return SUCCESS_RESULT",
            "    if hits == 0 and order == 0:\n"
            + "        return third.value + 2\n    return 97",
        )
        source = _PREFIX + "third: Box = Box(40)\n" + observer
        self._check_program(source.replace("EXPECTED_ENTERED", "0"), expected=42)

    def test_empty_argument_initializer_does_not_corrupt_globals(self) -> None:
        empty = "class Empty:\n    def __init__(self):\n        pass\n"
        observer = _OBSERVER.replace(
            "    return SUCCESS_RESULT",
            "    if hits == 0 and order == 0:\n"
            + "        return first.value + second.value + 39\n    return 97",
        )
        source = _PREFIX + empty + "third: Empty = Empty()\n" + observer
        self._check_program(source.replace("EXPECTED_ENTERED", "0"), expected=42)

    def test_implicit_operator_exception_cleans_prior_globals(self) -> None:
        failing = """\
class Fails:
    def __init__(self):
        pass
    def __add__(self, other: int64) -> int64:
        global hits
        hits = hits + 1
        raise ValueError("operator")
operand: Fails = Fails()
result: int64 = operand + 1
"""
        source = _PREFIX + failing + _OBSERVER
        self._check_program(source.replace("EXPECTED_ENTERED", "0"), expected=21)

    def test_throwing_destructor_matches_existing_explicit_argument_path(self) -> None:
        prefix = _PREFIX.replace(
            "        order = order * 10 + self.value\n",
            "        order = order * 10 + self.value\n"
            + '        if self.value == 2:\n            raise TypeError("destructor")\n',
        )
        source = prefix + "third: Box = Box()\n" + _OBSERVER
        # Destructor exceptions during module global init rollback report Python unraisable errors to stderr,
        # while remaining globals still clean up in reverse order and preserve the original ValueError.
        self._check_program(
            source.replace("EXPECTED_ENTERED", "0"),
            expected=21,
            expected_stderr=(
                "Exception ignored in: Guard.__del__\nTypeError: destructor\n"
            ),
        )

    def test_imported_module_initializer_uses_same_rollback(self) -> None:
        dependency = _PREFIX + "third: Box = Box()\n"
        main = "from dep import order, hits, entered\n" + _OBSERVER
        self._check_program(
            main.replace("EXPECTED_ENTERED", "0"), expected=21, dependency=dependency
        )

    def _check_program(
        self,
        source: str,
        *,
        expected: int,
        dependency: str | None = None,
        expected_stderr: str | None = None,
    ) -> None:
        source = source.replace("SUCCESS_RESULT", "99")
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            entry = directory / "main.cy"
            _ = entry.write_text(source, encoding="utf-8")
            if dependency is not None:
                _ = (directory / "dep.cy").write_text(dependency, encoding="utf-8")
            ir = compile_file(
                str(entry),
                search_paths=[directory_name, str(_ROOT)],
                compiled={},
                opt_level=0,
                externalize_imported_dependencies=dependency is not None,
            )
            dependency_ir = ""
            init_symbol = "__cy_module_init"
            if dependency is not None:
                dependency_path = directory / "dep.cy"
                dependency_ir = compile_file(
                    str(dependency_path),
                    search_paths=[directory_name, str(_ROOT)],
                    compiled={},
                    opt_level=0,
                    externalize_imported_dependencies=True,
                )
                dependency_ir = _prepare_dependency_source_for_optimization(
                    dependency_ir,
                    source_path=str(dependency_path),
                    module_name="dep",
                    qualify_public_functions=True,
                )
                # Explicitly invoke the dependency init function so exceptions can be caught in the observer.
                for registration in ("ctors", "dtors"):
                    dependency_ir, removed = re.subn(
                        rf"(?m)^@llvm\.global_{registration} = .*\n", "", dependency_ir
                    )
                    self.assertEqual(removed, 1)
                init_symbol = "__cy_module_dep_init"
                ir += f"\ndeclare void @{init_symbol}()\n"
            # Redirect only the stub inside the observer so Cy catch can verify module init exceptions.
            ir, replacements = re.subn(
                r'\b(invoke|call) void @"?probe_stub"?\(',
                rf"\1 void @{init_symbol}(",
                ir,
            )
            self.assertEqual(replacements, 1)
            if dependency is not None:
                linker = cast(_IrLinker, cast(object, load_lljit()))
                ir = linker.link_ir_modules(
                    ir,
                    [dependency_ir],
                    opt_level=0,
                    module_name="global_init_dependency",
                )
            ir_path = directory / "probe.ll"
            _ = ir_path.write_text(ir, encoding="utf-8")
            for level in (0, 2):
                with self.subTest(backend="lljit", level=level):
                    result = subprocess.run(
                        [sys.executable, "-c", _CHILD, str(ir_path), str(level)],
                        cwd=_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode, expected, result.stderr)
                    if expected_stderr is not None:
                        self.assertEqual(result.stderr, expected_stderr)
                if not check_in_process_linker_capabilities().available:
                    continue
                with self.subTest(backend="native", level=level):
                    native_ir, old_main = re.subn(
                        r'define\s+i64\s+@(?:"main"|main)\(',
                        'define i64 @"unused_main"(',
                        ir,
                        count=1,
                    )
                    native_ir, new_main = re.subn(
                        r'define\s+i64\s+@(?:"test_init"|test_init)\(',
                        'define i64 @"main"(',
                        native_ir,
                        count=1,
                    )
                    self.assertEqual((old_main, new_main), (1, 1))
                    executable = directory / f"probe_{level}"
                    native_ir_path = directory / f"native_{level}.ll"
                    _ = native_ir_path.write_text(native_ir, encoding="utf-8")
                    compilation = subprocess.run(
                        [
                            sys.executable,
                            "-c",
                            _NATIVE_CHILD,
                            str(entry),
                            str(native_ir_path),
                            str(executable),
                            str(level),
                        ],
                        cwd=_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(compilation.returncode, 0, compilation.stderr)
                    result = subprocess.run(
                        [str(executable)], capture_output=True, text=True, check=False
                    )
                    self.assertEqual(result.returncode, expected, result.stderr)
                    if expected_stderr is not None:
                        self.assertEqual(result.stderr, expected_stderr)
