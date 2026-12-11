"""Verify that class values held in containers recursively clean up their fields."""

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


class ClassContainerFieldCleanupIntegrationTests(unittest.TestCase):
    """Container element destruction must cover both the object itself and its fields."""

    def test_nested_custom_copy_does_not_double_free(self) -> None:
        source = """
            class Box:
                def __init__(self):
                    pass
            class Child:
                p: ref[Box]
                def __init__(self):
                    self.p = new Box()
                def __assign__(self, other: cref[Child]):
                    self.p = new Box()
                def __del__(self):
                    del self.p
            class Parent:
                child: Child
                def __init__(self):
                    self.child = Child()
            def exercise():
                values: list[Parent] = [Parent()]
            def main() -> int64:
                exercise()
                return 42
        """
        _, ir = compile_source(source)
        result = run_linked_main_result_isolated(ir, module_name="nested_custom_copy")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要进程内链接器构建原生可执行文件")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source_path = directory / "main.cy"
            source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            executable = directory / "program"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(source_path),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 42, result.stderr)

    def test_list_element_cleans_nested_class_without_own_destructor(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Child:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Parent:
                child: Child
                def __init__(self):
                    self.child = Child()

            def exercise():
                values: list[Parent] = [Parent()]

            def main() -> int64:
                exercise()
                return destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="list_class_field_cleanup"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 2)

    def test_list_element_cleans_nested_class_after_own_destructor(self) -> None:
        _, ir = compile_source(
            """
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
                def __init__(self):
                    self.child = Child()
                def __del__(self):
                    global parents
                    parents = parents + 1

            def exercise():
                values: list[Parent] = [Parent()]

            def main() -> int64:
                exercise()
                return children * 10 + parents
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="list_class_own_cleanup"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 22)

    def test_nested_class_field_cleanup_in_aggregate_values(self) -> None:
        source_prefix = """
            destroyed: int64 = 0
            class Child:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Parent:
                child: Child
                def __init__(self):
                    self.child = Child()
            def exercise():
        """
        declarations = {
            "dict": "values: dict[int64, Parent] = {1: Parent()}",
            "tuple": "values: tuple[Parent] = (Parent(),)",
            "array": "values: array[Parent, 1] = array[Parent, 1]([Parent()])",
            "variant": "parent = Parent()\n                values: variant[Parent, int64] = variant[Parent, int64](parent)",
            "list_variant": "parent = Parent()\n                values: list[variant[Parent, int64]] = [variant[Parent, int64](parent)]",
        }
        source_suffix = """
            def main() -> int64:
                exercise()
                return destroyed
        """
        for name, declaration in declarations.items():
            with self.subTest(container=name):
                source = (
                    source_prefix.rstrip()
                    + "\n                "
                    + declaration
                    + "\n"
                    + source_suffix
                )
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"class_field_{name}"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 2)

    def test_closure_owner_cleans_nested_fields(self) -> None:
        prefix = """
            destroyed: int64 = 0
            class Child:
                value: int64
                def __init__(self):
                    self.value = 42
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Parent:
                child: Child
                def __init__(self):
                    self.child = Child()
            def exercise():
        """
        suffix = """
            def main() -> int64:
                exercise()
                return destroyed
        """
        cases = {
            "closure": (
                "item = Parent()\n                f: callable[[], int64] = lambda: item.child.value\n                result = f()",
                2,
            ),
        }
        for name, (body, expected) in cases.items():
            with self.subTest(owner=name):
                source = prefix.rstrip() + "\n                " + body + "\n" + suffix
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"class_owner_{name}"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, expected)

    def test_external_class_fields_are_destroyed_in_native_build(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要进程内链接器构建原生可执行文件")
        dependency = textwrap.dedent("""
            destroyed: int64 = 0
            class Child:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Parent:
                child: Child
                def __init__(self):
                    self.child = Child()
            def make() -> list[Parent]:
                parent = Parent()
                return [parent]
            def count() -> int64:
                return destroyed
        """).lstrip()
        entry = textwrap.dedent("""
            from dep import make, count
            def scope():
                values = make()
            def main() -> int64:
                scope()
                return count()
        """).lstrip()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "dep.cy").write_text(dependency, encoding="utf-8")
            source = directory / "main.cy"
            source.write_text(entry, encoding="utf-8")
            executable = directory / "program"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    "--dependency-source-imports",
                    str(source),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 2, result.stderr)

    def test_native_throwing_destructor_cleans_nested_fields(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要进程内链接器构建原生可执行文件")
        source = textwrap.dedent("""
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
                def __init__(self):
                    self.child = Child()
                def __del__(self):
                    global parents
                    parents = parents + 1
                    if parents == 2:
                        raise ValueError("parent")
            def exercise():
                values: list[Parent] = []
                values.append(Parent())
            def main() -> int64:
                try:
                    exercise()
                except ValueError:
                    return 99
                return children * 10 + parents
        """).lstrip()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source_path = directory / "main.cy"
            source_path.write_text(source, encoding="utf-8")
            executable = directory / "program"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(source_path),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(
                result.stderr,
                "Exception ignored in: Parent.__del__\nValueError: parent\n",
            )
            self.assertEqual(result.returncode, 22, result.stderr)

    def test_element_destructor_exception_cleans_its_fields(self) -> None:
        _, ir = compile_source(
            """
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
                def __init__(self):
                    self.child = Child()
                def __del__(self):
                    global parents
                    parents = parents + 1
                    if parents == 2:
                        raise ValueError("parent")
            def exercise():
                values: list[Parent] = []
                values.append(Parent())
            def main() -> int64:
                try:
                    exercise()
                except ValueError:
                    return 99
                return children * 10 + parents
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="element_dtor_unwind")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Parent.__del__\nValueError: parent\n",
        )
        self.assertEqual(result.returncode, 22)

    def test_nested_field_exception_cleans_previous_sibling(self) -> None:
        _, ir = compile_source(
            """
            children: int64 = 0
            failing: int64 = 0
            class Child:
                def __init__(self):
                    pass
                def __del__(self):
                    global children
                    children = children + 1
            class Failing:
                child: Child
                def __init__(self):
                    self.child = Child()
                def __del__(self):
                    global failing
                    failing = failing + 1
                    if failing == 2:
                        raise ValueError("field")
            class Parent:
                first: Child
                second: Failing
                def __init__(self):
                    self.first = Child()
                    self.second = Failing()
            def exercise():
                values: list[Parent] = []
                values.append(Parent())
            def main() -> int64:
                try:
                    exercise()
                except ValueError:
                    return 99
                return children * 10 + failing
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="element_field_unwind")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Failing.__del__\nValueError: field\n",
        )
        self.assertEqual(result.returncode, 42)
