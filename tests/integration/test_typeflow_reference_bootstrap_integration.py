"""Verify TypeFlow pre-analysis identifies ref reads by resolved declarations."""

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
    """Same-named refs and callables are distinguished by declared type regardless of gate."""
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
    """Concrete type objects for type parameters are not shadowed by caller refs of the same name."""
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
