"""Protocol runtime parameter and default method mapping."""

from __future__ import annotations

import copy
from typing import override

from cyc.hir.nodes import (
    HirFunction,
    HirParam,
    HirProtocol,
    HirProtocolMethod,
    HirType,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase

__all__: list[str] = ["ProtocolRuntimeDefaultMixin"]


class ProtocolRuntimeDefaultMixin(ProtocolInferenceMixinBase):
    """Build protocol runtime parameters and resolve default method targets."""

    @override
    def _protocol_runtime_interface_param(
        self,
        param: HirParam,
        bindings: dict[str, HirType],
    ) -> HirParam:
        cloned = copy.copy(param)
        if cloned.default is not None:
            cloned.default = copy.deepcopy(cloned.default)
        if cloned.type_annotation is not None and self._type_associated_type_ref_names(
            cloned.type_annotation
        ) <= set(bindings):
            substituted = self._substitute_associated_types(
                cloned.type_annotation, bindings
            )
            if not self._type_associated_type_ref_names(substituted):
                substituted = self._resolve_type(substituted)
            cloned.type_annotation = substituted
            cloned.surface_type_annotation = substituted
            if cloned.declaration is not None:
                cloned.declaration = copy.copy(cloned.declaration)
                cloned.declaration.type_annotation = substituted
                cloned.declaration.resolved_type = substituted
        return cloned

    @override
    def _protocol_default_target(
        self, protocol: HirProtocol, method: HirProtocolMethod
    ) -> HirFunction | None:
        return protocol_default_function(protocol, method)

    @override
    def _protocol_default_target_for_interface_method(
        self, interface_method: HirFunction
    ) -> HirFunction | None:
        protocol_name = interface_method.owner_protocol_name
        protocol = (
            self._protocols.get(protocol_name) if protocol_name is not None else None
        )
        if protocol is None:
            return None
        self._infer_protocol(protocol)
        for method in self._protocol_all_methods(protocol):
            if method.name == (interface_method.source_name or interface_method.name):
                return self._protocol_default_target(protocol, method)
        return None
