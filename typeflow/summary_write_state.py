"""TypeFlow summary write-state composition responsibility."""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.domain import AbstractValue, BindingFact
from typeflow.summary_direct_writes import SummaryDirectWriteState
from typeflow.summary_nested_writes import SummaryNestedWriteState

__all__: list[str] = [
    "SummaryWriteState",
    "combine_summary_write_state",
]


_GlobalWrites = dict[str, BindingFact]
_ParamFieldWrites = dict[tuple[int, str], AbstractValue]
_ParamIndexWrites = dict[tuple[int, object], AbstractValue]
_ParamFieldIndexWrites = dict[tuple[int, tuple[str, ...], object], AbstractValue]
_ParamIndexFieldWrites = dict[tuple[int, object, tuple[str, ...]], AbstractValue]
_ParamFieldIndexFieldWrites = dict[
    tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
]


@dataclass(frozen=True, slots=True)
class SummaryWriteState:
    """Store definite/maybe write sets for one summary solving iteration."""

    current_global_writes: _GlobalWrites
    next_global_writes: _GlobalWrites
    current_captured_writes: _GlobalWrites
    next_captured_writes: _GlobalWrites
    current_param_field_writes: _ParamFieldWrites
    next_param_field_writes: _ParamFieldWrites
    current_maybe_param_field_writes: _ParamFieldWrites
    next_maybe_param_field_writes: _ParamFieldWrites
    current_param_index_writes: _ParamIndexWrites
    next_param_index_writes: _ParamIndexWrites
    current_maybe_param_index_writes: _ParamIndexWrites
    next_maybe_param_index_writes: _ParamIndexWrites
    current_param_field_index_writes: _ParamFieldIndexWrites
    next_param_field_index_writes: _ParamFieldIndexWrites
    current_maybe_param_field_index_writes: _ParamFieldIndexWrites
    next_maybe_param_field_index_writes: _ParamFieldIndexWrites
    current_param_index_field_writes: _ParamIndexFieldWrites
    next_param_index_field_writes: _ParamIndexFieldWrites
    current_maybe_param_index_field_writes: _ParamIndexFieldWrites
    next_maybe_param_index_field_writes: _ParamIndexFieldWrites
    current_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    next_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    current_maybe_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    next_maybe_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    current_maybe_param_contained_field_writes: _ParamFieldWrites
    next_maybe_param_contained_field_writes: _ParamFieldWrites


def combine_summary_write_state(
    direct: SummaryDirectWriteState,
    nested: SummaryNestedWriteState,
) -> SummaryWriteState:
    """Combine direct and nested write states while preserving original field order."""

    return SummaryWriteState(
        current_global_writes=direct.current_global_writes,
        next_global_writes=direct.next_global_writes,
        current_captured_writes=direct.current_captured_writes,
        next_captured_writes=direct.next_captured_writes,
        current_param_field_writes=direct.current_param_field_writes,
        next_param_field_writes=direct.next_param_field_writes,
        current_maybe_param_field_writes=direct.current_maybe_param_field_writes,
        next_maybe_param_field_writes=direct.next_maybe_param_field_writes,
        current_param_index_writes=direct.current_param_index_writes,
        next_param_index_writes=direct.next_param_index_writes,
        current_maybe_param_index_writes=direct.current_maybe_param_index_writes,
        next_maybe_param_index_writes=direct.next_maybe_param_index_writes,
        current_param_field_index_writes=direct.current_param_field_index_writes,
        next_param_field_index_writes=direct.next_param_field_index_writes,
        current_maybe_param_field_index_writes=(
            direct.current_maybe_param_field_index_writes
        ),
        next_maybe_param_field_index_writes=(
            direct.next_maybe_param_field_index_writes
        ),
        current_param_index_field_writes=nested.current_param_index_field_writes,
        next_param_index_field_writes=nested.next_param_index_field_writes,
        current_maybe_param_index_field_writes=(
            nested.current_maybe_param_index_field_writes
        ),
        next_maybe_param_index_field_writes=(
            nested.next_maybe_param_index_field_writes
        ),
        current_param_field_index_field_writes=(
            nested.current_param_field_index_field_writes
        ),
        next_param_field_index_field_writes=(
            nested.next_param_field_index_field_writes
        ),
        current_maybe_param_field_index_field_writes=(
            nested.current_maybe_param_field_index_field_writes
        ),
        next_maybe_param_field_index_field_writes=(
            nested.next_maybe_param_field_index_field_writes
        ),
        current_maybe_param_contained_field_writes=(
            nested.current_maybe_param_contained_field_writes
        ),
        next_maybe_param_contained_field_writes=(
            nested.next_maybe_param_contained_field_writes
        ),
    )
