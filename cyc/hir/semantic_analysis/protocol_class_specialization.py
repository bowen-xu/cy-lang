"""Class interface method slot specialization."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import override

from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.generic_binding import ResolvedGenericBindings
from cyc.hir.nodes import (
    HirAssociatedTypeRef,
    HirClass,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirPrimitiveType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.protocol_type_tree import protocol_type_children
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase
from cyc.hir.symbol_identity import set_function_owner

__all__: list[str] = ["ProtocolClassSpecializationMixin"]


class ProtocolClassSpecializationMixin(ProtocolInferenceMixinBase):
    """Specializes class methods according to interface method slot constraints."""

    @override
    def _instantiate_method_for_interface_slot(
        self,
        owner_cls: HirClass,
        candidate: HirFunction,
        requirement: HirFunction,
        *,
        force_instance: bool = False,
    ) -> HirFunction | None:
        candidate_static = decorators_mark_staticmethod(candidate.decorator_calls)
        requirement_static = decorators_mark_staticmethod(requirement.decorator_calls)
        if candidate_static != requirement_static:
            return None
        if not candidate_static and self._interface_receiver_key(
            candidate
        ) != self._interface_receiver_key(requirement):
            return None

        cand_params = [param for param in candidate.params if param.name != "self"]
        req_params = [param for param in requirement.params if param.name != "self"]
        if len(req_params) > len(cand_params):
            return None

        generic_params = list(candidate.generic_params)
        generic_names = {param.name for param in generic_params}
        type_args: dict[str, HirType] = {}
        concrete_types: dict[str, HirType] = {}
        associated_bindings = (
            owner_cls.associated_type_bindings
            or self._class_associated_type_defaults(owner_cls)
        )
        for cand, req in zip(cand_params, req_params):
            if req.type_annotation is None:
                return None
            expected = self._resolve_type(req.type_annotation)
            if cand.type_annotation is None:
                concrete_types[cand.name] = copy.deepcopy(expected)
                continue
            if generic_names:
                self._bind_generic_arg_types(
                    cand.type_annotation, expected, generic_names, type_args
                )
            concrete_cand_type = self._interface_slot_candidate_type(
                cand.type_annotation,
                type_args,
                associated_bindings=associated_bindings,
            )
            if self._protocol_signature_key(
                concrete_cand_type
            ) != self._protocol_signature_key(expected):
                return None
        for cand in cand_params[len(req_params) :]:
            if cand.default is None or cand.type_annotation is None:
                return None
            concrete_cand_type = self._interface_slot_candidate_type(
                cand.type_annotation,
                type_args,
                associated_bindings=associated_bindings,
            )
            reason = self._interface_slot_extra_default_open_type_reason(
                concrete_cand_type
            )
            if reason is not None:
                return None
            if self._interface_type_has_unbound_generics(
                concrete_cand_type, generic_names, type_args
            ):
                return None
        uses_default_args = len(cand_params) > len(req_params)

        req_return = requirement.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        req_return_is_variant = isinstance(
            self._resolve_type(req_return), (HirUnionType, HirVariantType)
        )
        if candidate.return_type is not None:
            if generic_names:
                self._bind_generic_arg_types(
                    candidate.return_type, req_return, generic_names, type_args
                )
            concrete_return = self._interface_slot_candidate_type(
                candidate.return_type,
                type_args,
                associated_bindings=associated_bindings,
            )
            if self._protocol_signature_key(
                concrete_return
            ) == self._protocol_signature_key(req_return):
                return_type = None
            elif (
                self._interface_slot_type_is_closed_for_return_coercion(req_return)
                and self._closed_interface_value_mismatch(req_return, concrete_return)
                is None
            ):
                return_type = copy.deepcopy(req_return)
            else:
                return None
        else:
            return_type = copy.deepcopy(req_return)

        if generic_names and len(type_args) != len(generic_params):
            return None
        if (
            not force_instance
            and not uses_default_args
            and not concrete_types
            and return_type is None
            and not type_args
        ):
            return None

        slot_param_keys = tuple(
            self._protocol_signature_key(param.type_annotation) for param in req_params
        )
        type_key_parts = [f"slot_params_{slot_param_keys}"]
        type_key_parts.extend(
            f"{name}_{self._protocol_signature_key(typ)}"
            for name, typ in sorted(concrete_types.items())
        )
        type_key_parts.extend(
            f"{name}_{self._protocol_signature_key(typ)}"
            for name, typ in sorted(type_args.items())
        )
        type_key_parts.append(f"return_{self._protocol_signature_key(req_return)}")
        safe_key = "_".join(
            ch if ch.isalnum() or ch == "_" else "_" for ch in "_".join(type_key_parts)
        )
        key = f"{candidate.name}__iface_{safe_key}"
        existing = next(
            (
                item
                for item in owner_cls.members
                if isinstance(item, HirFunction) and item.name == key
            ),
            None,
        )
        if existing is not None:
            return existing

        instance = copy.deepcopy(candidate)
        session = ResolvedGenericBindings(
            type_args, instance.generic_params
        ).new_session()
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance.specialization.bind_interface_slot(
            candidate,
            requires_wrapper=bool(return_type is not None or req_return_is_variant),
        )
        instance.specialization.clear_templates()
        instance.specialization.mark_instance(
            FunctionSpecializationKind.DUCK_PARAMETER,
            template=candidate,
        )
        if session:
            instance.specialization.mark_instance(
                FunctionSpecializationKind.GENERIC,
                template=candidate,
            )
        set_function_owner(instance, owner_cls.name)
        if session:
            instance.return_type = (
                self._substitute_type_args(instance.return_type, session)
                if instance.return_type
                else None
            )
            instance.body = [
                self._substitute_type_object_exprs(stmt, session)
                for stmt in instance.body
            ]
        if associated_bindings and instance.return_type is not None:
            instance.return_type = self._interface_slot_candidate_type(
                instance.return_type,
                {},
                associated_bindings=associated_bindings,
            )
        for param in instance.params:
            if session and param.default is not None:
                param.default = self._substitute_type_object_exprs(
                    param.default, session
                )
            if session and param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(
                    param.type_annotation, session
                )
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
            if associated_bindings and param.type_annotation is not None:
                param.type_annotation = self._interface_slot_candidate_type(
                    param.type_annotation,
                    {},
                    associated_bindings=associated_bindings,
                )
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
        if return_type is not None:
            instance.return_type = return_type
        self._clear_inferred_function(instance)
        owner_cls.members.append(instance)
        try:
            self._infer_function_with_owner_class(instance, owner_cls)
        except self._type_error_cls:
            owner_cls.members.remove(instance)
            return None
        instance.specialization.clear_templates()
        instance.specialization.mark_instance(
            FunctionSpecializationKind.DUCK_PARAMETER,
            template=candidate,
        )
        instance.specialization.mark_instance(
            FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER,
            template=candidate,
        )
        return instance

    @override
    def _interface_slot_candidate_type(
        self,
        typ: HirType,
        type_args: Mapping[str, HirType],
        *,
        associated_bindings: dict[str, HirType] | None = None,
    ) -> HirType:
        concrete = self._substitute_type_args(typ, type_args) if type_args else typ
        if associated_bindings:
            associated_names = set(associated_bindings)
            mentioned = self._type_unresolved_associated_names(
                concrete, associated_names
            )
            mentioned.update(self._type_associated_type_ref_names(concrete))
            if mentioned and mentioned <= associated_names:
                concrete = self._substitute_associated_types(
                    concrete, associated_bindings
                )
        return self._resolve_type(concrete)

    @override
    def _interface_slot_extra_default_open_type_reason(
        self, typ: HirType | None
    ) -> str | None:
        if typ is None:
            return None
        typ = self._resolve_type(typ)
        if isinstance(typ, HirUnionType):
            return "union constraints are not closed ABI types"
        if isinstance(typ, HirAssociatedTypeRef):
            return f"associated type {typ.name} is not bound"
        if isinstance(typ, HirUnresolvedType):
            cls = self._classes.get(typ.name)
            if cls is not None and cls.generic_params:
                missing = [
                    param.name for param in cls.generic_params if param.default is None
                ]
                if missing:
                    return f"generic class {typ.name} requires type arguments for closed ABI"
            return None
        if isinstance(typ, HirGenericClassType):
            for type_arg in typ.type_args:
                reason = self._interface_slot_extra_default_open_type_reason(type_arg)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirFuncType):
            for param in typ.params:
                reason = self._interface_slot_extra_default_open_type_reason(param)
                if reason is not None:
                    return reason
            return self._interface_slot_extra_default_open_type_reason(typ.return_type)
        for child in protocol_type_children(typ):
            reason = self._interface_slot_extra_default_open_type_reason(child)
            if reason is not None:
                return reason
        return None

    @override
    def _interface_type_has_unbound_generics(
        self,
        typ: HirType,
        generic_names: set[str],
        type_args: Mapping[str, HirType],
    ) -> bool:
        if not generic_names:
            return False
        concrete = self._substitute_type_args(typ, type_args)
        return self._interface_type_contains_generic(
            concrete, generic_names - set(type_args)
        )

    @override
    def _interface_type_contains_generic(
        self, typ: HirType | None, names: set[str]
    ) -> bool:
        if typ is None or not names:
            return False
        if isinstance(typ, HirUnresolvedType):
            return typ.name in names
        for child in protocol_type_children(typ):
            if self._interface_type_contains_generic(child, names):
                return True
        return False

    @override
    def _interface_slot_type_is_closed_for_return_coercion(
        self, typ: HirType | None
    ) -> bool:
        if typ is None:
            return True
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return False
        if isinstance(typ, HirUnresolvedType):
            return typ.name in self._classes or typ.name in self._protocols
        for child in protocol_type_children(typ):
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        return True
