"""声明 IR factory capability 共享的显式宿主状态。"""

from __future__ import annotations

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.ir_factory_provider import ensure_ir_backend

__all__: list[str] = ["IRFactoryCapabilityHost"]


class IRFactoryCapabilityHost:
    """集中声明 capability 消费的 module 与 builder 状态。"""

    _ir_backend: IRBackendProvider | None = None
    _builder: object | None = None
    _llvm_module: object | None = None

    def ir_backend(self) -> IRBackendProvider:
        """返回当前 provider，并按需延迟创建默认实现。"""

        backend = ensure_ir_backend(self._ir_backend)
        self._ir_backend = backend
        return backend

    def _get_ir_backend(self) -> IRBackendProvider:
        """返回当前 provider 的兼容私有别名。"""

        return self.ir_backend()

    def _on_builder_created(self, builder: object) -> None:
        """在新建 IRBuilder 后执行可选装配钩子（默认无操作）。"""

        _ = builder
