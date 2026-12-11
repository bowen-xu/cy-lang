"""Compose LLVM memory opcodes, storage ownership, and aggregate copy capabilities."""

from __future__ import annotations

from cyc.codegen.memory_dispatch_and_alloca import (
    MemoryCodegenDispatchAndAllocaMixin,
)
from cyc.codegen.memory_load_and_pointers import (
    MemoryCodegenLoadAndPointersMixin,
)
from cyc.codegen.memory_store_and_retain import (
    MemoryCodegenStoreAndRetainMixin,
)
from cyc.codegen.memory_tuple_copy import MemoryCodegenTupleCopyMixin

__all__: list[str] = ["MemoryCodegenMixin"]


# Host for the composed facade is provided by the composition root.
class MemoryCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    MemoryCodegenDispatchAndAllocaMixin,
    MemoryCodegenStoreAndRetainMixin,
    MemoryCodegenTupleCopyMixin,
    MemoryCodegenLoadAndPointersMixin,
):
    """Compose the four memory codegen responsibilities in a stable MRO."""
