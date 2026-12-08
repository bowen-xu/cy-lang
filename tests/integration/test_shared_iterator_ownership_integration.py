"""验证堆分配保存迭代器的共享游标、引用计数所有权、逃逸返回与异常清理。"""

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

__all__: list[str] = ["SharedIteratorOwnershipIntegrationTests"]

ROOT = Path(__file__).resolve().parents[2]


def _run_jit_and_native(
    test_case: unittest.TestCase,
    source: str,
    *,
    module_name: str,
    expected_code: int,
) -> None:
    """在 LLJIT 与原生 O0/O2 下验证返回值一致。"""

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


class SharedIteratorOwnershipIntegrationTests(unittest.TestCase):
    """覆盖 list/set/dict 及其 view 迭代器的共享所有权与异常清理契约。"""

    def test_alias_copy_self_assign_and_shared_cursor_for_temp_and_borrowed_list(
        self,
    ) -> None:
        source = """
            dtors: int64 = 0

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global dtors
                    if self.value >= 10:
                        dtors = dtors + 1

            def make_items() -> list[Item]:
                xs: list[Item] = [Item(0), Item(0), Item(0)]
                xs[0].value = 10
                xs[1].value = 20
                xs[2].value = 30
                return xs

            def exercise_temp() -> int64:
                it1 = iter(make_items())
                it2 = it1
                it1 = it1
                first: int64 = 0
                for item in it1:
                    first = item.value
                    break
                rest: int64 = 0
                for item in it2:
                    rest = rest + item.value
                # 重新绑定旧别名只递减引用计数，不提前销毁仍在使用的共享状态
                it1 = iter(make_items())
                extra: int64 = 0
                for item in it1:
                    extra = item.value
                    break
                return first + rest + extra

            def exercise_borrowed() -> int64:
                xs: list[Item] = [Item(0), Item(0)]
                xs[0].value = 11
                xs[1].value = 12
                it1 = iter(xs)
                it2 = it1
                acc: int64 = 0
                for item in it1:
                    acc = acc + item.value
                    break
                for item in it2:
                    acc = acc + item.value
                return acc

            def main() -> int64:
                a: int64 = exercise_temp()
                b: int64 = exercise_borrowed()
                # a == 10 + (20+30) + 10 == 70, b == 11 + 12 == 23
                # dtors: exercise_temp 两个 temp list 各 3 个 (6) + exercise_borrowed 原 list 2 个 (2)
                # 借用 iter(xs) 不得拷贝并泄漏 xs 元素；循环变量每轮值拷贝也会析构一次（6 次）。
                if a == 70 and b == 23 and dtors == 14:
                    return 42
                return dtors
        """
        _run_jit_and_native(
            self,
            source,
            module_name="shared_list_iter_alias_self_assign",
            expected_code=42,
        )

    def test_hash_and_dict_view_temp_iterators_alias_and_self_assign(self) -> None:
        source = """
            def make_set() -> set[int64]:
                return {1, 2, 3}

            def make_dict() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                s1 = iter(make_set())
                s2 = s1
                s1 = s1
                s_sum: int64 = 0
                for x in s1:
                    s_sum = s_sum + x
                    break
                for x in s2:
                    s_sum = s_sum + x

                dk1 = iter(make_dict())
                dk2 = dk1
                dk1 = dk1
                dk_sum: int64 = 0
                for k in dk1:
                    dk_sum = dk_sum + k
                    break
                for k in dk2:
                    dk_sum = dk_sum + k

                dv1 = iter(make_dict().values())
                dv2 = dv1
                dv1 = dv1
                dv_sum: int64 = 0
                for v in dv1:
                    dv_sum = dv_sum + v
                    break
                for v in dv2:
                    dv_sum = dv_sum + v

                di1 = iter(make_dict().items())
                di2 = di1
                di1 = di1
                di_sum: int64 = 0
                for k, v in di1:
                    di_sum = di_sum + k + v
                    break
                for k, v in di2:
                    di_sum = di_sum + k + v

                # s_sum=6, dk_sum=6, dv_sum=60, di_sum=66 => total=138
                return s_sum + dk_sum + dv_sum + di_sum
        """
        _run_jit_and_native(
            self,
            source,
            module_name="shared_hash_and_view_iter_alias",
            expected_code=138,
        )

    def test_returning_heap_iterator_from_function_survives_o2(self) -> None:
        source = """
            dtors: int64 = 0

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global dtors
                    if self.value >= 10:
                        dtors = dtors + 1

            def make_direct_iter() -> list.iterator:
                xs: list[Item] = [Item(0), Item(0)]
                xs[0].value = 15
                xs[1].value = 25
                return iter(xs)

            def make_owned_iter():
                return iter([10, 20, 30])

            def make_local_owned_iter():
                it = iter([4, 5, 6])
                for x in it:
                    ignored: int64 = x
                    break
                return it

            def main() -> int64:
                it1 = make_owned_iter()
                it2 = make_local_owned_iter()
                total: int64 = 0
                for x in it1:
                    total = total + x
                for x in it2:
                    total = total + x
                # 10+20+30 + 5+6 = 71
                return total
        """
        # 仅保留合法 Cy 语法（去掉上面未使用的 make_direct_iter 注解）
        clean_source = """
            def make_owned_list_iter():
                return iter([10, 20, 30])

            def make_local_owned_list_iter():
                it = iter([4, 5, 6])
                for x in it:
                    ignored: int64 = x
                    break
                return it

            def make_owned_dict_values_iter():
                return iter({1: 7, 2: 8}.values())

            def main() -> int64:
                it1 = make_owned_list_iter()
                it2 = make_local_owned_list_iter()
                it3 = make_owned_dict_values_iter()
                total: int64 = 0
                for x in it1:
                    total = total + x
                for x in it2:
                    total = total + x
                for x in it3:
                    total = total + x
                # 60 + 11 + 15 = 86
                return total
        """
        _ = source
        _run_jit_and_native(
            self,
            clean_source,
            module_name="shared_iter_escape_return",
            expected_code=86,
        )

    def test_temp_iterator_argument_tuple_and_direct_for_do_not_leak_or_double_free(
        self,
    ) -> None:
        source = """
            dtors: int64 = 0

            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global dtors
                    if self.value >= 10:
                        dtors = dtors + 1

            def make_items() -> list[Item]:
                xs: list[Item] = [Item(0), Item(0)]
                xs[0].value = 10
                xs[1].value = 20
                return xs

            def take_first(it) -> int64:
                for item in it:
                    return item.value
                return 0

            def exercise() -> int64:
                # 1. 临时 iterator 直接传参：不得泄漏临时 list
                a: int64 = take_first(iter(make_items()))
                # 2. 具名 iterator 传参：共享游标且调用双方各释放自己的引用计数
                it = iter(make_items())
                b: int64 = take_first(it)
                c: int64 = 0
                for item in it:
                    c = c + item.value
                # 3. tuple 持有同一 iterator 的两个别名：不得重复释放
                pair = (it, it)
                ignored = pair[0]
                # 4. 直接在 for 中使用临时 iterator 并 break：不得泄漏
                d: int64 = 0
                for item in iter(make_items()):
                    d = item.value
                    break
                # 5. 裸表达式语句丢弃临时 iterator：不得泄漏
                iter(make_items())
                return a + b + c + d

            def main() -> int64:
                res: int64 = exercise()
                # a=10, b=10, c=20, d=10 => res=50
                # 4 次 make_items() 每次局部 xs 析构 2 次 + 返回 list 由对应 iterator 精确析构 2 次 = 16
                if res == 50 and dtors == 16:
                    return 64
                return dtors
        """
        _run_jit_and_native(
            self,
            source,
            module_name="shared_iter_arg_tuple_temp_for",
            expected_code=64,
        )

    def test_temp_iterator_throwing_element_destructor_propagates_to_try_except(
        self,
    ) -> None:
        source = """
            should_throw: bool = False
            destroyed: int64 = 0

            class Bomb:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global destroyed
                    if self.value >= 10:
                        destroyed = destroyed + 1
                        if should_throw and self.value == 10:
                            raise ValueError("iter_cleanup_boom")

            def make_bombs() -> list[Bomb]:
                xs: list[Bomb] = [Bomb(0), Bomb(0)]
                xs[0].value = 10
                xs[1].value = 20
                return xs

            def main() -> int64:
                global should_throw, destroyed
                caught: int64 = 0
                try:
                    it1 = iter(make_bombs())
                    it2 = it1
                    destroyed = 0
                    should_throw = True
                except ValueError:
                    caught = 1
                # it2 先减计数 2->1 不释放，it1 减计数 1->0 析构 Bomb(20) 再析构 Bomb(10) 抛异常并被捕获
                if caught == 1 and destroyed == 2:
                    return 51
                return caught * 10 + destroyed
        """
        _run_jit_and_native(
            self,
            source,
            module_name="shared_iter_cleanup_exception_catch",
            expected_code=51,
        )

    def test_temp_iterator_second_throw_during_active_unwind_terminates(self) -> None:
        source = """
            should_throw: bool = False

            class Bomb:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    if should_throw and self.value == 10:
                        raise ValueError("second")

            def make_bombs() -> list[Bomb]:
                xs: list[Bomb] = [Bomb(0)]
                xs[0].value = 10
                return xs

            def trigger() -> None:
                global should_throw
                it = iter(make_bombs())
                should_throw = True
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
            ir, module_name="shared_iter_active_unwind_terminate"
        )
        self.assertEqual(jit_result.returncode, -signal.SIGABRT)
        if not check_in_process_linker_capabilities().available:
            return
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source_path = directory / "shared_iter_active_unwind_terminate.cy"
            _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            for opt_flag in ("-O0", "-O2"):
                with self.subTest(backend="native", opt_flag=opt_flag):
                    executable = (
                        directory
                        / f"shared_iter_active_unwind_terminate_{opt_flag.lstrip('-')}"
                    )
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


if __name__ == "__main__":
    _ = unittest.main()
