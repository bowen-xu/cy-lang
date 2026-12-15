"""HIR node provenance and source-order model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "GenericParameterIdentity",
    "HirProvenance",
    "SourceDeclarationIdentity",
]


@dataclass(frozen=True, slots=True)
class SourceDeclarationIdentity:
    """Declaration position within a source file in the current compilation graph; not used for external ABI."""

    source_path: str
    source_digest: str
    module_name: str
    module_order: int
    class_member_order: int | None


@dataclass(frozen=True, slots=True)
class GenericParameterIdentity:
    """Source declaration and ordinal distinguishing same-named type parameters; does not encode external ABI."""

    owner: SourceDeclarationIdentity
    owner_kind: Literal["function", "class"]
    index: int


@dataclass(slots=True)
class HirProvenance:
    """Record node provenance, source order, and import identity."""

    origin_module_name: str | None = None
    module_order: int | None = None
    class_member_order: int | None = None
    builtin_module: str | None = None
    imported_dependency: bool = False
    imported_public_name: str | None = None
    is_std_prelude: bool = False
    provider_sealed_interface: bool = False
    provider_exception_may_unwind: bool | None = None
    origin_source_path: str | None = None
    origin_source_digest: str | None = None
    span: SourceSpan | None = None
    name_span: SourceSpan | None = None
    instantiation_span: SourceSpan | None = None

    def source_declaration_identity(self) -> SourceDeclarationIdentity | None:
        """Return a provable source declaration identity; does not distinguish different instantiations of the same template."""

        if (
            self.origin_source_path is None
            or self.origin_source_digest is None
            or self.origin_module_name is None
            or self.module_order is None
        ):
            return None
        return SourceDeclarationIdentity(
            source_path=self.origin_source_path,
            source_digest=self.origin_source_digest,
            module_name=self.origin_module_name,
            module_order=self.module_order,
            class_member_order=self.class_member_order,
        )
