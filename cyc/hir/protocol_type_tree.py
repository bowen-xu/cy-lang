"""协议推导使用的 HIR 类型子节点查询。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
    HirVrefType,
)

__all__: list[str] = ["protocol_type_children"]


def protocol_type_children(typ: HirType) -> tuple[HirType, ...]:
    """返回协议签名类型的直接子类型。

    Args:
        typ: 待遍历的 HIR 类型。

    Returns:
        按源码结构排列的直接子类型。
    """

    if isinstance(
        typ,
        (
            HirArrayType,
            HirConstType,
            HirCrefType,
            HirIListType,
            HirListType,
            HirRefType,
            HirSetType,
            HirVrefType,
        ),
    ):
        return (typ.inner,)
    if isinstance(typ, HirDictType):
        return (typ.key, typ.value)
    if isinstance(typ, HirFuncType):
        if typ.return_type is None:
            return tuple(typ.params)
        return (*typ.params, typ.return_type)
    if isinstance(typ, HirGenericClassType):
        return tuple(typ.type_args)
    if isinstance(typ, HirTupleType):
        return tuple(typ.elements)
    if isinstance(typ, (HirUnionType, HirVariantType)):
        return tuple(typ.members)
    return ()
