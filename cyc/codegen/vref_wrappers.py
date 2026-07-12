"""LLVM helpers for vref wrapper functions and method matching."""

from __future__ import annotations

from cyc.hir.class_layout import class_linearization
from cyc.hir.decorators import decorators_mark_const_method, decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirClass,
    HirCrefType,
    HirFuncType,
    HirFunction,
    HirLiteral,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.vref_abi import is_vref_protocol_method_name, vref_unimplemented_symbol, vref_wrapper_symbol

from ._vref_wrapper_codegen_interface_identity import _VrefWrapperCodegenInterfaceIdentity
from ._vref_wrapper_codegen_wrapper_emission import _VrefWrapperCodegenWrapperEmission
from ._vref_wrapper_codegen_defaults_and_signatures import _VrefWrapperCodegenDefaultsAndSignatures
from ._vref_wrapper_codegen_actual_method_resolution import _VrefWrapperCodegenActualMethodResolution
from ._vref_wrapper_codegen_type_keys_and_constants import _VrefWrapperCodegenTypeKeysAndConstants

__all__: list[str] = ["VrefWrapperCodegenMixin"]


class VrefWrapperCodegenMixin(
    _VrefWrapperCodegenInterfaceIdentity,
    _VrefWrapperCodegenWrapperEmission,
    _VrefWrapperCodegenDefaultsAndSignatures,
    _VrefWrapperCodegenActualMethodResolution,
    _VrefWrapperCodegenTypeKeysAndConstants,
):
    """组合 interface identity、wrapper emission 与实际方法匹配。"""
