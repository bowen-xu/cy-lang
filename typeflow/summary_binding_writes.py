"""TypeFlow summary direct-binding materialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import AbstractValue, BindingFact, TypeEnv
from typeflow.functions import FunctionSummary

__all__: list[str] = [
    "SummaryBindingWritesHost",
    "apply_summary_direct_binding_writes",
]


class SummaryBindingWritesHost(Protocol):
    """summary direct-binding 写入所需的最小宿主能力。"""

    max_variant_members: int
    _materialize_summary_binding: Callable[..., BindingFact]


def apply_summary_direct_binding_writes(
    host: SummaryBindingWritesHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """物化 summary 的 global、maybe-global 与 captured 直接写入。"""

    current = env
    # 这里通过内部 host contract 兼容既有 solver 入口。
    materialize_binding = host._materialize_summary_binding  # pyright: ignore[reportPrivateUsage]
    for name, binding in summary.global_writes.items():
        existing = current.lookup(name)
        if existing is not None and existing.scope != "global":
            continue
        current = current.with_binding(
            materialize_binding(
                binding,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
        )

    for name, binding in summary.maybe_global_writes.items():
        existing = current.lookup(name)
        if existing is not None and existing.scope != "global":
            continue
        materialized = materialize_binding(
            binding,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        if existing is None:
            current = current.with_binding(materialized)
            continue
        joined_value = existing.value.join(
            materialized.value, max_members=host.max_variant_members
        )
        if (
            existing.storage_type is not None
            and joined_value.storage_type != existing.storage_type
        ):
            joined_value = replace(joined_value, storage_type=existing.storage_type)
        current = current.with_binding(
            replace(
                existing,
                value=joined_value,
                initialized=existing.initialized or materialized.initialized,
                version=max(existing.version, materialized.version),
            )
        )

    for name, binding in summary.captured_writes.items():
        existing = current.lookup(name)
        if existing is None:
            continue
        materialized = materialize_binding(
            binding,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        current = current.with_binding(replace(materialized, scope=existing.scope))
    return current
