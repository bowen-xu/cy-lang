"""Holds the resolved HIR declaration context required for LLVM codegen."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from cyc.hir.nodes import HirClass, HirProtocol

__all__: list[str] = ["CodegenDeclarationContext"]


@dataclass(slots=True)
class CodegenDeclarationContext:
    """Provides stable class/protocol declaration indices for codegen collaborators."""

    classes: list[HirClass] = field(default_factory=list)
    protocols: list[HirProtocol] = field(default_factory=list)
    class_map: dict[str, HirClass] = field(default_factory=dict, init=False)
    protocol_map: dict[str, HirProtocol] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.set_classes(self.classes)
        self.set_protocols(self.protocols)

    @classmethod
    def from_declarations(
        cls,
        classes: Iterable[HirClass] = (),
        protocols: Iterable[HirProtocol] = (),
    ) -> CodegenDeclarationContext:
        """Constructs a name index for codegen from resolved declarations.

        Args:
            classes: Semantically resolved class declarations.
            protocols: Semantically resolved protocol declarations.

        Returns:
            A context holding both declaration order and name indices.
        """

        return cls(classes=list(classes), protocols=list(protocols))

    def set_classes(self, classes: Iterable[HirClass]) -> None:
        """Updates class declarations and their name index.

        Args:
            classes: New sequence of class declarations.
        """

        self.classes = list(classes)
        self.class_map = {hir_class.name: hir_class for hir_class in self.classes}

    def set_protocols(self, protocols: Iterable[HirProtocol]) -> None:
        """Updates protocol declarations and their name index.

        Args:
            protocols: New sequence of protocol declarations.
        """

        self.protocols = list(protocols)
        self.protocol_map = {
            protocol.name: protocol for protocol in self.protocols
        }
