"""TypeFlow summary iteration effect and snapshot composition."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.engine_model import BlockResult, EffectContext, TypeFlowError
from typeflow.engine_summary_next_state import build_next_summary
from typeflow.functions import EffectSet, FunctionDef, FunctionKey, FunctionSummary
from typeflow.summary_analysis import (
    SummaryAnalysisCallbacks,
    analyze_summary_iteration,
)
from typeflow.summary_delete_join import SummaryDeleteState
from typeflow.summary_write_state import SummaryWriteState

__all__: list[str] = [
    "SummaryIterationCallbacks",
    "build_summary_iteration",
    "compose_summary_iteration",
]


_ReturnFieldWrites = dict[tuple[str, str], AbstractValue]
_JoinReturnFieldWrites = Callable[..., tuple[_ReturnFieldWrites, _ReturnFieldWrites]]
_NormalizeSummaryReturn = Callable[
    [FunctionDef, BlockResult, str | None], AbstractValue
]
_JoinSummaryWrites = Callable[..., SummaryWriteState]
_JoinSummaryDeletes = Callable[..., SummaryDeleteState]


@dataclass(frozen=True, slots=True)
class SummaryIterationCallbacks:
    """Store analysis, normalization, and effect-merging collaborators for a summary iteration."""

    analysis: SummaryAnalysisCallbacks
    normalize_return: _NormalizeSummaryReturn
    join_writes: _JoinSummaryWrites
    join_deletes: _JoinSummaryDeletes


def compose_summary_iteration(
    *,
    function: FunctionDef,
    key: FunctionKey,
    args: list[AbstractValue],
    base_env: TypeEnv | None,
    resolved_return_annotation: str | None,
    active_summaries: set[FunctionKey],
    effect_stack: list[EffectContext],
    return_annotation_stack: list[str | None],
    summary: FunctionSummary,
    previous_return_value: AbstractValue,
    max_variant_members: int,
    effect_subset: Callable[[EffectSet, EffectSet], bool],
    join_return_field_writes: _JoinReturnFieldWrites,
    callbacks: SummaryIterationCallbacks,
) -> FunctionSummary:
    """Run one summary analysis pass and build the next-round snapshot."""

    result, function_base_env, effect_context = analyze_summary_iteration(
        function=function,
        key=key,
        args=args,
        base_env=base_env,
        resolved_return_annotation=resolved_return_annotation,
        active_summaries=active_summaries,
        effect_stack=effect_stack,
        return_annotation_stack=return_annotation_stack,
        callbacks=callbacks.analysis,
    )
    return_value = callbacks.normalize_return(
        function,
        result,
        resolved_return_annotation,
    )
    write_state = callbacks.join_writes(
        key=key,
        effect_context=effect_context,
        effect_env=result.effect_env,
        function_base_env=function_base_env,
        summary=summary,
    )
    delete_state = callbacks.join_deletes(
        key=key,
        effect_context=effect_context,
        effect_env=result.effect_env,
        summary=summary,
    )
    return build_summary_iteration(
        function=function,
        key=key,
        summary=summary,
        previous_return_value=previous_return_value,
        return_value=return_value,
        result=result,
        effect_context=effect_context,
        write_state=write_state,
        delete_state=delete_state,
        max_variant_members=max_variant_members,
        effect_subset=effect_subset,
        join_return_field_writes=join_return_field_writes,
    )


def build_summary_iteration(
    *,
    function: FunctionDef,
    key: FunctionKey,
    summary: FunctionSummary,
    previous_return_value: AbstractValue,
    return_value: AbstractValue,
    result: BlockResult,
    effect_context: EffectContext,
    write_state: SummaryWriteState,
    delete_state: SummaryDeleteState,
    max_variant_members: int,
    effect_subset: Callable[[EffectSet, EffectSet], bool],
    join_return_field_writes: _JoinReturnFieldWrites,
) -> FunctionSummary:
    """Build effects and the next-round snapshot for a summary iteration."""

    inferred_effects = effect_context.effects.join(
        EffectSet(deletes_params=delete_state.current_param_deletes)
    )
    summary_effects = inferred_effects
    if function.declared_effects is not None:
        if not effect_subset(inferred_effects, function.declared_effects):
            raise TypeFlowError(
                f"function '{function.name}' effects exceed declared effect contract"
            )
        summary_effects = function.declared_effects
    (
        return_field_writes,
        maybe_return_field_writes,
    ) = join_return_field_writes(
        key=key,
        return_value=return_value,
        result=result,
        summary=summary,
        write_state=write_state,
    )
    return build_next_summary(
        summary,
        previous_return_value.join(
            return_value,
            max_members=max_variant_members,
        ),
        summary.effects.join(summary_effects),
        write_state,
        delete_state,
        return_field_writes,
        maybe_return_field_writes,
    )
