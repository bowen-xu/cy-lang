"""HIR variant/union target normalization owned by semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import HirType, HirUnionType, HirVariantType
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
