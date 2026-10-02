"""LLVM codegen composition root 的统一会话状态。"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.codegen.codegen_state import CodegenModuleState
from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module

__all__: list[str] = ["CodegenSession"]


@dataclass(slots=True)
class CodegenSession:
    """拥有一次 module generation 的缓存、声明索引与 grounding。"""

    module_state: CodegenModuleState
    declaration_context: CodegenDeclarationContext
    grounding: GroundingSpace

    @classmethod
    def create(cls, module_name: str) -> CodegenSession:
        """创建指定模块的空 codegen session。"""

        return cls(
            module_state=CodegenModuleState(),
            declaration_context=CodegenDeclarationContext(),
            grounding=grounding_for_module(module_name),
        )
