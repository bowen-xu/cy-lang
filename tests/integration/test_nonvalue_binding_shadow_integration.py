"""Verify binding identity when local variables shadow functions and type declarations."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_CASES: dict[str, str] = {
    "module_function": """\
def inc(x: int64) -> int64:
    return x + 1
def dec(x: int64) -> int64:
    return x - 1
def main() -> int64:
    inc: callable[[int64], int64] = dec
    return inc(43)
""",
    "local_function": """\
def main() -> int64:
    def inc(x: int64) -> int64:
        return x + 1
    def dec(x: int64) -> int64:
        return x - 1
    inc: callable[[int64], int64] = dec
    return inc(43)
""",
    "class": """\
class Box:
    value: int64 = 99
def main() -> int64:
    Box = 42
    return Box
""",
    "type_alias": """\
Alias = int64
def main() -> int64:
    Alias = 42
    return Alias
""",
    "initializer_reads_function": """\
def inc(x: int64) -> int64:
    return x + 1
def main() -> int64:
    inc: callable[[int64], int64] = inc
    return inc(41)
""",
    "branch_function": """\
def inc(x: int64) -> int64:
    return x + 1
def dec(x: int64) -> int64:
    return x - 1
def main() -> int64:
    if True:
        inc: callable[[int64], int64] = dec
    return inc(43)
""",
}


@pytest.mark.parametrize("case", tuple(_CASES))
@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
@pytest.mark.parametrize("optimization", (0, 2))
def test_nonvalue_binding_shadow_jit(
    tmp_path: Path, case: str, gate: str, optimization: int
) -> None:
    """Local variables bind to their own storage while still reading the original declaration during initialization."""
    source = tmp_path / "main.cy"
    _ = source.write_text(_CASES[case], encoding="utf-8")
    ir = compile_file(
        str(source),
        search_paths=[str(tmp_path), str(_ROOT)],
        compiled={},
        opt_level=optimization,
        typeflow_return_gate=gate,
    )
    result = run_linked_main_result_isolated(
        ir, module_name=f"nonvalue_shadow_{case}_{gate}", opt_level=optimization
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize(
    "case", ("module_function", "local_function", "initializer_reads_function")
)
@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
@pytest.mark.parametrize("optimization", (0, 2))
def test_nonvalue_binding_shadow_native(
    tmp_path: Path, case: str, gate: str, optimization: int
) -> None:
    """Native artifacts invoke local callables following the same lexical binding rules."""
    if not check_in_process_linker_capabilities().available:
        pytest.skip("当前平台不支持进程内原生链接")
    source = tmp_path / "main.cy"
    _ = source.write_text(_CASES[case], encoding="utf-8")
    executable = tmp_path / "program"
    built = subprocess.run(
        [
            sys.executable,
            "-m",
            "cyc.main",
            "build",
            f"-O{optimization}",
            f"--typeflow-return-gate={gate}",
            str(source),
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
        [str(executable)], capture_output=True, text=True, check=False, timeout=30
    )
    assert result.returncode == 42, result.stderr
