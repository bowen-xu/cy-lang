"""Verify in-place lifetime of rebinding an already-bound local class."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_CASES = {
    "address_and_branch": """\
class Item:
    value: int64
    own: ref[Item]
    def __init__(self, value: int64):
        self.value = value
        self.own = ref(self)
    def __del__(self):
        pass
def run(flag: bool) -> int64:
    item = Item(1)
    alias = ref(item)
    if flag:
        item = Item(42)
    else:
        item = Item(43)
    if flag and alias().value != 42:
        return 1
    if not flag and alias().value != 43:
        return 2
    item.value = 41
    return item.own().value + 1
def main() -> int64:
    if run(True) != 42:
        return 3
    return run(False)
""",
    "constructor_failure": """\
destroyed: int64 = 0
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
        if value == 2:
            raise ValueError("new")
    def __del__(self):
        global destroyed
        destroyed = destroyed + self.value
def run() -> int64:
    item = Item(1)
    try:
        item = Item(2)
    except ValueError:
        return 40 + item.value
    return 99
def main() -> int64:
    result = run()
    if destroyed != 1:
        return 3
    return result
""",
    "constructor_failure_cleans_initialized_child": """\
children: int64 = 0
parents: int64 = 0
class Child:
    def __init__(self):
        pass
    def __del__(self):
        global children
        children = children + 1
class Parent:
    child: Child
    def __init__(self, fail: bool):
        self.child = Child()
        if fail:
            raise ValueError("new")
    def __del__(self):
        global parents
        parents = parents + 1
def run() -> int64:
    item = Parent(False)
    try:
        item = Parent(True)
    except ValueError:
        return 42
    return 99
def main() -> int64:
    result = run()
    if children != 2 or parents != 1:
        return children * 10 + parents
    return result
""",
    "old_destructor_failure": """\
constructed: int64 = 0
destroyed: int64 = 0
class Item:
    def __init__(self):
        global constructed
        constructed = constructed + 1
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
        raise ValueError("old")
def run() -> int64:
    item = Item()
    try:
        item = Item()
    except ValueError:
        return 99
    if constructed != 2 or destroyed != 1:
        return 1
    return 42
def main() -> int64:
    result = run()
    if constructed != 2 or destroyed != 2:
        return 2
    return result
""",
    "argument_failure": """\
constructed: int64 = 0
destroyed: int64 = 0
class Item:
    value: int64
    def __init__(self, value: int64):
        global constructed
        constructed = constructed + 1
        self.value = value
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
def fail() -> int64:
    raise ValueError("argument")
def run() -> int64:
    item = Item(42)
    try:
        item = Item(fail())
    except ValueError:
        if constructed != 1 or destroyed != 0:
            return 1
        return item.value
    return 99
def main() -> int64:
    result = run()
    if destroyed != 1:
        return 2
    return result
""",
    "uninitialized_branches_no_destructor": """\
class Item:
    value: int64
    own: ref[Item]
    def __init__(self, value: int64):
        self.value = value
        self.own = ref(self)
def run(flag: bool) -> int64:
    item: Item
    if flag:
        item = Item(1)
    else:
        item = Item(2)
    item.value = 42
    return item.own().value
def main() -> int64:
    if run(True) != 42:
        return 1
    return run(False)
""",
    "uninitialized_constructor_failure": """\
destroyed: int64 = 0
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
        raise ValueError("new")
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
def run() -> int64:
    item: Item
    try:
        item = Item(42)
    except ValueError:
        return 42
    return 99
def main() -> int64:
    result = run()
    if destroyed != 0:
        return 1
    return result
""",
    "never_initialized": """\
destroyed: int64 = 0
class Item:
    def __init__(self):
        pass
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
def run() -> int64:
    item: Item
    return 42
def main() -> int64:
    result = run()
    if destroyed != 0:
        return 1
    return result
""",
    "shallow_copy_keeps_existing_ownership_boundary": """\
class Resource:
    def __init__(self):
        pass
class Item:
    resource: ref[Resource]
    def __init__(self):
        self.resource = new Resource()
    def __del__(self):
        del self.resource
def run() -> int64:
    source = Item()
    target: Item
    target = source
    return 42
def main() -> int64:
    return run()
""",
    "reinitialize_after_failure": """\
destroyed: int64 = 0
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
        if value == 2:
            raise ValueError("new")
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
def run() -> int64:
    item = Item(1)
    try:
        item = Item(2)
    except ValueError:
        item = Item(42)
        if destroyed != 1:
            return 1
        return item.value
    return 99
def main() -> int64:
    result = run()
    if destroyed != 2:
        return 2
    return result
""",
}


class ClassLocalRedefinitionInplaceTests(unittest.TestCase):
    """Local reassignment executes in-place in the original slot and preserves the guard after failure."""

    def test_local_redefinition_lifecycle(self) -> None:
        for name, source in _CASES.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                entry = directory / "main.cy"
                _ = entry.write_text(textwrap.dedent(source), encoding="utf-8")
                for opt_level in (0, 2):
                    with self.subTest(backend="lljit", opt_level=opt_level):
                        ir = compile_file(
                            str(entry),
                            search_paths=[str(directory), str(_ROOT)],
                            opt_level=opt_level,
                        )
                        result = run_linked_main_result_isolated(
                            ir, module_name=f"local_inplace_{name}_{opt_level}"
                        )
                        expected_stderr = (
                            "Exception ignored in: Item.__del__\nValueError: old\n" * 2
                            if name == "old_destructor_failure"
                            else ""
                        )
                        self.assertEqual(result.stderr, expected_stderr)
                        self.assertEqual(result.returncode, 42, result.stderr)
                    if not check_in_process_linker_capabilities().available:
                        continue
                    with self.subTest(backend="native", opt_level=opt_level):
                        executable = directory / f"program-{opt_level}"
                        build = subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "cyc.main",
                                "build",
                                f"-O{opt_level}",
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
                        self.assertEqual(result.stderr, expected_stderr)
                        self.assertEqual(result.returncode, 42, result.stderr)
