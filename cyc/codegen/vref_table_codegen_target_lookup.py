"""Resolve the public interface identity used by the vref table."""

from __future__ import annotations

from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.hir.nodes import HirClass, HirProtocol

__all__: list[str] = ["VrefTableCodegenTargetLookupMixin"]


class VrefTableCodegenTargetLookupMixin:
    """Look up the HIR protocol or class by canonical interface key."""

    def _protocol_for_vref_key(
        self: VrefTableCodegenHost, key: str
    ) -> HirProtocol | None:
        """Return the protocol corresponding to the canonical vref key."""

        protocols = self._hir_protocol_map
        if key in protocols:
            return protocols[key]
        for protocol in protocols.values():
            if key in protocol.vref_interface_methods_by_key:
                return protocol
        return None

    def _class_for_vref_key(self: VrefTableCodegenHost, key: str) -> HirClass | None:
        """Return the class interface corresponding to the canonical vref key."""

        classes = self._hir_class_map
        if key in classes:
            return classes[key]
        for cls in classes.values():
            if key in cls.vref_interface_methods_by_key:
                return cls
        return None
