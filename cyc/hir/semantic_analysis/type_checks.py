"""Shared type resolution and assignability checks for HIR analysis."""

from __future__ import annotations

import copy
import itertools

from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirClass,
    HirConstType,
    HirConstrainedProtocolType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.type_normalization import normalize_union_type, normalize_variant_type


class TypeCheckSupportMixin:
    """Type shape helpers used by ``TypeInferrer`` and semantic mixins."""

    _type_error_cls = TypeError

    def _is_slice_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        return isinstance(typ, HirUnresolvedType) and typ.name == "slice"

    def _resolve_type(self, t: HirType) -> HirType:
        """Resolve a type node to its concrete form."""
        if isinstance(t, HirUnresolvedType):
            primitives = {
                'int8': PrimitiveKind.INT8, 'int16': PrimitiveKind.INT16,
                'int32': PrimitiveKind.INT32, 'int64': PrimitiveKind.INT64,
                'uint8': PrimitiveKind.UINT8, 'uint16': PrimitiveKind.UINT16,
                'uint32': PrimitiveKind.UINT32, 'uint64': PrimitiveKind.UINT64,
                'float32': PrimitiveKind.FLOAT32, 'float64': PrimitiveKind.FLOAT64,
                'bool': PrimitiveKind.BOOL, 'str': PrimitiveKind.STR,
                'None': PrimitiveKind.NONETYPE, 'NoneType': PrimitiveKind.NONETYPE,
            }
            if t.name in primitives:
                return HirPrimitiveType(kind=primitives[t.name])
            scoped_alias = self._scoped_class_alias_target(t)
            if scoped_alias is not None:
                return HirUnresolvedType(name=scoped_alias.name)
            scoped_type_alias = self._scoped_type_alias_target(t)
            if scoped_type_alias is not None:
                return self._resolve_type_alias_target(t.name, scoped_type_alias)
            class_alias = getattr(self, "_class_aliases", {}).get(t.name)
            if class_alias is not None:
                return HirUnresolvedType(name=class_alias.name)
            type_alias = getattr(self, "_type_aliases", {}).get(t.name)
            if type_alias is not None:
                return self._resolve_type_alias_target(t.name, type_alias)
            return t
        if isinstance(t, HirAssociatedTypeRef):
            return t
        if isinstance(t, HirConstrainedProtocolType):
            t.associated_types = {
                name: self._resolve_type(typ)
                for name, typ in t.associated_types.items()
            }
            return t
        if isinstance(t, HirGenericClassType):
            return self._resolve_generic_class_type(t)
        if isinstance(t, HirRefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirCrefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirVrefType):
            t.inner = self._resolve_type(t.inner)
            normalize_class_target = getattr(self, "_normalize_class_interface_target_type", None)
            if normalize_class_target is not None:
                t.inner = normalize_class_target(t.inner)
            if self._is_protocol_type(t.inner):
                self._ensure_protocol_can_be_runtime_vref(t.inner)
            elif self._is_class_interface_type(t.inner):
                ensure_class_target = getattr(self, "_ensure_class_interface_can_be_runtime_vref", None)
                if ensure_class_target is not None:
                    ensure_class_target(t.inner)
            return t
        if isinstance(t, HirUrefType):
            return t
        if isinstance(t, HirFuncType):
            t.params = [self._resolve_type(param) for param in t.params]
            t.return_type = self._resolve_type(t.return_type) if t.return_type else None
            return t
        if isinstance(t, HirConstType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirTypeObjectType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirListType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirIListType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirDictType):
            t.key = self._resolve_type(t.key)
            t.value = self._resolve_type(t.value)
            return t
        if isinstance(t, HirSetType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirTupleType):
            t.elements = [self._resolve_type(e) for e in t.elements]
            return t
        if isinstance(t, HirArrayType):
            t.inner = self._resolve_type(t.inner)
            t.size = self._resolve_array_size(t.size)
            return t
        if isinstance(t, HirVariantType):
            t.members = [self._resolve_type(m) for m in t.members]
            return normalize_variant_type(t, self._resolve_type)
        if isinstance(t, HirUnionType):
            t.members = [self._resolve_type(m) for m in t.members]
            return normalize_union_type(t, self._resolve_type)
        return t

    def _scoped_class_alias_target(self, t: HirUnresolvedType) -> HirClass | None:
        scope = getattr(t, "scope", None)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_class_alias", None)
            if isinstance(alias, HirClass):
                return alias
        return None

    def _scoped_type_alias_target(self, t: HirUnresolvedType) -> HirType | None:
        scope = getattr(t, "scope", None)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirTypeAlias):
            return target.target_type
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_type_alias", None)
            if isinstance(alias, HirTypeAlias):
                return alias.target_type
        return None

    def _resolve_type_alias_target(self, alias_name: str, target_type: HirType) -> HirType:
        resolving = getattr(self, "_resolving_type_aliases", set())
        if alias_name in resolving:
            raise self._type_error_cls(f"cyclic type alias involving {alias_name}")
        resolving.add(alias_name)
        self._resolving_type_aliases = resolving
        try:
            return self._resolve_type(copy.deepcopy(target_type))
        finally:
            resolving.remove(alias_name)

    def _check_assignable(self, declared: HirType, inferred: HirType):
        """Check if inferred type is assignable to declared type."""
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if isinstance(declared, HirVariantType):
            if self._is_none_type(inferred):
                if any(self._is_none_type(member) for member in declared.members):
                    return
                raise self._type_error_cls(f"Cannot assign None to {declared}")
            if isinstance(inferred, HirVariantType):
                if len(declared.members) != len(inferred.members):
                    raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
                for declared_member, inferred_member in zip(declared.members, inferred.members):
                    if repr(self._resolve_type(declared_member)) != repr(self._resolve_type(inferred_member)):
                        raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
                return
            if self._select_variant_member(declared, inferred) is not None:
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUnionType):
            for member in declared.members:
                try:
                    self._check_assignable(member, inferred)
                    return
                except Exception:
                    continue
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if self._is_none_type(inferred):
            if self._is_none_type(declared) or isinstance(declared, (HirRefType, HirUrefType, HirVrefType)):
                return
            raise self._type_error_cls(f"Cannot assign None to {declared}")
        if isinstance(declared, HirConstType):
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(inferred, HirConstType):
            self._check_assignable(declared, inferred.inner)
            return
        if isinstance(declared, HirTypeObjectType):
            if isinstance(inferred, HirTypeObjectType):
                if repr(self._resolve_type(declared.inner)) == repr(self._resolve_type(inferred.inner)):
                    return
                if self._type_object_static_interface_assignable(declared.inner, inferred.inner):
                    return
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUrefType):
            if isinstance(inferred, (HirUrefType, HirRefType)):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to uref")
        if isinstance(declared, HirRefType):
            if isinstance(inferred, HirRefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirCrefType):
            if isinstance(inferred, HirCrefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(declared, HirVrefType):
            if isinstance(inferred, HirVrefType):
                if repr(self._resolve_type(declared.inner)) == repr(self._resolve_type(inferred.inner)):
                    return
                self._check_assignable(declared.inner, inferred.inner)
                return
            declared_inner = self._resolve_type(declared.inner)
            if (
                self._is_protocol_type(declared_inner)
                and isinstance(inferred, HirUnresolvedType)
                and self._class_satisfies_protocol(inferred, declared_inner)
            ):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}; construct it with vref[{declared.inner}](...)")
        if isinstance(declared, HirListType) and isinstance(inferred, HirListType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirIListType):
            if not isinstance(inferred, HirListType):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirDictType) and isinstance(inferred, HirDictType):
            if isinstance(inferred.key, HirUnresolvedType) and inferred.key.name == '?':
                return
            self._check_hashable_runtime_type(declared.key, "dict key")
            self._check_assignable(declared.key, inferred.key)
            self._check_assignable(declared.value, inferred.value)
            return
        if isinstance(declared, HirSetType) and isinstance(inferred, HirSetType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_hashable_runtime_type(declared.inner, "set element")
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirFuncType) and isinstance(inferred, HirFuncType):
            if len(declared.params) != len(inferred.params):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            for declared_param, inferred_param in zip(declared.params, inferred.params):
                self._check_callable_param_compatible(declared_param, inferred_param)
            self._check_assignable(declared.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE), inferred.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))
            return
        if isinstance(declared, HirArrayType) and isinstance(inferred, HirArrayType):
            self._check_assignable(declared.inner, inferred.inner)
            declared_size = self._resolve_array_size(declared.size)
            inferred_size = self._resolve_array_size(inferred.size)
            if declared_size == '...' or inferred_size == '...' or declared_size == inferred_size:
                if declared_size == '...' and inferred_size != '...':
                    declared.size = inferred_size
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if self._class_interface_target_has_surface(declared):
            if (
                isinstance(inferred, HirUnresolvedType)
                and self._class_satisfies_class_interface(inferred, declared)
            ):
                return
            declared_name = self._class_interface_type_name(declared) or repr(declared)
            raise self._type_error_cls(f"Cannot assign {inferred} to interface {declared_name}")
        if self._is_protocol_type(declared):
            if isinstance(inferred, HirUnresolvedType) and self._class_satisfies_protocol(inferred, declared):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to protocol {declared.name}")
        if isinstance(declared, HirPrimitiveType) and isinstance(inferred, HirPrimitiveType):
            if declared.kind == inferred.kind:
                return
            integer_kinds = {
                PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
                PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            }
            float_kinds = {PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64}
            if declared.kind in integer_kinds and inferred.kind in integer_kinds:
                return
            if declared.kind in float_kinds and inferred.kind in float_kinds:
                return
            if declared.kind in float_kinds and inferred.kind in integer_kinds:
                return
            raise self._type_error_cls(
                f"Cannot assign {self._kind_name(inferred)} to {self._kind_name(declared)}"
            )
        if isinstance(declared, HirUnresolvedType) and isinstance(inferred, HirUnresolvedType):
            if declared.name == "slice" and inferred.name == "slice":
                return
            if declared.name == inferred.name or self._is_subclass(inferred.name, declared.name):
                return
            raise self._type_error_cls(f"Cannot assign {inferred.name} to {declared.name}")
        if repr(self._resolve_type(declared)) == repr(self._resolve_type(inferred)):
            return
        if isinstance(declared, HirTupleType) and isinstance(inferred, HirTupleType):
            if len(declared.elements) != len(inferred.elements):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            for d, i in zip(declared.elements, inferred.elements):
                self._check_assignable(d, i)
            return
        raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")

    def _is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        if not isinstance(typ, HirPrimitiveType):
            return False
        return typ.kind in {
            PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
            PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64,
        }

    def _check_explicit_numeric_conversion_assignable(self, declared: HirType, inferred: HirType) -> None:
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if isinstance(declared, HirPrimitiveType) and isinstance(inferred, HirPrimitiveType):
            if self._is_numeric_primitive_type(declared) and self._is_numeric_primitive_type(inferred):
                return
        self._check_assignable(declared, inferred)

    def _type_object_static_interface_assignable(self, declared_inner: HirType, inferred_inner: HirType) -> bool:
        declared_inner = self._resolve_type(declared_inner)
        inferred_inner = self._resolve_type(inferred_inner)
        if not isinstance(inferred_inner, HirUnresolvedType):
            return False
        if not self._is_class_interface_type(declared_inner):
            return False
        target_name = self._class_interface_type_name(declared_inner)
        target_cls = getattr(self, "_classes", {}).get(target_name)
        actual_cls = getattr(self, "_classes", {}).get(inferred_inner.name)
        if target_cls is None or actual_cls is None:
            return False
        self._infer_class(target_cls)
        self._infer_class(actual_cls)
        if getattr(target_cls, "_is_hard_protocol", False):
            requirements = self._class_hard_requirement_methods_for_type(declared_inner)
        else:
            static_methods_for_type = getattr(self, "_class_static_interface_methods_for_type", None)
            requirements = static_methods_for_type(declared_inner) if static_methods_for_type is not None else []
            requirements = [
                method for method in requirements
                if getattr(method, "is_ellipsis_body", False)
            ]
        static_requirements = [
            method for method in requirements
            if decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
        ]
        if not static_requirements:
            return False
        return all(
            self._class_concrete_method_for_requirement(actual_cls, method) is not None
            for method in static_requirements
        )

    def _check_function_value_runtime_escape(self, declared: HirType, value, *, context: str = "assignment") -> None:
        target = self._function_value_target(value)
        if target is not None:
            self._check_interface_function_value_runtime_abi(declared, target)
            self._prepare_callable_union_dispatch(declared, target)
        return

    def _check_interface_function_value_runtime_abi(self, declared: HirType, target: HirFunction) -> None:
        if not getattr(target, "is_interface_abi", False):
            return
        declared = self._resolve_type(declared)
        if not isinstance(declared, HirFuncType):
            return
        for param_type in declared.params:
            reason = self._interface_callable_runtime_abi_mismatch(param_type, role="parameter")
            if reason is not None:
                raise self._type_error_cls(
                    f"Cannot store interface function {target.source_name or target.name} as {declared}: {reason}"
                )
        reason = self._interface_callable_runtime_abi_mismatch(declared.return_type, role="return")
        if reason is not None:
            raise self._type_error_cls(
                f"Cannot store interface function {target.source_name or target.name} as {declared}: {reason}"
            )

    def _interface_callable_runtime_abi_mismatch(self, typ: HirType | None, *, role: str) -> str | None:
        typ = self._resolve_type(typ)
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            return f"by-value class callable {role} {typ} has no stable interface function value ABI; use vref or variant"
        if isinstance(typ, (HirRefType, HirCrefType)):
            inner = self._resolve_type(typ.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in getattr(self, "_classes", {}):
                return f"{typ} callable {role} has no stable interface function value ABI"
            return self._interface_callable_runtime_abi_mismatch(typ.inner, role=role)
        if isinstance(typ, HirFuncType):
            for param in typ.params:
                reason = self._interface_callable_runtime_abi_mismatch(param, role=role)
                if reason is not None:
                    return reason
            return self._interface_callable_runtime_abi_mismatch(typ.return_type, role=role)
        if isinstance(typ, HirConstType):
            return self._interface_callable_runtime_abi_mismatch(typ.inner, role=role)
        return None

    def _check_callable_param_compatible(self, declared: HirType, inferred: HirType) -> None:
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if isinstance(declared, HirUnionType):
            for member in declared.members:
                self._check_callable_argument_assignable(inferred, member)
            return
        self._check_callable_argument_assignable(inferred, declared)

    def _check_callable_argument_assignable(self, parameter_type: HirType, argument_type: HirType) -> None:
        parameter_type = self._resolve_type(parameter_type)
        argument_type = self._resolve_type(argument_type)
        if isinstance(parameter_type, HirPrimitiveType) and isinstance(argument_type, HirPrimitiveType):
            integer_kinds = {
                PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
                PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            }
            float_kinds = {PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64}
            if parameter_type.kind in integer_kinds and argument_type.kind in float_kinds:
                raise self._type_error_cls(
                    f"Cannot assign {self._kind_name(argument_type)} to {self._kind_name(parameter_type)}"
                )
        self._check_assignable(parameter_type, argument_type)

    def _callable_runtime_param_type(self, param_type: HirType) -> HirType:
        param_type = self._resolve_type(param_type)
        if isinstance(param_type, HirUnionType):
            return self._variant_target_type(param_type)
        return param_type

    def _prepare_callable_union_dispatch(self, declared: HirType, target: HirFunction) -> None:
        declared = self._resolve_type(declared)
        if not isinstance(declared, HirFuncType):
            return
        union_positions = [
            (index, self._resolve_type(param_type))
            for index, param_type in enumerate(declared.params)
            if isinstance(self._resolve_type(param_type), HirUnionType)
        ]
        if not union_positions:
            return
        self._ensure_function_inferred(target)
        params = [
            param for param in self._callable_params(target)
            if not param.is_args and not param.is_kwargs
        ]
        callable_param_count = len(declared.params)
        if len(params) < callable_param_count:
            raise self._type_error_cls(f"Cannot assign {target.name} to {declared}")

        cases = []
        member_lists = [union_type.members for _, union_type in union_positions]
        for combo_indices in itertools.product(*(range(len(members)) for members in member_lists)):
            combo = tuple(member_lists[position][member_index] for position, member_index in enumerate(combo_indices))
            concrete_types = dict(zip((index for index, _ in union_positions), combo))
            for index, member_type in concrete_types.items():
                self._check_assignable(params[index].type_annotation or HirUnresolvedType(name="?"), member_type)
            instance = self._callable_union_instance(target, concrete_types)
            cases.append({
                "tags": tuple(combo_indices),
                "types": tuple(combo),
                "function": instance,
            })
        dispatch_key = repr(declared)
        dispatches = getattr(target, "_callable_union_dispatches", {})
        dispatches[dispatch_key] = {
            "type": declared,
            "positions": tuple(index for index, _ in union_positions),
            "cases": cases,
        }
        target._callable_union_dispatches = dispatches

    def _specialize_function_value_for_callable_type(self, target: HirFunction, declared: HirType) -> HirFunction:
        declared = self._resolve_type(declared)
        if not isinstance(declared, HirFuncType):
            return target
        params = [
            param for param in self._callable_params(target)
            if not param.is_args and not param.is_kwargs
        ]
        if len(params) != len(declared.params):
            return target
        concrete_types: dict[str, HirType] = {}
        for param, declared_param in zip(params, declared.params):
            if param.type_annotation is None:
                concrete_types[param.name] = self._callable_runtime_param_type(declared_param)
        if not concrete_types:
            return target
        return self._callable_duck_instance(target, concrete_types)

    def _callable_duck_instance(self, target: HirFunction, concrete_types: dict[str, HirType]) -> HirFunction:
        if not concrete_types:
            return target
        key_parts = "_".join(f"{name}_{self._type_key(typ)}" for name, typ in sorted(concrete_types.items()))
        name = f"{target.name}__duck_{key_parts}"
        existing = next((item for item in getattr(self, "_mono_instances", []) if item.name == name), None)
        if existing is not None:
            return existing
        instance = copy.deepcopy(target)
        instance.name = name
        instance.is_template = False
        instance._duck_param_instance = True
        instance._duck_param_template = target
        for param in instance.params:
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
        self._clear_inferred_function(instance)
        self._mono_instances.append(instance)
        return instance

    def _callable_union_instance(self, target: HirFunction, concrete_types: dict[int, HirType]) -> HirFunction:
        if not concrete_types:
            return target
        key_parts = "_".join(f"p{index}_{self._type_key(typ)}" for index, typ in sorted(concrete_types.items()))
        name = f"{target.name}__callable_union_{key_parts}"
        existing = next((item for item in getattr(self, "_mono_instances", []) if item.name == name), None)
        if existing is not None:
            return existing
        instance = copy.deepcopy(target)
        instance.name = name
        instance.is_template = False
        instance._union_param_instance = True
        instance._union_param_template = target
        for index, concrete_type in concrete_types.items():
            if index < len(instance.params):
                instance.params[index].type_annotation = copy.deepcopy(concrete_type)
                if getattr(instance.params[index], "_var_decl", None) is not None:
                    instance.params[index]._var_decl.type_annotation = instance.params[index].type_annotation
                    instance.params[index]._var_decl.resolved_type = instance.params[index].type_annotation
        self._clear_inferred_function(instance)
        self._mono_instances.append(instance)
        return instance

    def _function_value_target(self, value) -> HirFunction | None:
        target = getattr(value, "_function_value_target", None)
        if isinstance(target, HirFunction):
            return target
        if not isinstance(value, HirNameRef):
            return None
        if isinstance(value.resolved_def, HirFunction):
            return value.resolved_def
        if isinstance(value.resolved_def, HirVarDecl):
            target = getattr(value.resolved_def, "_function_alias", None)
            if isinstance(target, HirFunction):
                return target
        return None

    def _is_none_type(self, t: HirType) -> bool:
        t = self._resolve_type(t)
        return isinstance(t, HirPrimitiveType) and t.kind == PrimitiveKind.NONETYPE

    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        t = self._resolve_type(t)
        supported = {
            PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
            PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64, PrimitiveKind.BOOL, PrimitiveKind.STR,
        }
        if isinstance(t, HirUnresolvedType) and t.name == '?':
            return
        if isinstance(t, HirPrimitiveType) and t.kind in supported:
            return
        if isinstance(t, HirVariantType):
            for member in t.members:
                self._check_hashable_runtime_type(member, f"{role} variant member")
            return
        if isinstance(t, HirFuncType):
            raise self._type_error_cls(
                f"{role} callable type {t} is not hashable; runtime callable uses std::function-style copied closure values"
            )
        if isinstance(t, HirUnresolvedType) and t.name in self._classes:
            self._check_hashable_class_type(t, role)
            return
        raise self._type_error_cls(f"{role} type {t} is not supported by the current raw-buffer hash runtime")

    def _check_hashable_class_type(self, typ: HirUnresolvedType, role: str) -> None:
        cls = self._classes.get(typ.name)
        if cls is None:
            raise self._type_error_cls(f"{role} type {typ} is not a known class")

        hash_overloads = lookup_method_overloads(cls, "__hash__", self._classes)
        if hash_overloads is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __hash__(self) -> int64")
        hash_func = hash_overloads.resolve(
            [],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if hash_func is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __hash__(self) -> int64")
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), hash_func.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))

        eq_overloads = lookup_method_overloads(cls, "__eq__", self._classes)
        if eq_overloads is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __eq__(self, other: cref[{typ.name}]) -> bool")
        eq_func = eq_overloads.resolve(
            [HirCrefType(inner=typ)],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if eq_func is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __eq__(self, other: cref[{typ.name}]) -> bool")
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.BOOL), eq_func.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))

    def _resolve_array_size(self, size):
        if size == '...' or size is None:
            return size
        if isinstance(size, int):
            return size
        if isinstance(size, HirLiteral) and size.kind == 'int':
            return int(size.value)
        if isinstance(size, HirExpression):
            try:
                value = eval_const_expr(size)
            except ConstEvalError as exc:
                raise self._type_error_cls("Array size must be a compile-time integer") from exc
            if isinstance(value, bool) or not isinstance(value, int):
                raise self._type_error_cls("Array size must be a compile-time integer")
            return int(value)
        raise self._type_error_cls("Array size must be a compile-time integer")

    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = self._classes.get(current_name)
            if current is None:
                continue
            for parent in direct_nominal_base_names(current):
                if parent == base_name:
                    return True
                stack.append(parent)
        return False
