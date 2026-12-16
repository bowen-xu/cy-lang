"""Combine LLVM type mapping, layout, and callable ABI codegen capability."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.ir_factory import LLVMIRFactoryMixin
from cyc.codegen.llvm_type_callable_and_aggregate_abi import (
    LLVMTypeCodegenCallableAndAggregateAbiMixin,
)
from cyc.codegen.llvm_type_general_mapping import (
    LLVMTypeCodegenGeneralTypeMappingMixin,
)
from cyc.codegen.llvm_type_host import LLVMTypeCodegenHost
from cyc.codegen.llvm_type_mir_values import LLVMTypeCodegenMirValueTypesMixin
from cyc.codegen.values import LLVMValueCodegenMixin

if TYPE_CHECKING:

    class _LLVMTypeCodegenHostBase:
        pass

else:
    _LLVMTypeCodegenHostBase = LLVMTypeCodegenHost

__all__: list[str] = ["LLVMTypeCodegenMixin"]


class LLVMTypeCodegenMixin(
    LLVMTypeCodegenCallableAndAggregateAbiMixin,
    LLVMTypeCodegenMirValueTypesMixin,
    LLVMTypeCodegenGeneralTypeMappingMixin,
    _LLVMTypeCodegenHostBase,
    LLVMIRFactoryMixin,
    LLVMValueCodegenMixin,
):
    """Combine callable ABI and general LLVM type mapping."""
