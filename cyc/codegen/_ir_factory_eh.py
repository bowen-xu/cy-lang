"""LLVMIREHFactoryMixin 的 producer capability 实现。"""

from __future__ import annotations

__all__: list[str] = []

class LLVMIREHFactoryMixin:
    """Construct EH-specific LLVM IR objects at the producer boundary."""

    def _catch_clause(self, value):
        return self._get_ir_backend().catch_clause(value)
