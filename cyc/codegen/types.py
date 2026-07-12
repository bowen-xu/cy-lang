"""LLVM type mapping and ABI size helpers."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirTypeObjectType,
    HirUrefType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.codegen.ir_factory import LLVMIRFactoryMixin
from cyc.codegen.values import LLVMValueCodegenMixin
from cyc.codegen.callable_storage_meta import array_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import ref_inner_callable_storage_abi
from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata
from cyc.hir.type_normalization import is_variant_family_type, normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.exception_abi import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_OBJECT_TYPE_NAME,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_RECORD_TYPE_NAME,
)

from ._llvm_type_codegen_callable_and_aggregate_abi import _LLVMTypeCodegenCallableAndAggregateAbi
from ._llvm_type_codegen_recursive_callable_metadata import _LLVMTypeCodegenRecursiveCallableMetadata
from ._llvm_type_codegen_mir_value_types import _LLVMTypeCodegenMirValueTypes
from ._llvm_type_codegen_general_type_mapping import _LLVMTypeCodegenGeneralTypeMapping

__all__: list[str] = ["LLVMTypeCodegenMixin"]


class LLVMTypeCodegenMixin(
    _LLVMTypeCodegenCallableAndAggregateAbi,
    _LLVMTypeCodegenRecursiveCallableMetadata,
    _LLVMTypeCodegenMirValueTypes,
    _LLVMTypeCodegenGeneralTypeMapping,
    LLVMIRFactoryMixin,
    LLVMValueCodegenMixin,
):
    """组合 callable ABI、递归 metadata 与通用 LLVM 类型映射。"""
