"""Shared LLVM helpers for builtin container runtime calls."""

from __future__ import annotations

import re

from cyc.codegen.callable_storage_meta import (
    ref_inner_callable_storage_abi,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
    with_projected_callable_storage_fields,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads
from cyc.hir.type_normalization import is_variant_family_type
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerRuntimeUtilsMixin"]

from ._container_runtime_storage_and_callback_metadata import _ContainerRuntimeStorageAndCallbackMetadata
from ._container_runtime_variant_hash import _ContainerRuntimeVariantHash
from ._container_runtime_variant_equality import _ContainerRuntimeVariantEquality
from ._container_runtime_variant_lifecycle import _ContainerRuntimeVariantLifecycle
from ._container_runtime_class_callbacks import _ContainerRuntimeClassCallbacks

__all__: list[str] = ["ContainerRuntimeUtilsMixin"]


class ContainerRuntimeUtilsMixin(
    _ContainerRuntimeStorageAndCallbackMetadata,
    _ContainerRuntimeVariantHash,
    _ContainerRuntimeVariantEquality,
    _ContainerRuntimeVariantLifecycle,
    _ContainerRuntimeClassCallbacks,
):
    """组合容器存储布局、variant 回调与 class 回调能力。"""
