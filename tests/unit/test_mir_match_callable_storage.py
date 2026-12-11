"""Verify that match scrutinee loads preserve recursive callable storage ABI."""

from __future__ import annotations

from pathlib import Path

import pytest

from cyc.hir.modules import load_semantic_hir
from cyc.mir.ir import MirInstr, MirVar, Opcode
from cyc.mir.lower import MirLowerer


@pytest.mark.parametrize(
    ("source_text", "minimum_loads"),
    (
        (
            """\
def fail(x: int64) -> int64:
    raise RuntimeError("boom")
    return x
def run(value: variant[callable[[int64], int64], int64]) -> int64:
    match value:
        case callable[[int64], int64] as f:
            return f(5)
        case int64 as n:
            return n
    return 0
def main() -> int64:
    value: variant[callable[[int64], int64], int64] = fail
    try:
        return run(value)
    except RuntimeError:
        return 42
""",
            4,
        ),
        (
            """\
def run(value: tuple[callable[[int64], int64], int64]) -> int64:
    match value:
        case (callable[[int64], int64], int64) as pair:
            return 42
    return 0
def main() -> int64:
    return 0
""",
            1,
        ),
        (
            """\
def run(value: variant[tuple[callable[[int64], int64], int64], int64]) -> int64:
    match value:
        case (callable[[int64], int64], int64) as pair:
            return 42
        case int64 as number:
            return number
    return 0
def main() -> int64:
    return 0
""",
            1,
        ),
        (
            """\
class Box:
    value: int64
    def __init__(self, value: int64):
        self.value = value
def run(value: variant[Box, callable[[int64], int64]]) -> int64:
    match value:
        case Box(value: 42):
            return 42
        case callable[[int64], int64] as f:
            return f(5)
    return 0
def main() -> int64:
    return 0
""",
            1,
        ),
    ),
)
def test_match_subject_load_preserves_callable_storage_abi(
    tmp_path: Path, source_text: str, minimum_loads: int
) -> None:
    """Propagate the source slot callable ABI when loading variant and tuple scrutinees."""
    source = tmp_path / "case.cy"
    _ = source.write_text(source_text, encoding="utf-8")
    root = Path(__file__).resolve().parents[2]
    hir = load_semantic_hir(
        str(source),
        search_paths=[str(tmp_path), str(root)],
        compiled={},
        include_entry_declarations=True,
    )
    mir = MirLowerer().lower_module(hir)
    function = next(function for function in mir.functions if function.name == "run")
    loads: list[tuple[MirVar, MirVar]] = []
    for block in function.blocks.values():
        for instruction in block.instructions:
            if (
                not isinstance(instruction, MirInstr)
                or instruction.opcode != Opcode.LOAD
            ):
                continue
            if instruction.dest is None or instruction.lhs is None:
                continue
            origin = instruction.lhs.value
            if isinstance(origin, MirVar) and origin.callable_storage_abi is not None:
                loads.append((instruction.dest, origin))
    assert len(loads) >= minimum_loads
    for value, origin in loads:
        assert value.callable_storage_abi == origin.callable_storage_abi


def test_match_rvalue_subject_slot_preserves_callable_storage_abi(
    tmp_path: Path,
) -> None:
    """Preserve the call result ABI across the storage slot and subsequent loads of rvalue scrutinees."""
    source = tmp_path / "case.cy"
    _ = source.write_text(
        """\
def make(value: tuple[callable[[int64], int64], int64]) -> tuple[callable[[int64], int64], int64]:
    return value
def run(value: tuple[callable[[int64], int64], int64]) -> int64:
    match make(value):
        case (callable[[int64], int64], int64) as pair:
            return 42
    return 0
def main() -> int64:
    return 0
""",
        encoding="utf-8",
    )
    root = Path(__file__).resolve().parents[2]
    hir = load_semantic_hir(
        str(source),
        search_paths=[str(tmp_path), str(root)],
        compiled={},
        include_entry_declarations=True,
    )
    function = next(
        function
        for function in MirLowerer().lower_module(hir).functions
        if function.name == "run"
    )
    instructions = [
        instruction
        for block in function.blocks.values()
        for instruction in block.instructions
        if isinstance(instruction, MirInstr)
    ]
    stores = [
        instruction
        for instruction in instructions
        if instruction.opcode == Opcode.STORE
        and instruction.lhs is not None
        and instruction.rhs is not None
        and isinstance(instruction.lhs.value, MirVar)
        and isinstance(instruction.rhs.value, MirVar)
        and instruction.lhs.value.callable_storage_abi is not None
    ]
    assert stores
    subject_loads = 0
    for store in stores:
        assert store.lhs is not None and store.rhs is not None
        assert isinstance(store.lhs.value, MirVar)
        assert isinstance(store.rhs.value, MirVar)
        assert (
            store.rhs.value.callable_storage_abi == store.lhs.value.callable_storage_abi
        )
        for instruction in instructions:
            if (
                instruction.opcode == Opcode.LOAD
                and instruction.lhs is not None
                and instruction.lhs.value is store.rhs.value
                and instruction.dest is not None
            ):
                assert instruction.dest.callable_storage_abi == (
                    store.lhs.value.callable_storage_abi
                )
                subject_loads += 1
    assert subject_loads
