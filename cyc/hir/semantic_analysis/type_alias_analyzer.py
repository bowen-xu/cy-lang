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
        # 以下属性是 semantic host contract 的受控私有边界。
        # 这些局部绑定通过 semantic host contract 读取受控私有状态。
        # classes 是 host contract 的内部索引。
        classes = host._classes  # pyright: ignore[reportPrivateUsage]
        # protocols 是 host contract 的内部索引。
        protocols = host._protocols  # pyright: ignore[reportPrivateUsage]
        # type aliases 是 host contract 的内部索引。
        type_aliases = host._type_aliases  # pyright: ignore[reportPrivateUsage]
        # 异常类由 host contract 提供。
        type_error_cls = host._type_error_cls  # pyright: ignore[reportPrivateUsage]
        # storage resolver 由 host contract 提供。
        storage_type_context = host._storage_type_context  # pyright: ignore[reportPrivateUsage]
        # required type resolver 由 host contract 提供。
        resolve_type = host._resolve_required_type  # pyright: ignore[reportPrivateUsage]
        resolve_type_alias(
            alias,
            classes=classes,
            protocols=protocols,
            type_aliases=type_aliases,
            type_error_cls=type_error_cls,
            storage_type_context=storage_type_context,
            resolve_type=resolve_type,
        )
