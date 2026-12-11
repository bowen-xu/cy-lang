"""Verify TypeFlow prefers generic type objects resolved in the semantic phase."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]


class GenericTypeObjectShadowTests(unittest.TestCase):
    """Concrete generic types should not be shadowed by caller variables of the same name."""

    def test_bound_value_subscripts_under_all_typeflow_gates(self) -> None:
        """When a name is bound to a value, bootstrap must preserve the subscript expression."""
        source = """\
class Key:
    def __init__(self, value: int64):
        self.value = value
    def __hash__(self) -> int64:
        return self.value
    def __eq__(self, other: cref[Key]) -> bool:
        return self.value == other.value
def lookup(values: dict[Key, int64], key: Key) -> int64:
    return values[key]
def main() -> int64:
    key = Key(1)
    values: dict[Key, int64] = {key: 42}
    return lookup(values, key)
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            for gate in ("off", "audit", "enforce", "apply"):
                for optimization in (0, 2):
                    with self.subTest(gate=gate, optimization=optimization):
                        ir = compile_file(
                            str(path),
                            search_paths=[tmp, str(_ROOT)],
                            compiled={},
                            opt_level=optimization,
                            typeflow_return_gate=gate,
                        )
                        result = run_linked_main_result_isolated(
                            ir,
                            module_name=f"value_subscript_{gate}_{optimization}",
                            opt_level=optimization,
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)

    def test_value_parameter_shadows_generic_class_during_bootstrap(self) -> None:
        """Value parameter of the same name should shadow generic class and act as subscript receiver."""
        source = """\
class Box[T]:
    def __init__(self, value: T):
        self.value = value
def lookup(Box: dict[int64, int64], key: int64) -> int64:
    return Box[key]
def main() -> int64:
    values: dict[int64, int64] = {1: 42}
    return lookup(values, 1)
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            for gate in ("off", "audit", "enforce", "apply"):
                with self.subTest(gate=gate):
                    ir = compile_file(
                        str(path),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name=f"class_shadowed_by_value_{gate}"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)

    def test_native_value_subscripts_under_all_typeflow_gates(self) -> None:
        """Native builds preserve value subscripts across optimization levels and TypeFlow modes."""
        if not check_in_process_linker_capabilities().available:
            self.skipTest("当前平台不支持进程内原生链接")
        sources = (
            """\
def lookup(values: dict[int64, int64], key: int64) -> int64:
    return values[key]
def main() -> int64:
    values: dict[int64, int64] = {1: 42}
    return lookup(values, 1)
""",
            """\
def lookup(values: dict[int64, list[int64]], keys: list[int64], index: int64) -> int64:
    return values[keys[index]][0]
def main() -> int64:
    values: dict[int64, list[int64]] = {1: [42]}
    keys: list[int64] = [1]
    return lookup(values, keys, 0)
""",
        )
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for index, source in enumerate(sources):
                path = directory / f"case_{index}.cy"
                _ = path.write_text(source, encoding="utf-8")
                for gate in ("off", "audit", "enforce", "apply"):
                    for optimization in (0, 2):
                        with self.subTest(
                            index=index, gate=gate, optimization=optimization
                        ):
                            executable = (
                                directory / f"program_{index}_{gate}_{optimization}"
                            )
                            built = subprocess.run(
                                [
                                    sys.executable,
                                    "-m",
                                    "cyc.main",
                                    "build",
                                    f"-O{optimization}",
                                    f"--typeflow-return-gate={gate}",
                                    str(path),
                                    "-o",
                                    str(executable),
                                ],
                                cwd=_ROOT,
                                capture_output=True,
                                text=True,
                                check=False,
                                timeout=120,
                            )
                            self.assertEqual(built.returncode, 0, built.stderr)
                            result = subprocess.run(
                                [str(executable)],
                                capture_output=True,
                                text=True,
                                check=False,
                                timeout=30,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)

    def test_nested_value_subscripts_under_all_typeflow_gates(self) -> None:
        """Nested subscripts follow name bindings at each level instead of being treated as generic types."""
        source = """\
def lookup(values: dict[int64, list[int64]], keys: list[int64], index: int64) -> int64:
    return values[keys[index]][0]
def main() -> int64:
    values: dict[int64, list[int64]] = {1: [42]}
    keys: list[int64] = [1]
    return lookup(values, keys, 0)
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            for gate in ("off", "audit", "enforce", "apply"):
                for optimization in (0, 2):
                    with self.subTest(gate=gate, optimization=optimization):
                        ir = compile_file(
                            str(path),
                            search_paths=[tmp, str(_ROOT)],
                            compiled={},
                            opt_level=optimization,
                            typeflow_return_gate=gate,
                        )
                        result = run_linked_main_result_isolated(
                            ir,
                            module_name=f"nested_value_subscript_{gate}_{optimization}",
                            opt_level=optimization,
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)

    def test_indexed_callable_preserves_existing_typeflow_gates(self) -> None:
        """Subscripted function calls in existing modes continue to be called by value."""
        source = """\
def answer() -> int64:
    return 42
def invoke(callbacks: dict[int64, callable[[], int64]], key: int64) -> int64:
    return callbacks[key]()
def main() -> int64:
    callbacks: dict[int64, callable[[], int64]] = {1: answer}
    return invoke(callbacks, 1)
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            for gate in ("off", "audit", "enforce", "apply"):
                with self.subTest(gate=gate):
                    ir = compile_file(
                        str(path),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name=f"indexed_callable_{gate}"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)

    def test_indexed_ref_and_cref_dereference_under_all_typeflow_gates(self) -> None:
        """Zero-arg syntax on value subscripts distinguishes ref dereference from function calls by inferred type."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            for ref_kind, annotation, alias in (
                ("ref", "ref[int64]", ""),
                ("cref", "cref[int64]", ""),
                ("ref", "MyRef", "MyRef = ref[int64]"),
                ("cref", "MyRef", "MyRef = cref[int64]"),
            ):
                source = f"""\
{alias}
def read(values: list[{annotation}], key: int64) -> int64:
    return values[key]()
def main() -> int64:
    value = 42
    values: list[{annotation}] = [{ref_kind}(value)]
    return read(values, 0)
"""
                _ = path.write_text(source, encoding="utf-8")
                for gate in ("off", "audit", "enforce", "apply"):
                    for optimization in (0, 2):
                        with self.subTest(
                            annotation=annotation, gate=gate, optimization=optimization
                        ):
                            ir = compile_file(
                                str(path),
                                search_paths=[tmp, str(_ROOT)],
                                compiled={},
                                opt_level=optimization,
                                typeflow_return_gate=gate,
                            )
                            result = run_linked_main_result_isolated(
                                ir,
                                module_name=f"indexed_{ref_kind}_{gate}_{optimization}",
                                opt_level=optimization,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)

    def test_indexed_call_evaluates_index_once(self) -> None:
        """Subscript evaluation side effects are not executed repeatedly due to call disambiguation."""
        source = """\
calls: int64 = 0

def choose() -> int64:
    global calls
    calls = calls + 1
    return 0

def answer() -> int64:
    return 41

def invoke(callbacks: list[callable[[], int64]]) -> int64:
    return callbacks[choose()]()

def main() -> int64:
    callbacks: list[callable[[], int64]] = [answer]
    result = invoke(callbacks)
    return result + calls
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            for gate in ("off", "audit", "enforce", "apply"):
                for optimization in (0, 2):
                    with self.subTest(gate=gate, optimization=optimization):
                        ir = compile_file(
                            str(path),
                            search_paths=[tmp, str(_ROOT)],
                            compiled={},
                            opt_level=optimization,
                            typeflow_return_gate=gate,
                        )
                        result = run_linked_main_result_isolated(
                            ir,
                            module_name=f"indexed_side_effect_{gate}_{optimization}",
                            opt_level=optimization,
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)

    def test_nested_indexed_values_under_all_typeflow_gates(self) -> None:
        """Multi-level subscripts preserve both callable calls and ref dereferences."""
        sources = (
            """\
def answer() -> int64:
    return 42

def read(values: list[list[callable[[], int64]]], i: int64, j: int64) -> int64:
    return values[i][j]()

def main() -> int64:
    values: list[list[callable[[], int64]]] = [[answer]]
    return read(values, 0, 0)
""",
            """\
def read(values: list[list[ref[int64]]], i: int64, j: int64) -> int64:
    return values[i][j]()

def main() -> int64:
    value = 42
    values: list[list[ref[int64]]] = [[ref(value)]]
    return read(values, 0, 0)
""",
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            for index, source in enumerate(sources):
                _ = path.write_text(source, encoding="utf-8")
                for gate in ("off", "audit", "enforce", "apply"):
                    for optimization in (0, 2):
                        with self.subTest(
                            index=index, gate=gate, optimization=optimization
                        ):
                            ir = compile_file(
                                str(path),
                                search_paths=[tmp, str(_ROOT)],
                                compiled={},
                                opt_level=optimization,
                                typeflow_return_gate=gate,
                            )
                            result = run_linked_main_result_isolated(
                                ir,
                                module_name=f"nested_indexed_{index}_{gate}_{optimization}",
                                opt_level=optimization,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)

    def test_native_indexed_callable_and_ref_under_typeflow_gates(self) -> None:
        """Native builds distinguish calls from ref dereferences by value subscript result."""
        if not check_in_process_linker_capabilities().available:
            self.skipTest("当前平台不支持进程内原生链接")
        sources = (
            """\
def answer() -> int64:
    return 42

def invoke(values: list[callable[[], int64]]) -> int64:
    return values[0]()

def main() -> int64:
    values: list[callable[[], int64]] = [answer]
    return invoke(values)
""",
            """\
def read(values: list[ref[int64]]) -> int64:
    return values[0]()

def main() -> int64:
    value = 42
    values: list[ref[int64]] = [ref(value)]
    return read(values)
""",
        )
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for index, source in enumerate(sources):
                path = directory / f"case_{index}.cy"
                _ = path.write_text(source, encoding="utf-8")
                for gate in ("off", "apply"):
                    for optimization in (0, 2):
                        with self.subTest(
                            index=index, gate=gate, optimization=optimization
                        ):
                            executable = (
                                directory / f"program_{index}_{gate}_{optimization}"
                            )
                            built = subprocess.run(
                                [
                                    sys.executable,
                                    "-m",
                                    "cyc.main",
                                    "build",
                                    f"-O{optimization}",
                                    f"--typeflow-return-gate={gate}",
                                    str(path),
                                    "-o",
                                    str(executable),
                                ],
                                cwd=_ROOT,
                                capture_output=True,
                                text=True,
                                check=False,
                                timeout=120,
                            )
                            self.assertEqual(built.returncode, 0, built.stderr)
                            result = subprocess.run(
                                [str(executable)],
                                capture_output=True,
                                text=True,
                                check=False,
                                timeout=30,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)

    def test_generic_class_type_object_is_not_value_subscript(self) -> None:
        """True generic class names still retain type-object semantics."""
        source = """\
class Box[T]:
    def __init__(self, value: T):
        self.value = value
def main() -> int64:
    factory = Box[int64]
    item = factory(42)
    return item.value
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            ir = compile_file(
                str(path),
                search_paths=[tmp, str(_ROOT)],
                compiled={},
                typeflow_return_gate="off",
            )
            result = run_linked_main_result_isolated(
                ir, module_name="class_type_object"
            )
            self.assertEqual(result.returncode, 42, result.stderr)

    def test_function_and_class_instantiations_use_concrete_type_objects(self) -> None:
        source = """\
def zero[T](seed: T, value: T = T()) -> T:
    return value
class Box[T]:
    value: T
    def __init__(self, value: T = T()):
        self.value = value
def caller(T: str) -> int64:
    a = Box[bool]()
    b = Box[int64]()
    if a.value or zero(True):
        return 1
    return b.value + zero(3) + 42
def main() -> int64:
    return caller("shadow")
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            for gate in ("off", "audit"):
                with self.subTest(gate=gate):
                    ir = compile_file(
                        str(path),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name="typeobject_shadow"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                    self.assertFalse(result.stderr)
