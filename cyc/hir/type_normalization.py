"""Shared helpers for normalizing HIR type shapes."""

from __future__ import annotations

from collections.abc import Callable

from cyc.hir.nodes import HirType, HirUnionType, HirVariantType
from cyc.hir.type_identity import CanonicalTypeKey, semantic_type_key


TypeNormalizer = Callable[[HirType], HirType]


def is_variant_family_type(typ: HirType | None) -> bool:
    return isinstance(typ, (HirVariantType, HirUnionType))


def normalize_variant_members(
    members: list[HirType],
    normalize_type: TypeNormalizer,
) -> list[HirType]:
    """Flatten nested variant/union members and remove duplicates.

    Member order is semantic because it defines runtime variant tags. The first
    occurrence wins, which keeps tags stable under repeated type aliases such as
    ``variant[int64, optional[int64]]``.
    """
    normalized: list[HirType] = []
    seen: set[CanonicalTypeKey] = set()

    def add(member: HirType) -> None:
        member = normalize_type(member)
        if isinstance(member, (HirVariantType, HirUnionType)):
            for nested in member.members:
                add(nested)
            return
        key = semantic_type_key(member)
        if key in seen:
            return
        seen.add(key)
        normalized.append(member)

    for member in members:
        add(member)
    return normalized


def normalize_variant_type(
    typ: HirVariantType,
    normalize_type: TypeNormalizer,
) -> HirVariantType:
    typ.members = normalize_variant_members(typ.members, normalize_type)
    return typ


def normalize_variant_family_type(
    typ: HirVariantType | HirUnionType,
    normalize_type: TypeNormalizer,
) -> HirVariantType:
    if isinstance(typ, HirUnionType):
        typ = HirVariantType(members=list(typ.members))
    return normalize_variant_type(typ, normalize_type)


def normalize_union_type(
    typ: HirUnionType,
    normalize_type: TypeNormalizer,
) -> HirUnionType:
    typ.members = normalize_variant_members(typ.members, normalize_type)
    return typ
