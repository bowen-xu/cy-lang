"""Resolve the concrete class or runtime method for a vref interface slot."""

from __future__ import annotations

from cyc.codegen.vref_wrapper_codegen_contracts import vref_parameter_declared_type
from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.hir.class_layout import class_linearization
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import HirClass, HirFunction, HirParam, HirType
from cyc.hir.type_identity import semantic_types_equal
from cyc.hir.type_normalization import is_variant_family_type
from cyc.vref_abi import is_vref_protocol_method_name

__all__: list[str] = ["VrefWrapperCodegenActualMethodResolutionMixin"]


class VrefWrapperCodegenActualMethodResolutionMixin:
    """Resolve the concrete method for a witness slot by its resolved HIR signature."""

    def _find_vref_actual_method(
        self: VrefWrapperCodegenHost,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        """Find the concrete implementation method with interface specialization."""

        if actual_cls is None:
            return None
        source_name = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in reversed(self._class_chain(actual_cls)):
            overloads = (
                current.scope.overloads.get(source_name)
                if current.scope is not None
                else None
            )
            if overloads is not None:
                candidates.extend(overloads.funcs)
            candidates.extend(
                member
                for member in current.members
                if (
                    isinstance(member, HirFunction)
                    and member.specialization.interface_slot is not None
                    and (member.source_name or member.name) == source_name
                )
            )
        for candidate in reversed(candidates):
            if self._vref_actual_candidate_matches(candidate, interface_method):
                return candidate
        return None

    def _find_vref_actual_runtime_method(
        self: VrefWrapperCodegenHost,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        """Find the runtime method without interface specialization."""

        if actual_cls is None:
            return None
        source_name = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in reversed(self._class_chain(actual_cls)):
            overloads = (
                current.scope.overloads.get(source_name)
                if current.scope is not None
                else None
            )
            if overloads is not None:
                candidates.extend(overloads.funcs)
        for candidate in reversed(candidates):
            if candidate.specialization.interface_slot is not None:
                continue
            if self._vref_actual_candidate_matches(candidate, interface_method):
                return candidate
        return None

    def _vref_runtime_method_can_replace_slot_instance(
        self: VrefWrapperCodegenHost,
        runtime_method: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        """Check whether a runtime method can reuse the clean ABI of an interface slot."""

        if self._vref_receiver_key(runtime_method) != self._vref_receiver_key(
            interface_method
        ):
            return False
        if is_variant_family_type(interface_method.return_type):
            return False
        if self._vref_wrapper_value_param_count(
            runtime_method
        ) != self._vref_wrapper_value_param_count(interface_method):
            return False
        runtime_params = self._method_value_params(runtime_method)
        interface_params = self._method_value_params(interface_method)
        for runtime_param, interface_param in zip(runtime_params, interface_params):
            runtime_key = self._vref_type_key(
                self._vref_param_declared_type(runtime_param)
            )
            interface_key = self._vref_type_key(
                self._vref_param_declared_type(interface_param)
            )
            if runtime_key != interface_key:
                return False
        return self._vref_type_key(runtime_method.return_type) == self._vref_type_key(
            interface_method.return_type
        )

    def _method_is_imported_dependency(
        self: VrefWrapperCodegenHost, method: HirFunction
    ) -> bool:
        """Check whether a method symbol originates from an external module."""

        origin_module = method.provenance.origin_module_name
        return bool(origin_module and origin_module != self._module_name)

    def _vref_actual_candidate_matches(
        self: VrefWrapperCodegenHost,
        candidate: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        """Check whether a candidate method is valid as a concrete witness implementation."""

        if candidate.is_ellipsis_body:
            return False
        if (
            candidate.specialization.is_template(
                FunctionSpecializationKind.DUCK_PARAMETER
            )
            or candidate.specialization.is_template(FunctionSpecializationKind.GENERIC)
            or candidate.specialization.is_template(
                FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
            )
            or candidate.specialization.is_template(
                FunctionSpecializationKind.UNION_PARAMETER
            )
        ):
            return False
        return self._method_accepts_interface_call(candidate, interface_method)

    def _is_class_interface_method(
        self: VrefWrapperCodegenHost, method: HirFunction
    ) -> bool:
        """Check whether a method belongs to the class-interface ABI."""

        return (
            method.symbol_identity.owner_name is not None
            or method.owner_class_base_name is not None
        )

    def _is_vref_protocol_method(
        self: VrefWrapperCodegenHost, method: HirFunction
    ) -> bool:
        """Check whether a method name belongs to the vref protocol ABI."""

        return is_vref_protocol_method_name(method.source_name or method.name)

    def _vref_actual_inherits_interface_method_owner(
        self: VrefWrapperCodegenHost,
        actual_name: str,
        method: HirFunction,
    ) -> bool:
        """Check whether the concrete class inherits from the interface method's owner."""

        actual_cls = self._hir_class_map.get(actual_name)
        if actual_cls is None:
            return False
        try:
            owner_name = self._method_owner_name(method)
        except TypeError:
            return False
        return any(
            cls.name == owner_name
            for cls in class_linearization(actual_cls, self._hir_class_map)
        )

    def _method_accepts_interface_call(
        self: VrefWrapperCodegenHost,
        candidate: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        """Check whether a candidate signature can accept the arguments of an interface slot."""

        candidate_name = candidate.source_name or candidate.name
        interface_name = interface_method.source_name or interface_method.name
        if candidate_name != interface_name:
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
        return all(
            parameter.default is not None
            for parameter in actual_params[len(interface_params) :]
        )

    def _method_value_params(
        self: VrefWrapperCodegenHost, method: HirFunction
    ) -> list[HirParam]:
        """Return the ABI value parameters with implicit self stripped."""

        if method.params and method.params[0].name == "self":
            return method.params[1:]
        return method.params

    def _vref_param_declared_type(
        self: VrefWrapperCodegenHost, parameter: HirParam
    ) -> HirType | None:
        """Return the resolved HIR type of a parameter for the witness signature."""

        return vref_parameter_declared_type(parameter)

    def _vref_param_type_matches(
        self: VrefWrapperCodegenHost,
        actual: HirType | None,
        expected: HirType | None,
    ) -> bool:
        """Determine whether the actual parameter type is semantically equivalent to the interface parameter type."""

        if actual is None or expected is None:
            return actual is expected
        return semantic_types_equal(
            self._normalize_type_for_key(actual),
            self._normalize_type_for_key(expected),
        )
