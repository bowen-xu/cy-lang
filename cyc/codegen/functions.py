"""Compose function declaration, body, and terminator codegen responsibilities."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.function_codegen_body import FunctionCodegenBodyMixin
from cyc.codegen.function_codegen_declarations import (
    FunctionCodegenDeclarationsMixin,
)
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.codegen.function_codegen_terminators import (
    FunctionCodegenTerminatorsMixin,
)

if TYPE_CHECKING:
    class _FunctionCodegenHostBase:
        pass
else:
    _FunctionCodegenHostBase = FunctionCodegenHost

__all__: list[str] = ["FunctionCodegenMixin"]


# LLVMCodeGen provides the remaining runtime capabilities of FunctionCodegenHost at the composition root.
class FunctionCodegenMixin(
    FunctionCodegenDeclarationsMixin,
    FunctionCodegenBodyMixin,
    FunctionCodegenTerminatorsMixin,
    _FunctionCodegenHostBase,
):
    """Compose function signature, basic block body, and terminator translation."""
