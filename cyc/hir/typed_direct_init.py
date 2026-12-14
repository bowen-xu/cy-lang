"""Helpers for ``name: T(args...)`` declaration-site direct initialization."""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirCall,
    HirCallSourceEntry,
    HirConstType,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirKwStarArg,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)

__all__: list[str] = [
    "HirDirectInitArgs",
    "build_typed_direct_init",
    "direct_init_args_from_call",
]


@dataclass
class HirDirectInitArgs:
    """Holds positional and keyword arguments for declaration-site direct initialization."""

    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirKwStarArg] = field(default_factory=list)
    source_entries: list[HirCallSourceEntry] = field(default_factory=list)


def direct_init_args_from_call(call: HirCall) -> HirDirectInitArgs:
    """Extracts direct-initialization arguments from a constructed call expression."""

    return HirDirectInitArgs(
        args=call.args,
        kwargs=call.kwargs,
        kw_unpack_args=call.kw_unpack_args,
        source_entries=list(call.source_entries),
    )


def build_typed_direct_init(
    type_ann: HirType, arglist: HirDirectInitArgs
) -> HirExpression:
    """Constructs an equivalent direct-initialization HIR expression from a declaration type."""

    args = arglist.args
    kwargs = arglist.kwargs
    kw_unpack_args = arglist.kw_unpack_args
    if isinstance(type_ann, (HirArrayType, HirListType, HirDictType, HirSetType)):
        return _build_collection_direct_init(type_ann, args, kwargs, kw_unpack_args)
    if isinstance(
        type_ann,
        (
            HirPrimitiveType,
            HirPtrType,
            HirRefType,
            HirCrefType,
            HirVrefType,
            HirConstType,
        ),
    ):
        return _build_scalar_direct_init(type_ann, args, kwargs, kw_unpack_args)
    if isinstance(type_ann, (HirGenericClassType, HirUnresolvedType)):
        return _build_named_direct_init(
            type_ann, args, kwargs, kw_unpack_args, arglist.source_entries
        )
    if isinstance(type_ann, (HirVariantType, HirUnionType)):
        return _build_variant_direct_init(type_ann, args, kwargs, kw_unpack_args)
    raise ValueError(f"typed direct initialization is not supported for {type_ann}")


def _build_collection_direct_init(
    type_ann: HirArrayType | HirListType | HirDictType | HirSetType,
    args: list[HirExpression],
    kwargs: dict[str, HirExpression],
    kw_unpack_args: list[HirKwStarArg],
) -> HirExpression:
    """Constructs declaration-site direct-initialization expressions for arrays and containers."""

    if isinstance(type_ann, HirArrayType):
        if kw_unpack_args:
            raise ValueError(
                "array direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "array direct initialization does not accept keyword arguments"
            )
        if len(args) > 1:
            raise ValueError(
                "array direct initialization expects zero arguments or one list literal"
            )
        array_literal: HirListLiteral | None = None
        if args:
            candidate = args[0]
            if not isinstance(candidate, HirListLiteral):
                raise ValueError("array direct initialization expects a list literal")
            array_literal = candidate
        return HirArrayConsExpr(
            element_type=type_ann.inner,
            size=type_ann.size,
            elements=array_literal.elements if array_literal is not None else [],
            default_initialized=array_literal is None,
        )
    if isinstance(type_ann, HirListType):
        if kw_unpack_args:
            raise ValueError(
                "list direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "list direct initialization does not accept keyword arguments"
            )
        if len(args) > 1:
            raise ValueError(
                "list direct initialization expects zero arguments or one list literal"
            )
        if args and not isinstance(args[0], HirListLiteral):
            raise ValueError("list direct initialization expects a list literal")
        return args[0] if args else HirListLiteral(elements=[])
    if isinstance(type_ann, HirDictType):
        if kw_unpack_args:
            raise ValueError(
                "dict direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "dict direct initialization does not accept keyword arguments"
            )
        if len(args) > 1:
            raise ValueError(
                "dict direct initialization expects zero arguments or one dict literal"
            )
        if args and not isinstance(args[0], HirDictLiteral):
            raise ValueError("dict direct initialization expects a dict literal")
        return args[0] if args else HirDictLiteral(entries=[])
    if kw_unpack_args:
        raise ValueError(
            "set direct initialization does not accept ** keyword unpacking"
        )
    if kwargs:
        raise ValueError(
            "set direct initialization does not accept keyword arguments"
        )
    if len(args) > 1:
        raise ValueError(
            "set direct initialization expects zero arguments or one set literal"
        )
    if args and not isinstance(args[0], HirSetLiteral):
        raise ValueError("set direct initialization expects a set literal")
    return args[0] if args else HirSetLiteral(elements=[])


def _build_scalar_direct_init(
    type_ann: (
        HirPrimitiveType
        | HirPtrType
        | HirRefType
        | HirCrefType
        | HirVrefType
        | HirConstType
    ),
    args: list[HirExpression],
    kwargs: dict[str, HirExpression],
    kw_unpack_args: list[HirKwStarArg],
) -> HirExpression:
    """Constructs direct-initialization expressions for primitive, reference, and const declarations."""

    if isinstance(type_ann, HirPtrType):
        if kw_unpack_args:
            raise ValueError(
                "ptr direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "ptr direct initialization does not accept keyword arguments"
            )
        if len(args) > 1:
            raise ValueError("ptr direct initialization expects zero or one argument")
        return HirGenericClassConsExpr(
            class_name="ptr",
            type_args=[type_ann.inner],
            args=args,
        )
    if isinstance(type_ann, HirPrimitiveType):
        if kw_unpack_args:
            raise ValueError(
                "primitive direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "primitive direct initialization does not accept keyword arguments"
            )
        if args:
            raise ValueError("primitive direct initialization expects zero arguments")
        if type_ann.kind in (PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64):
            return HirLiteral(value=0.0, kind="float")
        if type_ann.kind == PrimitiveKind.BOOL:
            return HirLiteral(value=False, kind="bool")
        if type_ann.kind == PrimitiveKind.STR:
            return HirLiteral(value="", kind="str")
        if type_ann.kind == PrimitiveKind.NONETYPE:
            return HirLiteral(value=None, kind="none")
        return HirLiteral(value=0, kind="int")
    if isinstance(type_ann, HirRefType):
        if kw_unpack_args:
            raise ValueError(
                "ref direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "ref direct initialization does not accept keyword arguments"
            )
        if len(args) != 1:
            raise ValueError("ref direct initialization expects exactly one lvalue")
        return HirRefExpr(target=args[0])
    if isinstance(type_ann, HirCrefType):
        if kw_unpack_args:
            raise ValueError(
                "cref direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "cref direct initialization does not accept keyword arguments"
            )
        if len(args) != 1:
            raise ValueError("cref direct initialization expects exactly one lvalue")
        return HirCrefExpr(target=args[0])
    if isinstance(type_ann, HirVrefType):
        if kw_unpack_args:
            raise ValueError(
                "vref direct initialization does not accept ** keyword unpacking"
            )
        if kwargs:
            raise ValueError(
                "vref direct initialization does not accept keyword arguments"
            )
        if len(args) != 1:
            raise ValueError("vref direct initialization expects exactly one value")
        return HirVrefExpr(target_type=type_ann.inner, target=args[0])
    if kw_unpack_args:
        raise ValueError(
            "const direct initialization does not accept ** keyword unpacking"
        )
    if kwargs:
        raise ValueError(
            "const direct initialization does not accept keyword arguments"
        )
    if len(args) != 1:
        raise ValueError("const direct initialization expects exactly one value")
    return args[0]


def _build_named_direct_init(
    type_ann: HirGenericClassType | HirUnresolvedType,
    args: list[HirExpression],
    kwargs: dict[str, HirExpression],
    kw_unpack_args: list[HirKwStarArg],
    source_entries: list[HirCallSourceEntry] | None = None,
) -> HirExpression:
    """Constructs direct-initialization expressions for generic classes and unresolved names."""

    entries = list(source_entries) if source_entries else []
    if isinstance(type_ann, HirGenericClassType):
        return HirGenericClassConsExpr(
            class_name=type_ann.name,
            type_args=type_ann.type_args,
            args=args,
            kwargs=kwargs,
            kw_unpack_args=kw_unpack_args,
            source_entries=entries,
        )
    return HirCall(
        callee=HirNameRef(name=type_ann.name),
        args=args,
        kwargs=kwargs,
        kw_unpack_args=kw_unpack_args,
        source_entries=entries,
    )


def _build_variant_direct_init(
    type_ann: HirVariantType | HirUnionType,
    args: list[HirExpression],
    kwargs: dict[str, HirExpression],
    kw_unpack_args: list[HirKwStarArg],
) -> HirExpression:
    """Constructs direct-initialization expressions for variant and union declarations."""

    if kw_unpack_args:
        raise ValueError(
            "variant direct initialization does not accept ** keyword unpacking"
        )
    if kwargs:
        raise ValueError(
            "variant direct initialization does not accept keyword arguments"
        )
    if len(args) != 1:
        raise ValueError("variant direct initialization expects exactly one value")
    variant_type = (
        type_ann
        if isinstance(type_ann, HirVariantType)
        else HirVariantType(members=type_ann.members)
    )
    return HirVariantConsExpr(variant_type=variant_type, value=args[0])
