"""HIR type child-node queries for protocol inference."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayIteratorType,
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirGenericClassType,
    HirPtrType,
    HirRefType,
    HirTupleIteratorType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
    HirVrefType,
)

__all__: list[str] = ["protocol_type_children"]


def protocol_type_children(typ: HirType) -> tuple[HirType, ...]:
    """Return direct child types of a protocol signature type.

    Args:
        typ: HIR type to traverse.

    Returns:
        Direct child types ordered by source structure.
    """

    if isinstance(
        typ,
        (
            HirArrayIteratorType,
            HirArrayType,
            HirConstType,
            HirCrefType,
            HirPtrType,
            HirRefType,
            HirVrefType,
        ),
    ):
        return (typ.inner,)
    if isinstance(typ, HirTupleIteratorType):
        return (*typ.elements, typ.value_type)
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
