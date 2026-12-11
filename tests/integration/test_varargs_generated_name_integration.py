"""Verify internal names for variadic and keyword specializations do not overwrite user bindings."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_SOURCES: dict[str, str] = {
    "varargs_local": """\
def calculate(*xs: int64) -> int64:
    _xs_0 = 1
    result = 0
    for item in xs:
        result = result + item
    return result + _xs_0 - 1
def main() -> int64:
    return calculate(40, 2)
""",
    "varargs_fixed": """\
def calculate(_xs_0: int64, *xs: int64) -> int64:
    result = _xs_0
    for item in xs:
        result = result + item
    return result
def main() -> int64:
    return calculate(40, 2)
""",
    "varargs_global": """\
_xs_0: int64 = 40
def calculate(*xs: int64) -> int64:
    global _xs_0
    result = _xs_0
    for item in xs:
        result = result + item
    return result
def main() -> int64:
    return calculate(2)
""",
    "mixed_generated": """\
def calculate(*kw_a: int64, **kw: int64) -> int64:
    result = 0
    for value in kw_a:
        result = result + value
    return result + kw["a_0"]
def main() -> int64:
    return calculate(40, a_0=2)
""",
    "static_runtime_generated": """\
def make() -> dict[str, int64]:
    return {"a": 40}
def calculate(**kw: int64) -> int64:
    return kw["a"] + kw["runtime_dict"]
def main() -> int64:
    return calculate(runtime_dict=2, **make())
""",
    "kwargs_local": """\
def calculate(**kw: int64) -> int64:
    _kw_a = 40
    return _kw_a + kw["a"]
def main() -> int64:
    return calculate(a=2)
""",
    "kwargs_runtime_local": """\
def calculate(**kw: int64) -> int64:
    _kw_runtime_dict = 40
    return _kw_runtime_dict + kw["a"]
def make() -> dict[str, int64]:
    return {"a": 2}
def main() -> int64:
    data = make()
    return calculate(**data)
""",
    "keyword_source_name": """\
def calculate(**kw: int64) -> int64:
    return kw["a"] + kw["_kw_a"]
def main() -> int64:
    return calculate(a=2, _kw_a=40)
""",
    "match_binding": """\
def total(*xs: int64) -> int64:
    result = 40
    for item in xs:
        match item:
            case 2 as _xs_0:
                result = result + _xs_0
            case _:
                pass
    return result
def main() -> int64:
    return total(2)
""",
    "generic_multiple_instances": """\
def calculate[T](*xs: T) -> int64:
    _xs_0 = 20
    total = _xs_0
    for item in xs:
        total = total + item
    return total
def main() -> int64:
    a: int64 = 1
    b: int32 = 1
    return calculate(a) + calculate(b)
""",
    "generic_function": """\
def calculate[T](*xs: T) -> int64:
    _xs_0 = 40
    total = _xs_0
    for item in xs:
        total = total + item
    return total
def main() -> int64:
    return calculate(2)
""",
    "default_global": """\
_xs_0: int64 = 40
def calculate(*xs: int64, offset: int64 = _xs_0) -> int64:
    result = 0
    for item in xs:
        result = result + item
    return offset + result
def main() -> int64:
    return calculate(2)
""",
    "class_alias": """\
class Box:
    value: int64
    def __init__(self, value: int64):
        self.value = value
def calculate(*xs: int64) -> int64:
    _xs_0 = Box
    box = _xs_0(40)
    result = box.value
    for item in xs:
        result = result + item
    return result
def main() -> int64:
    return calculate(2)
""",
    "kwargs_fixed": """\
def calculate(_kw_a: int64, **kw: int64) -> int64:
    return _kw_a + kw["a"]
def main() -> int64:
    return calculate(40, a=2)
""",
}


@pytest.mark.parametrize("case", tuple(_SOURCES))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize("opt_level", (0, 2))
def test_generated_parameter_does_not_shadow_user_binding(
    tmp_path: Path, case: str, backend: str, opt_level: int
) -> None:
    """Execute name collisions across locals, parameters, and dynamic kwargs of different types."""
    _, ir = compile_source(_SOURCES[case])
    _assert_ir_result(ir, tmp_path, backend, opt_level)


def _assert_ir_result(ir: str, tmp_path: Path, backend: str, opt_level: int) -> None:
    if backend == "jit":
        result = run_linked_main_result_isolated(ir, opt_level=opt_level)
    else:
        if not check_in_process_linker_capabilities().available:
            pytest.skip("本机缺少进程内 native 链接器")
        ir_file = tmp_path / "input.ll"
        obj_file = tmp_path / "program.o"
        executable = tmp_path / "program"
        _ = ir_file.write_text(ir, encoding="utf-8")
        script = """\
import sys
from pathlib import Path
from cyc.support import emit_object, link_exe, link_support_into_module
level = int(sys.argv[4])
linked = link_support_into_module(Path(sys.argv[1]).read_text(encoding="utf-8"), opt_level=level)
emit_object(linked, sys.argv[2], opt_level=level)
link_exe(sys.argv[2], sys.argv[3])
"""
        build = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(ir_file),
                str(obj_file),
                str(executable),
                str(opt_level),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert build.returncode == 0, build.stderr
        result = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False
        )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize("opt_level", (0, 2))
def test_imported_kwargs_parameter_does_not_shadow_local(
    tmp_path: Path, backend: str, opt_level: int
) -> None:
    """Keyword instantiations from imported modules preserve original function locals."""
    _ = (tmp_path / "dep.cy").write_text(
        'def calculate(**kw: int64) -> int64:\n    _kw_a = 40\n    return _kw_a + kw["a"]\n',
        encoding="utf-8",
    )
    main = tmp_path / "main.cy"
    _ = main.write_text(
        "from dep import calculate\ndef main() -> int64:\n    return calculate(a=2)\n",
        encoding="utf-8",
    )
    ir = compile_file(
        str(main), search_paths=[str(tmp_path), str(Path.cwd())], compiled={}
    )
    _assert_ir_result(ir, tmp_path, backend, opt_level)
