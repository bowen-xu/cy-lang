"""Provide the backend provider ownership boundary shared by IR factory capabilities."""

from __future__ import annotations

from cyc.codegen.ir_backend_provider import IRBackendProvider

__all__: list[str] = ["IRFactoryProviderMixin", "ensure_ir_backend"]


def ensure_ir_backend(
    backend: IRBackendProvider | None,
) -> IRBackendProvider:
    """Return the injected or lazily created IR backend provider."""

    if backend is not None:
        return backend
    # Lazy import avoids loading native extension at factory import; default
    # selection stays in a separate registry, bypassed by explicit injection.
    from cyc.codegen.ir_backend_registry import create_default_ir_backend_provider

    return create_default_ir_backend_provider()


class IRFactoryProviderMixin:
    """Hold an injectable IR backend provider and lazily create the default implementation."""

    _ir_backend: IRBackendProvider | None = None

    def ir_backend(self) -> IRBackendProvider:
        """Return the current provider, lazily creating the default implementation on demand."""

        backend = ensure_ir_backend(self._ir_backend)
        self._ir_backend = backend
        return backend

    def _get_ir_backend(self) -> IRBackendProvider:
        return self.ir_backend()
