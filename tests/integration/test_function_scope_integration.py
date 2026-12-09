"""验证 Cy 统一函数作用域（try/except/finally、for/while、match）的编译与运行语义。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import CompileError, compile_file
from cyc.hir.modules import ModuleLoadError
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

__all__: list[str] = ["FunctionScopeIntegrationTests"]

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_jit_and_native(
    test_case: unittest.TestCase,
    source: str,
    name: str,
    expected: int,
    *,
    expected_stderr: str | None = None,
) -> None:
    """在 LLJIT 与原生后端的 ``-O0``/``-O2`` 下统一验证返回码。"""

    dedented = textwrap.dedent(source).lstrip()
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        source_path = tmp_path / f"{name}.cy"
        _ = source_path.write_text(dedented, encoding="utf-8")

        for opt_level in (0, 2):
            with test_case.subTest(backend="lljit", opt_level=opt_level):
                ir = compile_file(
                    str(source_path),
                    search_paths=[tmp_dir, str(_REPO_ROOT)],
                    compiled={},
                    opt_level=opt_level,
                )
                result = run_linked_main_result_isolated(
                    ir,
                    module_name=f"{name}_o{opt_level}",
                    opt_level=opt_level,
                )
                test_case.assertEqual(result.returncode, expected, result.stderr)
                if expected_stderr is not None:
                    test_case.assertEqual(result.stderr, expected_stderr)

        if not check_in_process_linker_capabilities().available:
            return

        for opt_level in (0, 2):
            with test_case.subTest(backend="native", opt_level=opt_level):
                bin_path = tmp_path / f"{name}_o{opt_level}"
                build = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "cyc.main",
                        "build",
                        str(source_path),
                        f"-O{opt_level}",
                        "-o",
                        str(bin_path),
                    ],
                    cwd=_REPO_ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                test_case.assertEqual(
                    build.returncode,
                    0,
                    f"native build -O{opt_level} failed:\n{build.stderr or build.stdout}",
                )
                run = subprocess.run(
                    [str(bin_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                test_case.assertEqual(run.returncode, expected, run.stderr)
                if expected_stderr is not None:
                    test_case.assertEqual(run.stderr, expected_stderr)


class FunctionScopeIntegrationTests(unittest.TestCase):
    """覆盖 try/except/finally、for/while、match 的函数作用域与生命周期契约。"""

    def test_try_user_var_survives_normal_and_except_while_temp_cleans_on_unwind(
        self,
    ) -> None:
        """try 内用户变量在正常退出和同函数 except 时均保持存活，编译器临时值则在异常传播前清理。"""

        source = """
            order: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global order
                    order = order * 10 + self.tag

            def fail_with_temp(item: Guard) -> int64:
                raise ValueError("boom")
                return item.tag

            def normal_case() -> int64:
                try:
                    kept = Guard(1)
                except ValueError:
                    kept = Guard(9)
                # 离开 try 后 kept 仍存活，可读其字段；在函数退出时才析构。
                return kept.tag * 10 + order

            def except_case() -> int64:
                outer = Guard(2)
                try:
                    inner = Guard(3)
                    ignored = fail_with_temp(Guard(4))
                except ValueError:
                    # 临时参数 Guard(4) 已随异常清理，但 inner(3) 与 outer(2) 仍存活。
                    return order
                return 99

            def main() -> int64:
                global order
                first = normal_case()
                after_first = order
                order = 0
                during_except = except_case()
                after_second = order
                # fail_with_temp(Guard(4)) 按值传参会构造形参副本与临时实参各 1 份，异常传播前均已清理（44）；
                # inner(3) 与 outer(2) 留在函数退出时逆序清理（4432）。
                if first == 10 and after_first == 1 and during_except == 44 and after_second == 4432:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "try_user_var_and_temp_timing", 42)

    def test_except_user_var_survives_after_except_while_as_binding_stays_local(
        self,
    ) -> None:
        """except 体普通用户变量存活至函数退出；except ... as e 的绑定保持 except 局部作用域。"""

        source = """
            destroyed: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.tag

            def run() -> int64:
                msg_len = 0
                try:
                    raise ValueError("abc")
                except ValueError as e:
                    handled = Guard(5)
                    msg_len = len(e.message)
                # except 结束后 e 已不可见，可以独立声明同名普通变量；handled 仍存活。
                e: int64 = 7
                return msg_len * 10 + e + destroyed * 100

            def main() -> int64:
                res = run()
                if res == 37 and destroyed == 5:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "except_var_and_as_binding_scope", 42)

        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    try:
                        raise ValueError("abc")
                    except ValueError as e:
                        pass
                    return len(e.message)
                """
            )

    def test_finally_user_var_survives_normal_exit_and_uncaught_unwind_drains_all(
        self,
    ) -> None:
        """finally 内用户变量在正常离开后仍可用，未捕获异常离开函数时按逆序排空全部存活对象。"""

        source = """
            order: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global order
                    order = order * 10 + self.tag

            def normal_finally() -> int64:
                try:
                    a = Guard(1)
                finally:
                    b = Guard(2)
                return a.tag * 10 + b.tag + order * 100

            def uncaught_finally() -> int64:
                outer = Guard(3)
                try:
                    inner = Guard(4)
                    raise ValueError("escape")
                finally:
                    fin = Guard(5)
                return 0

            def main() -> int64:
                global order
                norm = normal_finally()
                norm_order = order
                order = 0
                caught = 0
                try:
                    ignored = uncaught_finally()
                except ValueError:
                    caught = 1
                if norm == 12 and norm_order == 21 and caught == 1 and order == 543:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "finally_user_var_and_unwind", 42)

    def test_except_return_with_throwing_try_local_destructor_propagates_cleanly(
        self,
    ) -> None:
        """except 中 return 触发 try 存活对象的析构抛异常时，按 Python unraisable 报告到 stderr 并保留返回值。"""

        source = """
            class ThrowOnDel:
                def __init__(self):
                    pass

                def __del__(self):
                    raise RuntimeError("from_dtor")

            def inner() -> int64:
                try:
                    obj = ThrowOnDel()
                    raise ValueError("caught")
                except RuntimeError:
                    return 11
                except ValueError:
                    return 42
                return 0

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 99
                except ValueError:
                    return 13
                return 1
        """
        _run_jit_and_native(
            self,
            source,
            "except_return_throwing_dtor",
            42,
            expected_stderr=(
                "Exception ignored in: ThrowOnDel.__del__\n"
                "RuntimeError: from_dtor\n"
            ),
        )

    def test_for_range_target_and_body_vars_live_in_function_scope(self) -> None:
        """for range 的循环目标与循环体用户变量归属函数作用域，0 次迭代不覆写外层变量。"""

        source = """
            order: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global order
                    order = order * 10 + self.tag

            def run() -> int64:
                i: int64 = 99
                for i in range(0):
                    pass
                zero_kept = i

                for i in range(3):
                    g = Guard(i + 1)
                after_range = i
                after_loop_order = order

                for i in range(10):
                    if i == 4:
                        break
                after_break = i

                if zero_kept == 99 and after_range == 2 and after_loop_order == 12 and after_break == 4:
                    return 1
                return 0

            def main() -> int64:
                ok = run()
                if ok == 1 and order == 123:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "for_range_function_scope", 42)

    def test_for_container_target_overwrites_outer_owner_and_enforces_static_rules(
        self,
    ) -> None:
        """容器 for 目标覆盖外层拥有资源变量时先释放旧对象；类型不兼容、const 与可能 0 次迭代读取仍报错。"""

        source = """
            destroyed: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + self.tag

            def run() -> int64:
                x: int64 = 10
                xs: list[int64] = [20, 30]
                empty: list[int64] = []
                for x in xs:
                    pass
                after_full = x
                for x in empty:
                    pass
                after_empty = x

                g = Guard(1)
                items: list[Guard] = [Guard(2), Guard(3)]
                for g in items:
                    pass
                # g 原先拥有的 Guard(1) 已被释放；items 仍拥有 Guard(2)/Guard(3)，且 g 当前持有非拥有视图。
                if after_full == 30 and after_empty == 30 and g.tag == 3 and destroyed == 1:
                    return 1
                return 0

            def main() -> int64:
                ok = run()
                # run 返回时逆序释放 items（3、2）及列表字面量临时值（3、2），不对 g 二次析构。
                if ok == 1 and destroyed == 13232:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "for_container_target_owner_overwrite", 42)

        # 不兼容类型重定义报错
        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    x: int64 = 1
                    names: list[str] = ["a"]
                    for x in names:
                        pass
                    return x
                """
            )

        # const 变量不可被 for 目标覆写
        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    x: const[int64] = 1
                    for x in range(2):
                        pass
                    return x
                """
            )

        # 确定赋值契约：普通 for/while 仍按可能 0 次迭代处理，循环后直接读取未预声明变量报错
        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    for i in range(3):
                        y = i
                    return i
                """
            )

        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    for i in range(3):
                        y = i
                    return y
                """
            )

    def test_while_body_user_vars_survive_break_until_function_exit(self) -> None:
        """while True + break 体内创建的用户对象离开循环后保持存活并可用，函数退出时析构。"""

        source = """
            destroyed: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + self.tag

            def run() -> int64:
                step: int64 = 0
                while True:
                    step = step + 1
                    g = Guard(step)
                    if step == 1:
                        continue
                    break
                # 第 2 轮覆写销毁了 Guard(1)；break 后 Guard(2) 仍存活且可访问。
                return g.tag * 10 + destroyed

            def main() -> int64:
                res = run()
                if res == 21 and destroyed == 12:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "while_true_break_user_var", 42)

    def test_match_case_body_user_var_survives_while_pattern_binding_is_case_local(
        self,
    ) -> None:
        """match case 体内用户变量归属函数作用域，而模式绑定仅限该 case 内可见。"""

        source = """
            destroyed: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + self.tag

            def run(pair: tuple[int64, int64]) -> int64:
                match pair:
                    case (int64 as bound, 1):
                        chosen = Guard(bound)
                        inside = chosen.tag
                    case _:
                        chosen = Guard(9)
                        inside = chosen.tag
                # 模式绑定 bound 仅属于 case 子作用域，match 后可独立声明同名变量；chosen 仍存活。
                bound: int64 = 5
                return chosen.tag * 100 + inside * 10 + bound + destroyed * 1000

            def main() -> int64:
                res = run((3, 1))
                if res == 335 and destroyed == 3:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "match_case_body_function_scope", 42)

        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    pair: tuple[int64, int64] = (3, 1)
                    match pair:
                        case (int64 as bound, 1):
                            pass
                        case _:
                            pass
                    return bound
                """
            )

    def test_try_except_joined_local_after_raise_edge_survives_to_finally_and_exit(
        self,
    ) -> None:
        """try 异常边后与 except 赋同类型对象时，分支内、finally 与 try 后均可读取且在函数退出析构。"""

        source = """
            destroyed: int64 = 0
            seen_finally: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + self.tag

            def pick(should_raise: bool) -> int64:
                global seen_finally
                try:
                    if should_raise:
                        raise ValueError("boom")
                    chosen = Guard(4)
                    inner = chosen.tag
                except ValueError:
                    chosen = Guard(7)
                    inner = chosen.tag
                finally:
                    seen_finally = seen_finally * 10 + chosen.tag
                return chosen.tag * 10 + inner + destroyed * 100

            def main() -> int64:
                global destroyed
                a = pick(False)
                d1 = destroyed
                destroyed = 0
                b = pick(True)
                d2 = destroyed
                if a == 44 and d1 == 4 and b == 77 and d2 == 7 and seen_finally == 47:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "try_joined_local_after_raise", 42)


if __name__ == "__main__":
    _ = unittest.main()
