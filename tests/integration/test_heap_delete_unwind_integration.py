"""验证显式删除的析构异常和堆存储生命周期。"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source, ir_function


class HeapDeleteUnwindTests(unittest.TestCase):
    """显式删除应释放已销毁对象并传播异常。"""

    def _assert_execution(
        self, source: str, name: str, *, expect_unwind_wrapper: bool = True
    ) -> None:
        _, ir = compile_source(source)
        if expect_unwind_wrapper:
            wrapper = re.search(
                r'define internal void @"?(__cy_heap_delete_\d+)"?\(', ir
            )
            self.assertIsNotNone(wrapper)
            cleanup_ir = ir_function(ir, wrapper.group(1))
            unwind = cleanup_ir[cleanup_ir.index("aggregate_unwind_1:") :]
            self.assertRegex(unwind, r'(?:call|invoke) void @"?cy_dealloc"?\(')
            self.assertIn("resume", unwind)
        result = run_linked_main_result_isolated(ir, module_name=name)
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
        if not check_in_process_linker_capabilities().available:
            return
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            entry = directory / "main.cy"
            entry.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            executable = directory / "program"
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
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            native = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(native.returncode, 42, native.stderr)

    def test_nested_field_destructor_unwinds_to_local_catch(self) -> None:
        source = """
            armed: bool = False
            destroyed: int64 = 0
            class Child:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    global destroyed
                    destroyed = destroyed + 1
                    if armed:
                        armed = False
                        raise ValueError("expected")
            class Parent:
                child: Child
                def __init__(self):
                    self.child = Child()
            def main() -> int64:
                global armed
                item: ref[Parent] = new Parent()
                try:
                    armed = True
                    del item
                except ValueError:
                    if item == None and destroyed == 1:
                        return 42
                    return destroyed
                return 99
        """
        self._assert_execution(source, "delete_field_unwind")

    def test_binding_remains_visible_during_destructor_then_is_cleared(self) -> None:
        source = """
            seen: int64 = 0
            class Item:
                slot: ref[ref[Item]]
                def __init__(self):
                    self.slot = None
                def __del__(self):
                    global seen
                    if self.slot() != None:
                        seen = 41
                    raise ValueError("expected")
            def main() -> int64:
                item: ref[Item] = new Item()
                item.slot = ref(item)
                try:
                    del item
                except ValueError:
                    if item == None:
                        return seen + 1
                    return 0
                return 99
        """
        self._assert_execution(source, "delete_binding_visibility")

    def test_nonthrowing_global_delete_clears_binding(self) -> None:
        source = """
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    pass
            item: ref[Item] = None
            def main() -> int64:
                global item
                item = new Item()
                del item
                if item == None:
                    return 42
                return 1
        """
        self._assert_execution(
            source, "delete_global_nothrow", expect_unwind_wrapper=False
        )

    def test_global_binding_is_cleared_on_normal_and_exceptional_delete(self) -> None:
        source = """
            armed: bool = False
            destroyed: int64 = 0
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    global destroyed
                    destroyed = destroyed + 1
                    if armed:
                        armed = False
                        raise ValueError("expected")
            item: ref[Item] = None
            def main() -> int64:
                global armed
                global item
                item = new Item()
                del item
                if item != None:
                    return 1
                item = new Item()
                try:
                    armed = True
                    del item
                except ValueError:
                    if item == None and destroyed == 2:
                        return 42
                    return destroyed
                return 99
        """
        self._assert_execution(source, "delete_global_binding")

    def test_nonlocal_binding_is_cleared_when_destructor_throws(self) -> None:
        source = """
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("expected")
            def main() -> int64:
                item: ref[Item] = new Item()
                def dispose() -> int64:
                    nonlocal item
                    del item
                    return 0
                try:
                    dispose()
                except ValueError:
                    if item == None:
                        return 42
                    return 1
                return 99
        """
        self._assert_execution(source, "delete_nonlocal_binding")

    def test_delete_exception_reaches_caller(self) -> None:
        source = """
            armed: bool = False
            destroyed: int64 = 0
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    global destroyed
                    destroyed = destroyed + 1
                    if armed:
                        armed = False
                        raise ValueError("expected")
            def dispose(item: ref[Item]):
                del item
            def main() -> int64:
                global armed
                item: ref[Item] = new Item()
                try:
                    armed = True
                    dispose(item)
                except ValueError:
                    if destroyed == 1:
                        return 42
                    return destroyed
                return 99
        """
        self._assert_execution(source, "delete_caller_unwind")

    def test_delete_exception_cleans_callee_scope_before_propagating(self) -> None:
        source = """
            destroyed: int64 = 0
            class Watch:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 10
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    raise ValueError("expected")
            def dispose(item: ref[Item]):
                watch = Watch()
                del item
            def main() -> int64:
                item: ref[Item] = new Item()
                try:
                    dispose(item)
                except ValueError:
                    if destroyed == 11:
                        return 42
                    return destroyed
                return 99
        """
        self._assert_execution(source, "delete_callee_scope")

    def test_loop_reconstructs_reference_after_throwing_deletion(self) -> None:
        source = """
            destroyed: int64 = 0
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    raise ValueError("expected")
            def main() -> int64:
                index = 0
                while index < 3:
                    item: ref[Item] = new Item()
                    try:
                        del item
                    except ValueError:
                        if item != None:
                            return 0
                    index = index + 1
                if destroyed == 3:
                    return 42
                return destroyed
        """
        self._assert_execution(source, "delete_loop_unwind")

    def test_array_element_destructor_unwinds_after_remaining_elements(self) -> None:
        source = """
            armed: bool = False
            destroyed: int64 = 0
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    global destroyed
                    destroyed = destroyed + 1
                    if armed:
                        armed = False
                        raise ValueError("expected")
            def main() -> int64:
                global armed
                values: ref[array[Item, 3]] = new array[Item, 3]()
                try:
                    armed = True
                    del values
                except ValueError:
                    if values == None and destroyed == 3:
                        return 42
                    return destroyed
                return 99
        """
        self._assert_execution(source, "delete_array_unwind")
