"""Generic call inference and monomorphization helpers."""

from __future__ import annotations

import copy

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirClass,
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
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)


class GenericCallInferenceMixin:
    """Infer generic call type arguments and build concrete function copies."""

    def _function_has_union_params(self, func: HirFunction, *, skip_self: bool = False) -> bool:
        params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        return any(isinstance(self._resolve_type(param.type_annotation), HirUnionType) for param in params if param.type_annotation is not None)

    def _monomorphize_union_params(
        self,
        func: HirFunction,
        args: list,
        kwargs: dict | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs or {}
        params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        params = [param for param in params if not param.is_args and not param.is_kwargs]
        param_args: dict[str, object] = {}
        for index, arg in enumerate(args):
            if index >= len(params):
                break
            param_args[params[index].name] = arg
        for name, arg in kwargs.items():
            param_args[name] = arg

        concrete_types: dict[str, HirType] = {}
        for param in params:
            if param.type_annotation is None:
                continue
            param_type = self._resolve_type(param.type_annotation)
            if not isinstance(param_type, HirUnionType):
                continue
            arg = param_args.get(param.name)
            if arg is None and param.default is not None:
                arg = param.default
                if getattr(arg, "resolved_type", None) is None:
                    self._infer_expr(arg)
            if arg is None:
                raise self._type_error_cls(f"Cannot specialize union parameter {param.name} without an argument")
            arg_type = getattr(arg, "resolved_type", None)
            if arg_type is None:
                raise self._type_error_cls(f"Cannot infer type for union parameter {param.name}")
            concrete = self._resolve_type(arg_type)
            self._check_assignable(param_type, concrete)
            concrete_types[param.name] = concrete
        if not concrete_types:
            return None

        type_key = "_".join(f"{name}_{self._type_key(typ)}" for name, typ in sorted(concrete_types.items()))
        key = f"{func.name}__union_{type_key}"
        existing = next((item for item in getattr(self, "_mono_instances", []) if item.name == key), None)
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next((item for item in owner_class.members if isinstance(item, HirFunction) and item.name == key), None)
            if existing is not None:
                return existing

        instance = copy.deepcopy(func)
        instance.name = key
        instance.is_template = False
        instance._union_param_instance = True
        instance._union_param_template = func
        for param in instance.params:
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
        self._clear_inferred_function(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance

    def _clear_inferred_function(self, func: HirFunction) -> None:
        for param in func.params:
            if getattr(param, "_var_decl", None) is not None:
                param._var_decl.resolved_type = param.type_annotation
        self._clear_inference_state(func.body)

    def _type_key(self, typ: HirType | None) -> str:
        if typ is None:
            return "unknown"
        text = repr(self._resolve_type(typ))
        for old, new in (("[", "_"), ("]", "_"), (", ", "_"), (" ", ""), ("|", "_or_"), (".", "_")):
            text = text.replace(old, new)
        return text

    def _infer_generic_args(self, func: HirFunction, args: list) -> dict[str, HirType] | None:
        """Infer concrete types for generic params from call arguments."""
        if len(func.generic_params) == 0:
            return None
        type_args = {}
        for i, gp in enumerate(func.generic_params):
            if i < len(args):
                arg = args[i]
                if isinstance(arg, HirLiteral):
                    k = arg.kind
                    if k == 'int':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.INT64)
                    elif k == 'float':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
                    elif k == 'bool':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    elif k == 'str':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(arg, HirNameRef) and arg.resolved_def:
                    if isinstance(arg.resolved_def, HirVarDecl) and arg.resolved_def.resolved_type:
                        type_args[gp.name] = arg.resolved_def.resolved_type
        return type_args if len(type_args) == len(func.generic_params) else None

    def _monomorphize(self, func: HirFunction, type_args: dict[str, HirType]) -> HirFunction | None:
        """Create a monomorphized copy of a generic function."""
        key = func.name + "_" + "_".join(str(v).replace(' ', '') for v in type_args.values())
        instance = copy.deepcopy(func)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = self._substitute_type_args(instance.return_type, type_args) if instance.return_type else None
        for param in instance.params:
            if param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
        instance._monomorphized = True
        return instance

    def _substitute_type_args(self, typ: HirType, type_args: dict[str, HirType]) -> HirType:
        typ = copy.deepcopy(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [self._substitute_type_args(type_arg, type_args) for type_arg in typ.type_args]
            return typ
        if isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType, HirConstType, HirListType, HirIListType, HirSetType)):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._substitute_type_args(typ.key, type_args)
            typ.value = self._substitute_type_args(typ.value, type_args)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self._substitute_type_args(element, type_args) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._substitute_type_args(member, type_args) for member in typ.members]
            return typ
        return typ
