"""Unified session state for the LLVM codegen composition root."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.codegen.codegen_state import CodegenModuleState
from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module

__all__: list[str] = ["CodegenSession"]


@dataclass(slots=True)
class CodegenSession:
    """Owns caches, declaration indices, and grounding for a single module generation."""

    module_state: CodegenModuleState
    declaration_context: CodegenDeclarationContext
    grounding: GroundingSpace

    @classmethod
    def create(cls, module_name: str) -> CodegenSession:
        """Create an empty codegen session for the specified module."""

        return cls(
            module_state=CodegenModuleState(),
            declaration_context=CodegenDeclarationContext(),
            grounding=grounding_for_module(module_name),
        )
