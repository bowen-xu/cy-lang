"""Declare explicit host state shared across IR factory capabilities."""

from __future__ import annotations

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.ir_factory_provider import ensure_ir_backend

__all__: list[str] = ["IRFactoryCapabilityHost"]


class IRFactoryCapabilityHost:
    """Centralize module and builder state declarations consumed by capabilities."""

    _ir_backend: IRBackendProvider | None = None
    _builder: object | None = None
    _llvm_module: object | None = None

    def ir_backend(self) -> IRBackendProvider:
        """Return the current provider, lazily creating the default implementation on demand."""

        backend = ensure_ir_backend(self._ir_backend)
        self._ir_backend = backend
        return backend

    def _get_ir_backend(self) -> IRBackendProvider:
        """Return a compatibility private alias for the current provider."""

        return self.ir_backend()

    def _on_builder_created(self, builder: object) -> None:
        """Run an optional wiring hook after creating a new IRBuilder (no-op by default)."""

        _ = builder
