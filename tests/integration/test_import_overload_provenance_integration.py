"""Verify cross-module overload ABI and generated members remain consistent across JIT and native."""

import subprocess
import sys
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_FIXTURES = _ROOT / "tests" / "fixtures" / "import_overload_provenance"


@pytest.mark.parametrize("opt_level", [0, 2])
def test_imported_overloads_and_generated_method_in_jit(opt_level: int) -> None:
    ir = compile_file(
        str(_FIXTURES / "entry.cy"),
        search_paths=[str(_FIXTURES), str(_ROOT)],
        compiled={},
        opt_level=opt_level,
    )
    result = run_linked_main_result_isolated(
        ir, module_name="import_overload_provenance", opt_level=opt_level
    )
    assert result.returncode == 42, result.stderr
    assert not result.stderr


@pytest.mark.parametrize("opt_level", [0, 2])
def test_imported_overloads_and_generated_method_in_native(
    opt_level: int, tmp_path: Path
) -> None:
    if not check_in_process_linker_capabilities().available:
        pytest.skip("缺少项目支持的进程内链接能力")
    executable = tmp_path / "program"
    build = subprocess.run(
        [
            sys.executable,
            "-m",
            "cyc.main",
            "build",
            f"-O{opt_level}",
            str(_FIXTURES / "entry.cy"),
            "-o",
            str(executable),
        ],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stderr
    result = subprocess.run(
        [str(executable)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 42, result.stderr
    assert not result.stderr
