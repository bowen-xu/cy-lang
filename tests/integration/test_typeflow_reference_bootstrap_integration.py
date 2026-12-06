"""验证 TypeFlow 预分析按已解析声明识别引用读取。"""

from __future__ import annotations

from pathlib import Path

import pytest

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated


@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
@pytest.mark.parametrize("opt_level", (0, 2))
@pytest.mark.parametrize(
    "source_text",
    (
        """\
def main() -> int64:
    number: int64 = 42
    value: ref[int64] = ref(number)
    return value()
""",
        """\
def read(value: ref[int64]) -> int64:
    return value()
def read_const(value: cref[int64]) -> int64:
    return value()
def call(value: callable[[], int64]) -> int64:
    return value()
def answer() -> int64:
    return 2
def main() -> int64:
    first: int64 = 20
    second: int64 = 20
    return read(ref(first)) + read_const(cref(second)) + call(answer)
""",
    ),
)
def test_annotated_reference_calls_in_bootstrap(
    tmp_path: Path, gate: str, opt_level: int, source_text: str
) -> None:
    """同名引用及 callable 以声明类型区分，且与 gate 无关。"""
    path = tmp_path / "ref_bootstrap.cy"
    _ = path.write_text(source_text, encoding="utf-8")
    ir = compile_file(
        str(path), search_paths=[str(tmp_path), "."], typeflow_return_gate=gate
    )
    result = run_linked_main_result_isolated(ir, opt_level=opt_level)
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("gate", ("off", "audit", "enforce"))
@pytest.mark.parametrize("opt_level", (0, 2))
def test_generic_type_object_does_not_resolve_to_caller_reference(
    tmp_path: Path, gate: str, opt_level: int
) -> None:
    """类型形参的具体类型对象不被调用者的同名引用遮蔽。"""
    path = tmp_path / "generic_ref_shadow.cy"
    _ = path.write_text(
        """\
def zero[T](seed: T) -> T:
    return T()
def caller(T: ref[int64]) -> int64:
    return zero(42) + 42
def main() -> int64:
    value: int64 = 9
    return caller(ref(value))
""",
        encoding="utf-8",
    )
    ir = compile_file(
        str(path), search_paths=[str(tmp_path), "."], typeflow_return_gate=gate
    )
    result = run_linked_main_result_isolated(ir, opt_level=opt_level)
    assert result.returncode == 42, result.stderr
