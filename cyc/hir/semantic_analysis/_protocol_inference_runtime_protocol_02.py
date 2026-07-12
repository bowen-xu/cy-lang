"""Protocol inference 的 runtime_protocol 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.protocol import (
    HirFunction,
    HirProtocol,
    HirProtocolMethod,
    HirType,
    copy,
    protocol_default_function,
)

class _ProtocolInferenceRuntimeProtocol02:
    """封装 runtime_protocol 相关的协议推导规则。"""

    def _protocol_runtime_interface_param(self, param, bindings: dict[str, HirType]):
        cloned = copy.copy(param)
        if cloned.default is not None:
            cloned.default = copy.deepcopy(cloned.default)
        if cloned.type_annotation is not None and self._type_associated_type_ref_names(cloned.type_annotation) <= set(bindings):
            cloned.type_annotation = self._substitute_associated_types(cloned.type_annotation, bindings)
        return cloned

    def _protocol_default_target(self, protocol: HirProtocol, method: HirProtocolMethod) -> HirFunction | None:
        return protocol_default_function(protocol, method)

    def _protocol_default_target_for_interface_method(self, interface_method: HirFunction) -> HirFunction | None:
        protocol_name = getattr(interface_method, "_owner_protocol_name", None)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        if protocol is None:
            return None
        self._infer_protocol(protocol)
        for method in self._protocol_all_methods(protocol):
            if method.name == (interface_method.source_name or interface_method.name):
                return self._protocol_default_target(protocol, method)
        return None
