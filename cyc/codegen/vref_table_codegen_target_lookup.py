"""解析 vref table 使用的公开 interface identity。"""

from __future__ import annotations

from typing import override

from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.hir.nodes import HirClass, HirProtocol

__all__: list[str] = ["VrefTableCodegenTargetLookupMixin"]


class VrefTableCodegenTargetLookupMixin(VrefTableCodegenHost):
    """按 canonical interface key 查找 HIR protocol 或 class。"""

    @override
    def _protocol_for_vref_key(self, key: str) -> HirProtocol | None:
        """返回 canonical vref key 对应的 protocol。"""

        protocols = self._hir_protocol_map
        if key in protocols:
            return protocols[key]
        for protocol in protocols.values():
            if key in protocol.vref_interface_methods_by_key:
                return protocol
        return None

    @override
    def _class_for_vref_key(self, key: str) -> HirClass | None:
        """返回 canonical vref key 对应的 class interface。"""

        classes = self._hir_class_map
        if key in classes:
            return classes[key]
        for cls in classes.values():
            if key in cls.vref_interface_methods_by_key:
                return cls
        return None
