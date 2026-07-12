"""LLVM lowering helpers for list runtime calls."""

from __future__ import annotations

from cyc.codegen.callable_storage_meta import (
    array_element_callable_storage_abi,
    bind_list_element_metadata_from_meta,
    bind_list_metadata_from_meta,
    dict_value_callable_storage_abi,
    list_element_callable_storage_abi,
    projected_list_element_fields,
    with_projected_callable_storage_fields,
)

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)

from cyc.hir.type_normalization import is_variant_family_type

from cyc.mir.callable_storage_abi import CallableStorageAbi

from cyc.mir.ir import MirOperand, Opcode

__all__: list[str] = ["ListContainerCodegenMixin"]

from ._list_container_codegen_instruction_dispatch_01 import _ListContainerCodegenInstructionDispatch01
from ._list_container_codegen_metadata_and_types_01 import _ListContainerCodegenMetadataAndTypes01
from ._list_container_codegen_value_boundary_retain_01 import _ListContainerCodegenValueBoundaryRetain01
from ._list_container_codegen_value_boundary_retain_02 import _ListContainerCodegenValueBoundaryRetain02
from ._list_container_codegen_copy_and_loops_01 import _ListContainerCodegenCopyAndLoops01
from ._list_container_codegen_copy_and_loops_02 import _ListContainerCodegenCopyAndLoops02

__all__: list[str] = ["ListContainerCodegenMixin"]


class ListContainerCodegenMixin(
    _ListContainerCodegenInstructionDispatch01,
    _ListContainerCodegenMetadataAndTypes01,
    _ListContainerCodegenValueBoundaryRetain01,
    _ListContainerCodegenValueBoundaryRetain02,
    _ListContainerCodegenCopyAndLoops01,
    _ListContainerCodegenCopyAndLoops02,
):
    """组合 list/array 指令、metadata、retain、copy 与循环生成。"""

    _LIST_CONTAINER_OPS = {
        Opcode.LIST_NEW,
        Opcode.LIST_COPY,
        Opcode.LIST_APPEND,
        Opcode.LIST_GET_ADDR,
        Opcode.LIST_LEN,
        Opcode.LIST_CONCAT,
        Opcode.LIST_SLICE,
        Opcode.LIST_SET_SLICE,
    }
