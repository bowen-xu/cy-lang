"""组合 function declaration、body 与 terminator codegen 职责。"""

from __future__ import annotations

from cyc.codegen.function_codegen_body import FunctionCodegenBodyMixin
from cyc.codegen.function_codegen_declarations import (
    FunctionCodegenDeclarationsMixin,
)
from cyc.codegen.function_codegen_terminators import (
    FunctionCodegenTerminatorsMixin,
)

__all__: list[str] = ["FunctionCodegenMixin"]


class FunctionCodegenMixin(
    FunctionCodegenDeclarationsMixin,
    FunctionCodegenBodyMixin,
    FunctionCodegenTerminatorsMixin,
):
    """组合 function signature、basic block body 与 terminator translation。"""
