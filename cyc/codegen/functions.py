"""组合 function declaration、body 与 terminator codegen 职责。"""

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


# LLVMCodeGen 会在组合根补齐 FunctionCodegenHost 的运行时能力。
class FunctionCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    FunctionCodegenDeclarationsMixin,
    FunctionCodegenBodyMixin,
    FunctionCodegenTerminatorsMixin,
    _FunctionCodegenHostBase,
):
    """组合 function signature、basic block body 与 terminator translation。"""
