"""类型别名解析的显式 semantic feature analyzer。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import HirClass, HirProtocol, HirType, HirTypeAlias
from cyc.hir.semantic_analysis.type_alias_inference import resolve_type_alias

__all__: list[str] = [
    "TypeAliasInferenceAnalyzer",
    "TypeAliasInferenceHost",
]


class TypeAliasInferenceHost(Protocol):
    """声明类型别名 analyzer 所需的最小 semantic 能力。"""

    @property
    def _classes(self) -> dict[str, HirClass]: ...

    @property
    def _protocols(self) -> dict[str, HirProtocol]: ...

    @property
    def _type_aliases(self) -> dict[str, HirType]: ...

    @property
    def _type_error_cls(self) -> type[Exception]: ...

    def _storage_type_context(self, typ: HirType) -> HirType: ...

    def _resolve_required_type(self, typ: HirType) -> HirType: ...


@dataclass(slots=True)
class TypeAliasInferenceAnalyzer:
    """拥有类型别名解析的 feature 闭包，并通过 host contract 消费语义状态。"""

    host: TypeAliasInferenceHost

    def resolve(self, alias: HirTypeAlias) -> None:
        """解析一个类型别名并写回 HIR 元数据。"""

        host = self.host
        resolve_type_alias(
            alias,
            classes=host._classes,  # pyright: ignore[reportPrivateUsage]  # semantic host contract
            protocols=host._protocols,  # pyright: ignore[reportPrivateUsage]  # semantic host contract
            type_aliases=host._type_aliases,  # pyright: ignore[reportPrivateUsage]  # semantic host contract
            type_error_cls=host._type_error_cls,  # pyright: ignore[reportPrivateUsage]  # semantic host contract
            storage_type_context=host._storage_type_context,  # pyright: ignore[reportPrivateUsage]  # semantic host contract
            resolve_type=host._resolve_required_type,  # pyright: ignore[reportPrivateUsage]  # semantic host contract
        )
