"""提供封闭 interface ABI 的稳定签名键查询。"""

from __future__ import annotations

from collections.abc import Callable

from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirParam,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.type_identity import semantic_type_key

__all__: list[str] = [
    "InterfaceMethodCallKey",
    "InterfaceMethodSlotKey",
    "InterfaceTypeSignatureKey",
    "interface_method_call_key",
    "interface_method_slot_key",
    "interface_receiver_key",
    "interface_type_signature_key",
    "interface_value_params",
]

type InterfaceTypeSignatureKey = tuple[object, ...]
type InterfaceMethodCallKey = tuple[
    str,
    tuple[InterfaceTypeSignatureKey, ...],
]
type InterfaceMethodSlotKey = tuple[
    str,
    tuple[InterfaceTypeSignatureKey, ...],
    InterfaceTypeSignatureKey,
]


def interface_receiver_key(method: HirFunction) -> str:
    """返回 interface method 的 receiver ABI 类别。"""

    if decorators_mark_staticmethod(method.decorator_calls):
        return "static"
    if decorators_mark_const_method(method.decorator_calls):
        return "cref"
    return "ref"


def interface_value_params(method: HirFunction) -> list[HirParam]:
    """返回 interface method 中排除隐式 ``self`` 的值参数。"""

    if method.params and method.params[0].name == "self":
        return list(method.params[1:])
    return list(method.params)


def interface_type_signature_key(
    typ: HirType | None,
    *,
    resolve_type: Callable[[HirType], HirType] | None = None,
) -> InterfaceTypeSignatureKey:
    """返回 HIR 类型的封闭 interface ABI 签名键。"""

    if typ is not None and resolve_type is not None:
        typ = resolve_type(typ)
    if typ is None:
        return ("none",)
    if isinstance(typ, HirAssociatedTypeRef):
        return ("associated", typ.protocol_name, typ.name)
    if isinstance(typ, HirUnresolvedType):
        return ("unresolved", typ.name)
    if isinstance(typ, HirPrimitiveType):
        return ("primitive", typ.kind)
    if isinstance(typ, HirRefType):
        return (
            "ref",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirCrefType):
        return (
            "cref",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirUrefType):
        return ("uref",)
    if isinstance(typ, HirVrefType):
        return (
            "vref",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirConstType):
        return (
            "const",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirTypeObjectType):
        return (
            "type",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirListType):
        return (
            "list",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirIListType):
        return (
            "ilist",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirSetType):
        return (
            "set",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
        )
    if isinstance(typ, HirDictType):
        return (
            "dict",
            interface_type_signature_key(typ.key, resolve_type=resolve_type),
            interface_type_signature_key(typ.value, resolve_type=resolve_type),
        )
    if isinstance(typ, HirTupleType):
        return (
            "tuple",
            tuple(
                interface_type_signature_key(element, resolve_type=resolve_type)
                for element in typ.elements
            ),
        )
    if isinstance(typ, HirArrayType):
        size_key = semantic_type_key(typ).parts[-1]
        return (
            "array",
            interface_type_signature_key(typ.inner, resolve_type=resolve_type),
            size_key,
        )
    if isinstance(typ, HirFuncType):
        return (
            "func",
            tuple(
                interface_type_signature_key(param, resolve_type=resolve_type)
                for param in typ.params
            ),
            interface_type_signature_key(typ.return_type, resolve_type=resolve_type),
        )
    if isinstance(typ, HirVariantType):
        return (
            "variant",
            tuple(
                interface_type_signature_key(member, resolve_type=resolve_type)
                for member in typ.members
            ),
        )
    if isinstance(typ, HirUnionType):
        return (
            "union",
            tuple(
                interface_type_signature_key(member, resolve_type=resolve_type)
                for member in typ.members
            ),
        )
    if isinstance(typ, HirConstrainedProtocolType):
        return (
            "constrained",
            typ.name,
            tuple(
                (name, interface_type_signature_key(binding, resolve_type=resolve_type))
                for name, binding in sorted(typ.associated_types.items())
            ),
        )
    if isinstance(typ, HirGenericClassType):
        return (
            "generic",
            typ.name,
            tuple(
                interface_type_signature_key(arg, resolve_type=resolve_type)
                for arg in typ.type_args
            ),
        )
    return ("canonical", semantic_type_key(typ))


def interface_method_call_key(
    method: HirFunction,
    *,
    resolve_type: Callable[[HirType], HirType] | None = None,
) -> InterfaceMethodCallKey:
    """返回 interface method 调用参数的 ABI 键。"""

    return (
        interface_receiver_key(method),
        tuple(
            interface_type_signature_key(
                param.type_annotation, resolve_type=resolve_type
            )
            for param in interface_value_params(method)
        ),
    )


def interface_method_slot_key(
    method: HirFunction,
    *,
    resolve_type: Callable[[HirType], HirType] | None = None,
) -> InterfaceMethodSlotKey:
    """返回包含返回类型的完整 interface method slot 键。"""

    return (
        *interface_method_call_key(method, resolve_type=resolve_type),
        interface_type_signature_key(method.return_type, resolve_type=resolve_type),
    )
