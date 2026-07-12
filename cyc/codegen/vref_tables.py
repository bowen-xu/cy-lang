"""LLVM helpers for vref table globals."""

from __future__ import annotations

from cyc.codegen.vref_wrappers import VrefWrapperCodegenMixin

from cyc.hir.nodes import HirCrefType, HirRefType

from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type

from cyc.mir.ir import MirOperand, MirVar

from cyc.vref_abi import (
    INTERFACE_ABI_MANIFEST_COUNT_SYMBOL,
    INTERFACE_ABI_MANIFEST_INDEX_SYMBOL,
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL,
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
    abi_identity_hash,
    module_interface_abi_manifest_count_symbol,
    module_interface_abi_manifest_index_symbol,
    module_interface_abi_manifest_symbol,
    module_type_object_constructor_table_count_symbol,
    module_type_object_constructor_table_index_symbol,
    module_type_object_result_layout_count_symbol,
    module_type_object_result_layout_index_symbol,
    module_type_object_static_witness_table_count_symbol,
    module_type_object_static_witness_table_index_symbol,
    module_vref_witness_descriptor_count_symbol,
    module_vref_witness_descriptor_index_symbol,
    type_object_result_drop_symbol,
    type_object_result_layout_symbol,
    vtable_clean_slots_symbol,
    vtable_descriptor_symbol,
    vtable_handle_symbol,
    vtable_slots_symbol,
    vtable_symbol,
)

from ._vref_table_codegen_vref_witness_01 import _VrefTableCodegenVrefWitness01
from ._vref_table_codegen_type_object_tables_01 import _VrefTableCodegenTypeObjectTables01
from ._vref_table_codegen_type_object_tables_02 import _VrefTableCodegenTypeObjectTables02
from ._vref_table_codegen_static_dispatch_01 import _VrefTableCodegenStaticDispatch01
from ._vref_table_codegen_constructor_dispatch_01 import _VrefTableCodegenConstructorDispatch01
from ._vref_table_codegen_result_layout_01 import _VrefTableCodegenResultLayout01
from ._vref_table_codegen_target_lookup_01 import _VrefTableCodegenTargetLookup01

__all__: list[str] = ["VrefTableCodegenMixin"]


class VrefTableCodegenMixin(
    _VrefTableCodegenVrefWitness01,
    _VrefTableCodegenTypeObjectTables01,
    _VrefTableCodegenTypeObjectTables02,
    _VrefTableCodegenStaticDispatch01,
    _VrefTableCodegenConstructorDispatch01,
    _VrefTableCodegenResultLayout01,
    _VrefTableCodegenTargetLookup01,
    VrefWrapperCodegenMixin,
):
    """组合 VRef witness、type-object dispatch 与 result layout 表生成。"""
