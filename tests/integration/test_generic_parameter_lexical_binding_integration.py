"""Generic type parameters and same-named local declarations are distinguished by lexical identity."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirCall, HirFunction, HirNameRef
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_CASES = {
    "function_local_ref": """\
def work[T](seed: T) -> int64:
    value = 42
    T: ref[int64] = ref(value)
    return T()
def main() -> int64:
    return work(1)
""",
    "class_local_ref": """\
class Holder[T]:
    def __init__(self):
        pass
    def read(self) -> int64:
        value = 42
        T: ref[int64] = ref(value)
        return T()
def main() -> int64:
    holder = Holder[int64]()
    return holder.read()
""",
    "function_local_type_alias": """\
def work[T](seed: T) -> int64:
    T = str
    value: T = "hello"
    return len(value) + 37
def main() -> int64:
    return work(1)
""",
    "class_local_type_alias_nested": """\
class Holder[T]:
    def read(self) -> int64:
        T = str
        values: list[T] = ["hello"]
        return len(values[0]) + 37
def main() -> int64:
    holder = Holder[int64]()
    return holder.read()
""",
    "class_local_user_type_alias_nested": """\
class Widget:
    value: int64 = 42
class Holder[T]:
    def read(self) -> int64:
        T = Widget
        values: list[T] = [T()]
        return values[0].value
def main() -> int64:
    holder = Holder[int64]()
    return holder.read()
""",
    "local_value": """\
def work[T](seed: T) -> int64:
    T = 40
    return T + 2
def main() -> int64:
    return work(1)
""",
    "parameter_shadows_generic": """\
def work[T](T: int64, seed: T) -> int64:
    return T + 2
def main() -> int64:
    return work(40, True)
""",
    "closure_local_shadow": """\
def work[T](seed: T) -> int64:
    T = 40
    def inner() -> int64:
        return T + 2
    return inner()
def main() -> int64:
    return work(1)
""",
    "nested_parameter": """\
def work[T](seed: T) -> int64:
    def inner(T: int64) -> int64:
        return T + 2
    return inner(40)
def main() -> int64:
    return work(1)
""",
    "nested_outer_type": """\
def work[T](seed: T) -> T:
    def inner() -> T:
        return T()
    return inner()
def main() -> int64:
    return work(1) + 42
""",
    "class_method_same_name": """\
class Holder[T]:
    def __init__(self):
        pass
    def zero[T](self, seed: T, value: T = T()) -> T:
        return value
def main() -> int64:
    holder = Holder[bool]()
    return holder.zero(1) + 42
""",
    "class_method_distinct_name": """\
class Holder[T]:
    def __init__(self):
        pass
    def zero[U](self, seed: U, value: U = U()) -> U:
        return value
def main() -> int64:
    holder = Holder[bool]()
    return holder.zero(1) + 42
""",
}


class GenericParameterLexicalBindingTests(unittest.TestCase):
    """Validate observable behavior of type parameters, local values, and nested methods."""

    def test_lexical_bindings_survive_specialization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            for name, source in _CASES.items():
                _ = entry.write_text(source, encoding="utf-8")
                for gate in ("off", "audit"):
                    for opt_level in (0, 2):
                        with self.subTest(name=name, gate=gate, opt_level=opt_level):
                            ir = compile_file(
                                str(entry),
                                search_paths=[tmp, str(_ROOT)],
                                compiled={},
                                typeflow_return_gate=gate,
                                opt_level=opt_level,
                            )
                            result = run_linked_main_result_isolated(
                                ir, module_name="generic_lexical_binding"
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)
                            self.assertFalse(result.stderr)

    def test_imported_instances_do_not_mutate_cached_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            dependency = directory / "dep.cy"
            _ = dependency.write_text(
                "def zero[T](seed: T, value: T = T()) -> T:\n    return value\n",
                encoding="utf-8",
            )
            _ = (directory / "first.cy").write_text(
                "from dep import zero\ndef main() -> int64:\n    return zero(3) + 42\n",
                encoding="utf-8",
            )
            _ = (directory / "second.cy").write_text(
                "from dep import zero as alias\ndef main() -> int64:\n"
                + "    if alias(True):\n        return 1\n    return 42\n",
                encoding="utf-8",
            )
            for order in (("first", "second"), ("second", "first")):
                with self.subTest(order=order):
                    compiled: dict[str, object] = {}
                    module = load_semantic_hir(
                        str(dependency),
                        search_paths=[tmp, str(_ROOT)],
                        compiled=compiled,
                        include_entry_declarations=False,
                    )
                    template = next(
                        declaration
                        for declaration in module.declarations
                        if isinstance(declaration, HirFunction)
                        and declaration.name == "zero"
                    )
                    default = template.params[1].default
                    self.assertIsInstance(default, HirCall)
                    assert isinstance(default, HirCall)
                    self.assertIsInstance(default.callee, HirNameRef)
                    assert isinstance(default.callee, HirNameRef)
                    for name in order:
                        ir = compile_file(
                            str(directory / f"{name}.cy"),
                            search_paths=[tmp, str(_ROOT)],
                            compiled=compiled,
                            typeflow_return_gate="off",
                        )
                        result = run_linked_main_result_isolated(
                            ir, module_name="generic_cached_template"
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)
                        self.assertIs(template.params[1].default, default)
                        self.assertIsNone(default.callee.generic_type_object_type)
                        self.assertIsNone(default.callee.resolved_type)

    def test_native_local_reference_and_nested_method_generics(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("本机链接器不可用")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            entry = directory / "main.cy"
            for name in (
                "function_local_ref",
                "class_local_ref",
                "class_local_type_alias_nested",
                "class_method_same_name",
            ):
                _ = entry.write_text(_CASES[name], encoding="utf-8")
                for opt_level in (0, 2):
                    with self.subTest(name=name, opt_level=opt_level):
                        executable = directory / f"{name}_{opt_level}"
                        build = subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "cyc.main",
                                "build",
                                f"-O{opt_level}",
                                str(entry),
                                "-o",
                                str(executable),
                            ],
                            cwd=_ROOT,
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(build.returncode, 0, build.stderr)
                        result = subprocess.run(
                            [str(executable)],
                            cwd=_ROOT,
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)
                        self.assertFalse(result.stderr)
