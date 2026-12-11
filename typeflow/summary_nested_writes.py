"""TypeFlow summary nested parameter-write join responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from typeflow.domain import AbstractValue
from typeflow.engine_model import EffectContext
from typeflow.functions import FunctionKey, FunctionSummary
from typeflow.type_env import TypeEnv

__all__: list[str] = [
    "SummaryNestedWriteState",
    "join_summary_nested_writes",
]


_ParamFieldWrites = dict[tuple[int, str], AbstractValue]
_ParamFieldIndexWrites = dict[tuple[int, tuple[str, ...], object], AbstractValue]
_ParamIndexFieldWrites = dict[tuple[int, object, tuple[str, ...]], AbstractValue]
_ParamFieldIndexFieldWrites = dict[
    tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
]


@dataclass(frozen=True, slots=True)
class SummaryNestedWriteState:
    """Store definite/maybe results of deep parameter write paths for one iteration."""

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


def join_summary_nested_writes(
    *,
    param_index_field_writes_from_result: Callable[..., _ParamIndexFieldWrites],
    param_field_index_field_writes_from_result: Callable[
        ..., _ParamFieldIndexFieldWrites
    ],
    param_contained_field_writes_from_result: Callable[..., _ParamFieldWrites],
    join_index_field_writes: Callable[
        [_ParamIndexFieldWrites, _ParamIndexFieldWrites], _ParamIndexFieldWrites
    ],
    join_field_index_field_writes: Callable[
        [_ParamFieldIndexFieldWrites, _ParamFieldIndexFieldWrites],
        _ParamFieldIndexFieldWrites,
    ],
    join_field_writes: Callable[
        [_ParamFieldWrites, _ParamFieldWrites], _ParamFieldWrites
    ],
    key: FunctionKey,
    effect_context: EffectContext,
    effect_env: TypeEnv,
    summary: FunctionSummary,
) -> SummaryNestedWriteState:
    """Extract and merge deep parameter writes for a single summary iteration."""

    current_param_index_field_writes = param_index_field_writes_from_result(
        effect_context.param_indices, effect_env
    )
    current_maybe_param_index_field_writes = param_index_field_writes_from_result(
        effect_context.param_indices, effect_env, include_maybe=True
    )
    current_param_field_index_field_writes = param_field_index_field_writes_from_result(
        effect_context.param_indices, effect_env
    )
    current_maybe_param_field_index_field_writes = (
        param_field_index_field_writes_from_result(
            effect_context.param_indices, effect_env, include_maybe=True
        )
    )
    current_maybe_param_contained_field_writes = (
        param_contained_field_writes_from_result(key, effect_env, include_maybe=True)
    )
    return SummaryNestedWriteState(
        current_param_index_field_writes=current_param_index_field_writes,
        next_param_index_field_writes=join_index_field_writes(
            summary.param_index_field_writes, current_param_index_field_writes
        ),
        current_maybe_param_index_field_writes=current_maybe_param_index_field_writes,
        next_maybe_param_index_field_writes=join_index_field_writes(
            summary.maybe_param_index_field_writes,
            current_maybe_param_index_field_writes,
        ),
        current_param_field_index_field_writes=current_param_field_index_field_writes,
        next_param_field_index_field_writes=join_field_index_field_writes(
            summary.param_field_index_field_writes,
            current_param_field_index_field_writes,
        ),
        current_maybe_param_field_index_field_writes=(
            current_maybe_param_field_index_field_writes
        ),
        next_maybe_param_field_index_field_writes=join_field_index_field_writes(
            summary.maybe_param_field_index_field_writes,
            current_maybe_param_field_index_field_writes,
        ),
        current_maybe_param_contained_field_writes=(
            current_maybe_param_contained_field_writes
        ),
        next_maybe_param_contained_field_writes=join_field_writes(
            summary.maybe_param_contained_field_writes,
            current_maybe_param_contained_field_writes,
        ),
    )
