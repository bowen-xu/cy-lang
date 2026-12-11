"""TypeFlow summary contained-object and return-field writes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary

__all__: list[str] = [
    "SummaryContainedReturnWritesHost",
    "apply_summary_contained_and_return_field_writes",
]


class SummaryContainedReturnWritesHost(Protocol):
    """Minimal host capability required for contained/return field writes."""

    _materialize_summary_return: Callable[..., AbstractValue]


def apply_summary_contained_and_return_field_writes(
    host: SummaryContainedReturnWritesHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """Materialize field writes on contained objects and returned objects."""

    current = env
    # Keep compatibility with the existing summary materializer via an internal host contract.
    materialize_return = host._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
    for (index, field_name), value in summary.param_contained_field_writes.items():
        if index >= len(args):
            continue
        materialized = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        contained = replace(
            AbstractValue.bottom(),
            object_ids=args[index].contained_object_ids,
        )
        current = current.with_value_field(contained, field_name, materialized)

    for (
        index,
        field_name,
    ), value in summary.maybe_param_contained_field_writes.items():
        if index >= len(args):
            continue
        materialized = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        contained = replace(
            AbstractValue.bottom(),
            object_ids=args[index].contained_object_ids,
        )
        current = current.with_maybe_value_field(contained, field_name, materialized)

    for (object_id, field_name), value in summary.return_field_writes.items():
        materialized_object = materialize_return(
            replace(AbstractValue.bottom(), object_ids=frozenset({object_id})),
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        materialized_value = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        current = current.with_value_field(
            materialized_object, field_name, materialized_value
        )

    for (object_id, field_name), value in summary.maybe_return_field_writes.items():
        materialized_object = materialize_return(
            replace(AbstractValue.bottom(), object_ids=frozenset({object_id})),
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        materialized_value = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        current = current.with_maybe_value_field(
            materialized_object, field_name, materialized_value
        )
    return current
