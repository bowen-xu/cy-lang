"""TypeFlow function-summary parameter delete join responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from typeflow.domain import TypeEnv
from typeflow.engine_model import EffectContext
from typeflow.functions import FunctionKey, FunctionSummary

__all__: list[str] = [
    "SummaryDeleteState",
    "join_summary_param_deletes",
]


@dataclass(frozen=True, slots=True)
class SummaryDeleteState:
    """Store parameter delete sets from a single summary solving round."""

    current_param_deletes: frozenset[int]
    next_param_deletes: frozenset[int]
    next_maybe_param_deletes: frozenset[int]
    next_param_field_deletes: frozenset[tuple[int, tuple[str, ...]]]
    next_param_index_deletes: frozenset[tuple[int, object]]
    next_param_field_index_deletes: frozenset[tuple[int, tuple[str, ...], object]]
    next_param_index_field_deletes: frozenset[tuple[int, object, tuple[str, ...]]]
    next_param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ]
    next_maybe_param_field_deletes: frozenset[tuple[int, tuple[str, ...]]]
    next_maybe_param_index_deletes: frozenset[tuple[int, object]]
    next_maybe_param_field_index_deletes: frozenset[tuple[int, tuple[str, ...], object]]
    next_maybe_param_index_field_deletes: frozenset[tuple[int, object, tuple[str, ...]]]
    next_maybe_param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ]


def join_summary_param_deletes(
    *,
    param_deletes_from_result: Callable[..., frozenset[int]],
    param_child_deletes_from_result: Callable[
        ...,
        tuple[
            frozenset[tuple[int, tuple[str, ...]]],
            frozenset[tuple[int, object]],
            frozenset[tuple[int, tuple[str, ...], object]],
            frozenset[tuple[int, object, tuple[str, ...]]],
            frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]],
        ],
    ],
    key: FunctionKey,
    effect_context: EffectContext,
    effect_env: TypeEnv,
    summary: FunctionSummary,
) -> SummaryDeleteState:
    """Extract and merge parameter delete effects for a single summary iteration."""

    current_param_deletes = param_deletes_from_result(key, effect_env)
    current_maybe_param_deletes = param_deletes_from_result(
        key,
        effect_env,
        include_maybe=True,
    )
    (
        current_param_field_deletes,
        current_param_index_deletes,
        current_param_field_index_deletes,
        current_param_index_field_deletes,
        current_param_field_index_field_deletes,
    ) = param_child_deletes_from_result(
        effect_context.param_indices,
        effect_env,
    )
    (
        current_maybe_param_field_deletes,
        current_maybe_param_index_deletes,
        current_maybe_param_field_index_deletes,
        current_maybe_param_index_field_deletes,
        current_maybe_param_field_index_field_deletes,
    ) = param_child_deletes_from_result(
        effect_context.param_indices,
        effect_env,
        include_maybe=True,
    )
    return SummaryDeleteState(
        current_param_deletes=current_param_deletes,
        next_param_deletes=summary.param_deletes | current_param_deletes,
        next_maybe_param_deletes=(
            summary.maybe_param_deletes | current_maybe_param_deletes
        ),
        next_param_field_deletes=(
            summary.param_field_deletes | current_param_field_deletes
        ),
        next_param_index_deletes=(
            summary.param_index_deletes | current_param_index_deletes
        ),
        next_param_field_index_deletes=(
            summary.param_field_index_deletes | current_param_field_index_deletes
        ),
        next_param_index_field_deletes=(
            summary.param_index_field_deletes | current_param_index_field_deletes
        ),
        next_param_field_index_field_deletes=(
            summary.param_field_index_field_deletes
            | current_param_field_index_field_deletes
        ),
        next_maybe_param_field_deletes=(
            summary.maybe_param_field_deletes | current_maybe_param_field_deletes
        ),
        next_maybe_param_index_deletes=(
            summary.maybe_param_index_deletes | current_maybe_param_index_deletes
        ),
        next_maybe_param_field_index_deletes=(
            summary.maybe_param_field_index_deletes
            | current_maybe_param_field_index_deletes
        ),
        next_maybe_param_index_field_deletes=(
            summary.maybe_param_index_field_deletes
            | current_maybe_param_index_field_deletes
        ),
        next_maybe_param_field_index_field_deletes=(
            summary.maybe_param_field_index_field_deletes
            | current_maybe_param_field_index_field_deletes
        ),
    )
