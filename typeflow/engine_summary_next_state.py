"""Assemble the immutable snapshot produced by one summary iteration."""

from __future__ import annotations

from dataclasses import replace
from typing import Protocol

from typeflow.domain import AbstractValue, BindingFact
from typeflow.functions import EffectSet, FunctionSummary

__all__: list[str] = ["build_next_summary"]


_GlobalWrites = dict[str, BindingFact]
_ParamFieldWrites = dict[tuple[int, str], AbstractValue]
_ParamIndexWrites = dict[tuple[int, object], AbstractValue]
_ParamFieldIndexWrites = dict[tuple[int, tuple[str, ...], object], AbstractValue]
_ParamIndexFieldWrites = dict[tuple[int, object, tuple[str, ...]], AbstractValue]
_ParamFieldIndexFieldWrites = dict[
    tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
]


class _SummaryWriteStateLike(Protocol):
    """Provide the next-iteration write state required for summary snapshots."""

    @property
    def next_global_writes(self) -> _GlobalWrites:
        """Return next-iteration definite global writes."""
        ...

    @property
    def next_captured_writes(self) -> _GlobalWrites:
        """Return next-iteration definite capture writes."""
        ...

    @property
    def next_param_field_writes(self) -> _ParamFieldWrites:
        """Return next-iteration definite parameter field writes."""
        ...

    @property
    def next_maybe_param_field_writes(self) -> _ParamFieldWrites:
        """Return next-iteration possible parameter field writes."""
        ...

    @property
    def next_param_index_writes(self) -> _ParamIndexWrites:
        """Return next-iteration definite parameter index writes."""
        ...

    @property
    def next_maybe_param_index_writes(self) -> _ParamIndexWrites:
        """Return next-iteration possible parameter index writes."""
        ...

    @property
    def next_param_field_index_writes(self) -> _ParamFieldIndexWrites:
        """Return next-iteration definite parameter field-index writes."""
        ...

    @property
    def next_maybe_param_field_index_writes(self) -> _ParamFieldIndexWrites:
        """Return next-iteration possible parameter field-index writes."""
        ...

    @property
    def next_param_index_field_writes(self) -> _ParamIndexFieldWrites:
        """Return next-iteration definite parameter index-field writes."""
        ...

    @property
    def next_maybe_param_index_field_writes(self) -> _ParamIndexFieldWrites:
        """Return next-iteration possible parameter index-field writes."""
        ...

    @property
    def next_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """Return next-iteration definite parameter field-index-field writes."""
        ...

    @property
    def next_maybe_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """Return next-iteration possible parameter field-index-field writes."""
        ...

    @property
    def next_maybe_param_contained_field_writes(self) -> _ParamFieldWrites:
        """Return next-iteration possible parameter contained-object field writes."""
        ...


class _SummaryDeleteStateLike(Protocol):
    """Provide the next-iteration delete state required for summary snapshots."""

    @property
    def next_param_deletes(self) -> frozenset[int]:
        """Return next-iteration definitely deleted parameters."""
        ...

    @property
    def next_maybe_param_deletes(self) -> frozenset[int]:
        """Return next-iteration possibly deleted parameters."""
        ...

    @property
    def next_param_field_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...]]]:
        """Return next-iteration definitely deleted parameter fields."""
        ...

    @property
    def next_param_index_deletes(self) -> frozenset[tuple[int, object]]:
        """Return next-iteration definitely deleted parameter indices."""
        ...

    @property
    def next_param_field_index_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...], object]]:
        """Return next-iteration definitely deleted parameter field indices."""
        ...

    @property
    def next_param_index_field_deletes(
        self,
    ) -> frozenset[tuple[int, object, tuple[str, ...]]]:
        """Return next-iteration definitely deleted parameter index fields."""
        ...

    @property
    def next_param_field_index_field_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]]:
        """Return next-iteration definitely deleted parameter field-index fields."""
        ...

    @property
    def next_maybe_param_field_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...]]]:
        """Return next-iteration possibly deleted parameter fields."""
        ...

    @property
    def next_maybe_param_index_deletes(
        self,
    ) -> frozenset[tuple[int, object]]:
        """Return next-iteration possibly deleted parameter indices."""
        ...

    @property
    def next_maybe_param_field_index_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...], object]]:
        """Return next-iteration possibly deleted parameter field indices."""
        ...

    @property
    def next_maybe_param_index_field_deletes(
        self,
    ) -> frozenset[tuple[int, object, tuple[str, ...]]]:
        """Return next-iteration possibly deleted parameter index fields."""
        ...

    @property
    def next_maybe_param_field_index_field_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]]:
        """Return next-iteration possibly deleted parameter field-index fields."""
        ...


def build_next_summary(
    summary: FunctionSummary,
    return_value: AbstractValue,
    effects: EffectSet,
    write_state: _SummaryWriteStateLike,
    delete_state: _SummaryDeleteStateLike,
    return_field_writes: dict[tuple[str, str], AbstractValue],
    maybe_return_field_writes: dict[tuple[str, str], AbstractValue],
) -> FunctionSummary:
    """Install the write/delete state from one summary iteration into a new snapshot."""

    next_summary = replace(summary)
    next_summary.return_value = return_value
    next_summary.effects = effects
    next_summary.global_writes = write_state.next_global_writes
    next_summary.captured_writes = write_state.next_captured_writes
    next_summary.param_field_writes = write_state.next_param_field_writes
    next_summary.maybe_param_field_writes = write_state.next_maybe_param_field_writes
    next_summary.param_index_writes = write_state.next_param_index_writes
    next_summary.maybe_param_index_writes = write_state.next_maybe_param_index_writes
    next_summary.param_field_index_writes = write_state.next_param_field_index_writes
    next_summary.maybe_param_field_index_writes = (
        write_state.next_maybe_param_field_index_writes
    )
    next_summary.param_index_field_writes = write_state.next_param_index_field_writes
    next_summary.maybe_param_index_field_writes = (
        write_state.next_maybe_param_index_field_writes
    )
    next_summary.param_field_index_field_writes = (
        write_state.next_param_field_index_field_writes
    )
    next_summary.maybe_param_field_index_field_writes = (
        write_state.next_maybe_param_field_index_field_writes
    )
    next_summary.maybe_param_contained_field_writes = (
        write_state.next_maybe_param_contained_field_writes
    )
    next_summary.return_field_writes = return_field_writes
    next_summary.maybe_return_field_writes = maybe_return_field_writes
    next_summary.param_deletes = delete_state.next_param_deletes
    next_summary.maybe_param_deletes = delete_state.next_maybe_param_deletes
    next_summary.param_field_deletes = delete_state.next_param_field_deletes
    next_summary.param_index_deletes = delete_state.next_param_index_deletes
    next_summary.param_field_index_deletes = delete_state.next_param_field_index_deletes
    next_summary.param_index_field_deletes = delete_state.next_param_index_field_deletes
    next_summary.param_field_index_field_deletes = (
        delete_state.next_param_field_index_field_deletes
    )
    next_summary.maybe_param_field_deletes = delete_state.next_maybe_param_field_deletes
    next_summary.maybe_param_index_deletes = delete_state.next_maybe_param_index_deletes
    next_summary.maybe_param_field_index_deletes = (
        delete_state.next_maybe_param_field_index_deletes
    )
    next_summary.maybe_param_index_field_deletes = (
        delete_state.next_maybe_param_index_field_deletes
    )
    next_summary.maybe_param_field_index_field_deletes = (
        delete_state.next_maybe_param_field_index_field_deletes
    )
    return next_summary
