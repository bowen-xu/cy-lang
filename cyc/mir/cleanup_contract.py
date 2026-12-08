"""MIR cleanup fragments 共享的强类型状态与协作契约。"""

from __future__ import annotations

from cyc.mir.cleanup_host import CleanupLoweringContext, CleanupRangeContext
from cyc.mir.cleanup_models import (
    AggregateCleanupMetadata,
    ArrayCleanupPayload,
    CallableCleanupPayload,
    ClassCleanupMetadata,
    CleanupContainerKind,
    CleanupEntry,
    CleanupKind,
    CleanupLoopInfo,
    CleanupMetadata,
    ContainerFreePayload,
    IteratorFreePayload,
    TupleCleanupPayload,
    VariantCleanupPayload,
    init_array_elem_guard_flags,
    mir_callable_storage_abi,
    mir_hir_type,
    required_class_cleanup_metadata,
    required_current_block,
    required_current_function,
)

__all__: list[str] = [
    "AggregateCleanupMetadata",
    "ArrayCleanupPayload",
    "CallableCleanupPayload",
    "ClassCleanupMetadata",
    "CleanupContainerKind",
    "CleanupEntry",
    "CleanupKind",
    "CleanupLoopInfo",
    "CleanupLoweringContext",
    "CleanupMetadata",
    "CleanupRangeContext",
    "ContainerFreePayload",
    "IteratorFreePayload",
    "TupleCleanupPayload",
    "VariantCleanupPayload",
    "init_array_elem_guard_flags",
    "mir_callable_storage_abi",
    "mir_hir_type",
    "required_class_cleanup_metadata",
    "required_current_block",
    "required_current_function",
]
