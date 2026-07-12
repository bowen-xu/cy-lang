"""Structural protocol helpers used by HIR type inference."""

from __future__ import annotations

import copy

from cyc.exceptions import BUILTIN_EXCEPTIONS

from cyc.hir.class_layout import class_linearization, is_interface_only_class

from cyc.hir.decorators import decorators_mark_const_method, decorators_mark_staticmethod

from cyc.hir.interface_keys import interface_type_signature_key

from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirCall,
    HirConstrainedProtocolType,
    HirConstType,
    HirFunction,
    HirIListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirProtocol,
    HirAssociatedTypeDecl,
    HirProtocolMethod,
    HirDictType,
    HirFuncType,
    HirGenericClassType,
    HirListType,
    HirRefType,
    HirCrefType,
    HirSetType,
    HirSubscript,
    HirType,
    HirTupleType,
    HirUnresolvedType,
    HirUnionType,
    HirVariantType,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)

from cyc.hir.protocol_defaults import protocol_default_function

from ._protocol_inference_declaration_01 import _ProtocolInferenceDeclaration01
from ._protocol_inference_class_interface_01 import _ProtocolInferenceClassInterface01
from ._protocol_inference_class_interface_02 import _ProtocolInferenceClassInterface02
from ._protocol_inference_class_interface_03 import _ProtocolInferenceClassInterface03
from ._protocol_inference_class_interface_04 import _ProtocolInferenceClassInterface04
from ._protocol_inference_runtime_protocol_01 import _ProtocolInferenceRuntimeProtocol01
from ._protocol_inference_runtime_protocol_02 import _ProtocolInferenceRuntimeProtocol02
from ._protocol_inference_associated_type_01 import _ProtocolInferenceAssociatedType01
from ._protocol_inference_sequence_iterator_01 import _ProtocolInferenceSequenceIterator01

__all__: list[str] = ["ProtocolInferenceMixin"]


class ProtocolInferenceMixin(
    _ProtocolInferenceDeclaration01,
    _ProtocolInferenceClassInterface01,
    _ProtocolInferenceClassInterface02,
    _ProtocolInferenceClassInterface03,
    _ProtocolInferenceClassInterface04,
    _ProtocolInferenceRuntimeProtocol01,
    _ProtocolInferenceRuntimeProtocol02,
    _ProtocolInferenceAssociatedType01,
    _ProtocolInferenceSequenceIterator01,
):
    """组合协议声明、class interface、runtime 与 associated type 推导。"""
