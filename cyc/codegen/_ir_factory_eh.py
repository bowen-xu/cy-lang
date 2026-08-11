"""提供 LLVM IR exception handling 对象构造适配。"""

from __future__ import annotations

from cyc.codegen._ir_factory_provider import IRFactoryProviderMixin

__all__: list[str] = ["LLVMIREHFactoryMixin"]


class LLVMIREHFactoryMixin(IRFactoryProviderMixin):
    """在 producer 边界构造 EH 专用的 LLVM IR 对象。"""

    def _catch_clause(self, value: object) -> object:
        return self._get_ir_backend().catch_clause(value)
