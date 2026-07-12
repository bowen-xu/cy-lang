"""LLVMIRConstantFactoryMixin 的 producer capability 实现。"""

from __future__ import annotations

__all__: list[str] = []

class LLVMIRConstantFactoryMixin:
    """Construct LLVM constants at the producer boundary."""

    def _bitcast_value(self, value, target_type):
        return self._get_ir_backend().bitcast_value(value, target_type)

    def _gep_value(self, value, indices):
        return self._get_ir_backend().gep_value(value, indices)

    def _const(self, typ, value):
        return self._get_ir_backend().constant(typ, value)
