"""LLVM lowering helpers for Cy variant values."""

from cyc.codegen.callable_storage_meta import bind_tuple_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_storage_value_metadata_from_meta
from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata
from cyc.codegen.callable_storage_meta import variant_member_callable_storage_abi
from cyc.codegen.callable_storage_meta import variant_member_callable_storage_abis
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.hir.nodes import HirArrayType, HirCrefType, HirDictType, HirFuncType, HirListType, HirRefType, HirSetType, HirTupleType, HirUnresolvedType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi, clean_callable_storage_abi_for_type

from ._variant_codegen_construction_and_access import _VariantCodegenConstructionAndAccess
from ._variant_codegen_address_and_copy import _VariantCodegenAddressAndCopy
from ._variant_codegen_tuple_lifecycle import _VariantCodegenTupleLifecycle
from ._variant_codegen_variant_destruction import _VariantCodegenVariantDestruction
from ._variant_codegen_owned_value_cleanup import _VariantCodegenOwnedValueCleanup

__all__: list[str] = ["VariantCodegenMixin"]


class VariantCodegenMixin(
    _VariantCodegenConstructionAndAccess,
    _VariantCodegenAddressAndCopy,
    _VariantCodegenTupleLifecycle,
    _VariantCodegenVariantDestruction,
    _VariantCodegenOwnedValueCleanup,
):
    """组合 variant 构造、访问、复制与生命周期管理能力。"""
