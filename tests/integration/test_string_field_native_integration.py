"""Verify string field layout handling by the real native provider."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file


def _run_jit(ir: str, directory: Path, root: Path, optimization: int) -> int:
    ir_path = directory / "module.ll"
    _ = ir_path.write_text(ir, encoding="utf-8")
    script = (
        "import sys; from pathlib import Path; "
        "from tests.integration.lljit_execution_helpers import run_linked_main_value; "
        "ir = Path(sys.argv[1]).read_text(encoding='utf-8'); "
        "result = run_linked_main_value(ir, entry_symbol='main', "
        "opt_level=int(sys.argv[2])); raise SystemExit(result % 256)"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(ir_path), str(optimization)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode >= 0, result.stderr
    return result.returncode


def _run_native(
    source: Path, directory: Path, root: Path, optimization: int, *, dependencies: bool
) -> int:
    if not check_in_process_linker_capabilities().available:
        pytest.skip("当前平台不支持进程内原生链接")
    executable = directory / "program"
    dependency_flags = ["--dependency-source-imports"] if dependencies else []
    built = subprocess.run(
        [
            sys.executable,
            "-m",
            "cyc.main",
            "build",
            *dependency_flags,
            f"-O{optimization}",
            str(source),
            "-o",
            str(executable),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert built.returncode == 0, built.stderr
    result = subprocess.run(
        [str(executable)], capture_output=True, text=True, check=False, timeout=30
    )
    assert result.returncode >= 0, result.stderr
    return result.returncode


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize(
    ("expression", "expected"),
    (
        ("item.text.byte_at(1)", 195),
        ("len(item.text.byte_slice(1, 3))", 2),
        ("item.text.codepoint_at(1)", 233),
        ("item.text.codepoint_len()", 3),
        ("item.text.grapheme_len()", 3),
    ),
)
def test_string_field_preserves_byte_pointer_metadata(
    tmp_path: Path, optimization: int, backend: str, expression: str, expected: int
) -> None:
    """Real provider can read byte and Unicode views of string fields."""
    root = Path(__file__).resolve().parents[2]
    source = tmp_path / "main.cy"
    _ = source.write_text(
        f"""\
class Label:
    text: str
    def __init__(self):
        self.text = "AéB"
def main() -> int64:
    item = Label()
    if {expression} == {expected}:
        return 42
    return 1
""",
        encoding="utf-8",
    )
    if backend == "jit":
        ir = compile_file(
            str(source), search_paths=[str(tmp_path), str(root)], opt_level=optimization
        )
        assert _run_jit(ir, tmp_path, root, optimization) == 42
        return
    assert _run_native(source, tmp_path, root, optimization, dependencies=False) == 42


@pytest.mark.parametrize(
    ("setup", "expression"),
    (
        ('pair: tuple[str, int64] = ("abc", 1)', "pair[0].byte_at(1)"),
        ('items: list[str] = ["abc"]', "items[0].byte_at(1)"),
        ('items: array[str, 1] = array[str, 1](["abc"])', "items[0].byte_at(1)"),
    ),
)
def test_aggregate_string_elements_preserve_byte_pointer_metadata(
    tmp_path: Path, setup: str, expression: str
) -> None:
    """tuple, list, and array elements preserve the same string read contract."""
    root = Path(__file__).resolve().parents[2]
    source = tmp_path / "aggregate.cy"
    _ = source.write_text(
        f"def main() -> int64:\n    {setup}\n    return {expression}\n",
        encoding="utf-8",
    )
    ir = compile_file(str(source), search_paths=[str(tmp_path), str(root)])
    assert _run_jit(ir, tmp_path, root, 0) == 98


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_imported_class_string_field_keeps_layout(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """Cross-module class fields preserve the string data pointer layout."""
    root = Path(__file__).resolve().parents[2]
    _ = (tmp_path / "model.cy").write_text(
        """\
class Label:
    text: str
    def __init__(self):
        self.text = "abc"
""",
        encoding="utf-8",
    )
    source = tmp_path / "main.cy"
    _ = source.write_text(
        """\
from model import Label
def main() -> int64:
    item = Label()
    if item.text.byte_at(1) == 98:
        return 42
    return 1
""",
        encoding="utf-8",
    )
    if backend == "jit":
        ir = compile_file(
            str(source), search_paths=[str(tmp_path), str(root)], opt_level=optimization
        )
        assert _run_jit(ir, tmp_path, root, optimization) == 42
    else:
        assert (
            _run_native(source, tmp_path, root, optimization, dependencies=True) == 42
        )
