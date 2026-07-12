"""Function, class, and variable body resolution helpers."""

import copy

from cyc.hir.decorators import (
    DecoratorSemanticError,
    decorators_mark_interface,
    decorators_mark_overload,
    decorators_mark_staticmethod,
    validate_decorators,
)
from cyc.hir.class_layout import class_linearization
from cyc.hir.interface_keys import (
    interface_method_call_key,
    interface_method_slot_key,
    interface_type_signature_key,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAssociatedTypeDecl,
    HirAttr,
    HirClass,
    HirConstType,
    HirConstrainedProtocolType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirNameRef,
    HirNode,
    HirParam,
    HirProtocol,
    HirRefType,
    HirScope,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.protocol_defaults import protocol_default_function

from ._body_name_resolution_declaration_bodies import _BodyNameResolutionDeclarationBodies
from ._body_name_resolution_interface_overloads import _BodyNameResolutionInterfaceOverloads
from ._body_name_resolution_class_initializers_and_validation import _BodyNameResolutionClassInitializersAndValidation
from ._body_name_resolution_interface_signatures import _BodyNameResolutionInterfaceSignatures
from ._body_name_resolution_variable_aliases import _BodyNameResolutionVariableAliases

__all__: list[str] = ["BodyNameResolutionMixin"]


class BodyNameResolutionMixin(
    _BodyNameResolutionDeclarationBodies,
    _BodyNameResolutionInterfaceOverloads,
    _BodyNameResolutionClassInitializersAndValidation,
    _BodyNameResolutionInterfaceSignatures,
    _BodyNameResolutionVariableAliases,
):
    """组合声明、interface、class initializer 与变量别名解析。"""
