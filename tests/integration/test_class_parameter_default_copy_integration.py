"""Verify default arguments and exception cleanup for class value-parameter copy hooks."""

from __future__ import annotations

import copy
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file, run_post_inference_hir_passes
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirFunction, HirLiteral
from cyc.hir.semantic_analysis import new_type_inferrer
from cyc.hir.symbol_identity import function_abi_symbol_name
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]


def _compile_source(
    source: str, optimization: int, *, dependency: str | None = None
) -> str:
    with tempfile.TemporaryDirectory() as directory_name:
        directory = Path(directory_name)
        path = directory / "main.cy"
        _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        if dependency is not None:
            _ = (directory / "dep.cy").write_text(
                textwrap.dedent(dependency).lstrip(), encoding="utf-8"
            )
        return compile_file(
            str(path), search_paths=[directory_name, str(_ROOT)], opt_level=optimization
        )


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize(
    ("default_declaration", "default_expression"),
    (
        ("", "2"),
        (
            "calls: int64 = 0\ndef bonus() -> int64:\n    global calls\n    calls = calls + 1\n    return 2\n",
            "bonus()",
        ),
    ),
)
def test_class_parameter_copy_completes_default_arguments(
    optimization: int, default_declaration: str, default_expression: str
) -> None:
    """Default expressions evaluate only once during value-parameter copying."""
    call_count_check = " and calls == 1" if default_declaration else ""
    source = f"""
{default_declaration}
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = {default_expression}):
        self.value = other().value + extra

def consume(item: Box) -> int64:
    return item.value

def main() -> int64:
    original = Box(40)
    value = consume(original)
    if value == 42{call_count_check}:
        return 42
    return 0
"""
    ir = _compile_source(source, optimization)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"class_parameter_default_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_default_uses_hook_definition_scope_when_parameter_shadows_global(
    optimization: int,
) -> None:
    """Matching parameter names must not shadow default-value bindings in the hook declaration scope."""
    source = """
default_value: int64 = 2
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = default_value):
        self.value = other().value + extra
def consume(default_value: int64, box: Box) -> int64:
    return box.value
def main() -> int64:
    box = Box(40)
    return consume(99, box)
"""
    ir = _compile_source(source, optimization)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"class_parameter_default_scope_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_default_reference_uses_defining_global_address(optimization: int) -> None:
    """Default references must bind to the defining module address rather than a same-named local parameter."""
    source = """
bonus: int64 = 2
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: cref[int64] = cref(bonus)):
        self.value = other().value + extra()
def consume(bonus: int64, box: Box) -> int64:
    return box.value
def main() -> int64:
    box = Box(40)
    return consume(99, box)
"""
    ir = _compile_source(source, optimization)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"class_parameter_default_ref_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_imported_hook_default_uses_defining_module_global(optimization: int) -> None:
    """Imported copy hooks reference only default values from their defining module."""
    dependency = """
bonus: int64 = 2
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = bonus):
        self.value = other().value + extra
"""
    source = """
from dep import Box
bonus: int64 = 99
def consume(bonus: int64, box: Box) -> int64:
    return box.value
def main() -> int64:
    box = Box(40)
    return consume(99, box)
"""
    ir = _compile_source(source, optimization, dependency=dependency)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"class_parameter_imported_default_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_imported_hook_default_function_is_available(optimization: int) -> None:
    """Default call dependencies of a copy hook must be imported from its defining module."""
    dependency = """
def bonus() -> int64:
    return 2
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = bonus()):
        self.value = other().value + extra
"""
    source = """
from dep import Box
def bonus() -> int64:
    return 99
def consume(box: Box) -> int64:
    return box.value
def main() -> int64:
    box = Box(40)
    return consume(box)
"""
    ir = _compile_source(source, optimization, dependency=dependency)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"class_parameter_default_import_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_imported_method_with_same_name_as_top_level_function(
    optimization: int,
) -> None:
    """Same-named methods on different classes and top-level functions preserve distinct declaration identities."""
    dependency = """
class Box:
    def __init__(self):
        pass
    def value(self) -> int64:
        return 40
class Other:
    def __init__(self):
        pass
    def value(self) -> int64:
        return 2
"""
    source = """
from dep import Box, Other
def value() -> int64:
    return 99
def main() -> int64:
    box = Box()
    other = Other()
    return box.value() + other.value()
"""
    ir = _compile_source(source, optimization, dependency=dependency)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"imported_method_identity_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_imported_generic_default_function_keeps_specialization_identity(
    optimization: int,
) -> None:
    """Generic specializations of imported default calls must not collide with same-named functions in the caller."""
    dependency = """
def bonus[T](value: T) -> int64:
    return 2
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = bonus(1)):
        self.value = other().value + extra
"""
    source = """
from dep import Box
def bonus(value: int64) -> int64:
    return 99
def consume(box: Box) -> int64:
    return box.value
def main() -> int64:
    box = Box(40)
    return consume(box)
"""
    ir = _compile_source(source, optimization, dependency=dependency)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"generic_default_dependency_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_multiple_imported_default_functions_keep_distinct_identities(
    optimization: int,
) -> None:
    """Same-named dependencies across modules and user symbol collisions still invoke their respective definitions."""
    source = """
from left import BoxLeft
from right import BoxRight
def bonus() -> int64:
    return 99
def left__bonus() -> int64:
    return 99
def consume(a: BoxLeft, b: BoxRight) -> int64:
    return a.value + b.value
def main() -> int64:
    a = BoxLeft(19)
    b = BoxRight(20)
    return consume(a, b)
"""
    with tempfile.TemporaryDirectory() as directory_name:
        directory = Path(directory_name)
        main = directory / "main.cy"
        _ = main.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        for module, class_name, value in (
            ("left", "BoxLeft", 1),
            ("right", "BoxRight", 2),
        ):
            dependency = f"""
def bonus() -> int64:
    return {value}
class {class_name}:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[{class_name}], extra: int64 = bonus()):
        self.value = other().value + extra
"""
            _ = (directory / f"{module}.cy").write_text(
                textwrap.dedent(dependency).lstrip(), encoding="utf-8"
            )
        ir = compile_file(
            str(main), search_paths=[directory_name, str(_ROOT)], opt_level=optimization
        )
        result = run_linked_main_result_isolated(
            ir,
            module_name=f"distinct_default_dependencies_{optimization}",
            opt_level=optimization,
        )
        assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
def test_copy_default_arguments_are_evaluated_once_in_order(optimization: int) -> None:
    """Multiple default values are each evaluated once in parameter order."""
    source = """
order: int64 = 0
def first() -> int64:
    global order
    order = order * 10 + 1
    return 1
def second() -> int64:
    global order
    order = order * 10 + 2
    return 1
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], a: int64 = first(), b: int64 = second()):
        self.value = other().value + a + b
def consume(box: Box) -> int64:
    if order == 12:
        return box.value
    return 0
def main() -> int64:
    box = Box(40)
    return consume(box)
"""
    ir = _compile_source(source, optimization)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"class_parameter_default_order_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("default", ("bonus", "get_bonus()"))
def test_imported_copy_default_native(optimization: int, default: str) -> None:
    """Separate builds preserve imported hook default values along with their function and global dependencies."""
    if not check_in_process_linker_capabilities().available:
        pytest.skip("当前平台不支持进程内原生链接")
    dependency = f"""
bonus: int64 = 2
def get_bonus() -> int64:
    return bonus
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = {default}):
        self.value = other().value + extra
    def get(self) -> int64:
        return self.value
"""
    source = """
from dep import Box
bonus: int64 = 99
def get_bonus() -> int64:
    return 99
def get() -> int64:
    return 99
def consume(bonus: int64, box: Box) -> int64:
    return box.get()
def main() -> int64:
    box = Box(40)
    return consume(99, box)
"""
    with tempfile.TemporaryDirectory() as directory_name:
        directory = Path(directory_name)
        main = directory / "main.cy"
        _ = main.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        _ = (directory / "dep.cy").write_text(
            textwrap.dedent(dependency).lstrip(), encoding="utf-8"
        )
        executable = directory / "program"
        built = subprocess.run(
            [
                sys.executable,
                "-m",
                "cyc.main",
                "build",
                f"-O{optimization}",
                "--dependency-source-imports",
                str(main),
                "-o",
                str(executable),
            ],
            cwd=_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert built.returncode == 0, built.stderr
        result = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False, timeout=10
        )
        assert result.returncode == 42, result.stderr


def _assert_inherited_copy_result(
    path: Path,
    optimization: int,
    backend: str,
    expected: int,
    *,
    dependency_source_imports: bool = False,
) -> None:
    if backend == "jit":
        ir = compile_file(
            str(path),
            search_paths=[str(path.parent), str(_ROOT)],
            opt_level=optimization,
        )
        result = run_linked_main_result_isolated(
            ir, module_name="inherited_copy", opt_level=optimization
        )
    else:
        if not check_in_process_linker_capabilities().available:
            pytest.skip("当前平台不支持进程内原生链接")
        executable = path.parent / "program"
        dependency_args = (
            ["--dependency-source-imports"] if dependency_source_imports else []
        )
        built = subprocess.run(
            [
                sys.executable,
                "-m",
                "cyc.main",
                "build",
                *dependency_args,
                f"-O{optimization}",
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
        assert built.returncode == 0, built.stderr
        result = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False, timeout=10
        )
    assert result.returncode == expected, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize("base_order", ("Left, Right", "Right, Left", "Middle, Right"))
@pytest.mark.parametrize(
    ("body", "expected"),
    (
        (
            "dest = Child(1)\n    dest = original\n    return dest.left * 10 + dest.right",
            112,
        ),
        ("dest = original\n    return dest.right", 42),
        (
            "dest = Child(1)\n    p: ref[Child] = ref(dest)\n    p() = original\n    return dest.left * 10 + dest.right",
            112,
        ),
        (
            "holder = Holder()\n    holder.child = original\n    return holder.child.left * 10 + holder.child.right",
            112,
        ),
        ("return consume(original)", 42),
    ),
)
def test_inherited_copy_hook_receives_declaring_base_address(
    tmp_path: Path,
    optimization: int,
    backend: str,
    base_order: str,
    body: str,
    expected: int,
) -> None:
    """Copy hooks under multiple inheritance must access their declaring base class subobject."""
    source = f"""\
class Left:
    def __init__(self):
        self.left = 0
class Middle(Left):
    def __init__(self):
        self.left = 0
        self.middle = 0
class Right:
    def __init__(self):
        self.right = 0
    def __assign__(self, other: cref[Right], extra: int64 = 2):
        self.right = other().right + extra
class Child({base_order}):
    def __init__(self, x: int64):
        self.left = 7
        self.right = x
        self.extra = 9
class Holder:
    def __init__(self):
        self.child = Child(1)
def consume(value: Child) -> int64:
    return value.right
def main() -> int64:
    original = Child(40)
    {body}
"""
    path = tmp_path / "main.cy"
    _ = path.write_text(source, encoding="utf-8")
    _assert_inherited_copy_result(path, optimization, backend, expected)


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_imported_inherited_copy_hook_uses_base_views(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """Both receiver and source in cross-module copying point to the base class declaring the hook."""
    dependency = """\
class Left:
    def __init__(self):
        self.left = 0
class Right:
    def __init__(self):
        self.right = 0
    def __assign__(self, other: cref[Right], extra: int64 = 2):
        self.right = other().right + extra
class Child(Left, Right):
    def __init__(self, x: int64):
        self.left = 7
        self.right = x
"""
    source = """\
from dep import Child
def consume(value: Child) -> int64:
    return value.right
def main() -> int64:
    original = Child(40)
    dest = Child(1)
    dest = original
    if dest.left == 7 and dest.right == 42:
        return consume(original)
    return 0
"""
    path = tmp_path / "main.cy"
    _ = path.write_text(source, encoding="utf-8")
    _ = (tmp_path / "dep.cy").write_text(dependency, encoding="utf-8")
    _assert_inherited_copy_result(
        path, optimization, backend, 42, dependency_source_imports=True
    )


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_inherited_copy_hook_with_empty_trailing_base(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """The receiver of a trailing empty base class may point to the end of the complete object."""
    source = """\
class Left:
    def __init__(self):
        self.left = 0
class Right:
    def __assign__(self, other: cref[Right]):
        pass
class Child(Left, Right):
    def __init__(self, x: int64):
        self.left = x
def main() -> int64:
    original = Child(40)
    dest = Child(42)
    dest = original
    return dest.left
"""
    path = tmp_path / "main.cy"
    _ = path.write_text(source, encoding="utf-8")
    _assert_inherited_copy_result(path, optimization, backend, 42)


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_inherited_copy_hook_exception_preserves_cleanup(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """When an inherited copy hook throws, completed writes and normal outer cleanup are preserved."""
    source = """\
destroyed: int64 = 0
class Guard:
    def __init__(self):
        pass
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
class Left:
    def __init__(self):
        self.left = 0
class Right:
    def __init__(self):
        self.right = 0
    def __assign__(self, other: cref[Right]):
        self.right = other().right + 2
        raise ValueError("copy")
class Child(Left, Right):
    def __init__(self, x: int64):
        self.left = 7
        self.right = x
def execute() -> int64:
    guard = Guard()
    original = Child(40)
    dest = Child(1)
    try:
        dest = original
    except ValueError:
        if dest.left == 7 and dest.right == 42:
            return 40
    return 1
def main() -> int64:
    value = execute()
    if destroyed == 1:
        return value + 2
    return 3
"""
    path = tmp_path / "main.cy"
    _ = path.write_text(source, encoding="utf-8")
    _assert_inherited_copy_result(path, optimization, backend, 42)


def test_parameter_copy_defaults_are_rebuilt_after_reinference() -> None:
    """Re-inference clears stale default values before repopulating from the current hook."""
    source = """
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = 2):
        self.value = other().value + extra
def consume(box: Box) -> int64:
    return box.value
def main() -> int64:
    box = Box(40)
    return consume(box)
"""
    with tempfile.TemporaryDirectory() as directory_name:
        path = Path(directory_name) / "main.cy"
        _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        module = run_post_inference_hir_passes(
            load_semantic_hir(
                str(path), search_paths=[directory_name, str(_ROOT)], compiled={}
            )
        )
        function = next(
            item
            for item in module.declarations
            if isinstance(item, HirFunction) and item.name.startswith("consume__class_")
        )
        param = function.params[0]
        assert len(param.class_assign_arguments) == 1
        inferrer = new_type_inferrer()
        inferrer.type_check_clear_inferred_function(function)
        assert param.class_assign_function is None
        assert param.class_assign_arguments == []
        _ = inferrer.infer(module)
        assert param.class_assign_function is not None
        assert len(param.class_assign_arguments) == 1
        argument = param.class_assign_arguments[0]
        assert isinstance(argument, HirLiteral)
        assert argument.value == 2


@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
def test_parameter_copy_default_under_typeflow_gates(gate: str, tmp_path: Path) -> None:
    """TypeFlow modes must not alter the results of implicit-copy default values."""
    source = """
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], extra: int64 = 2):
        self.value = other().value + extra
def consume(box: Box) -> int64:
    return box.value
def main() -> int64:
    box = Box(40)
    return consume(box)
"""
    path = tmp_path / "main.cy"
    _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    ir = compile_file(
        str(path), search_paths=[str(tmp_path), str(_ROOT)], typeflow_return_gate=gate
    )
    result = run_linked_main_result_isolated(
        ir, module_name=f"copy_default_gate_{gate}"
    )
    assert result.returncode == 42, result.stderr


def test_inline_symbol_prefix_tracks_cloned_specialization_name() -> None:
    """Inline qualification must not fold distinct specializations into one symbol or alter the external ABI."""
    template = HirFunction("bonus")
    template.symbol_identity.inline_name_prefix = "dep__2__"
    first = copy.deepcopy(template)
    first.name = "bonus__int64"
    second = copy.deepcopy(template)
    second.name = "bonus__float64"
    assert function_abi_symbol_name(first) == "dep__2__bonus__int64"
    assert function_abi_symbol_name(second) == "dep__2__bonus__float64"
    assert (
        function_abi_symbol_name(
            first, origin_module="dep", current_module="main", externalize_imported=True
        )
        == "dep__bonus__int64"
    )


@pytest.mark.parametrize("optimization", (0, 2))
def test_default_failure_cleans_completed_parameter_and_propagates(
    optimization: int,
) -> None:
    """Default-value exceptions propagate before entering the function body and clean up completed parameters."""
    source = """
live: int64 = 0
destroyed: int64 = 0
class Guard:
    def __init__(self):
        global live
        live = live + 1
    def __assign__(self, other: cref[Guard]):
        global live
        live = live + 1
    def __del__(self):
        global live
        live = live - 1
class Box:
    def __init__(self):
        pass
    def __assign__(self, other: cref[Box], extra: int64 = fail()):
        pass
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
def fail() -> int64:
    raise ValueError("default failed")
def consume(guard: Guard, box: Box):
    try:
        pass
    except ValueError:
        live = 99
def work():
    guard = Guard()
    box = Box()
    consume(guard, box)
def main() -> int64:
    try:
        work()
    except ValueError:
        if live == 0 and destroyed == 1:
            return 42
    return 0
"""
    ir = _compile_source(source, optimization)
    result = run_linked_main_result_isolated(
        ir,
        module_name=f"class_parameter_default_unwind_{optimization}",
        opt_level=optimization,
    )
    assert result.returncode == 42, result.stderr
