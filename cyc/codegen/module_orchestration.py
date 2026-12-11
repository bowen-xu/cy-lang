"""Phase orchestration collaborator for LLVM module generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.mir.ir import MirModule

__all__: list[str] = ["CodegenModuleHost", "CodegenModuleOrchestrator"]


class CodegenModuleHost(Protocol):
    """Declare the minimal root capabilities required for module-level codegen orchestration."""

    @property
    def module(self) -> object:
        """Return the current backend module."""
        ...

    def prepare_module_declarations(self, mir: MirModule) -> None:
        """Prepare type, global variable, and function declarations."""
        ...

    def emit_module_abi_indexes(self) -> None:
        """Emit the module-level ABI index and manifest."""
        ...


@dataclass(slots=True)
class CodegenModuleOrchestrator:
    """Own the stable phase order for LLVM module generation."""

    root: CodegenModuleHost
    function_host: FunctionCodegenHost

    def run(self, mir: MirModule) -> object:
        """Generate the backend module in order: declarations, function bodies, and ABI index."""

        self.root.prepare_module_declarations(mir)
        for func in mir.functions:
            if func.is_external_declaration:
                continue
            self.function_host._generate_function(func)
        self.root.emit_module_abi_indexes()
        return self.root.module
