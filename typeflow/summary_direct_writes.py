"""TypeFlow summary direct parameter-write join responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from typeflow.domain import AbstractValue, BindingFact, TypeEnv
from typeflow.engine_model import EffectContext
from typeflow.functions import FunctionKey, FunctionSummary

__all__: list[str] = [
    "SummaryDirectWriteState",
    "join_summary_direct_writes",
]


_GlobalWrites = dict[str, BindingFact]
_ParamFieldWrites = dict[tuple[int, str], AbstractValue]
_ParamIndexWrites = dict[tuple[int, object], AbstractValue]
_ParamFieldIndexWrites = dict[tuple[int, tuple[str, ...], object], AbstractValue]


@dataclass(frozen=True, slots=True)
class SummaryDirectWriteState:
    """Store merged global/captured and one-level parameter writes from a single round."""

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


def join_summary_direct_writes(
    *,
    join_global_and_captured_writes: Callable[..., tuple[_GlobalWrites, ...]],
    join_param_field_writes: Callable[..., tuple[_ParamFieldWrites, ...]],
    join_param_index_writes: Callable[..., tuple[_ParamIndexWrites, ...]],
    join_param_field_index_writes: Callable[..., tuple[_ParamFieldIndexWrites, ...]],
    key: FunctionKey,
    effect_context: EffectContext,
    effect_env: TypeEnv,
    function_base_env: TypeEnv,
    summary: FunctionSummary,
) -> SummaryDirectWriteState:
    """Extract and merge direct parameter writes for a single summary iteration."""

    (
        current_global_writes,
        next_global_writes,
        current_captured_writes,
        next_captured_writes,
    ) = join_global_and_captured_writes(
        function_base_env,
        effect_env,
        summary.global_writes,
        summary.captured_writes,
    )
    (
        current_param_field_writes,
        next_param_field_writes,
        current_maybe_param_field_writes,
        next_maybe_param_field_writes,
    ) = join_param_field_writes(
        key,
        effect_env,
        summary.param_field_writes,
        summary.maybe_param_field_writes,
    )
    (
        current_param_index_writes,
        next_param_index_writes,
        current_maybe_param_index_writes,
        next_maybe_param_index_writes,
    ) = join_param_index_writes(
        effect_context,
        effect_env,
        summary.param_index_writes,
        summary.maybe_param_index_writes,
    )
    (
        current_param_field_index_writes,
        next_param_field_index_writes,
        current_maybe_param_field_index_writes,
        next_maybe_param_field_index_writes,
    ) = join_param_field_index_writes(
        effect_context,
        effect_env,
        summary.param_field_index_writes,
        summary.maybe_param_field_index_writes,
    )
    return SummaryDirectWriteState(
        current_global_writes=current_global_writes,
        next_global_writes=next_global_writes,
        current_captured_writes=current_captured_writes,
        next_captured_writes=next_captured_writes,
        current_param_field_writes=current_param_field_writes,
        next_param_field_writes=next_param_field_writes,
        current_maybe_param_field_writes=current_maybe_param_field_writes,
        next_maybe_param_field_writes=next_maybe_param_field_writes,
        current_param_index_writes=current_param_index_writes,
        next_param_index_writes=next_param_index_writes,
        current_maybe_param_index_writes=current_maybe_param_index_writes,
        next_maybe_param_index_writes=next_maybe_param_index_writes,
        current_param_field_index_writes=current_param_field_index_writes,
        next_param_field_index_writes=next_param_field_index_writes,
        current_maybe_param_field_index_writes=(current_maybe_param_field_index_writes),
        next_maybe_param_field_index_writes=next_maybe_param_field_index_writes,
    )
