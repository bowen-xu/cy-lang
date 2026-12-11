"""Provide LLVM IR constant and constant expression construction adapters."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.ir_factory_host import IRFactoryCapabilityHost

__all__: list[str] = ["LLVMIRConstantFactoryMixin"]


class LLVMIRConstantFactoryMixin(IRFactoryCapabilityHost):
    """Construct LLVM constants at the producer boundary."""

    def _bitcast_value(
        self, value: object, target_type: object
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().bitcast_value(value, target_type),
        )

    def _gep_value(
        self, pointer: object, indices: Iterable[object]
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().gep_value(pointer, tuple(indices)),
        )

    def _const(self, typ: object, value: object) -> ContainerIRValueLike:
        return cast(ContainerIRValueLike, self.ir_backend().constant(typ, value))
