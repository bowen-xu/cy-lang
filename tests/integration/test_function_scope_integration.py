"""Verify compilation and runtime semantics of Cy's unified function scope (try/except/finally, for/while, match)."""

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
    """Verify exit codes consistently across LLJIT and native backends under ``-O0``/``-O2``."""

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
    """Cover function scope and lifetime contracts for try/except/finally, for/while, and match."""

    def test_try_user_var_survives_normal_and_except_while_temp_cleans_on_unwind(
        self,
    ) -> None:
        """User variables inside try stay alive on normal exit and in same-function except blocks, while compiler temporaries are cleaned up before exception propagation."""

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
        """Regular user variables in an except body survive until function exit; except ... as e bindings remain local to the except scope."""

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
        """User variables inside finally remain usable after normal exit, and all live objects are drained in reverse order when an uncaught exception exits the function."""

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
        """When a return inside except triggers a throwing destructor on a live try object, report it to stderr as Python unraisable and preserve the return value."""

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
        """Loop targets and body user variables in for-range loops belong to function scope, and zero iterations do not overwrite outer variables."""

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
        """When a container for-loop target overwrites an outer resource-owning variable, the old object is released first; incompatible types, const targets, and reads after possible zero iterations still report errors."""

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

        # Error on incompatible type redefinition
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

        # const variables cannot be overwritten by a for-loop target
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

        # Definite assignment contract: regular for/while loops assume 0 iterations possible; reading unpredeclared vars after loop errors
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
        """User objects created in a while True + break body stay alive and usable after leaving the loop, and are destroyed on function exit."""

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

    def test_match_pattern_binding_and_case_body_user_var_share_function_scope(
        self,
    ) -> None:
        """Pattern bindings and case-body variables share function scope and obey definite assignment."""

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
                        bound = 9
                        chosen = Guard(bound)
                        inside = chosen.tag
                after_match = bound
                bound = 5
                return chosen.tag * 1000 + inside * 100 + after_match * 10 + bound + destroyed * 10000

            def main() -> int64:
                res = run((3, 1))
                if res == 3335 and destroyed == 3:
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
        """When an object of the same type is assigned after a throwing edge in try and in except, it is readable in both branches, in finally, and after try, and destroyed on function exit."""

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

    def test_match_pattern_binding_cross_case_type_rules(self) -> None:
        """Cross-case pattern bindings must share type unless explicitly declared as an outer variant."""

        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    value: int64 | str = 1
                    match value:
                        case int64 as n:
                            pass
                        case str as n:
                            pass
                    return 0
                """
            )

        source = """
            def inspect_val(value: variant[int64, str]) -> int64:
                out: int64 | str
                match value:
                    case int64 as out:
                        pass
                    case str as out:
                        pass
                    case _:
                        out = 0
                match out:
                    case int64 as num:
                        return num
                    case str as text:
                        return len(text)
                    case _:
                        return 0

            def main() -> int64:
                v1: variant[int64, str] = 37
                v2: variant[int64, str] = "hello"
                a = inspect_val(v1)
                b = inspect_val(v2)
                return a + b
        """
        _run_jit_and_native(self, source, "match_binding_outer_variant", 42)

    def test_match_pattern_binding_guard_sees_binding_and_fallthrough_semantics(
        self,
    ) -> None:
        """A case guard can read pattern bindings; failed guards fall through and do not satisfy definite assignment."""

        source = """
            def classify(value: variant[int64, str]) -> int64:
                match value:
                    case int64 as n if n > 10:
                        tag = 100
                    case int64 as n:
                        tag = 200
                    case _:
                        n = 7
                        tag = 300
                return tag + n

            def main() -> int64:
                v1: variant[int64, str] = 15
                v2: variant[int64, str] = 5
                v3: variant[int64, str] = "x"
                a = classify(v1)
                b = classify(v2)
                c = classify(v3)
                if a == 115 and b == 205 and c == 307:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "match_binding_guard_fallthrough", 42)

        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = compile_source(
                """
                def main() -> int64:
                    value = 5
                    match value:
                        case int64 as n if n > 10:
                            pass
                    return n
                """
            )

    def test_match_class_pattern_binding_outlives_temporary_subject_and_variant_reassignment(
        self,
    ) -> None:
        """Function-scoped class pattern bindings own an independent copy that outlives temporary subjects and variant updates."""

        source = """
            destroyed: int64 = 0

            class Guard:
                tag: int64

                def __init__(self, tag: int64):
                    self.tag = tag

                def bump(self):
                    self.tag = self.tag + 1

                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + self.tag

            def make_guard() -> Guard:
                return Guard(4)

            def from_temp() -> int64:
                match make_guard():
                    case Guard as item:
                        item.bump()
                    case _:
                        item = Guard(9)
                return item.tag

            def from_variant() -> int64:
                holder: variant[Guard, int64] = Guard(2)
                match holder:
                    case Guard as saved:
                        saved.bump()
                    case _:
                        saved = Guard(8)
                holder = 99
                return saved.tag

            def main() -> int64:
                global destroyed
                t = from_temp()
                d1 = destroyed
                destroyed = 0
                v = from_variant()
                d2 = destroyed
                if t == 5 and d1 == 45 and v == 3 and d2 == 23:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "match_class_binding_outlives_subject", 42)

    def test_match_class_pattern_binding_in_loop_retires_previous_copy_each_iteration(
        self,
    ) -> None:
        """Rebinding a class value across loop iterations retires the previous copy cleanly and destroys the final copy on exit."""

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
                i = 1
                while True:
                    src = Guard(i)
                    match src:
                        case Guard as item:
                            pass
                        case _:
                            item = Guard(9)
                    if i == 3:
                        break
                    i = i + 1
                return item.tag

            def main() -> int64:
                last = run()
                if last == 3 and destroyed == 112233:
                    return 42
                return 1
        """
        _run_jit_and_native(self, source, "match_class_binding_loop_reentry", 42)

    def test_local_function_in_control_flow_captures_outer_vars(self) -> None:
        """Nested local functions inside while/if blocks capture outer variables cleanly."""

        source = """
            def main() -> int64:
                x = 10
                acc = 0
                while x <= 11:
                    def add(a: int64) -> int64:
                        return a + x
                    acc = acc + add(1)
                    x = x + 1
                if acc == 23:
                    def finish(b: int64) -> int64:
                        return b + x
                    acc = acc + finish(7)
                return acc
        """
        _run_jit_and_native(self, source, "local_fn_control_flow_capture", 42)

    def test_local_function_defined_only_in_while_or_partial_if_rejected_after_block(
        self,
    ) -> None:
        """Conditionally defined local functions fail definite-definition checks after the block."""

        cases = (
            (
                "while_capture_call",
                """
                def main() -> int64:
                    x = 10
                    while x <= 10:
                        def add(a: int64) -> int64:
                            return a + x
                        add(1)
                        x = x + 1
                    return add(32)
                """,
            ),
            (
                "while_no_capture_call",
                """
                def main() -> int64:
                    x = 10
                    while x <= 10:
                        def add(a: int64) -> int64:
                            return a + 1
                        add(1)
                        x = x + 1
                    return add(32)
                """,
            ),
            (
                "while_value_ref",
                """
                def main() -> int64:
                    x = 10
                    while x <= 10:
                        def add(a: int64) -> int64:
                            return a + 1
                        x = x + 1
                    fn: callable[[int64], int64] = add
                    return fn(32)
                """,
            ),
            (
                "if_without_else_call",
                """
                def main() -> int64:
                    x = 10
                    if x <= 10:
                        def add(a: int64) -> int64:
                            return a + x
                        add(1)
                    return add(32)
                """,
            ),
        )
        for label, source in cases:
            with self.subTest(case=label):
                with self.assertRaises((CompileError, ModuleLoadError)) as ctx:
                    _ = compile_source(source)
                self.assertIn("Local function used before definition: add", str(ctx.exception))


if __name__ == "__main__":
    _ = unittest.main()
