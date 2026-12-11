"""Type narrowing and normalization utilities for the HIR variant family."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeIs

from cyc.hir.nodes import HirType, HirUnionType, HirVariantType
from cyc.hir.type_identity import CanonicalTypeKey, semantic_type_key

__all__: list[str] = [
    "HirVariantFamily",
    "TypeNormalizer",
    "is_variant_family_type",
    "normalize_union_type",
    "normalize_variant_family_type",
    "normalize_variant_members",
    "normalize_variant_type",
]

type HirVariantFamily = HirVariantType | HirUnionType
type TypeNormalizer = Callable[[HirType], HirType]


def is_variant_family_type(typ: HirType | None) -> TypeIs[HirVariantFamily]:
    """Checks whether an HIR type belongs to the variant family.

    Args:
        typ: HIR type to check; may not yet be resolved.

    Returns:
        ``True`` if the type is a variant or union, narrowing the type for the caller.
    """

    return isinstance(typ, (HirVariantType, HirUnionType))


def normalize_variant_members(
    members: list[HirType],
    normalize_type: TypeNormalizer,
) -> list[HirType]:
    """Flattens variant family members and deduplicates them by semantic identity.

    Member order determines runtime variant tags, so duplicate members retain their first occurrence.

    Args:
        members: List of member types to normalize.
        normalize_type: Recursive normalization function for a single member.

    Returns:
        Flattened, deduplicated list of members preserving first-occurrence order.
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
    """Normalizes a variant type in place.

    Args:
        typ: Variant type to normalize.
        normalize_type: Recursive normalization function for a single member.

    Returns:
        The original variant type with normalized members.
    """

    typ.members = normalize_variant_members(typ.members, normalize_type)
    return typ


def normalize_variant_family_type(
    typ: HirVariantFamily,
    normalize_type: TypeNormalizer,
) -> HirVariantType:
    """Normalizes a variant family uniformly into a variant type.

    Args:
        typ: Variant or union type to normalize.
        normalize_type: Recursive normalization function for a single member.

    Returns:
        Normalized variant type preserving semantic member order.
    """

    if isinstance(typ, HirUnionType):
        typ = HirVariantType(members=list(typ.members))
    return normalize_variant_type(typ, normalize_type)


def normalize_union_type(
    typ: HirUnionType,
    normalize_type: TypeNormalizer,
) -> HirUnionType:
    """Normalizes a union type in place.

    Args:
        typ: Union type to normalize.
        normalize_type: Recursive normalization function for a single member.

    Returns:
        The original union type with normalized members.
    """

    typ.members = normalize_variant_members(typ.members, normalize_type)
    return typ
