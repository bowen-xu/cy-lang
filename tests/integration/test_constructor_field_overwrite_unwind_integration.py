"""Verify ownership and unwind behavior when replacing an initialized field in place inside a constructor."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_ROOT = Path(__file__).resolve().parents[2]


def _write(path: Path, source: str) -> None:
    _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")


def _assert_local(
    source: str, name: str, expected: int, *, expected_stderr: str = ""
) -> None:
    _, ir = compile_source(source)
    result = run_linked_main_result_isolated(ir, module_name=name)
    assert result.stderr == expected_stderr, result.stderr
    assert result.returncode == expected
    if not check_in_process_linker_capabilities().available:
        return
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        entry = directory / "main.cy"
        executable = directory / "program"
        _write(entry, source)
        build = subprocess.run(
            [
                sys.executable,
                "-m",
                "cyc.main",
                "build",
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
        run = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False
        )
        assert run.stderr == expected_stderr, run.stderr
        assert run.returncode == expected, run.stderr


def test_throwing_old_destructor_cleans_other_fields_once() -> None:
    _assert_local(
        """
        trace: int64 = 0
        class Item:
            value: int64
            def __init__(self, value: int64):
                self.value = value
            def __del__(self):
                global trace
                trace = trace * 10 + self.value
                if self.value == 1:
                    raise ValueError("old field")
        class Holder:
            previous: Item
            item: Item
            def __init__(self):
                self.previous = Item(2)
                self.item = Item(1)
                self.item = Item(3)
        def work() -> int64:
            try:
                holder = Holder()
            except ValueError:
                return 99
            return 0
        def main() -> int64:
            code = work()
            if code != 0:
                return code
            return trace
    """,
        "ctor_field_old_destructor",
        132,
        expected_stderr=(
            "Exception ignored in: Item.__del__\nValueError: old field\n"
        ),
    )


def test_new_constructor_exception_preserves_destroyed_state() -> None:
    _assert_local(
        """
        trace: int64 = 0
        class Item:
            value: int64
            def __init__(self, value: int64):
                self.value = value
                if value == 3:
                    raise ValueError("new field")
            def __del__(self):
                global trace
                trace = trace * 10 + self.value
        class Holder:
            previous: Item
            item: Item
            def __init__(self):
                self.previous = Item(2)
                self.item = Item(1)
                self.item = Item(3)
        def main() -> int64:
            try:
                holder = Holder()
            except ValueError:
                return trace
            return 99
    """,
        "ctor_field_new_constructor",
        12,
    )


def test_constructor_arguments_observe_old_field_before_replacement() -> None:
    _assert_local(
        """
        trace: int64 = 0
        class Item:
            value: int64
            def __init__(self, value: int64):
                self.value = value
            def __del__(self):
                global trace
                trace = trace * 10 + self.value
        class Holder:
            item: Item
            def __init__(self):
                self.item = Item(7)
                self.item = Item(self.item.value + 1)
        def use():
            holder = Holder()
        def main() -> int64:
            use()
            return trace
    """,
        "ctor_field_old_value",
        78,
    )


def test_split_object_throwing_old_destructor() -> None:
    expected_stderr = "Exception ignored in: Item.__del__\nValueError: old field\n"
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        _write(
            directory / "dep.cy",
            """
            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    if self.value == 1:
                        raise ValueError("old field")
            class Holder:
                item: Item
                def __init__(self):
                    self.item = Item(1)
                    self.item = Item(2)
        """,
        )
        entry = directory / "main.cy"
        _write(
            entry,
            """
            from dep import Holder
            def main() -> int64:
                try:
                    holder = Holder()
                except ValueError:
                    return 9
                return 42
        """,
        )
        ir = compile_file(
            str(entry), search_paths=[str(directory), str(_ROOT)], compiled={}
        )
        result = run_linked_main_result_isolated(ir, module_name="ctor_field_split")
        assert result.stderr == expected_stderr, result.stderr
        assert result.returncode == 42
        if not check_in_process_linker_capabilities().available:
            return
        executable = directory / "program"
        build = subprocess.run(
            [
                sys.executable,
                "-m",
                "cyc.main",
                "build",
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
        run = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False
        )
        assert run.stderr == expected_stderr, run.stderr
        assert run.returncode == 42, run.stderr


def test_branch_initialized_field_uses_runtime_flag() -> None:
    for branch, expected, expected_stderr in (
        ("True", 13, "Exception ignored in: Item.__del__\nValueError: old field\n"),
        ("False", 23, ""),
    ):
        source = f"""
            trace: int64 = 0
            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global trace
                    trace = trace * 10 + self.value
                    if self.value == 1:
                        raise ValueError("old field")
            class Holder:
                item: Item
                def __init__(self, first: bool):
                    if first:
                        self.item = Item(1)
                    else:
                        self.item = Item(2)
                    self.item = Item(3)
            def work():
                holder = Holder({branch})
            def main() -> int64:
                try:
                    work()
                except ValueError:
                    return 99
                return trace
        """
        _assert_local(
            source,
            f"ctor_field_conditional_{branch}",
            expected,
            expected_stderr=expected_stderr,
        )


def test_nested_destructor_failure_cleans_sibling_field() -> None:
    _assert_local(
        """
        trace: int64 = 0
        class Leaf:
            value: int64
            def __init__(self, value: int64):
                self.value = value
            def __del__(self):
                global trace
                trace = trace * 10 + self.value
                if self.value == 1:
                    raise ValueError("old leaf")
        class Item:
            first: Leaf
            leaf: Leaf
            def __init__(self, value: int64):
                self.first = Leaf(4)
                self.leaf = Leaf(value)
        class Holder:
            previous: Item
            item: Item
            def __init__(self):
                self.previous = Item(2)
                self.item = Item(1)
                self.item = Item(3)
        def work() -> int64:
            try:
                holder = Holder()
            except ValueError:
                return 99
            return 0
        def main() -> int64:
            code = work()
            if code != 0:
                return code
            if trace == 143424:
                return 42
            return trace % 97
    """,
        "ctor_nested_field_throw",
        42,
        expected_stderr=(
            "Exception ignored in: Leaf.__del__\nValueError: old leaf\n"
        ),
    )


def test_self_assignment_field_success_path() -> None:
    _assert_local(
        """
        trace: int64 = 0
        class Item:
            value: int64
            def __init__(self, value: int64):
                self.value = value
            def __del__(self):
                global trace
                trace = trace * 10 + self.value
        class Holder:
            item: Item
            def __init__(self):
                self.item = Item(7)
                self.item = self.item
        def use():
            holder = Holder()
        def main() -> int64:
            use()
            return trace
    """,
        "ctor_field_self_assign",
        77,
    )


def test_constructor_argument_failure_keeps_old_field_until_cleanup() -> None:
    _assert_local(
        """
        trace: int64 = 0
        def fail() -> int64:
            raise ValueError("argument")
        class Item:
            value: int64
            def __init__(self, value: int64):
                self.value = value
            def __del__(self):
                global trace
                trace = trace * 10 + self.value
        class Holder:
            previous: Item
            item: Item
            def __init__(self):
                self.previous = Item(2)
                self.item = Item(1)
                self.item = Item(fail())
        def main() -> int64:
            try:
                holder = Holder()
            except ValueError:
                return trace
            return 99
    """,
        "ctor_field_argument_failure",
        12,
    )

def test_caught_old_destructor_failure_can_reinitialize_field() -> None:
    _assert_local(
        """
        trace: int64 = 0
        class Item:
            value: int64
            def __init__(self, value: int64):
                self.value = value
            def __del__(self):
                global trace
                trace = trace * 10 + self.value
                if self.value == 1:
                    raise ValueError("old field")
        class Holder:
            item: Item
            def __init__(self):
                self.item = Item(1)
                try:
                    self.item = Item(2)
                except ValueError:
                    self.item = Item(3)
        def work():
            holder = Holder()
        def main() -> int64:
            work()
            return trace
    """,
        "ctor_catch_reinitialize",
        12,
        expected_stderr=(
            "Exception ignored in: Item.__del__\nValueError: old field\n"
        ),
    )


def test_reconstructed_field_preserves_self_reference_address() -> None:
    _assert_local(
        """
        class Item:
            value: int64
            address: ref[Item]
            def __init__(self, value: int64):
                self.value = value
                self.address = ref(self)
            def __del__(self):
                if self.value == 0:
                    raise ValueError("old field")
            def read(self) -> int64:
                return self.address().value
        class Holder:
            item: Item
            def __init__(self):
                self.item = Item(1)
                self.item = Item(2)
        def main() -> int64:
            holder = Holder()
            holder.item.value = 42
            return holder.item.read()
    """,
        "ctor_field_self_address",
        42,
    )
