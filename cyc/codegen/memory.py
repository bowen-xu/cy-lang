"""LLVM lowering helpers for memory and pointer MIR opcodes."""

from __future__ import annotations

from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi
from cyc.codegen.callable_storage_meta import list_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import set_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata
from cyc.hir.nodes import HirArrayType, HirCrefType, HirDictType, HirFuncType, HirListType, HirRefType, HirSetType, HirTupleType, HirUrefType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirOperand, Opcode

from ._memory_codegen_dispatch_and_alloca import _MemoryCodegenDispatchAndAlloca
from ._memory_codegen_store_and_retain import _MemoryCodegenStoreAndRetain
from ._memory_codegen_tuple_copy import _MemoryCodegenTupleCopy
from ._memory_codegen_load_and_pointers import _MemoryCodegenLoadAndPointers

__all__: list[str] = ["MemoryCodegenMixin"]


class MemoryCodegenMixin(
    _MemoryCodegenDispatchAndAlloca,
    _MemoryCodegenStoreAndRetain,
    _MemoryCodegenTupleCopy,
    _MemoryCodegenLoadAndPointers,
):
    """组合 memory opcode 分派、存储、tuple copy 与指针操作。"""

    _MEMORY_OPS = {
            Opcode.ALLOCA,
            Opcode.STORE,
            Opcode.LOAD,
            Opcode.PTR_ADD,
            Opcode.PTR_DIFF,
            Opcode.RAW_ALLOC,
            Opcode.RAW_DEALLOC,
            Opcode.GEP,
            Opcode.SLICE_NEW,
            Opcode.CLASS_BASE_ADDR,
        }
