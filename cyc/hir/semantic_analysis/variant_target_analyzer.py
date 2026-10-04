"""HIR variant/union target normalization owned by semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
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
from cyc.hir.type_normalization import normalize_variant_type

__all__: list[str] = [
    "VariantTargetAnalyzer",
    "VariantTargetAnalyzerHost",
]


class VariantTargetAnalyzerHost(Protocol):
    """声明 variant target analyzer 所需的最小语义能力。"""

    @property
    def type_error_cls(self) -> type[Exception]: ...

    def resolve_variant_target_type(self, typ: HirType) -> HirType | None: ...

    def check_variant_member_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None: ...


@dataclass(slots=True)
class VariantTargetAnalyzer:
    """拥有 variant/union target 的识别与规范化。"""

    host: VariantTargetAnalyzerHost

    def _normalize_type(self, typ: HirType) -> HirType:
        """返回 variant normalization 所需的非空解析类型。"""

        resolved = self.host.resolve_variant_target_type(typ)
        if resolved is None:
            raise self.host.type_error_cls(f"Unresolved variant target type: {typ}")
        return resolved

    def is_variant_target(self, typ: HirType) -> bool:
        """判断类型是否为 variant family 的可存储目标。"""

        resolved = self.host.resolve_variant_target_type(typ)
        return isinstance(resolved, (HirVariantType, HirUnionType))

    def target_type(self, typ: HirType) -> HirVariantType:
        """将 variant 或 union 目标规范化为 ``HirVariantType``。"""

        resolved = self.host.resolve_variant_target_type(typ)
        if isinstance(resolved, HirVariantType):
            return normalize_variant_type(resolved, self._normalize_type)
        if isinstance(resolved, HirUnionType):
            return normalize_variant_type(
                HirVariantType(members=resolved.members),
                self._normalize_type,
            )
        raise self.host.type_error_cls(f"Expected variant target type, got {resolved}")

    def select_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        """返回首个可接收值类型的 variant member 下标。"""

        for index, member in enumerate(variant_type.members):
            try:
                self.host.check_variant_member_assignable(member, value_type)
            except self.host.type_error_cls:
                continue
            return index
        return None

    def storage_type_context(self, typ: HirType) -> HirType:
        """递归将 variant family 与容器元素转换为 storage context。"""

        if isinstance(typ, HirIListType):
            raise self.host.type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        typ = self._normalize_type(typ)
        if isinstance(typ, HirIListType):
            raise self.host.type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        if isinstance(typ, HirUnionType):
            return normalize_variant_type(
                HirVariantType(
                    members=[self.storage_type_context(member) for member in typ.members]
                ),
                self._normalize_type,
            )
        if isinstance(typ, HirVariantType):
            typ.members = [self.storage_type_context(member) for member in typ.members]
            return normalize_variant_type(typ, self._normalize_type)
        if isinstance(typ, HirListType):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self.storage_type_context(typ.key)
            typ.value = self.storage_type_context(typ.value)
            return typ
        if isinstance(typ, HirSetType):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self.storage_type_context(element) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType)):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, HirFuncType):
            typ.return_type = (
                self.storage_type_context(typ.return_type)
                if typ.return_type is not None
                else None
            )
            return typ
        return typ
