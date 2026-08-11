"""Vref wrapper codegen 的 actual_method_resolution 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.vref_wrappers import (
    HirClass,
    HirFunction,
    class_linearization,
    is_variant_family_type,
    is_vref_protocol_method_name,
)
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.type_identity import semantic_types_equal


class _VrefWrapperCodegenActualMethodResolution:
    """封装 vref wrapper 的 actual_method_resolution 能力。"""

    def _find_vref_actual_method(self, actual_cls: HirClass | None, interface_method: HirFunction) -> HirFunction | None:
        if actual_cls is None:
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in reversed(self._class_chain(actual_cls)):
            if current.scope is None:
                overloads = None
            else:
                overloads = current.scope.overloads.get(source)
            if overloads is not None:
                candidates.extend(overloads.funcs)
            candidates.extend(
                member for member in getattr(current, "members", [])
                if (
                    isinstance(member, HirFunction)
                    and member.specialization.interface_slot is not None
                    and (member.source_name or member.name) == source
                )
            )
        for candidate in reversed(candidates):
            if self._vref_actual_candidate_matches(candidate, interface_method):
                return candidate
        return None

    def _find_vref_actual_runtime_method(
        self,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        if actual_cls is None:
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in reversed(self._class_chain(actual_cls)):
            overloads = current.scope.overloads.get(source) if current.scope is not None else None
            if overloads is not None:
                candidates.extend(overloads.funcs)
        for candidate in reversed(candidates):
            if candidate.specialization.interface_slot is not None:
                continue
            if self._vref_actual_candidate_matches(candidate, interface_method):
                return candidate
        return None

    def _vref_runtime_method_can_replace_slot_instance(
        self,
        runtime_method: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        if self._vref_receiver_key(runtime_method) != self._vref_receiver_key(interface_method):
            return False
        if is_variant_family_type(interface_method.return_type):
            return False
        if self._vref_wrapper_value_param_count(runtime_method) != self._vref_wrapper_value_param_count(interface_method):
            return False
        runtime_params = runtime_method.params[1:] if runtime_method.params and runtime_method.params[0].name == "self" else runtime_method.params
        interface_params = interface_method.params[1:] if interface_method.params and interface_method.params[0].name == "self" else interface_method.params
        for runtime_param, interface_param in zip(runtime_params, interface_params):
            if self._vref_type_key(self._vref_param_declared_type(runtime_param)) != self._vref_type_key(
                self._vref_param_declared_type(interface_param)
            ):
                return False
        return self._vref_type_key(runtime_method.return_type) == self._vref_type_key(interface_method.return_type)

    def _method_is_imported_dependency(self, method: HirFunction) -> bool:
        origin_module = method.provenance.origin_module_name
        return bool(origin_module and origin_module != getattr(self, "_module_name", None))

    def _vref_actual_candidate_matches(self, candidate: HirFunction, interface_method: HirFunction) -> bool:
        if getattr(candidate, "is_ellipsis_body", False):
            return False
        if (
            candidate.specialization.is_template(
                FunctionSpecializationKind.DUCK_PARAMETER
            )
            or candidate.specialization.is_template(
                FunctionSpecializationKind.GENERIC
            )
            or candidate.specialization.is_template(
                FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
            )
            or candidate.specialization.is_template(
                FunctionSpecializationKind.UNION_PARAMETER
            )
        ):
            return False
        return self._method_accepts_interface_call(candidate, interface_method)

    def _is_class_interface_method(self, method: HirFunction) -> bool:
        return (
            method.symbol_identity.owner_name is not None
            or method.owner_class_base_name is not None
        )

    def _is_vref_protocol_method(self, method: HirFunction) -> bool:
        return is_vref_protocol_method_name(method.source_name or method.name)

    def _vref_actual_inherits_interface_method_owner(self, actual_name: str, method: HirFunction) -> bool:
        actual_cls = self._hir_class_map.get(actual_name)
        if actual_cls is None:
            return False
        try:
            owner_name = self._method_owner_name(method)
        except TypeError:
            return False
        return any(cls.name == owner_name for cls in class_linearization(actual_cls, self._hir_class_map))

    def _method_accepts_interface_call(self, candidate: HirFunction, interface_method: HirFunction) -> bool:
        if (candidate.source_name or candidate.name) != (interface_method.source_name or interface_method.name):
            return False
        actual_params = self._method_value_params(candidate)
        interface_params = self._method_value_params(interface_method)
        if len(interface_params) > len(actual_params):
            return False
        for actual, expected in zip(actual_params, interface_params):
            if not self._vref_param_type_matches(
                self._vref_param_declared_type(actual),
                self._vref_param_declared_type(expected),
            ):
                return False
        for actual in actual_params[len(interface_params):]:
            if actual.default is None:
                return False
        return True

    def _method_value_params(self, method: HirFunction):
        if method.params and method.params[0].name == "self":
            return method.params[1:]
        return method.params

    def _vref_param_declared_type(self, param):
        return param.type_annotation or getattr(param, "resolved_type", None)

    def _vref_param_type_matches(self, actual, expected) -> bool:
        if actual is None or expected is None:
            return actual is expected
        return semantic_types_equal(
            self._normalize_type_for_key(actual),
            self._normalize_type_for_key(expected),
        )
