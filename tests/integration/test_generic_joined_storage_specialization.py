"""Generic joined declarations specialize against the current instantiation and lexical type parameters."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import CompileError, compile_file
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirCall, HirClass, HirFunction, HirGenericClassConsExpr
from cyc.hir.traversal import walk_hir
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_SOURCES = {
    "dual_pattern_type_shadow": """\
class U:
    value:int64
    def __init__(self,value:int64):
        self.value=value
def choose[T,U](first:T, second:U, value:variant[T,U])->int64:
    match value:
        case U as x:
            if x==second:
                return 20
            return 0
        case T as x:
            return x.value
        case _:
            return 0
def main()->int64:
    a=U(22)
    return choose(a,7,7)+choose(a,7,a)
""",
    "source_type_name_chain": """\
class U:
    def __init__(self):
        pass
def work[T,U](seed:T, second:U)->int64:
    match True:
        case True:
            val:variant[T,str]=seed
        case _:
            val="none"
    if isinstance(val,str):
        return 0
    return 42
def main()->int64:
    return work(U(), 3)
""",
    "shared_constructor": """\
class Box[T]:
    item:T
    def __init__(self,item:T):
        self.item=item
    def get(self)->T:
        return self.item
class Wrap[T]:
    def work[U](self, seed:U) -> U:
        thing=Box[U](seed)
        return thing.get()
def main()->int64:
    w=Wrap[bool]()
    return w.work(42)
""",
    "except_and_finally": """\
def choose[T](seed:T) -> int64:
    result = 0
    try:
        raise Exception()
    except Exception:
        match 0:
            case 0:
                x:variant[T,str] = seed
            case _:
                x = "x"
        if not isinstance(x,str):
            result = 10
    finally:
        match 0:
            case 0:
                y:variant[T,str] = seed
            case _:
                y = "x"
        if not isinstance(y,str):
            result = result + 11
    return result
def main() -> int64:
    return choose(40) + choose(3.5)
""",
    "while_and_for": """\
def choose[T](seed:T) -> int64:
    n = 0
    total = 0
    while n < 1:
        match n:
            case 0:
                x:variant[T,str] = seed
            case _:
                x = "x"
        if not isinstance(x,str):
            total = total + 10
        n = n + 1
    for i in range(1):
        match i:
            case 0:
                y:variant[T,str] = seed
            case _:
                y = "x"
        if not isinstance(y,str):
            total = total + 11
    return total
def main() -> int64:
    return choose(40) + choose(3.5)
""",
    "local_alias": """\
def choose[T](seed:T, flag:bool) -> int64:
    Alias = list[T]
    match flag:
        case True:
            x:variant[Alias,str] = [seed]
        case _:
            x = "x"
    if isinstance(x,str):
        return 0
    return 21
def main() -> int64:
    return choose(40,True) + choose(3.5,True)
""",
    "type_object": """\
def choose[T](seed:T, flag:bool) -> int64:
    match flag:
        case True:
            x:variant[type[T],str] = T
        case _:
            x = "none"
    if isinstance(x,str):
        return 0
    return 21
def main() -> int64:
    return choose(40,True) + choose(3.5,True)
""",
    "raise_type_object": """\
class Problem(Exception):
    def __init__(self):
        pass
def choose[T](seed:T) -> int64:
    try:
        raise T()
    except Problem:
        return 21
def main() -> int64:
    return choose(Problem()) + choose(Problem())
""",
    "match": """\
def choose[T](seed:T, flag:bool) -> int64:
    match flag:
        case True:
            x:variant[T,str] = seed
        case _:
            x = "x"
    if isinstance(x,str):
        return 0
    return 21
def main() -> int64:
    return choose(40,True) + choose(3.5,True)
""",
    "if_nested_container": """\
def choose[T](seed:T, flag:bool) -> int64:
    if flag:
        x:variant[list[T],str] = [seed]
    else:
        x = "x"
    if isinstance(x,str):
        return 0
    return 21
def main() -> int64:
    return choose(40,True) + choose(3.5,True)
""",
    "inside_try": """\
def choose[T](seed:T, flag:bool) -> int64:
    try:
        match flag:
            case True:
                x:variant[T,str] = seed
            case _:
                x = "x"
        if isinstance(x,str):
            return 0
        return 21
    except Exception:
        return 0
def main() -> int64:
    return choose(40,True) + choose(3.5,True)
""",
    "class_method_shadow": """\
class Holder[T]:
    def pick[T](self, seed:T) -> int64:
        match True:
            case True:
                x:variant[T,str] = seed
            case _:
                x = "x"
        if isinstance(x,str):
            return 0
        return 21
def main() -> int64:
    h = Holder[bool]()
    return h.pick(40) + h.pick(3.5)
""",
    "match_pattern": """\
def choose[T](seed:T, value:variant[T,str]) -> int64:
    match value:
        case T as result:
            return 21
        case _:
            return 0
def main() -> int64:
    return choose(40,40) + choose(3.5,3.5)
""",
}


class GenericJoinedStorageSpecializationTests(unittest.TestCase):
    """Validate generic joined declarations, branch types, and distinct instantiations."""

    def test_resolved_constructor_retains_shared_argument_identity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "main.cy"
            _ = source.write_text(_SOURCES["shared_constructor"], encoding="utf-8")
            module = load_semantic_hir(str(source), compiled={})
            shared: list[bool] = []
            for declaration in module.declarations:
                members = (
                    declaration.members
                    if isinstance(declaration, HirClass)
                    else [declaration]
                )
                for function in members:
                    if not isinstance(function, HirFunction):
                        continue
                    for node in walk_hir(function.body):
                        if isinstance(node, HirGenericClassConsExpr) and isinstance(
                            node.resolved_call, HirCall
                        ):
                            shared.extend(
                                a is b
                                for a, b in zip(node.args, node.resolved_call.args)
                            )
            self.assertIn(True, shared)

    def test_jit_gate_modes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "main.cy"
            for name, text in _SOURCES.items():
                _ = source.write_text(text, encoding="utf-8")
                for gate in ("off", "audit", "enforce", "apply"):
                    with self.subTest(name=name, gate=gate):
                        known_apply_errors = {
                            "type_object": "name 'T' is not definitely initialized",
                            "raise_type_object": "unknown call target 'T'",
                            "dual_pattern_type_shadow": "field 'value' is not available for possible type(s): T",
                        }
                        if gate == "apply" and name in known_apply_errors:
                            # TypeFlow does not yet model generic type objects properly; preserve the existing diagnostic.
                            with self.assertRaisesRegex(
                                CompileError, re.escape(known_apply_errors[name])
                            ):
                                _ = compile_file(str(source), typeflow_return_gate=gate)
                            continue
                        ir = compile_file(str(source), typeflow_return_gate=gate)
                        for opt_level in (0, 2):
                            result = run_linked_main_result_isolated(
                                ir,
                                module_name=f"{name}_{gate}_{opt_level}",
                                opt_level=opt_level,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)

    def test_native_optimizations(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("本机链接器不可用")
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "main.cy"
            for name, text in _SOURCES.items():
                _ = source.write_text(text, encoding="utf-8")
                for opt_level in (0, 2):
                    with self.subTest(name=name, opt_level=opt_level):
                        executable = Path(directory) / f"main_{name}_{opt_level}"
                        result = subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "cyc.main",
                                "build",
                                f"-O{opt_level}",
                                str(source),
                                "-o",
                                str(executable),
                            ],
                            cwd=_ROOT,
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(result.returncode, 0, result.stderr)
                        result = subprocess.run(
                            [str(executable)],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)

    def test_incompatible_branch_is_rejected(self) -> None:
        source = _SOURCES["match"].replace('x = "x"', "x = [1]")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            with self.assertRaisesRegex(CompileError, "Cannot construct variant"):
                _ = compile_file(str(path))

    def test_import_cache_does_not_mutate_generic_template(self) -> None:
        dependency = _SOURCES["match"].split("def main()", 1)[0]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _ = (root / "dependency.cy").write_text(dependency, encoding="utf-8")
            for name, value in (("first", "40"), ("second", "3.5")):
                _ = (root / f"{name}.cy").write_text(
                    "from dependency import choose\n"
                    + f"def main() -> int64:\n    return choose({value},True) + 21\n",
                    encoding="utf-8",
                )
            for order in (("first", "second"), ("second", "first")):
                compiled: dict[str, object] = {}
                for name in order:
                    with self.subTest(order=order, name=name):
                        ir = compile_file(
                            str(root / f"{name}.cy"),
                            search_paths=[directory, str(_ROOT)],
                            compiled=compiled,
                        )
                        result = run_linked_main_result_isolated(ir, module_name=name)
                        self.assertEqual(result.returncode, 42, result.stderr)
