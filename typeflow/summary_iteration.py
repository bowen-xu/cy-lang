"""TypeFlow summary iteration effect and snapshot composition."""

from __future__ import annotations

from collections.abc import Callable

from typeflow.domain import AbstractValue
from typeflow.engine_model import BlockResult, EffectContext, TypeFlowError
from typeflow.engine_summary_next_state import build_next_summary
from typeflow.functions import EffectSet, FunctionDef, FunctionKey, FunctionSummary
from typeflow.summary_delete_join import SummaryDeleteState
from typeflow.summary_write_state import SummaryWriteState

__all__: list[str] = ["build_summary_iteration"]


_ReturnFieldWrites = dict[tuple[str, str], AbstractValue]
_JoinReturnFieldWrites = Callable[..., tuple[_ReturnFieldWrites, _ReturnFieldWrites]]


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
    """构造一次 summary iteration 的 effect 与下一轮快照。"""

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
