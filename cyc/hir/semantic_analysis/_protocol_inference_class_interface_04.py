"""Protocol inference 的 class_interface 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.protocol import (
    HirConstrainedProtocolType,
    HirFunction,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
    decorators_mark_staticmethod,
)

class _ProtocolInferenceClassInterface04:
    """封装 class_interface 相关的协议推导规则。"""

    def _class_missing_interface_methods(self, target_cls, actual_cls) -> list[HirFunction]:
        return [
            method for method in self._class_instance_interface_methods(target_cls)
            if self._class_concrete_method_for_requirement(actual_cls, method) is None
        ]

    def _class_missing_interface_methods_for_type(self, interface_type: HirType, actual_cls) -> list[HirFunction]:
        return [
            method for method in self._class_interface_methods_for_type(interface_type)
            if self._class_concrete_method_for_requirement(actual_cls, method) is None
        ]

    def _class_missing_associated_type_bindings_for_interface(self, interface_type: HirType, actual_cls) -> list[str]:
        interface_type = self._resolve_type(interface_type)
        class_name = self._class_interface_type_name(interface_type)
        target_cls = getattr(self, "_classes", {}).get(class_name)
        if target_cls is None:
            return []
        self._infer_class(target_cls)
        self._infer_class(actual_cls)
        actual_bindings = getattr(actual_cls, "_associated_type_bindings", {}) or {}
        target_defaults = self._class_associated_type_defaults(target_cls)
        explicit_bindings = (
            interface_type.associated_types
            if isinstance(interface_type, HirConstrainedProtocolType)
            else {}
        )
        missing: list[str] = []
        for decl in self._class_associated_type_decls(target_cls):
            if decl.name in explicit_bindings:
                continue
            if decl.name in actual_bindings:
                continue
            if decl.name in target_defaults:
                continue
            missing.append(decl.name)
        return missing

    def _protocol_method_function_signatures_compatible(self, candidate: HirFunction, requirement: HirFunction) -> bool:
        if (candidate.source_name or candidate.name) != (requirement.source_name or requirement.name):
            return False
        candidate_static = decorators_mark_staticmethod(getattr(candidate, "decorator_calls", []))
        requirement_static = decorators_mark_staticmethod(getattr(requirement, "decorator_calls", []))
        if candidate_static != requirement_static:
            return False
        if not candidate_static and self._interface_receiver_key(candidate) != self._interface_receiver_key(requirement):
            return False
        cand_params = [param for param in candidate.params if param.name != "self"]
        req_params = [param for param in requirement.params if param.name != "self"]
        if len(cand_params) != len(req_params):
            return False
        for cand, req in zip(cand_params, req_params):
            if self._protocol_signature_key(cand.type_annotation) != self._protocol_signature_key(req.type_annotation):
                return False
        cand_return = candidate.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        req_return = requirement.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return self._protocol_signature_key(cand_return) == self._protocol_signature_key(req_return)

    def _class_unimplemented_hard_protocol_requirements(self, cls) -> list[HirFunction]:
        requirements = self._class_hard_protocol_requirements(cls)
        return [
            requirement for requirement in requirements
            if self._class_concrete_method_for_requirement(cls, requirement) is None
        ]

    def _class_unimplemented_hard_protocol_requirement_names(self, cls) -> list[str]:
        names = [
            requirement.source_name or requirement.name
            for requirement in self._class_unimplemented_hard_protocol_requirements(cls)
        ]
        bindings = getattr(cls, "_associated_type_bindings", {}) or {}
        for decl in self._class_associated_type_decls(cls):
            if decl.type_annotation is None and decl.name not in bindings:
                names.append(decl.name)
        return names

    def _ensure_concrete_class(self, cls, context: str) -> None:
        missing = self._class_unimplemented_hard_protocol_requirement_names(cls)
        if missing:
            names = ", ".join(missing)
            raise self._type_error_cls(f"class {cls.name} has unimplemented hard protocol requirement(s) for {context}: {names}")

    def _check_explicit_protocol_impls(self, cls) -> None:
        self._normalize_class_protocol_impls(cls)
        for protocol_type in getattr(cls, "protocol_impls", []):
            if not self._class_satisfies_protocol(HirUnresolvedType(name=cls.name), protocol_type):
                raise self._type_error_cls(f"class {cls.name} does not satisfy protocol {protocol_type.name}")
