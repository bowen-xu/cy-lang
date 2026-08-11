"""组合 LLVM type mapping、layout 与 callable ABI codegen capability。"""

from __future__ import annotations

from cyc.codegen._llvm_type_codegen_callable_and_aggregate_abi import (
    LLVMTypeCodegenCallableAndAggregateAbiMixin,
)
from cyc.codegen._llvm_type_codegen_general_type_mapping import (
    LLVMTypeCodegenGeneralTypeMappingMixin,
)
from cyc.codegen._llvm_type_codegen_mir_value_types import LLVMTypeCodegenMirValueTypesMixin
from cyc.codegen._llvm_type_codegen_recursive_callable_metadata import (
    LLVMTypeCodegenRecursiveCallableMetadataMixin,
)
from cyc.codegen.ir_factory import LLVMIRFactoryMixin
from cyc.codegen.values import LLVMValueCodegenMixin

__all__: list[str] = ["LLVMTypeCodegenMixin"]


class LLVMTypeCodegenMixin(
    LLVMTypeCodegenCallableAndAggregateAbiMixin,
    LLVMTypeCodegenRecursiveCallableMetadataMixin,
    LLVMTypeCodegenMirValueTypesMixin,
    LLVMTypeCodegenGeneralTypeMappingMixin,
    LLVMIRFactoryMixin,
    LLVMValueCodegenMixin,
):
    """组合 callable ABI、递归 metadata 与通用 LLVM 类型映射。"""
