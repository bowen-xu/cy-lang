"""验证 list 与局部 array 原位替换的 owner 状态与异常清理。"""

from __future__ import annotations

import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

__all__: list[str] = ["InplaceReplacementOwnerStateIntegrationTests"]

ROOT = Path(__file__).resolve().parents[2]


def _run_jit_and_native(
    test_case: unittest.TestCase,
    source: str,
    *,
    module_name: str,
    expected_code: int,
) -> None:
    """在 LLJIT 与原生 O0/O2 下验证程序返回值一致。"""

    _, ir = compile_source(source)
    jit_result = run_linked_main_result_isolated(ir, module_name=module_name)
    test_case.assertFalse(jit_result.stderr, jit_result.stderr)
    test_case.assertEqual(jit_result.returncode, expected_code)
    if not check_in_process_linker_capabilities().available:
        return
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        source_path = directory / f"{module_name}.cy"
        _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        for opt_flag in ("-O0", "-O2"):
            with test_case.subTest(backend="native", opt_flag=opt_flag):
                executable = directory / f"{module_name}_{opt_flag.lstrip('-')}"
                build = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "cyc.main",
                        "build",
                        str(source_path),
                        opt_flag,
                        "-o",
                        str(executable),
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                test_case.assertEqual(build.returncode, 0, build.stderr)
                run = subprocess.run(
                    [str(executable)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                test_case.assertEqual(run.returncode, expected_code % 256, run.stderr)


class InplaceReplacementOwnerStateIntegrationTests(unittest.TestCase):
    """覆盖 list、array 与局部对象的原位替换、重试、迁移及异常清理契约。"""

    def test_list_inplace_ctor_failure_owned_fields_and_retry(self) -> None:
        source = """
            fail: bool = False
            child_dtors: int64 = 0
            item_dtors: int64 = 0
            trace: int64 = 0

            class Child:
                tag: int64
                def __init__(self, tag: int64):
                    self.tag = tag
                def __del__(self):
                    global child_dtors
                    child_dtors = child_dtors + 1

            class Item:
                value: int64
                child: Child
                nums: list[int64]
                def __init__(self, value: int64):
                    self.value = value
                    self.child = Child(value)
                    self.nums = [value, value + 1]
                    if fail:
                        raise ValueError("ctor")
                def __del__(self):
                    global item_dtors, trace
                    if self.value > 0:
                        item_dtors = item_dtors + 1
                        trace = trace * 10 + self.value

            def exercise() -> int64:
                global fail
                values: list[Item] = [Item(0), Item(0)]
                values[0].value = 1
                values[1].value = 2
                fail = True
                try:
                    values[0] = Item(9)
                except ValueError:
                    pass
                fail = False
                # 重试构造不应再次析构未完成的 Item(9)
                values[0] = Item(3)
                return values[0].value * 10 + values[1].value

            def main() -> int64:
                res: int64 = exercise()
                # 只统计 value > 0 的容器元素析构：旧 values[0] (1) + 退出 values[1] (2), values[0] (3)
                # child_dtors 含：2 个字面量临时 + 2 个拷贝 + 失败构造回滚 Child(9) + 重试 Child(3) = 6
                if res == 32 and item_dtors == 3 and child_dtors == 6 and trace == 123:
                    return 42
                return res
        """
        _run_jit_and_native(
            self,
            source,
            module_name="list_inplace_owned_retry",
            expected_code=42,
        )

    def test_list_inplace_non_ctor_retry_resize_clone_and_ref_helper(self) -> None:
        source = """
            fail: bool = False
            dtors: int64 = 0
            bad_dtors: int64 = 0

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    if fail:
                        raise ValueError("ctor")
                def __del__(self):
                    global dtors, bad_dtors
                    if self.value == 9:
                        bad_dtors = bad_dtors + 1
                    elif self.value >= 10:
                        dtors = dtors + 1

            def replace_via_ref(xs: ref[list[Item]], idx: int64) -> None:
                xs()[idx] = Item(9)

            def exercise() -> int64:
                global fail
                values: list[Item] = [Item(1), Item(2)]
                values[0].value = 11
                values[1].value = 12
                fail = True
                try:
                    replace_via_ref(ref(values), 0)
                except ValueError:
                    pass
                fail = False
                # 触发扩容，保持未初始化槽位状态与扩容同步
                values.append(Item(3))
                values.append(Item(4))
                values.append(Item(5))
                values.append(Item(6))
                values[2].value = 13
                values[3].value = 14
                values[4].value = 15
                values[5].value = 16
                # 克隆含未初始化槽位的 list 不得析构或误标该槽位
                copied: list[Item] = values
                # 对原 list 的未初始化槽位执行非构造器赋值恢复
                replacement = Item(7)
                values[0] = replacement
                values[0].value = 17
                return values[0].value + len(copied)

            def main() -> int64:
                res: int64 = exercise()
                # values 退出析构 6 个完整项，copied 退出析构 5 个完整项（跳过槽 0），
                # 外加旧 values[0] (11) = 12，且 bad_dtors == 0。
                if res == 23 and bad_dtors == 0 and dtors == 12:
                    return 55
                return bad_dtors * 100 + dtors
        """
        _run_jit_and_native(
            self,
            source,
            module_name="list_inplace_resize_clone_ref",
            expected_code=55,
        )

    def test_list_slice_throwing_old_destructor_not_called_twice(self) -> None:
        source = """
            fail: bool = False
            calls_a: int64 = 0
            calls_b: int64 = 0

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global calls_a, calls_b
                    if self.value == 11:
                        calls_a = calls_a + 1
                        if fail and calls_a == 1:
                            raise ValueError("slice_old")
                    elif self.value == 12:
                        calls_b = calls_b + 1

            def exercise() -> None:
                global fail
                values: list[Item] = [Item(1), Item(2)]
                values[0].value = 11
                values[1].value = 12
                fail = True
                try:
                    values[0:2] = [Item(3)]
                except ValueError:
                    pass
                fail = False

            def main() -> int64:
                exercise()
                # 切片替换中 values[0] (11) 抛异常后不再重复析构，values[1] (12) 析构一次
                if calls_a == 1 and calls_b == 1:
                    return 31
                return calls_a * 10 + calls_b
        """
        _run_jit_and_native(
            self,
            source,
            module_name="list_slice_throwing_dtor",
            expected_code=31,
        )

    def test_list_active_unwind_skips_uninitialized_and_terminates_on_second_throw(
        self,
    ) -> None:
        source = """
            fail_ctor: bool = False
            fail_dtor: bool = False

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    if fail_ctor and value == 9:
                        raise ValueError("ctor")
                def __del__(self):
                    if fail_dtor and self.value == 1:
                        raise ValueError("second")

            def trigger() -> None:
                global fail_ctor, fail_dtor
                values: list[Item] = [Item(1), Item(2)]
                fail_ctor = True
                try:
                    values[1] = Item(9)
                except ValueError:
                    pass
                fail_ctor = False
                fail_dtor = True
                raise ValueError("primary")

            def main() -> int64:
                try:
                    trigger()
                except ValueError:
                    return 99
                return 0
        """
        _, ir = compile_source(source)
        jit_result = run_linked_main_result_isolated(
            ir, module_name="list_active_unwind_terminate"
        )
        self.assertEqual(jit_result.returncode, -signal.SIGABRT)
        if not check_in_process_linker_capabilities().available:
            return
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source_path = directory / "list_active_unwind_terminate.cy"
            _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            for opt_flag in ("-O0", "-O2"):
                with self.subTest(backend="native", opt_flag=opt_flag):
                    executable = directory / f"list_active_unwind_terminate_{opt_flag.lstrip('-')}"
                    build = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "cyc.main",
                            "build",
                            str(source_path),
                            opt_flag,
                            "-o",
                            str(executable),
                        ],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(build.returncode, 0, build.stderr)
                    run = subprocess.run(
                        [str(executable)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(run.returncode, -signal.SIGABRT)

    def test_array_inplace_ctor_failure_old_dtor_throw_and_retry(self) -> None:
        source = """
            fail_ctor: bool = False
            fail_old: bool = False
            bad_dtors: int64 = 0
            old_calls: int64 = 0
            ok_dtors: int64 = 0

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    if fail_ctor and value == 9:
                        raise ValueError("ctor")
                def __del__(self):
                    global bad_dtors, old_calls, ok_dtors
                    if self.value == 9:
                        bad_dtors = bad_dtors + 1
                    elif self.value == 88:
                        old_calls = old_calls + 1
                        if fail_old and old_calls == 1:
                            raise ValueError("old")
                    elif self.value >= 10:
                        ok_dtors = ok_dtors + 1

            def case_ctor_fail() -> int64:
                global fail_ctor
                arr: array[Item, 2] = array[Item, 2]([Item(1), Item(2)])
                arr[0].value = 11
                arr[1].value = 12
                fail_ctor = True
                try:
                    arr[0] = Item(9)
                except ValueError:
                    pass
                fail_ctor = False
                return arr[1].value

            def case_old_dtor_fail_and_retry() -> int64:
                global fail_old
                arr: array[Item, 2] = array[Item, 2]([Item(1), Item(2)])
                arr[0].value = 88
                arr[1].value = 13
                fail_old = True
                try:
                    arr[0] = Item(3)
                except ValueError:
                    pass
                fail_old = False
                # 重试构造后不再重复析构 Item(88)
                arr[0] = Item(14)
                # 通过非构造器赋值替换第二个元素
                repl = Item(5)
                arr[1] = repl
                arr[1].value = 15
                return arr[0].value * 100 + arr[1].value

            def main() -> int64:
                a: int64 = case_ctor_fail()
                b: int64 = case_old_dtor_fail_and_retry()
                # ok_dtors: case1 (11, 12) + case2 (旧 13, 退出 15, 14) = 5
                if a == 12 and b == 1415 and bad_dtors == 0 and old_calls == 1 and ok_dtors == 5:
                    return 63
                return bad_dtors * 100 + old_calls * 10 + ok_dtors
        """
        _run_jit_and_native(
            self,
            source,
            module_name="array_inplace_owner_state",
            expected_code=63,
        )

    def test_array_inplace_with_dynamic_cleanup_stack(self) -> None:
        source = """
            fail: bool = False
            bad_dtors: int64 = 0
            trace: int64 = 0

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    if fail and value == 9:
                        raise ValueError("ctor")
                def __del__(self):
                    global bad_dtors, trace
                    if self.value == 9:
                        bad_dtors = bad_dtors + 1
                    elif self.value > 0:
                        trace = trace * 10 + self.value

            def exercise(flag: bool) -> int64:
                global fail
                if flag:
                    branch_item = Item(7)
                arr: array[Item, 2] = array[Item, 2]([Item(0), Item(0)])
                arr[0].value = 1
                arr[1].value = 2
                fail = True
                try:
                    arr[0] = Item(9)
                except ValueError:
                    pass
                fail = False
                return arr[1].value

            def main() -> int64:
                res: int64 = exercise(True)
                # 旧 arr[0] (1) 先析构，随后退出时 arr[1] (2) -> branch_item (7) => trace == 127
                if res == 2 and bad_dtors == 0 and trace == 127:
                    return 77
                return trace
        """
        _run_jit_and_native(
            self,
            source,
            module_name="array_inplace_dynamic_stack",
            expected_code=77,
        )


if __name__ == "__main__":
    _ = unittest.main()
