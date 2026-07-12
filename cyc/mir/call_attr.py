"""MIR lowering for attribute-style call expressions."""

from __future__ import annotations

from cyc.hir.class_layout import class_base_field_offset, class_linearization
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirListType,
    HirModule,
    HirNameRef,
    HirPrimitiveType,
    HirSetType,
    HirTupleType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.exception_context import ExceptionAbiContextMixin
from cyc.mir.ir import MirInstr, MirOperand, Opcode

from ._attribute_call_lowering_dispatch_and_static import _AttributeCallLoweringDispatchAndStatic
from ._attribute_call_lowering_vref_and_primitive import _AttributeCallLoweringVrefAndPrimitive
from ._attribute_call_lowering_collection_and_class import _AttributeCallLoweringCollectionAndClass
from ._attribute_call_lowering_arguments_and_receiver import _AttributeCallLoweringArgumentsAndReceiver

__all__: list[str] = ["AttributeCallLoweringMixin"]


class AttributeCallLoweringMixin(
    _AttributeCallLoweringDispatchAndStatic,
    _AttributeCallLoweringVrefAndPrimitive,
    _AttributeCallLoweringCollectionAndClass,
    _AttributeCallLoweringArgumentsAndReceiver,
):
    """组合 static、vref、primitive、collection 与 class 属性调用 lowering。"""
