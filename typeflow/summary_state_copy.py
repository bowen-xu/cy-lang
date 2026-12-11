"""TypeFlow summary convergence state copy responsibility."""

from __future__ import annotations

from typeflow.functions import FunctionSummary

__all__: list[str] = ["copy_summary_effect_state"]


def copy_summary_effect_state(
    target: FunctionSummary,
    source: FunctionSummary,
) -> None:
    """Copy the effect state produced by a convergence computation iteration."""

    target.return_value = source.return_value
    target.effects = source.effects
    target.global_writes = source.global_writes
    target.captured_writes = source.captured_writes
    target.param_field_writes = source.param_field_writes
    target.maybe_param_field_writes = source.maybe_param_field_writes
    target.param_index_writes = source.param_index_writes
    target.maybe_param_index_writes = source.maybe_param_index_writes
    target.param_field_index_writes = source.param_field_index_writes
    target.maybe_param_field_index_writes = source.maybe_param_field_index_writes
    target.param_index_field_writes = source.param_index_field_writes
    target.maybe_param_index_field_writes = source.maybe_param_index_field_writes
    target.param_field_index_field_writes = source.param_field_index_field_writes
    target.maybe_param_field_index_field_writes = (
        source.maybe_param_field_index_field_writes
    )
    target.maybe_param_contained_field_writes = (
        source.maybe_param_contained_field_writes
    )
    target.return_field_writes = source.return_field_writes
    target.maybe_return_field_writes = source.maybe_return_field_writes
    target.param_deletes = source.param_deletes
    target.maybe_param_deletes = source.maybe_param_deletes
    target.param_field_deletes = source.param_field_deletes
    target.param_index_deletes = source.param_index_deletes
    target.param_field_index_deletes = source.param_field_index_deletes
    target.param_index_field_deletes = source.param_index_field_deletes
    target.param_field_index_field_deletes = source.param_field_index_field_deletes
    target.maybe_param_field_deletes = source.maybe_param_field_deletes
    target.maybe_param_index_deletes = source.maybe_param_index_deletes
    target.maybe_param_field_index_deletes = source.maybe_param_field_index_deletes
    target.maybe_param_index_field_deletes = source.maybe_param_index_field_deletes
    target.maybe_param_field_index_field_deletes = (
        source.maybe_param_field_index_field_deletes
    )
