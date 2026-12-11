"""Verify array temporary ownership transfer from an assignment transaction to the target slot."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_CASES = {
    "cy-array-staging-nested": """
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def __del__(self):
        if self.value == 0:
            raise ValueError("item")
def work() -> int64:
    a: array[array[list[Item], 1], 1] = array[array[list[Item], 1], 1]([array[list[Item], 1]([[Item(1)]])])
    b: array[array[list[Item], 1], 1] = array[array[list[Item], 1], 1]([array[list[Item], 1]([[Item(42)]])])
    a = b
    b[0][0][0].value = 8
    return a[0][0][0].value
def main() -> int64:
    return work()
    """,
    "cy-array-staging-alias": """
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def __del__(self):
        if self.value == 0:
            raise ValueError("item")
def work() -> int64:
    a: array[list[Item], 1] = array[list[Item], 1]([[Item(1)]])
    b: array[list[Item], 1] = array[list[Item], 1]([[Item(42)]])
    a = b
    b[0][0].value = 8
    return a[0][0].value
def main() -> int64:
    return work()
    """,
    "cy-array-staging-branch-loop": """
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def __del__(self):
        if self.value == 0:
            raise ValueError("item")
def work() -> int64:
    a: array[list[Item], 1] = array[list[Item], 1]([[Item(1)]])
    b: array[list[Item], 1] = array[list[Item], 1]([[Item(42)]])
    i = 0
    while i < 3:
        if i == 1:
            a = a
        else:
            a = b
        i = i + 1
    return a[0][0].value
def main() -> int64:
    return work()
    """,
    "cy-array-staging-throws": """
armed: bool = False
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def __del__(self):
        global armed
        if armed and self.value == 0:
            armed = False
            raise ValueError("item")
def work() -> int64:
    global armed
    a: array[list[Item], 1] = array[list[Item], 1]([[Item(0)]])
    b: array[list[Item], 1] = array[list[Item], 1]([[Item(42)]])
    armed = True
    try:
        a = b
    except ValueError:
        return 9
    return a[0][0].value
def main() -> int64:
    return work()
    """,
}


def _count_list_owners(ir: str) -> str:
    """Record actual runtime list creations and destructions while checking the original program result."""
    assert ir.count("define i64 @main()") == 1
    assert "call ptr @cy_list_create(" in ir
    assert "call void @cy_list_free(" in ir
    ir = ir.replace("define i64 @main()", "define i64 @cy_user_main()", 1)
    ir = ir.replace("call ptr @cy_list_create(", "call ptr @count_create(")
    ir = ir.replace("call void @cy_list_free(", "call void @count_free(")
    return (
        ir
        + """
@create_count = internal global i64 0
@free_count = internal global i64 0
define internal ptr @count_create(i64 %size) {
 %old = load i64, ptr @create_count
 %next = add i64 %old, 1
 store i64 %next, ptr @create_count
 %result = call ptr @cy_list_create(i64 %size)
 ret ptr %result
}
define internal void @count_free(ptr %list) {
 %is_null = icmp eq ptr %list, null
 br i1 %is_null, label %done, label %count
count:
 %old = load i64, ptr @free_count
 %next = add i64 %old, 1
 store i64 %next, ptr @free_count
 call void @cy_list_free(ptr %list)
 br label %done
done:
 ret void
}
define i64 @main() {
 %result = call i64 @cy_user_main()
 %created = load i64, ptr @create_count
 %freed = load i64, ptr @free_count
 %ok_value = icmp eq i64 %result, 42
 %ok_counts = icmp eq i64 %created, %freed
 %ok = and i1 %ok_value, %ok_counts
 %answer = select i1 %ok, i64 42, i64 9
 ret i64 %answer
}
"""
    )


def _assert_backends(
    instrumented: str, name: str, *, expected_stderr: str = ""
) -> None:
    for level in (0, 2):
        result = run_linked_main_result_isolated(
            instrumented, module_name=f"pending_return_{name}_{level}", opt_level=level
        )
        assert result.returncode == 42, result.stderr
        assert result.stderr == expected_stderr
    if not check_in_process_linker_capabilities().available:
        return
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        executable = directory / "program"
        obj = directory / "program.o"
        ir_path = directory / "program.ll"
        _ = ir_path.write_text(instrumented, encoding="utf-8")
        script = """
import sys
from pathlib import Path
from cyc.support import emit_object, link_exe, link_support_into_module
linked = link_support_into_module(Path(sys.argv[1]).read_text(encoding="utf-8"))
emit_object(linked, sys.argv[2], opt_level=0)
link_exe(sys.argv[2], sys.argv[3])
"""
        build = subprocess.run(
            [sys.executable, "-c", script, str(ir_path), str(obj), str(executable)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert build.returncode == 0, build.stderr
        result = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False
        )
        assert result.returncode == 42, result.stderr
        assert result.stderr == expected_stderr


class ArrayOwnedTransferIntegrationTests(unittest.TestCase):
    """Temporary owners transfer only once across normal, exception, and self-assignment paths."""

    def test_owned_assignment_transfer(self) -> None:
        for name, source in _CASES.items():
            with self.subTest(name=name):
                _, ir = compile_source(source)
                expected_stderr = (
                    "Exception ignored in: Item.__del__\nValueError: item\n"
                    if name == "cy-array-staging-throws"
                    else ""
                )
                _assert_backends(
                    _count_list_owners(ir), name, expected_stderr=expected_stderr
                )

    def test_call_and_return_still_copy_borrowed_array(self) -> None:
        source = """
class Item:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def __del__(self):
        if self.value == 0:
            raise ValueError("item")
def make() -> array[list[Item], 1]:
    return array[list[Item], 1]([[Item(42)]])
def mutate(value: array[list[Item], 1]) -> int64:
    value[0][0].value = 7
    return value[0][0].value
def main() -> int64:
    original = make()
    if mutate(original) != 7:
        return 9
    return original[0][0].value
        """
        _, ir = compile_source(source)
        _assert_backends(ir, "array_call_return")
