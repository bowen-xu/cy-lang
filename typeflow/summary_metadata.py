"""TypeFlow function-summary return metadata initialization."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from typeflow.functions import FunctionDef, FunctionSummary

__all__: list[str] = [
    "SummaryReturnMetadataResolvers",
    "initialize_summary_metadata",
]


@dataclass(frozen=True, slots=True)
class SummaryReturnMetadataResolvers:
    """Store the narrow callback set for inferring direct return sources from a function body."""

    direct_return_param_field: Callable[[FunctionDef], tuple[int, str] | None]
    direct_return_param_field_path: Callable[
        [FunctionDef], tuple[int, tuple[str, ...]] | None
    ]
    direct_return_param_field_index: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], object] | None
    ]
    direct_return_param_field_index_param: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], int] | None
    ]
    direct_return_param_field_index_param_field: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], int, tuple[str, ...]] | None
    ]
    direct_return_param_field_index_field: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], object, tuple[str, ...]] | None
    ]
    direct_return_param_index: Callable[[FunctionDef], tuple[int, object] | None]
    direct_return_param_index_param: Callable[[FunctionDef], tuple[int, int] | None]
    direct_return_param_index_param_field: Callable[
        [FunctionDef], tuple[int, int, tuple[str, ...]] | None
    ]
    direct_return_param_index_field: Callable[
        [FunctionDef], tuple[int, object, tuple[str, ...]] | None
    ]
    direct_return_deref_param: Callable[[FunctionDef], int | None]


def initialize_summary_metadata(
    function: FunctionDef,
    summary: FunctionSummary,
    resolvers: SummaryReturnMetadataResolvers,
) -> None:
    """Install summary return and parameter metadata according to declaration precedence."""

    summary.return_param = function.declared_return_param
    summary.return_param_contained = function.declared_return_param_contained
    summary.return_param_field = (
        function.declared_return_param_field
        or resolvers.direct_return_param_field(function)
    )
    summary.return_param_field_path = (
        function.declared_return_param_field_path
        or resolvers.direct_return_param_field_path(function)
    )
    summary.return_param_field_index = resolvers.direct_return_param_field_index(
        function
    )
    if function.declared_return_param_field_index is not None:
        summary.return_param_field_index = function.declared_return_param_field_index
    summary.return_param_field_index_param = (
        function.declared_return_param_field_index_param
        or resolvers.direct_return_param_field_index_param(function)
    )
    summary.return_param_field_index_param_field = (
        function.declared_return_param_field_index_param_field
        or resolvers.direct_return_param_field_index_param_field(function)
    )
    summary.return_param_field_index_field = (
        function.declared_return_param_field_index_field
        or resolvers.direct_return_param_field_index_field(function)
    )
    summary.return_param_contained_field = (
        function.declared_return_param_contained_field
    )
    summary.return_param_index = (
        function.declared_return_param_index
        or resolvers.direct_return_param_index(function)
    )
    summary.return_param_index_param = (
        function.declared_return_param_index_param
        or resolvers.direct_return_param_index_param(function)
    )
    summary.return_param_index_param_field = (
        function.declared_return_param_index_param_field
        or resolvers.direct_return_param_index_param_field(function)
    )
    summary.return_param_index_field = (
        function.declared_return_param_index_field
        or resolvers.direct_return_param_index_field(function)
    )
    summary.return_deref_param = function.declared_return_deref_param
    if summary.return_deref_param is None:
        summary.return_deref_param = resolvers.direct_return_deref_param(function)
    summary.param_names = tuple(param.name for param in function.params)
