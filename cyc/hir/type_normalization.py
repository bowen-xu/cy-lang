"""HIR variant family 的类型收窄与规范化工具。"""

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
    """判断 HIR 类型是否属于 variant family。

    Args:
        typ: 待判断的 HIR 类型；允许尚未解析出类型。

    Returns:
        若类型是 variant 或 union，则返回 ``True`` 并收窄调用方类型。
    """

    return isinstance(typ, (HirVariantType, HirUnionType))


def normalize_variant_members(
    members: list[HirType],
    normalize_type: TypeNormalizer,
) -> list[HirType]:
    """展平 variant family 成员并按语义身份去重。

    成员顺序决定运行时 variant tag，因此重复成员保留首次出现的位置。

    Args:
        members: 待规范化的成员类型列表。
        normalize_type: 单个成员的递归规范化函数。

    Returns:
        保持首次出现顺序的扁平去重成员列表。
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
    """原位规范化 variant 类型。

    Args:
        typ: 待规范化的 variant 类型。
        normalize_type: 单个成员的递归规范化函数。

    Returns:
        成员已规范化的原 variant 类型。
    """

    typ.members = normalize_variant_members(typ.members, normalize_type)
    return typ


def normalize_variant_family_type(
    typ: HirVariantFamily,
    normalize_type: TypeNormalizer,
) -> HirVariantType:
    """把 variant family 统一规范化为 variant 类型。

    Args:
        typ: 待规范化的 variant 或 union 类型。
        normalize_type: 单个成员的递归规范化函数。

    Returns:
        保持成员语义顺序的规范化 variant 类型。
    """

    if isinstance(typ, HirUnionType):
        typ = HirVariantType(members=list(typ.members))
    return normalize_variant_type(typ, normalize_type)


def normalize_union_type(
    typ: HirUnionType,
    normalize_type: TypeNormalizer,
) -> HirUnionType:
    """原位规范化 union 类型。

    Args:
        typ: 待规范化的 union 类型。
        normalize_type: 单个成员的递归规范化函数。

    Returns:
        成员已规范化的原 union 类型。
    """

    typ.members = normalize_variant_members(typ.members, normalize_type)
    return typ
