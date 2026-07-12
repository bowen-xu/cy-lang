"""Protocol inference 的 class_interface 职责分片 3。"""

from __future__ import annotations

from cyc.hir.symbol_identity import set_function_owner

__all__: list[str] = []

from cyc.hir.semantic_analysis.protocol import (
    HirAssociatedTypeRef,
    HirFuncType,
    HirFunction,
    HirGenericClassType,
    HirPrimitiveType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
    copy,
    decorators_mark_staticmethod,
)

class _ProtocolInferenceClassInterface03:
    """封装 class_interface 相关的协议推导规则。"""

    def _instantiate_method_for_interface_slot(
        self,
        owner_cls,
        candidate: HirFunction,
        requirement: HirFunction,
        *,
        force_instance: bool = False,
    ) -> HirFunction | None:
        candidate_static = decorators_mark_staticmethod(getattr(candidate, "decorator_calls", []))
        requirement_static = decorators_mark_staticmethod(getattr(requirement, "decorator_calls", []))
        if candidate_static != requirement_static:
            return None
        if not candidate_static and self._interface_receiver_key(candidate) != self._interface_receiver_key(requirement):
            return None

        cand_params = [param for param in candidate.params if param.name != "self"]
        req_params = [param for param in requirement.params if param.name != "self"]
        if len(req_params) > len(cand_params):
            return None

        generic_params = list(getattr(candidate, "generic_params", []) or [])
        generic_names = {param.name for param in generic_params}
        type_args: dict[str, HirType] = {}
        concrete_types: dict[str, HirType] = {}
        associated_bindings = getattr(owner_cls, "_associated_type_bindings", {}) or self._class_associated_type_defaults(owner_cls)
        for cand, req in zip(cand_params, req_params):
            if req.type_annotation is None:
                return None
            expected = self._resolve_type(req.type_annotation)
            if cand.type_annotation is None:
                concrete_types[cand.name] = copy.deepcopy(expected)
                continue
            if generic_names:
                self._bind_generic_arg_types(cand.type_annotation, expected, generic_names, type_args)
            concrete_cand_type = self._interface_slot_candidate_type(
                cand.type_annotation,
                type_args,
                associated_bindings=associated_bindings,
            )
            if self._protocol_signature_key(concrete_cand_type) != self._protocol_signature_key(expected):
                return None
        for cand in cand_params[len(req_params):]:
            if cand.default is None or cand.type_annotation is None:
                return None
            concrete_cand_type = self._interface_slot_candidate_type(
                cand.type_annotation,
                type_args,
                associated_bindings=associated_bindings,
            )
            reason = self._interface_slot_extra_default_open_type_reason(concrete_cand_type)
            if reason is not None:
                return None
            if self._interface_type_has_unbound_generics(concrete_cand_type, generic_names, type_args):
                return None
        uses_default_args = len(cand_params) > len(req_params)

        req_return = requirement.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        req_return_is_variant = isinstance(self._resolve_type(req_return), (HirUnionType, HirVariantType))
        if candidate.return_type is not None:
            if generic_names:
                self._bind_generic_arg_types(candidate.return_type, req_return, generic_names, type_args)
            concrete_return = self._interface_slot_candidate_type(
                candidate.return_type,
                type_args,
                associated_bindings=associated_bindings,
            )
            if self._protocol_signature_key(concrete_return) == self._protocol_signature_key(req_return):
                return_type = None
            elif (
                self._interface_slot_type_is_closed_for_return_coercion(req_return)
                and self._closed_interface_value_mismatch(req_return, concrete_return) is None
            ):
                return_type = copy.deepcopy(req_return)
            else:
                return None
        else:
            return_type = copy.deepcopy(req_return)

        if generic_names and len(type_args) != len(generic_params):
            return None
        if not force_instance and not uses_default_args and not concrete_types and return_type is None and not type_args:
            return None

        type_key_parts = [f"slot_params_{tuple(self._protocol_signature_key(param.type_annotation) for param in req_params)}"]
        type_key_parts.extend(f"{name}_{self._protocol_signature_key(typ)}" for name, typ in sorted(concrete_types.items()))
        type_key_parts.extend(f"{name}_{self._protocol_signature_key(typ)}" for name, typ in sorted(type_args.items()))
        type_key_parts.append(f"return_{self._protocol_signature_key(req_return)}")
        safe_key = "_".join(
            ch if ch.isalnum() or ch == "_" else "_"
            for ch in "_".join(type_key_parts)
        )
        key = f"{candidate.name}__iface_{safe_key}"
        existing = next(
            (item for item in owner_cls.members if isinstance(item, HirFunction) and item.name == key),
            None,
        )
        if existing is not None:
            return existing

        instance = copy.deepcopy(candidate)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance._interface_slot_instance = True
        instance._interface_slot_template = candidate
        instance._interface_slot_requires_wrapper = bool(return_type is not None or req_return_is_variant)
        instance._duck_param_instance = True
        instance._monomorphized = bool(type_args)
        set_function_owner(instance, owner_cls.name)
        instance._duck_param_template = False
        instance._generic_template = False
        instance._class_constraint_param_template = False
        instance._union_param_template = False
        instance._varargs_template = False
        instance._kwargs_template = False
        if type_args:
            instance.return_type = self._substitute_type_args(instance.return_type, type_args) if instance.return_type else None
            instance.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in instance.body]
        if associated_bindings and instance.return_type is not None:
            instance.return_type = self._interface_slot_candidate_type(
                instance.return_type,
                {},
                associated_bindings=associated_bindings,
            )
        for param in instance.params:
            if type_args and param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
            if associated_bindings and param.type_annotation is not None:
                param.type_annotation = self._interface_slot_candidate_type(
                    param.type_annotation,
                    {},
                    associated_bindings=associated_bindings,
                )
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
        if return_type is not None:
            instance.return_type = return_type
        self._clear_inferred_function(instance)
        owner_cls.members.append(instance)
        try:
            self._infer_function_with_owner_class(instance, owner_cls)
        except self._type_error_cls:
            owner_cls.members.remove(instance)
            return None
        instance._duck_param_template = False
        instance._generic_template = False
        instance._class_constraint_param_template = False
        instance._union_param_template = False
        instance._varargs_template = False
        instance._kwargs_template = False
        instance._duck_param_instance = True
        instance._class_constraint_param_instance = True
        return instance

    def _interface_slot_candidate_type(
        self,
        typ: HirType,
        type_args: dict[str, HirType],
        *,
        associated_bindings: dict[str, HirType] | None = None,
    ) -> HirType:
        concrete = self._substitute_type_args(typ, type_args) if type_args else typ
        if associated_bindings:
            associated_names = set(associated_bindings)
            mentioned = self._type_unresolved_associated_names(concrete, associated_names)
            mentioned.update(self._type_associated_type_ref_names(concrete))
            if mentioned and mentioned <= associated_names:
                concrete = self._substitute_associated_types(concrete, associated_bindings)
        return self._resolve_type(concrete)

    def _interface_slot_extra_default_open_type_reason(self, typ: HirType | None) -> str | None:
        if typ is None:
            return None
        typ = self._resolve_type(typ)
        if isinstance(typ, HirUnionType):
            return "union constraints are not closed ABI types"
        if isinstance(typ, HirAssociatedTypeRef):
            return f"associated type {typ.name} is not bound"
        if isinstance(typ, HirUnresolvedType):
            cls = getattr(self, "_classes", {}).get(typ.name)
            if cls is not None and getattr(cls, "generic_params", None):
                missing = [
                    param.name
                    for param in cls.generic_params
                    if getattr(param, "default", None) is None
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
        for attr in ("inner", "key", "value"):
            child = getattr(typ, attr, None)
            if child is not None:
                reason = self._interface_slot_extra_default_open_type_reason(child)
                if reason is not None:
                    return reason
        for child in getattr(typ, "elements", []) or []:
            reason = self._interface_slot_extra_default_open_type_reason(child)
            if reason is not None:
                return reason
        for child in getattr(typ, "members", []) or []:
            reason = self._interface_slot_extra_default_open_type_reason(child)
            if reason is not None:
                return reason
        return None

    def _interface_type_has_unbound_generics(
        self,
        typ: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> bool:
        if not generic_names:
            return False
        concrete = self._substitute_type_args(typ, type_args)
        return self._interface_type_contains_generic(concrete, generic_names - set(type_args))

    def _interface_type_contains_generic(self, typ: HirType | None, names: set[str]) -> bool:
        if typ is None or not names:
            return False
        if isinstance(typ, HirUnresolvedType):
            return typ.name in names
        for attr in ("inner", "key", "value", "return_type"):
            child = getattr(typ, attr, None)
            if self._interface_type_contains_generic(child, names):
                return True
        for child in getattr(typ, "elements", []) or []:
            if self._interface_type_contains_generic(child, names):
                return True
        for child in getattr(typ, "members", []) or []:
            if self._interface_type_contains_generic(child, names):
                return True
        for child in getattr(typ, "type_args", []) or []:
            if self._interface_type_contains_generic(child, names):
                return True
        return False

    def _interface_slot_type_is_closed_for_return_coercion(self, typ: HirType | None) -> bool:
        if typ is None:
            return True
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return False
        if isinstance(typ, HirUnresolvedType):
            return typ.name in getattr(self, "_classes", {}) or typ.name in getattr(self, "_protocols", {})
        for attr in ("inner", "key", "value"):
            child = getattr(typ, attr, None)
            if child is not None and not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "elements", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "members", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "params", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "type_args", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        return True
