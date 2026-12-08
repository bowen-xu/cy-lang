"""验证拥有托管字段的 class 在返回转移、闭包捕获、递归结构与自赋值下的生命周期。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

__all__: list[str] = ["ClassOwnedFieldsRecursiveLifecycleTests"]

ROOT = Path(__file__).resolve().parents[2]


def _run_jit_and_native(
    test_case: unittest.TestCase,
    source: str,
    module_name: str,
    expected: int,
) -> None:
    """在 LLJIT 与原生 O0/O2 下验证同一段源码的返回值。"""

    _, ir = compile_source(source)
    jit_result = run_linked_main_result_isolated(ir, module_name=module_name)
    test_case.assertFalse(jit_result.stderr, jit_result.stderr)
    test_case.assertEqual(jit_result.returncode, expected)
    if not check_in_process_linker_capabilities().available:
        return
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        source_path = directory / f"{module_name}.cy"
        _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        for opt_flag in ("-O0", "-O2"):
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
            test_case.assertEqual(run.returncode, expected % 256, run.stderr)


class ClassOwnedFieldsRecursiveLifecycleTests(unittest.TestCase):
    """覆盖递归拥有容器字段的 class 在各边界的深复制、移动和析构契约。"""

    def test_direct_rvalue_return_moves_without_extra_destructor(self) -> None:
        """直接返回匿名构造结果时应转移所有权，不产生多余拷贝与临时析构。"""

        source = """
            destroyed: int64 = 0

            class Container:
                values: list[int64]

                def __init__(self, values: list[int64]):
                    self.values = values

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def make_container() -> Container:
                values: list[int64] = [1, 2]
                return Container(values)

            def exercise() -> int64:
                original = make_container()
                copy = original
                original.values.append(3)
                copy.values[0] = 9
                if (
                    len(original.values) == 3
                    and len(copy.values) == 2
                    and original.values[0] == 1
                    and copy.values[0] == 9
                ):
                    return 1
                return 0

            def main() -> int64:
                valid = exercise()
                return valid * 10 + destroyed
        """
        _run_jit_and_native(self, source, "class_rvalue_return_move", 12)

    def test_direct_rvalue_return_destroyed_when_finally_overrides(self) -> None:
        """finally 覆盖 return 时，待返回的匿名 class 临时值仍须析构。"""

        source = """
            destroyed: int64 = 0

            class Container:
                values: list[int64]

                def __init__(self, values: list[int64]):
                    self.values = values

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def make_and_abort() -> Container:
                values: list[int64] = [7, 8]
                try:
                    return Container(values)
                finally:
                    raise ValueError("override")

            def main() -> int64:
                try:
                    c = make_and_abort()
                    return len(c.values)
                except ValueError:
                    return destroyed
        """
        _run_jit_and_native(self, source, "class_rvalue_return_finally_override", 1)

    def test_closure_capture_class_called_zero_and_multiple_times(self) -> None:
        """按值捕获 class 的闭包在调用 0 次、多次及复制闭包时均保持精确析构计数。"""

        source = """
            destroyed: int64 = 0

            class Box:
                values: list[int64]

                def __init__(self, x: int64):
                    self.values = [x]

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def exercise() -> int64:
                item = Box(10)
                unused: callable[[], int64] = lambda: item.values[0]
                f: callable[[], int64] = lambda: item.values[0]
                g = f
                item.values[0] = 99
                return f() + f() + g()

            def main() -> int64:
                total = exercise()
                return total + destroyed
        """
        # total = 10 + 10 + 10 = 30；按 Cy 既定闭包按值捕获语义，每次调用按值物化独立深拷贝参数：
        # destroyed = item + unused + f + g + 3 次调用参数 = 7，总计 37。
        _run_jit_and_native(self, source, "class_closure_capture_counts", 37)

    def test_recursive_class_dict_field_deep_copy_isolation(self) -> None:
        """包含自引用 dict[str, Node] 字段的 class 深复制与清理互不干扰。"""

        source = """
            class TrieNode:
                children: dict[str, TrieNode]
                terminal: bool

                def __init__(self):
                    self.children = {}
                    self.terminal = False

            def main() -> int64:
                leaf = TrieNode()
                leaf.terminal = True
                root = TrieNode()
                root.children["a"] = leaf
                cloned = root
                cloned.children["a"].terminal = False
                if root.children["a"].terminal and not cloned.children["a"].terminal:
                    return 42
                return 0
        """
        _run_jit_and_native(self, source, "class_recursive_dict_copy", 42)

    def test_class_owned_field_self_assignment_preserves_data(self) -> None:
        """含托管容器字段的 class 自赋值不应提前释放底层存储。"""

        source = """
            class Bag:
                items: list[int64]
                labels: dict[str, int64]

                def __init__(self):
                    self.items = [10, 20, 12]
                    self.labels = {"k": 42}

            def main() -> int64:
                bag = Bag()
                bag = bag
                return bag.items[0] + bag.items[1] + bag.items[2] + bag.labels["k"] - 42
        """
        _run_jit_and_native(self, source, "class_owned_self_assign", 42)
