"""Pre-analysis should treat keyword variadic parameters as dicts."""

from __future__ import annotations

from pathlib import Path

import pytest

from cyc.compiler import CompileError, compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated


@pytest.mark.parametrize("mode", ["off", "audit", "enforce", "apply"])
@pytest.mark.parametrize(
    "source_text",
    [
        """\
def f(**kw: int64) -> int64:
    return kw["a"]
def main() -> int64:
    return f(a=42)
""",
        """\
def f(**kw: dict[str, int64]) -> int64:
    return kw["a"]["x"]
def main() -> int64:
    return f(a={"x": 42})
""",
        """\
def make() -> dict[str, int64]:
    return {"a": 42}
def f(**kw: int64) -> int64:
    return kw["a"]
def main() -> int64:
    return f(**make())
""",
    ],
)
def test_kwargs_parameter_index_is_available_in_bootstrap(
    tmp_path: Path, mode: str, source_text: str
) -> None:
    """All four TypeFlow gates execute the same static keyword calls."""
    source = tmp_path / "kwargs.cy"
    source.write_text(source_text)
    ir = compile_file(
        str(source), search_paths=[str(tmp_path), "."], typeflow_return_gate=mode
    )
    result = run_linked_main_result_isolated(ir, module_name=f"kwargs_bootstrap_{mode}")
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("mode", ["off", "audit", "enforce", "apply"])
@pytest.mark.parametrize(
    "source_text",
    [
        """\
def f(**kw: int64) -> str:
    return kw["a"]
def main() -> int64:
    if f(a="hello") == "hello":
        return 42
    return 1
""",
        """\
def make() -> dict[str, str]:
    return {"a": "hello"}
def f(**kw: int64) -> str:
    return kw["a"]
def main() -> int64:
    if f(**make()) == "hello":
        return 42
    return 1
""",
    ],
)
def test_kwargs_value_annotation_rejects_incompatible_values(
    tmp_path: Path, mode: str, source_text: str
) -> None:
    """Explicit and dynamic keyword arguments must still satisfy the variadic parameter's element annotation."""
    source = tmp_path / "kwargs_bad.cy"
    source.write_text(source_text)
    with pytest.raises(CompileError) as error:
        _ = compile_file(
            str(source), search_paths=[str(tmp_path), "."], typeflow_return_gate=mode
        )
    message = str(error.value)
    if mode == "apply":
        assert "no overload" in message and "a=str" in message
    else:
        assert "Cannot assign str to int64" in message
