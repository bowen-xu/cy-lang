"""Verify that duplicate explicit keyword arguments in a call are not overwritten by the HIR dict."""

from __future__ import annotations

from pathlib import Path

import pytest

from cyc.compiler import CompileError, compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_SOURCE = """\
def target(value: int64) -> int64:
    return value

class Box:
    def __init__(self, value: int64):
        pass

    def method(self, value: int64) -> int64:
        return value

class Generic[T]:
    def __init__(self, value: int64):
        pass

def main() -> int64:
    {statement}
    return 42
"""


@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
@pytest.mark.parametrize(
    "statement",
    (
        "target(value=1, value=2)",
        "Box(1).method(value=1, value=2)",
        "box = new Box(value=1, value=2)",
        "box = Generic[int64](value=1, value=2)",
        "target(value=target(value=1, value=2))",
    ),
)
def test_duplicate_explicit_keyword_is_rejected(
    tmp_path: Path, gate: str, statement: str
) -> None:
    """Preserve existing type-error diagnostics for duplicate keyword arguments across all call forms."""
    path = tmp_path / "duplicate_keyword.cy"
    _ = path.write_text(_SOURCE.format(statement=statement), encoding="utf-8")
    with pytest.raises(
        CompileError,
        match=r"Type error in .*duplicate_keyword\.cy: Keyword argument value passed multiple times",
    ):
        _ = compile_file(
            str(path), search_paths=[str(tmp_path), "."], typeflow_return_gate=gate
        )


@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
def test_duplicate_explicit_and_literal_unpack_keyword_remains_rejected(
    tmp_path: Path, gate: str
) -> None:
    """Continue rejecting cases where an explicit keyword collides with a key from literal unpacking."""
    path = tmp_path / "duplicate_unpack.cy"
    _ = path.write_text(
        _SOURCE.format(statement='target(value=1, **{"value": 2})'),
        encoding="utf-8",
    )
    with pytest.raises(
        CompileError, match=r"Keyword argument value passed multiple times|no overload"
    ):
        _ = compile_file(
            str(path), search_paths=[str(tmp_path), "."], typeflow_return_gate=gate
        )


@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
@pytest.mark.parametrize("opt_level", (0, 2))
def test_duplicate_dictionary_keys_are_not_call_keywords(
    tmp_path: Path, gate: str, opt_level: int
) -> None:
    """Duplicate keys in dict literals are handled by dict runtime semantics and are not duplicate keyword arguments."""
    path = tmp_path / "duplicate_dict_key.cy"
    _ = path.write_text(
        """\
def read(value: dict[str, int64]) -> int64:
    return value["same"]
def main() -> int64:
    return read(value={"same": 1, "same": 42})
""",
        encoding="utf-8",
    )
    ir = compile_file(
        str(path), search_paths=[str(tmp_path), "."], typeflow_return_gate=gate
    )
    result = run_linked_main_result_isolated(ir, opt_level=opt_level)
    assert result.returncode == 42, result.stderr
