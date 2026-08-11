"""提供 LLVM IR constant 与 constant expression 构造适配。"""

from __future__ import annotations

from collections.abc import Iterable

from cyc.codegen._ir_factory_provider import IRFactoryProviderMixin

__all__: list[str] = ["LLVMIRConstantFactoryMixin"]


class LLVMIRConstantFactoryMixin(IRFactoryProviderMixin):
    """在 producer 边界构造 LLVM constant。"""

    def _bitcast_value(self, value: object, target_type: object) -> object:
        return self._get_ir_backend().bitcast_value(value, target_type)

    def _gep_value(self, value: object, indices: Iterable[object]) -> object:
        return self._get_ir_backend().gep_value(value, indices)

    def _const(self, typ: object, value: object) -> object:
        return self._get_ir_backend().constant(typ, value)
