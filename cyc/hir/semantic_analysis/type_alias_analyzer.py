"""Explicit semantic feature analyzer for type alias resolution."""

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
    """Declare the minimal semantic capabilities required by the type alias analyzer."""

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
    """Own the type alias resolution feature closure, consuming semantic state via the host contract."""

    host: TypeAliasInferenceHost

    def resolve(self, alias: HirTypeAlias) -> None:
        """Resolve a type alias and write back HIR metadata."""

        host = self.host
        # Controlled private boundary of the semantic host contract.
        # Local bindings reading controlled private state via the semantic host contract.
        # classes is an internal index of the host contract.
        classes = host._classes  # pyright: ignore[reportPrivateUsage]
        # protocols is an internal index of the host contract.
        protocols = host._protocols  # pyright: ignore[reportPrivateUsage]
        # type aliases is an internal index of the host contract.
        type_aliases = host._type_aliases  # pyright: ignore[reportPrivateUsage]
        # Exception class provided by the host contract.
        type_error_cls = host._type_error_cls  # pyright: ignore[reportPrivateUsage]
        # storage resolver provided by the host contract.
        storage_type_context = host._storage_type_context  # pyright: ignore[reportPrivateUsage]
        # required type resolver provided by the host contract.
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
