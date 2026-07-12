"""VRef table codegen 的 target_lookup 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

class _VrefTableCodegenTargetLookup01:
    """封装 target_lookup 相关的表生成与 dispatch。"""

    def _protocol_for_vref_key(self, key: str):
        protocols = getattr(self, "_hir_protocol_map", {})
        if key in protocols:
            return protocols[key]
        for protocol in protocols.values():
            if key in getattr(protocol, "_vref_interface_methods_by_key", {}):
                return protocol
        return None

    def _class_for_vref_key(self, key: str):
        classes = getattr(self, "_hir_class_map", {})
        if key in classes:
            return classes[key]
        for cls in classes.values():
            if key in getattr(cls, "_vref_interface_methods_by_key", {}):
                return cls
        return None
