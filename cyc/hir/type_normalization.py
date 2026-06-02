"""Shared helpers for normalizing HIR type shapes."""

from __future__ import annotations

from collections.abc import Callable

from cyc.hir.nodes import HirType, HirUnionType, HirVariantType


TypeNormalizer = Callable[[HirType], HirType]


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
    seen: set[str] = set()

    def add(member: HirType) -> None:
        member = normalize_type(member)
        if isinstance(member, (HirVariantType, HirUnionType)):
            for nested in member.members:
                add(nested)
            return
        key = repr(member)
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


def normalize_union_type(
    typ: HirUnionType,
    normalize_type: TypeNormalizer,
) -> HirUnionType:
    typ.members = normalize_variant_members(typ.members, normalize_type)
    return typ
