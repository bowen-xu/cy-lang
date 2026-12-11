"""Generic type objects cannot be rebound by same-named values at the call site."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file, run_post_inference_hir_passes
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirCall, HirFunction, HirNameRef
from cyc.hir.semantic_analysis import new_name_resolver, new_type_inferrer
from cyc.hir.traversal import walk_hir
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_PREFIX = """\
class Box:
    value: int64
    def __init__(self):
        self.value = 7
def zero[T](seed: T, value: T = T()) -> T:
    return value
"""
_CASES = {
    "type_object": """\
def caller(T: type[Box]) -> int64:
    return zero(1) + 42
def main() -> int64:
    return caller(Box)
""",
    "reference": """\
def caller(T: ref[int64]) -> int64:
    return zero(1) + 42
def main() -> int64:
    value = 9
    return caller(ref(value))
""",
    "ordinary_value": """\
def caller(T: str) -> int64:
    return zero(1) + 42
def main() -> int64:
    return caller("wrong")
""",
    "two_instances": """\
def caller(T: type[Box]) -> int64:
    if zero(True):
        return 0
    return zero(1) + 42
def main() -> int64:
    return caller(Box)
""",
    "dynamic_type": """\
def caller(t: type[Box]) -> int64:
    item = t()
    return item.value + 35
def main() -> int64:
    return caller(Box)
""",
    "generic_class": """\
def caller(T: int64) -> int64:
    item = zero(Box())
    return item.value + 35
def main() -> int64:
    return caller(9)
""",
    "witness_int": """\
T: int64 = 17
def witness[T](seed: T) -> type[T]:
    return T
def main() -> int64:
    result = witness(1)
    return result() + 42
""",
    "witness_class": """\
T: type[Box] = Box
def witness[T](seed: T) -> type[T]:
    return T
def main() -> int64:
    result = witness(Box())
    return result().value + 35
""",
    "callable_value": """\
def ninety_nine() -> int64:
    return 99
def caller(T: callable[[], int64]) -> int64:
    return zero(1) + 42
def main() -> int64:
    return caller(ninety_nine)
""",
    "builtin_name": """\
def value_or_zero[len](seed: len, value: len = len()) -> len:
    return value
def caller(len: str) -> int64:
    return value_or_zero(1) + 42
def main() -> int64:
    return caller("shadow")
""",
    "local_class_alias": """\
def caller() -> int64:
    T = Box
    return zero(1) + 42
def main() -> int64:
    return caller()
""",
    "ordinary_class_alias": """\
def caller() -> int64:
    T = Box
    item = T()
    return item.value + 35
def main() -> int64:
    return caller()
""",
    "nested_parameter": """\
def work[T](seed: T) -> int64:
    def inner(T: int64) -> int64:
        return T + 2
    return inner(40)
def main() -> int64:
    return work(1)
""",
}


_LIFECYCLE_CASES = {
    "interface_type_object": """\
class Animal:
    @interface
    def speak(self)->int64: ...
class Dog:
    def __init__(self):
        pass
    def speak(self)->int64:
        return 1
def zero[T](seed:T,value:T=T())->T:
    return value
def caller(T:type[Animal])->int64:
    return zero(1)+42
def main()->int64:
    return caller(Dog)
""",
    "normal_class": """\
counter:int64=0
class Box:
    value:int64
    def __init__(self):
        global counter
        counter=counter+1
        self.value=42
    def __del__(self):
        global counter
        counter=counter-1
def make(T:type[Box])->int64:
    b=T()
    return b.value
def main()->int64:
    value=make(Box)
    return value+counter
""",
    "generic_zero_no_constructor": """\
counter:int64=0
class Box:
    value:int64
    def __init__(self):
        global counter
        counter=counter+1
        self.value=42
    def __del__(self):
        global counter
        counter=counter-1
def zero[T](seed:T,value:T=T())->T:
    return value
def caller(T:type[Box])->int64:
    return zero(1)+42
def main()->int64:
    x=caller(Box)
    return x+counter*10
""",
    "primitive_no_ctor": """\
class Box:
    def __init__(self):
        raise ValueError("bad")
def zero[T](seed:T,value:T=T())->T:
    return value
def caller(T:type[Box])->int64:
    return zero(1)+42
def main()->int64:
    try:
        return caller(Box)
    except ValueError:
        return 1
""",
    "actual_ctor_throws": """\
class Box:
    def __init__(self):
        raise ValueError("bad")
def caller(T:type[Box])->int64:
    x=T()
    return 1
def main()->int64:
    try:
        return caller(Box)
    except ValueError:
        return 42
""",
}


class GenericTypeObjectBindingTests(unittest.TestCase):
    """Verify that static type arguments and truly dynamic type objects each preserve their semantics."""

    def test_resolved_generic_type_is_not_shadowed_by_caller(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            for name, source in _CASES.items():
                _ = entry.write_text(_PREFIX + source, encoding="utf-8")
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
                                ir, module_name="generic_typeobject_binding"
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)
                            self.assertFalse(result.stderr)

    def test_repeated_resolution_and_compilation_use_stable_binding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            _ = entry.write_text(_PREFIX + _CASES["type_object"], encoding="utf-8")
            cache: dict[str, object] = {}
            module = load_semantic_hir(
                str(entry), search_paths=[tmp, str(_ROOT)], compiled=cache
            )
            for _ in range(3):
                module = new_name_resolver().resolve(module)
                module = new_type_inferrer().infer(module)
            for opt_level in (0, 2, 1, 0):
                with self.subTest(opt_level=opt_level):
                    ir = compile_file(
                        str(entry),
                        search_paths=[tmp, str(_ROOT)],
                        compiled=cache,
                        opt_level=opt_level,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name="generic_typeobject_repeated"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                    self.assertFalse(result.stderr)

    def test_reinference_replaces_stale_zero_call_with_dynamic_constructor(
        self,
    ) -> None:
        source = _PREFIX + _CASES["dynamic_type"]
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            _ = entry.write_text(source, encoding="utf-8")
            cache: dict[str, object] = {}
            module = load_semantic_hir(
                str(entry), search_paths=[tmp, str(_ROOT)], compiled=cache
            )
            caller = next(
                item
                for item in module.declarations
                if isinstance(item, HirFunction) and item.name == "caller"
            )
            call = next(
                node
                for node in walk_hir(caller.body)
                if isinstance(node, HirCall)
                and isinstance(node.callee, HirNameRef)
                and node.callee.name == "t"
            )
            # Simulate prior inference as a zero-value type-object call before callee reverts to a dynamic class.
            call.is_type_object_zero_call = True
            call.resolved_type = None
            _ = new_type_inferrer().infer(module)
            self.assertFalse(call.is_type_object_zero_call)
            ir = compile_file(
                str(entry), search_paths=[tmp, str(_ROOT)], compiled=cache
            )
            result = run_linked_main_result_isolated(
                ir, module_name="generic_typeobject_reinferred"
            )
            self.assertEqual(result.returncode, 42, result.stderr)
            self.assertFalse(result.stderr)

    def test_zero_and_dynamic_construction_preserve_cleanup_and_exceptions(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            for name, source in _LIFECYCLE_CASES.items():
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
                                ir, module_name="generic_typeobject_lifetime"
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)
                            self.assertFalse(result.stderr)

    def test_reinference_preserves_generic_binding_with_local_class_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            _ = entry.write_text(
                _PREFIX + _CASES["local_class_alias"], encoding="utf-8"
            )
            cache: dict[str, object] = {}
            module = run_post_inference_hir_passes(
                load_semantic_hir(
                    str(entry), search_paths=[tmp, str(_ROOT)], compiled=cache
                )
            )
            caller = next(
                item
                for item in module.declarations
                if isinstance(item, HirFunction) and item.name == "caller"
            )
            inferrer = new_type_inferrer()
            # Specialization rewriting re-infers the call body; verify resolved generic targets are not preempted by a same-named alias.
            inferrer._clear_inference_state(caller.body)  # pyright: ignore[reportPrivateUsage]
            _ = inferrer.infer(module)
            ir = compile_file(
                str(entry), search_paths=[tmp, str(_ROOT)], compiled=cache
            )
            result = run_linked_main_result_isolated(
                ir, module_name="generic_alias_reinferred"
            )
            self.assertEqual(result.returncode, 42, result.stderr)
            self.assertFalse(result.stderr)

    def test_native_type_object_collision_and_dynamic_constructor(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("本机链接器不可用")
        sources = {
            name: _PREFIX + _CASES[name]
            for name in (
                "type_object",
                "reference",
                "ordinary_value",
                "callable_value",
                "local_class_alias",
                "ordinary_class_alias",
                "builtin_name",
                "dynamic_type",
            )
        }
        sources["mixed_lifetime"] = """\
counter:int64=0
class Box:
    value:int64
    def __init__(self):
        global counter
        counter=counter+1
        self.value=42
    def __del__(self):
        global counter
        counter=counter-1
def zero[T](seed:T,value:T=T())->T:
    return value
def caller(T:type[Box])->int64:
    return zero(1)+42
def make(T:type[Box])->int64:
    x=T()
    return x.value
def main()->int64:
    a=caller(Box)
    b=make(Box)
    return a+b+counter-42
"""
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            entry = directory / "main.cy"
            for name, source in sources.items():
                _ = entry.write_text(source, encoding="utf-8")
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
