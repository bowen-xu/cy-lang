"""Class interface method slot construction and implementation resolution."""

from __future__ import annotations

import copy
from typing import override

from cyc.hir.call_resolution import lookup_method_overloads
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
from cyc.hir.nodes import (
    HirClass,
    HirConstrainedProtocolType,
    HirFunction,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase
from cyc.hir.symbol_identity import set_function_owner, set_function_source_name
from cyc.hir.type_identity import semantic_types_equal

__all__: list[str] = ["ProtocolClassMethodMixin"]


class ProtocolClassMethodMixin(ProtocolInferenceMixinBase):
    """Builds class interface method slots and resolves concrete implementations."""

    @override
    def _class_interface_type_for_actual_bindings(
        self,
        interface_type: HirType,
        target_cls: HirClass,
        actual_cls: HirClass,
    ) -> HirType | None:
        interface_type = self._resolve_type(interface_type)
        if isinstance(interface_type, HirConstrainedProtocolType):
            return (
                interface_type
                if self._class_interface_explicit_bindings_match_actual(
                    actual_cls, interface_type
                )
                else None
            )
        bindings = self._class_associated_type_defaults(target_cls)
        bindings.update(actual_cls.associated_type_bindings)
        associated_names = {
            decl.name for decl in self._class_associated_type_decls(target_cls)
        }
        if not associated_names:
            return interface_type
        if not associated_names <= set(bindings):
            return None
        return HirConstrainedProtocolType(
            name=target_cls.name,
            associated_types={
                name: copy.deepcopy(bindings[name]) for name in sorted(associated_names)
            },
        )

    @override
    def _class_interface_explicit_bindings_match_actual(
        self,
        actual_cls: HirClass,
        interface_type: HirType,
    ) -> bool:
        interface_type = self._resolve_type(interface_type)
        if not isinstance(interface_type, HirConstrainedProtocolType):
            return True
        actual_bindings = self._class_associated_type_defaults(actual_cls)
        for name, required in interface_type.associated_types.items():
            actual = actual_bindings.get(name)
            if actual is None:
                return False
            if not semantic_types_equal(
                self._resolve_type(actual),
                self._resolve_type(required),
            ):
                return False
        return True

    @override
    def _class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        signatures = method.class_interface_signatures
        existing = signatures.get(interface_key)
        if isinstance(existing, HirFunction):
            return existing
        source_name = method.source_name or method.name
        substituted_return = (
            self._substitute_associated_types(method.return_type, bindings)
            if (
                method.return_type is not None
                and self._type_associated_type_ref_names(method.return_type)
                <= set(bindings)
            )
            else method.return_type
        )
        if (
            substituted_return is not None
            and not self._type_associated_type_ref_names(substituted_return)
        ):
            substituted_return = self._resolve_type(substituted_return)
        func = HirFunction(
            name=f"{interface_key}__{method.name}",
            generic_params=list(method.generic_params),
            params=[
                self._protocol_runtime_interface_param(param, bindings)
                for param in method.params
            ],
            return_type=substituted_return,
            body=[],
        )
        set_function_source_name(func, source_name)
        func.decorator_calls = list(method.decorator_calls)
        func.decorators = list(method.decorators)
        func.is_interface_abi = True
        func.is_ellipsis_body = method.is_ellipsis_body
        set_function_owner(
            func,
            interface_key,
            owner_qualified_name=func.name,
        )
        func.owner_class_base_name = (
            method.symbol_identity.owner_name or owner_base_name
        )
        self._validate_closed_interface_signature_defaults(func)
        signatures[interface_key] = func
        return func

    @override
    def _class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        if cls is None:
            return []
        self._infer_class(cls)
        methods = self._class_raw_hard_requirement_methods(cls)
        interface_key = self._protocol_runtime_key(interface_type)
        bindings = self._class_interface_runtime_bindings(interface_type)
        signature_names = self._class_methods_signature_associated_type_names(
            cls, methods
        )
        if interface_key == cls.name and not (signature_names & set(bindings)):
            return methods
        methods_by_key = cls.hard_requirement_methods_by_key
        if interface_key not in methods_by_key:
            methods_by_key[interface_key] = [
                self._class_runtime_interface_method(
                    method,
                    bindings,
                    interface_key,
                    cls.name,
                )
                for method in methods
            ]
        return list(methods_by_key[interface_key])

    @override
    def _class_hard_protocol_requirements(self, cls: HirClass) -> list[HirFunction]:
        requirements: list[HirFunction] = []
        seen: set[tuple[object, ...]] = set()
        for base_type in cls.base_types:
            base_name = (
                base_type.name
                if isinstance(
                    base_type,
                    (HirConstrainedProtocolType, HirUnresolvedType),
                )
                else ""
            )
            base = self._classes.get(base_name)
            if base is None:
                continue
            base_requirements = (
                self._class_hard_requirement_methods_for_type(
                    self._class_interface_type_with_context_bindings(base_type, cls)
                )
                if base.is_hard_protocol
                else self._class_hard_protocol_requirements(base)
            )
            for method in base_requirements:
                key = self._class_requirement_key(method)
                if key not in seen:
                    seen.add(key)
                    requirements.append(method)
        if cls.is_hard_protocol:
            for method in self._class_interface_requirement_methods(cls):
                key = self._class_requirement_key(method)
                if key not in seen:
                    seen.add(key)
                    requirements.append(method)
        return requirements

    @override
    def _class_interface_type_with_context_bindings(
        self,
        interface_type: HirType,
        context_cls: HirClass,
    ) -> HirType:
        resolved = self._resolve_type(interface_type)
        if isinstance(resolved, HirConstrainedProtocolType):
            return resolved
        class_name = self._class_interface_type_name(resolved)
        interface_cls = (
            self._classes.get(class_name) if class_name is not None else None
        )
        if interface_cls is None:
            return interface_type
        context_bindings = self._class_associated_type_defaults(context_cls)
        if not context_bindings:
            return interface_type
        allowed = {
            decl.name for decl in self._class_associated_type_decls(interface_cls)
        }
        bindings = {
            name: copy.deepcopy(typ)
            for name, typ in context_bindings.items()
            if name in allowed
        }
        if not bindings:
            return interface_type
        return HirConstrainedProtocolType(
            name=interface_cls.name, associated_types=bindings
        )

    @override
    def _class_requirement_key(self, method: HirFunction) -> tuple[object, ...]:
        params = tuple(
            self._protocol_signature_key(param.type_annotation)
            for param in method.params
            if param.name != "self"
        )
        return_type = method.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        return (
            method.source_name or method.name,
            self._interface_receiver_key(method),
            params,
            self._protocol_signature_key(return_type),
        )

    @override
    def _interface_receiver_key(self, method: HirFunction) -> str:
        if decorators_mark_staticmethod(method.decorator_calls):
            return "static"
        if decorators_mark_const_method(method.decorator_calls):
            return "cref"
        return "ref"

    @override
    def _class_concrete_method_for_requirement(
        self,
        cls: HirClass,
        requirement: HirFunction,
    ) -> HirFunction | None:
        source = requirement.source_name or requirement.name
        impls_by_actual = requirement.interface_implementations_by_actual_class
        if cls.name in impls_by_actual:
            return impls_by_actual[cls.name]
        overloads = lookup_method_overloads(cls, source, self._classes)
        candidates = list(overloads.funcs) if overloads is not None else []
        for candidate in reversed(candidates):
            if candidate is requirement:
                if candidate.is_ellipsis_body:
                    continue
                impls_by_actual[cls.name] = candidate
                return candidate
            if candidate.is_ellipsis_body:
                continue
            if self._protocol_method_function_signatures_compatible(
                candidate, requirement
            ):
                if candidate.is_interface_abi:
                    impls_by_actual[cls.name] = candidate
                    return candidate
                instance = self._instantiate_method_for_interface_slot(
                    cls,
                    candidate,
                    requirement,
                    force_instance=True,
                )
                if instance is not None:
                    impls_by_actual[cls.name] = instance
                    return instance
                continue
            instance = self._instantiate_method_for_interface_slot(
                cls, candidate, requirement
            )
            if instance is not None:
                impls_by_actual[cls.name] = instance
                return instance
        return None
