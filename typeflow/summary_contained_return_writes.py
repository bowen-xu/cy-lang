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
    """contained/return field 写入所需的最小宿主能力。"""

    _materialize_summary_return: Callable[..., AbstractValue]


def apply_summary_contained_and_return_field_writes(
    host: SummaryContainedReturnWritesHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """物化 contained object 与返回对象上的字段写入。"""

    current = env
    # 这里通过内部 host contract 兼容既有 summary materializer。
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
