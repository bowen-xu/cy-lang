"""Materialize external function declarations into TypeFlow summaries."""

from __future__ import annotations

from typing import Protocol

from typeflow.domain import AbstractValue, BindingFact
from typeflow.functions import EffectSet, FunctionDef, FunctionSummary, SummaryStatus

__all__: list[str] = [
    "ExternalFunctionSummaryHost",
    "materialize_external_function_summary",
]


class ExternalFunctionSummaryHost(Protocol):
    """Declaration metadata collaboration contract required for external summary materialization."""

    def _external_function_return(self, function: FunctionDef) -> AbstractValue: ...

    def _declared_param_field_writes(
        self, writes: dict[tuple[int, str], str]
    ) -> dict[tuple[int, str], AbstractValue]: ...

    def _declared_param_index_writes(
        self, writes: dict[tuple[int, object], str]
    ) -> dict[tuple[int, object], AbstractValue]: ...

    def _declared_param_field_index_writes(
        self, writes: dict[tuple[int, tuple[str, ...], object], str]
    ) -> dict[tuple[int, tuple[str, ...], object], AbstractValue]: ...

    def _declared_param_index_field_writes(
        self, writes: dict[tuple[int, object, tuple[str, ...]], str]
    ) -> dict[tuple[int, object, tuple[str, ...]], AbstractValue]: ...

    def _declared_param_field_index_field_writes(
        self, writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str]
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue]: ...

    def _declared_return_field_writes(
        self, writes: dict[str, object], *, root_annotation: str | None = None
    ) -> dict[tuple[str, str], AbstractValue]: ...

    def _declared_global_writes(
        self, writes: dict[str, str]
    ) -> dict[str, BindingFact]: ...


def materialize_external_function_summary(
    host: ExternalFunctionSummaryHost,
    function: FunctionDef,
    summary: FunctionSummary,
) -> AbstractValue:
    """Copy ABI effects from external declarations into consumable summaries."""
    # Cross-responsibility host contract.
    external_function_return = host._external_function_return  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    declared_param_field_writes = host._declared_param_field_writes  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    declared_param_index_writes = host._declared_param_index_writes  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    declared_param_field_index_writes = host._declared_param_field_index_writes  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    declared_param_index_field_writes = host._declared_param_index_field_writes  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    declared_param_field_index_field_writes = (
        host._declared_param_field_index_field_writes  # pyright: ignore[reportPrivateUsage]  # Cross-responsibility contract
    )
    # Cross-responsibility host contract.
    declared_return_field_writes = host._declared_return_field_writes  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    declared_global_writes = host._declared_global_writes  # pyright: ignore[reportPrivateUsage]

    return_value = external_function_return(function)
    summary.return_value = return_value
    summary.return_param = function.declared_return_param
    summary.return_param_contained = function.declared_return_param_contained
    summary.return_param_field = function.declared_return_param_field
    summary.return_param_field_path = function.declared_return_param_field_path
    summary.return_param_field_index = function.declared_return_param_field_index
    summary.return_param_field_index_param = (
        function.declared_return_param_field_index_param
    )
    summary.return_param_field_index_param_field = (
        function.declared_return_param_field_index_param_field
    )
    summary.return_param_field_index_field = (
        function.declared_return_param_field_index_field
    )
    summary.return_param_contained_field = (
        function.declared_return_param_contained_field
    )
    summary.return_param_index = function.declared_return_param_index
    summary.return_param_index_param = function.declared_return_param_index_param
    summary.return_param_index_param_field = (
        function.declared_return_param_index_param_field
    )
    summary.return_param_index_field = function.declared_return_param_index_field
    summary.return_deref_param = function.declared_return_deref_param
    summary.param_names = tuple(param.name for param in function.params)
    summary.effects = function.declared_effects or EffectSet.empty()

    summary.param_field_writes = declared_param_field_writes(
        function.declared_param_field_writes
    )
    summary.maybe_param_field_writes = declared_param_field_writes(
        function.declared_maybe_param_field_writes
    )
    summary.param_index_writes = declared_param_index_writes(
        function.declared_param_index_writes
    )
    summary.maybe_param_index_writes = declared_param_index_writes(
        function.declared_maybe_param_index_writes
    )
    summary.param_field_index_writes = declared_param_field_index_writes(
        function.declared_param_field_index_writes
    )
    summary.maybe_param_field_index_writes = declared_param_field_index_writes(
        function.declared_maybe_param_field_index_writes
    )
    summary.param_index_field_writes = declared_param_index_field_writes(
        function.declared_param_index_field_writes
    )
    summary.maybe_param_index_field_writes = declared_param_index_field_writes(
        function.declared_maybe_param_index_field_writes
    )
    summary.param_field_index_field_writes = declared_param_field_index_field_writes(
        function.declared_param_field_index_field_writes
    )
    summary.maybe_param_field_index_field_writes = (
        declared_param_field_index_field_writes(
            function.declared_maybe_param_field_index_field_writes
        )
    )
    summary.param_contained_field_writes = declared_param_field_writes(
        function.declared_param_contained_field_writes
    )
    summary.maybe_param_contained_field_writes = declared_param_field_writes(
        function.declared_maybe_param_contained_field_writes
    )

    summary.param_field_deletes = function.declared_param_field_deletes
    summary.param_index_deletes = function.declared_param_index_deletes
    summary.param_field_index_deletes = function.declared_param_field_index_deletes
    summary.param_index_field_deletes = function.declared_param_index_field_deletes
    summary.param_field_index_field_deletes = (
        function.declared_param_field_index_field_deletes
    )
    summary.maybe_param_deletes = function.declared_maybe_param_deletes
    summary.maybe_param_field_deletes = function.declared_maybe_param_field_deletes
    summary.maybe_param_index_deletes = function.declared_maybe_param_index_deletes
    summary.maybe_param_field_index_deletes = (
        function.declared_maybe_param_field_index_deletes
    )
    summary.maybe_param_index_field_deletes = (
        function.declared_maybe_param_index_field_deletes
    )
    summary.maybe_param_field_index_field_deletes = (
        function.declared_maybe_param_field_index_field_deletes
    )

    summary.return_field_writes = declared_return_field_writes(
        function.declared_return_field_writes,
        root_annotation=function.return_annotation,
    )
    summary.maybe_return_field_writes = declared_return_field_writes(
        function.declared_maybe_return_field_writes,
        root_annotation=function.return_annotation,
    )
    summary.global_writes = declared_global_writes(function.declared_global_writes)
    summary.maybe_global_writes = declared_global_writes(
        function.declared_maybe_global_writes
    )
    summary.status = SummaryStatus.SOLVED
    summary.iterations = 1
    return summary.return_value
