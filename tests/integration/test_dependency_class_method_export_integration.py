"""Cross-module class methods should preserve call behavior consistent with single-module calls."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.main_dependencies import (
    _dependency_source_public_function_symbols,  # pyright: ignore[reportPrivateUsage]  # Verify dependency export boundary
)
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_CASES: dict[str, dict[str, str]] = {
    "protocols": {
        "dep.cy": """\
class Other:
    def __init__(self):
        pass
class Box:
    value: int64
    def __init__(self):
        self.value = 40
    def __assign__(self, other: cref[Other]):
        self.value = 1
    def __assign__(self, other: cref[Box]):
        self.value = other().value + 2
    def __len__(self) -> int64:
        return self.value
    def __getitem__(self, index: int64) -> int64:
        return self.value + index
    def __setitem__(self, index: int64, value: int64):
        self.value = value + index
    def __add__(self, other: int64) -> int64:
        return self.value + other
    def _internal(self) -> int64:
        return self.value
    def __custom__(self) -> int64:
        return self.value
    def _unused(self) -> int64:
        return 0
""",
        "main.cy": """\
from dep import Box, Other
def main() -> int64:
    source = Box()
    copied = source
    if len(copied) != 42:
        return 1
    if copied[0] != 42:
        return 2
    copied[0] = 42
    if copied + 0 != 42:
        return 3
    if copied._internal() != 42 or copied.__custom__() != 42:
        return 4
    return 42
""",
    },
    "iteration": {
        "dep.cy": """\
class Iter:
    value: int64
    def __init__(self):
        self.value = 0
    def __iter__(self) -> ref[Iter]:
        return ref(self)
    def __next__(self) -> int64:
        self.value = self.value + 1
        if self.value > 3:
            raise StopIteration
        return self.value
""",
        "main.cy": """\
from dep import Iter
def main() -> int64:
    values = Iter()
    total = 0
    for item in values:
        total = total + item
    return total + 36
""",
    },
    "inheritance": {
        "base.cy": """\
class Base:
    def __init__(self):
        pass
    def __getitem__(self, index: int64) -> int64:
        return index + 42
""",
        "child.cy": """\
from base import Base
class Derived(Base):
    def __init__(self):
        pass
""",
        "main.cy": """\
from base import Base
from child import Derived
def main() -> int64:
    item = Derived()
    return item[0]
""",
    },
    "private_helper": {
        "dep.cy": """\
def _hidden() -> int64:
    return 42
class Box:
    def __init__(self):
        pass
    def _internal(self) -> int64:
        return _hidden()
""",
        "main.cy": """\
from dep import Box
def main() -> int64:
    item = Box()
    return item._internal()
""",
    },
    "operators": {
        "dep.cy": """\
class Box:
    def __init__(self):
        pass
    def __sub__(self, other: int64) -> int64:
        return 42
    def __mul__(self, other: int64) -> int64:
        return 42
    def __div__(self, other: int64) -> int64:
        return 42
    def __truncdiv__(self, other: int64) -> int64:
        return 42
    def __mod__(self, other: int64) -> int64:
        return 42
    def __and__(self, other: int64) -> int64:
        return 42
    def __or__(self, other: int64) -> int64:
        return 42
    def __xor__(self, other: int64) -> int64:
        return 42
    def __lshift__(self, other: int64) -> int64:
        return 42
    def __rshift__(self, other: int64) -> int64:
        return 42
    def __eq__(self, other: int64) -> bool:
        return True
    def __ne__(self, other: int64) -> bool:
        return True
    def __lt__(self, other: int64) -> bool:
        return True
    def __le__(self, other: int64) -> bool:
        return True
    def __gt__(self, other: int64) -> bool:
        return True
    def __ge__(self, other: int64) -> bool:
        return True
""",
        "main.cy": """\
from dep import Box
def main() -> int64:
    box = Box()
    if box - 1 != 42:
        return 1
    if box * 1 != 42:
        return 1
    if box / 1 != 42:
        return 1
    if box // 1 != 42:
        return 1
    if box % 1 != 42:
        return 1
    if box & 1 != 42:
        return 1
    if box | 1 != 42:
        return 1
    if box ^ 1 != 42:
        return 1
    if box << 1 != 42:
        return 1
    if box >> 1 != 42:
        return 1
    if not box == 1:
        return 2
    if not box != 1:
        return 2
    if not box < 1:
        return 2
    if not box <= 1:
        return 2
    if not box > 1:
        return 2
    if not box >= 1:
        return 2
    return 42
""",
    },
}


class DependencyClassMethodExportTests(unittest.TestCase):
    """Separate compilation of source dependencies exports semantically accessible class methods."""

    def test_accessible_methods_with_separate_dependency_objects(self) -> None:
        for case, sources in _CASES.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                for name, content in sources.items():
                    _ = (directory / name).write_text(content, encoding="utf-8")
                entry = directory / "main.cy"
                for opt_level in (0, 2):
                    with self.subTest(opt_level=opt_level, backend="lljit"):
                        ir = compile_file(
                            str(entry),
                            search_paths=[str(directory), str(_ROOT)],
                            opt_level=opt_level,
                        )
                        result = run_linked_main_result_isolated(
                            ir, module_name=f"class_exports_{case}_{opt_level}"
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)
                    if not check_in_process_linker_capabilities().available:
                        continue
                    with self.subTest(opt_level=opt_level, backend="native"):
                        executable = directory / f"program-{opt_level}"
                        build = subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "cyc.main",
                                "build",
                                f"-O{opt_level}",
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
                        result = subprocess.run(
                            [str(executable)],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)

    def test_export_scanner_keeps_top_level_private_functions_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dependency = Path(tmp) / "dep.cy"
            _ = dependency.write_text(
                _CASES["protocols"]["dep.cy"]
                + "\n"
                + _CASES["private_helper"]["dep.cy"].split("class Box:")[0],
                encoding="utf-8",
            )
            symbols = _dependency_source_public_function_symbols(str(dependency))
            self.assertNotIn("_hidden", symbols)
            self.assertIn("Box___internal", symbols)
            self.assertIn("Box____custom__", symbols)
            self.assertIn("Box____assign____ov1", symbols)
            self.assertIn("Box____assign____ov2", symbols)
