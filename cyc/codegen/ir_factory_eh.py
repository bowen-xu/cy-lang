"""Provide LLVM IR exception handling object construction adapters."""

from __future__ import annotations

from cyc.codegen.ir_factory_host import IRFactoryCapabilityHost

__all__: list[str] = ["LLVMIREHFactoryMixin"]


class LLVMIREHFactoryMixin(IRFactoryCapabilityHost):
    """Construct EH-specific LLVM IR objects at the producer boundary."""

    def _catch_clause(self, value: object) -> object:
        return self.ir_backend().catch_clause(value)
