"""组合 LLVM memory opcode、存储所有权与 aggregate copy 能力。"""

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


# 组合 facade 的 host 由 composition root 提供。
class MemoryCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    MemoryCodegenDispatchAndAllocaMixin,
    MemoryCodegenStoreAndRetainMixin,
    MemoryCodegenTupleCopyMixin,
    MemoryCodegenLoadAndPointersMixin,
):
    """按稳定 MRO 组合 memory codegen 的四项职责。"""
