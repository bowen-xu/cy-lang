"""LLVM lowering helpers for container element cleanup."""

from __future__ import annotations

from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi

from cyc.codegen.callable_storage_meta import list_element_callable_storage_abi

from cyc.codegen.callable_storage_meta import projected_dict_value_fields

from cyc.codegen.callable_storage_meta import projected_list_element_fields

from cyc.codegen.callable_storage_meta import projected_set_element_fields

from cyc.codegen.callable_storage_meta import set_element_callable_storage_abi

from cyc.codegen.container_slice_cleanup import ContainerSliceCleanupCodegenMixin

from cyc.hir.nodes import HirArrayType, HirDictType, HirFuncType, HirListType, HirSetType, HirTupleType, HirUnresolvedType

from cyc.hir.type_normalization import is_variant_family_type

from cyc.mir.callable_storage_abi import CallableStorageAbi

from cyc.vref_abi import abi_identity_hash

from ._container_cleanup_codegen_iterator_and_view_01 import _ContainerCleanupCodegenIteratorAndView01
from ._container_cleanup_codegen_container_free_01 import _ContainerCleanupCodegenContainerFree01
from ._container_cleanup_codegen_element_cleanup_01 import _ContainerCleanupCodegenElementCleanup01
from ._container_cleanup_codegen_dtor_factory_01 import _ContainerCleanupCodegenDtorFactory01
from ._container_cleanup_codegen_dtor_factory_02 import _ContainerCleanupCodegenDtorFactory02
from ._container_cleanup_codegen_owned_value_dtors_01 import _ContainerCleanupCodegenOwnedValueDtors01

__all__: list[str] = ["ContainerCleanupCodegenMixin"]


class ContainerCleanupCodegenMixin(
    _ContainerCleanupCodegenIteratorAndView01,
    _ContainerCleanupCodegenContainerFree01,
    _ContainerCleanupCodegenElementCleanup01,
    _ContainerCleanupCodegenDtorFactory01,
    _ContainerCleanupCodegenDtorFactory02,
    _ContainerCleanupCodegenOwnedValueDtors01,
    ContainerSliceCleanupCodegenMixin,
):
    """组合 iterator、container free、element cleanup 与 owned dtor 生成。"""
