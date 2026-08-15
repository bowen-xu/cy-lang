"""提供 IR factory capability 共享的 backend provider 所有权边界。"""

from __future__ import annotations

from cyc.codegen.ir_backend_provider import IRBackendProvider

__all__: list[str] = ["IRFactoryProviderMixin", "ensure_ir_backend"]


def ensure_ir_backend(
    backend: IRBackendProvider | None,
) -> IRBackendProvider:
    """返回已注入或按需创建的 IR backend provider。"""

    if backend is not None:
        return backend
    # 延迟导入保持 factory 模块加载时不触发 native extension；默认实现的
    # 选择仍由独立 registry 拥有，显式注入可完全绕过该路径。
    from cyc.codegen.ir_backend_registry import create_default_ir_backend_provider

    return create_default_ir_backend_provider()


class IRFactoryProviderMixin:
    """持有可注入的 IR backend provider，并负责延迟创建默认实现。"""

    _ir_backend: IRBackendProvider | None = None

    def ir_backend(self) -> IRBackendProvider:
        """返回当前 provider，并按需延迟创建默认实现。"""

        backend = ensure_ir_backend(self._ir_backend)
        self._ir_backend = backend
        return backend

    def _get_ir_backend(self) -> IRBackendProvider:
        return self.ir_backend()
