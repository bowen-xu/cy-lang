"""Generic call inference and monomorphization helpers."""

from __future__ import annotations

import copy
from dataclasses import fields, is_dataclass

from cyc.hir.nodes import (
    HirArrayType,
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstType,
    HirCrefLoadExpr,
    HirCrefExpr,
    HirCrefType,
    HirDictType,
    HirDictLiteral,
    HirClass,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericClassType,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirIListType,
    HirIf,
    HirListType,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirPrimitiveType,
    HirRaise,
    HirReturn,
    HirRefExpr,
    HirRefType,
    HirSetType,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirKwStarArg,
    HirSubscript,
    HirTernary,
    HirTupleType,
    HirTupleLiteral,
    HirTry,
    HirType,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirUrefType,
    HirVarDecl,
    HirVariantType,
    HirVariantConsExpr,
    HirVrefExpr,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)


class GenericCallInferenceMixin:
    """Infer generic call type arguments and build concrete function copies."""

    def _function_has_duck_params(self, func: HirFunction, *, skip_self: bool = False) -> bool:
        params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        return any(
            param.type_annotation is None
            for param in params
            if not param.is_args and not param.is_kwargs
        )

    def _monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list,
        kwargs: dict | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs if kwargs is not None else {}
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
            if param.type_annotation is not None:
                continue
            arg = param_args.get(param.name)
            if arg is None and param.default is not None:
                arg = param.default
                if getattr(arg, "resolved_type", None) is None:
                    self._infer_expr(arg)
            if arg is None:
                raise self._type_error_cls(f"Cannot specialize duck parameter {param.name} without an argument")
            arg_type = getattr(arg, "resolved_type", None)
            if arg_type is None:
                raise self._type_error_cls(f"Cannot infer type for duck parameter {param.name}")
            concrete_types[param.name] = self._resolve_type(arg_type)
        if not concrete_types:
            return None

        type_key = "_".join(f"{name}_{self._type_key(typ)}" for name, typ in sorted(concrete_types.items()))
        key = f"{func.name}__duck_{type_key}"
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
        instance._duck_param_instance = True
        instance._duck_param_template = func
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

    def _function_has_union_params(self, func: HirFunction, *, skip_self: bool = False) -> bool:
        params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        return any(isinstance(self._resolve_type(param.type_annotation), HirUnionType) for param in params if param.type_annotation is not None)

    def _function_has_class_constraint_params(self, func: HirFunction, *, skip_self: bool = False) -> bool:
        if getattr(func, "is_interface_abi", False):
            return False
        params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        for param in params:
            if param.type_annotation is None or param.is_args or param.is_kwargs:
                continue
            annotation = self._resolve_type(param.type_annotation)
            if (
                isinstance(annotation, HirUnresolvedType)
                and annotation.name in getattr(self, "_classes", {})
            ) or self._class_interface_target_has_surface(annotation):
                return True
        return False

    def _monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list,
        kwargs: dict | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs if kwargs is not None else {}
        param_offset = 1 if skip_self and func.params and func.params[0].name == "self" else 0
        params = [param for param in func.params[param_offset:] if not param.is_args and not param.is_kwargs]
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
            annotation = self._resolve_type(param.type_annotation)
            if not (
                (
                    isinstance(annotation, HirUnresolvedType)
                    and annotation.name in getattr(self, "_classes", {})
                )
                or self._class_interface_target_has_surface(annotation)
            ):
                continue
            arg = param_args.get(param.name)
            if arg is None:
                continue
            if getattr(arg, "resolved_type", None) is None:
                self._infer_expr(arg)
            arg_type = self._resolve_type(getattr(arg, "resolved_type", None))
            if not isinstance(arg_type, HirUnresolvedType) or arg_type.name not in getattr(self, "_classes", {}):
                continue
            self._check_assignable(annotation, arg_type)
            concrete_types[param.name] = arg_type
        if not concrete_types:
            return None

        type_key = "_".join(f"{name}_{self._type_key(typ)}" for name, typ in sorted(concrete_types.items()))
        key = f"{func.name}__class_{type_key}"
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
        instance._class_constraint_param_instance = True
        instance._class_constraint_param_template = func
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

    def _function_has_varargs(self, func: HirFunction, *, skip_self: bool = False) -> bool:
        params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        return any(param.is_args for param in params)

    def _function_has_kwargs(self, func: HirFunction, *, skip_self: bool = False) -> bool:
        params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        return any(param.is_kwargs for param in params)

    def _monomorphize_varargs(
        self,
        func: HirFunction,
        args: list,
        kwargs: dict | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs if kwargs is not None else {}
        param_offset = 1 if skip_self and func.params and func.params[0].name == "self" else 0
        vararg_index = next((i for i, param in enumerate(func.params[param_offset:], start=param_offset) if param.is_args), None)
        if vararg_index is None:
            return None
        kwarg_template = next((param for param in func.params[param_offset:] if param.is_kwargs), None)

        call_vararg_start = max(0, vararg_index - param_offset)
        fixed_prefix = func.params[:vararg_index]
        vararg_template = func.params[vararg_index]
        post_params = [param for param in func.params[vararg_index + 1:] if not param.is_kwargs]
        vararg_args = list(args[call_vararg_start:])
        post_defaults = {param.name: self._clone_vararg_replacement(param.default) for param in post_params if param.default is not None}
        remaining_kwargs = dict(kwargs)
        consumed_post_kwargs: list[str] = []
        for name, value in kwargs.items():
            if name in post_defaults:
                post_defaults[name] = self._clone_vararg_replacement(value)
                remaining_kwargs.pop(name, None)
                consumed_post_kwargs.append(name)
            elif any(param.name == name for param in fixed_prefix[param_offset:]):
                remaining_kwargs.pop(name, None)
            elif kwarg_template is None:
                raise self._type_error_cls(f"Unknown keyword argument {name} for {func.name}")

        arg_types = []
        for arg in vararg_args:
            arg_type = getattr(arg, "resolved_type", None)
            if arg_type is None:
                raise self._type_error_cls(f"Cannot infer type for *{vararg_template.name} argument")
            arg_types.append(self._resolve_type(arg_type))
        type_key = "_".join(self._type_key(typ) for typ in arg_types) or "empty"
        kw_key = "_".join(f"{name}_{self._expr_key(value)}" for name, value in sorted(kwargs.items()))
        key = f"{func.name}__va_{len(vararg_args)}_{type_key}" + (f"__kw_{kw_key}" if kw_key else "")

        existing = next((item for item in getattr(self, "_mono_instances", []) if item.name == key), None)
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next((item for item in owner_class.members if isinstance(item, HirFunction) and item.name == key), None)
            if existing is not None:
                return existing

        generated_params = [
            HirParam(name=f"_{vararg_template.name}_{index}", type_annotation=copy.deepcopy(arg_type))
            for index, arg_type in enumerate(arg_types)
        ]
        for param in generated_params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param._var_decl = decl
        instance = copy.deepcopy(func)
        instance.name = key
        instance.params = copy.deepcopy(fixed_prefix) + generated_params
        instance.generic_params = []
        instance.is_template = False
        instance._varargs_instance = True
        instance._varargs_template = func
        self._clear_inferred_function(instance)
        instance.body = self._rewrite_varargs_body(instance.body, vararg_template.name, generated_params, post_defaults, func.name)
        for name in consumed_post_kwargs:
            kwargs.pop(name, None)
        if kwarg_template is not None:
            kw_replacements, kw_params = self._kwargs_replacements(func, kwarg_template, remaining_kwargs)
            self._rewrite_call_kwargs_for_generated_params(kwargs, kwarg_template.name, kw_params)
            instance.params.extend(kw_params)
            instance.body = [self._substitute_kwargs_access(stmt, kwarg_template.name, kw_replacements) for stmt in instance.body]
        instance.scope = None
        for param in instance.params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param._var_decl = decl
        self._rebind_varargs_instance_locals(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance

    def _monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list,
        kwargs: dict | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs if kwargs is not None else {}
        param_offset = 1 if skip_self and func.params and func.params[0].name == "self" else 0
        kwarg_template = next((param for param in func.params[param_offset:] if param.is_kwargs), None)
        if kwarg_template is None:
            return None
        if any(param.is_args for param in func.params[param_offset:]):
            return None
        fixed_params = [param for param in func.params if not param.is_kwargs]
        known_names = {param.name for param in fixed_params[param_offset:]}
        catchall_kwargs = {name: value for name, value in kwargs.items() if name not in known_names}
        runtime_sources = list(getattr(call_expr, "_runtime_kwarg_sources", []))
        kw_key_parts = [f"{name}_{self._expr_key(value)}" for name, value in sorted(catchall_kwargs.items())]
        kw_key_parts.extend(f"rt_{self._expr_key(source)}" for source in runtime_sources)
        kw_key = "_".join(kw_key_parts) or "empty"
        key = f"{func.name}__kw_{kw_key}"
        existing = next((item for item in getattr(self, "_mono_instances", []) if item.name == key), None)
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next((item for item in owner_class.members if isinstance(item, HirFunction) and item.name == key), None)
            if existing is not None:
                return existing

        instance = copy.deepcopy(func)
        instance.name = key
        instance.params = copy.deepcopy(fixed_params)
        instance.generic_params = []
        instance.is_template = False
        instance._kwargs_instance = True
        instance._kwargs_template = func
        kw_replacements, kw_params = self._kwargs_replacements(func, kwarg_template, catchall_kwargs)
        self._rewrite_call_kwargs_for_generated_params(kwargs, kwarg_template.name, kw_params)
        runtime_param = self._runtime_kwargs_param(kwarg_template, runtime_sources)
        if runtime_param is not None:
            kw_params.append(runtime_param)
            self._rewrite_call_runtime_kwargs_for_generated_param(kwargs, runtime_sources[0], runtime_param)
        instance.params.extend(kw_params)
        self._clear_inferred_function(instance)
        runtime_replacement = self._runtime_kwargs_replacement(runtime_param)
        instance.body = [
            self._substitute_kwargs_access(copy.deepcopy(stmt), kwarg_template.name, kw_replacements, runtime_replacement)
            for stmt in instance.body
        ]
        instance.scope = None
        for param in instance.params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param._var_decl = decl
        self._rebind_varargs_instance_locals(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance

    def _kwargs_replacements(
        self,
        func: HirFunction,
        kwarg_template: HirParam,
        kwargs: dict[str, HirExpression],
    ) -> tuple[dict[str, HirExpression], list[HirParam]]:
        if kwarg_template.type_annotation is None:
            raise self._type_error_cls(f"**{kwarg_template.name} requires a value type annotation")
        value_type = self._resolve_type(kwarg_template.type_annotation)
        replacements: dict[str, HirExpression] = {}
        generated_params: list[HirParam] = []
        for name, value in sorted(kwargs.items()):
            if getattr(value, "resolved_type", None) is None:
                raise self._type_error_cls(f"Cannot infer type for **{kwarg_template.name} keyword {name}")
            self._check_assignable(value_type, value.resolved_type)
            param_name = f"_{kwarg_template.name}_{name}"
            param = HirParam(name=param_name, type_annotation=copy.deepcopy(value_type))
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param._var_decl = decl
            generated_params.append(param)
            replacement = HirNameRef(name=param.name, resolved_def=decl)
            replacement.resolved_type = param.type_annotation
            replacements[name] = replacement
        return replacements, generated_params

    def _runtime_kwargs_param(self, kwarg_template: HirParam, runtime_sources: list[HirExpression]) -> HirParam | None:
        if not runtime_sources:
            return None
        if len(runtime_sources) != 1:
            raise self._type_error_cls("runtime **dict unpacking into **kwargs currently supports one runtime dict source")
        value_type = self._resolve_type(kwarg_template.type_annotation)
        dict_type = HirDictType(
            key=HirPrimitiveType(kind=PrimitiveKind.STR),
            value=copy.deepcopy(value_type),
        )
        param = HirParam(name=f"_{kwarg_template.name}_runtime_dict", type_annotation=dict_type)
        decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
        decl.resolved_type = param.type_annotation
        param._var_decl = decl
        return param

    def _runtime_kwargs_replacement(self, param: HirParam | None) -> HirNameRef | None:
        if param is None:
            return None
        replacement = HirNameRef(name=param.name, resolved_def=param._var_decl)
        replacement.resolved_type = param.type_annotation
        return replacement

    def _rewrite_call_kwargs_for_generated_params(
        self,
        kwargs: dict[str, HirExpression],
        kwargs_name: str,
        generated_params: list[HirParam],
    ) -> None:
        for param in generated_params:
            prefix = f"_{kwargs_name}_"
            if not param.name.startswith(prefix):
                continue
            original_name = param.name[len(prefix):]
            if original_name in kwargs:
                kwargs[param.name] = kwargs.pop(original_name)

    def _rewrite_call_runtime_kwargs_for_generated_param(
        self,
        kwargs: dict[str, HirExpression],
        runtime_source: HirExpression,
        generated_param: HirParam,
    ) -> None:
        kwargs[generated_param.name] = runtime_source

    def _substitute_kwargs_access(
        self,
        node,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ):
        if isinstance(node, HirSubscript) and isinstance(node.obj, HirNameRef) and node.obj.name == kwargs_name:
            key = node.index
            if not isinstance(key, HirLiteral) or key.kind != "str":
                raise self._type_error_cls(f"**{kwargs_name} currently supports only string literal key access")
            replacement = replacements.get(key.value)
            if replacement is None and runtime_replacement is not None:
                replacement = HirSubscript(
                    obj=copy.deepcopy(runtime_replacement),
                    index=copy.deepcopy(key),
                )
                replacement.scope = getattr(node, "scope", None)
            if replacement is None:
                raise self._type_error_cls(f"Missing keyword argument {key.value} for **{kwargs_name}")
            return copy.deepcopy(replacement)
        return self._substitute_kwargs_access_children(node, kwargs_name, replacements, runtime_replacement)

    def _substitute_kwargs_access_children(
        self,
        node,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ):
        if isinstance(node, HirVarDecl):
            if node.initializer is not None:
                node.initializer = self._substitute_kwargs_access(node.initializer, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_kwargs_access(node.target, kwargs_name, replacements, runtime_replacement)
            node.value = self._substitute_kwargs_access(node.value, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirReturn):
            if node.value is not None:
                node.value = self._substitute_kwargs_access(node.value, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirRaise):
            if node.expr is not None:
                node.expr = self._substitute_kwargs_access(node.expr, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_kwargs_access(node.expr, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_kwargs_access(node.callee, kwargs_name, replacements, runtime_replacement)
            node.args = [self._substitute_kwargs_access(arg, kwargs_name, replacements, runtime_replacement) for arg in node.args]
            node.kwargs = {name: self._substitute_kwargs_access(arg, kwargs_name, replacements, runtime_replacement) for name, arg in node.kwargs.items()}
            node.kw_unpack_args = [self._substitute_kwargs_access(arg, kwargs_name, replacements, runtime_replacement) for arg in node.kw_unpack_args]
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_kwargs_access(node.left, kwargs_name, replacements, runtime_replacement)
            node.right = self._substitute_kwargs_access(node.right, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_kwargs_access(node.operand, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirTernary):
            node.cond = self._substitute_kwargs_access(node.cond, kwargs_name, replacements, runtime_replacement)
            node.true_val = self._substitute_kwargs_access(node.true_val, kwargs_name, replacements, runtime_replacement)
            node.false_val = self._substitute_kwargs_access(node.false_val, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirSubscript):
            node.obj = self._substitute_kwargs_access(node.obj, kwargs_name, replacements, runtime_replacement)
            node.index = self._substitute_kwargs_access(node.index, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_kwargs_access(node.obj, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            node.elements = [self._substitute_kwargs_access(element, kwargs_name, replacements, runtime_replacement) for element in node.elements]
            return node
        if isinstance(node, HirDictLiteral):
            node.entries = [
                (
                    self._substitute_kwargs_access(key, kwargs_name, replacements, runtime_replacement),
                    self._substitute_kwargs_access(value, kwargs_name, replacements, runtime_replacement),
                )
                for key, value in node.entries
            ]
            return node
        if isinstance(node, HirGenericClassConsExpr):
            if getattr(node, "_call_fallback", None) is not None:
                fallback = node._call_fallback
                if (
                    isinstance(fallback, HirCall)
                    and isinstance(fallback.callee, HirSubscript)
                    and isinstance(fallback.callee.obj, HirNameRef)
                    and fallback.callee.obj.name == kwargs_name
                    and (not isinstance(fallback.callee.index, HirLiteral) or fallback.callee.index.kind != "str")
                ):
                    raise self._type_error_cls(f"**{kwargs_name} currently supports only string literal key access")
                node._call_fallback = self._substitute_kwargs_access(node._call_fallback, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirGenericClassTypeObjectExpr):
            if node.class_name == kwargs_name:
                raise self._type_error_cls(f"**{kwargs_name} currently supports only string literal key access")
            if getattr(node, "_subscript_fallback", None) is not None:
                fallback = node._subscript_fallback
                if (
                    isinstance(fallback, HirSubscript)
                    and isinstance(fallback.obj, HirNameRef)
                    and fallback.obj.name == kwargs_name
                    and (not isinstance(fallback.index, HirLiteral) or fallback.index.kind != "str")
                ):
                    raise self._type_error_cls(f"**{kwargs_name} currently supports only string literal key access")
                node._subscript_fallback = self._substitute_kwargs_access(node._subscript_fallback, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirIf):
            node.cond = self._substitute_kwargs_access(node.cond, kwargs_name, replacements, runtime_replacement)
            node.then_body = [self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement) for stmt in node.then_body]
            node.elif_clauses = [
                (
                    self._substitute_kwargs_access(cond, kwargs_name, replacements, runtime_replacement),
                    [self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement) for stmt in body],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [
                    self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                    for stmt in node.else_body
                ]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_kwargs_access(node.cond, kwargs_name, replacements, runtime_replacement)
            node.body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.body
            ]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_kwargs_access(node.iterable, kwargs_name, replacements, runtime_replacement)
            node.body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.body
            ]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_kwargs_access(node.subject, kwargs_name, replacements, runtime_replacement)
            for case in node.cases:
                self._substitute_kwargs_match_case(case, kwargs_name, replacements, runtime_replacement)
            return node
        if isinstance(node, HirTry):
            node.body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.body
            ]
            node.except_clauses = [
                (
                    exc_type,
                    as_name,
                    [self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement) for stmt in body],
                )
                for exc_type, as_name, body in node.except_clauses
            ]
            node.finally_body = [
                self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
                for stmt in node.finally_body
            ]
            return node
        return node

    def _substitute_kwargs_match_case(
        self,
        case,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_kwargs_access(
                case.pattern_expr,
                kwargs_name,
                replacements,
                runtime_replacement,
            )
        if case.guard is not None:
            case.guard = self._substitute_kwargs_access(
                case.guard,
                kwargs_name,
                replacements,
                runtime_replacement,
            )
        case.body = [
            self._substitute_kwargs_access(stmt, kwargs_name, replacements, runtime_replacement)
            for stmt in case.body
        ]
        for element in getattr(case, "pattern_elements", []):
            self._substitute_kwargs_match_case(element, kwargs_name, replacements, runtime_replacement)
        for field in getattr(case, "pattern_fields", []):
            self._substitute_kwargs_match_case(field, kwargs_name, replacements, runtime_replacement)

    def _rewrite_varargs_body(
        self,
        body: list,
        vararg_name: str,
        generated_params: list[HirParam],
        defaults: dict[str, HirExpression],
        func_name: str,
    ) -> list:
        rewritten = []
        for stmt in body:
            if isinstance(stmt, HirFor) and isinstance(stmt.iterable, HirNameRef) and stmt.iterable.name == vararg_name:
                for index, param in enumerate(generated_params):
                    loop_body = self._clone_vararg_template(stmt.body)
                    if func_name == "print":
                        loop_body = self._without_print_sep(loop_body)
                        if index > 0 and "sep" in defaults:
                            rewritten.append(HirExprStmt(expr=HirCall(callee=HirNameRef(name="_print"), args=[self._clone_vararg_replacement(defaults["sep"])])))
                    replacement = HirNameRef(name=param.name)
                    replacement.resolved_type = param.type_annotation
                    replacement.resolved_def = getattr(param, "_var_decl", None)
                    for inner in loop_body:
                        rewritten.append(self._substitute_vararg_names(inner, {stmt.targets[0]: replacement, **defaults}))
            else:
                rewritten.append(self._substitute_vararg_names(self._clone_vararg_template(stmt), defaults))
        return rewritten

    def _without_print_sep(self, body: list) -> list:
        result = []
        for stmt in body:
            if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
                call = stmt.expr
                if isinstance(call.callee, HirNameRef) and call.callee.name == "_print" and len(call.args) == 1:
                    arg = call.args[0]
                    if isinstance(arg, HirNameRef) and arg.name == "sep":
                        continue
            result.append(stmt)
        return result

    def _clone_vararg_replacement(self, expr: HirExpression) -> HirExpression:
        if isinstance(expr, HirNameRef):
            cloned = HirNameRef(name=expr.name, resolved_def=expr.resolved_def)
            if hasattr(expr, "resolved_type"):
                cloned.resolved_type = copy.deepcopy(expr.resolved_type)
            return cloned
        return self._clone_vararg_template(expr)

    def _clone_vararg_template(self, node):
        if isinstance(node, HirNameRef):
            return self._clone_vararg_replacement(node)
        if isinstance(node, list):
            return [self._clone_vararg_template(item) for item in node]
        if isinstance(node, tuple):
            return tuple(self._clone_vararg_template(item) for item in node)
        if isinstance(node, dict):
            return {
                self._clone_vararg_template(key): self._clone_vararg_template(value)
                for key, value in node.items()
            }
        if is_dataclass(node):
            cloned = copy.copy(node)
            for field in fields(node):
                setattr(cloned, field.name, self._clone_vararg_template(getattr(node, field.name)))
            if hasattr(node, "resolved_type"):
                cloned.resolved_type = copy.deepcopy(node.resolved_type)
            return cloned
        return copy.deepcopy(node)

    def _substitute_vararg_names(self, node, replacements: dict[str, HirExpression]):
        if isinstance(node, HirNameRef) and node.name in replacements:
            return self._clone_vararg_replacement(replacements[node.name])
        if isinstance(node, HirVarDecl):
            if node.initializer is not None:
                node.initializer = self._substitute_vararg_names(node.initializer, replacements)
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_vararg_names(node.target, replacements)
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirReturn):
            if node.value is not None:
                node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirRaise):
            if node.expr is not None:
                node.expr = self._substitute_vararg_names(node.expr, replacements)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_vararg_names(node.expr, replacements)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_vararg_names(node.callee, replacements)
            node.args = [self._substitute_vararg_names(arg, replacements) for arg in node.args]
            node.kwargs = {name: self._substitute_vararg_names(arg, replacements) for name, arg in node.kwargs.items()}
            node.kw_unpack_args = [self._substitute_vararg_names(arg, replacements) for arg in node.kw_unpack_args]
            return node
        if isinstance(node, HirStarArg):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirKwStarArg):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirNewExpr):
            if node.placement is not None:
                node.placement = self._substitute_vararg_names(node.placement, replacements)
            node.args = [self._substitute_vararg_names(arg, replacements) for arg in node.args]
            node.kwargs = {name: self._substitute_vararg_names(arg, replacements) for name, arg in node.kwargs.items()}
            node.kw_unpack_args = [self._substitute_vararg_names(arg, replacements) for arg in node.kw_unpack_args]
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_vararg_names(node.obj, replacements)
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_vararg_names(node.left, replacements)
            node.right = self._substitute_vararg_names(node.right, replacements)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_vararg_names(node.operand, replacements)
            return node
        if isinstance(node, HirTernary):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.true_val = self._substitute_vararg_names(node.true_val, replacements)
            node.false_val = self._substitute_vararg_names(node.false_val, replacements)
            return node
        if isinstance(node, HirSubscript):
            node.obj = self._substitute_vararg_names(node.obj, replacements)
            node.index = self._substitute_vararg_names(node.index, replacements)
            return node
        if isinstance(node, HirSlice):
            if node.start is not None:
                node.start = self._substitute_vararg_names(node.start, replacements)
            if node.stop is not None:
                node.stop = self._substitute_vararg_names(node.stop, replacements)
            if node.step is not None:
                node.step = self._substitute_vararg_names(node.step, replacements)
            return node
        if isinstance(node, (HirRefExpr, HirCrefExpr)):
            node.target = self._substitute_vararg_names(node.target, replacements)
            return node
        if isinstance(node, HirCrefLoadExpr):
            node.source = self._substitute_vararg_names(node.source, replacements)
            return node
        if isinstance(node, HirVrefExpr):
            node.target = self._substitute_vararg_names(node.target, replacements)
            return node
        if isinstance(node, HirUnsafeCastExpr):
            node.value = self._substitute_vararg_names(node.value, replacements)
            return node
        if isinstance(node, HirArrayConsExpr):
            node.elements = [self._substitute_vararg_names(element, replacements) for element in node.elements]
            return node
        if isinstance(node, HirListLiteral):
            node.elements = [self._substitute_vararg_names(element, replacements) for element in node.elements]
            return node
        if isinstance(node, HirTupleLiteral):
            node.elements = [self._substitute_vararg_names(element, replacements) for element in node.elements]
            return node
        if isinstance(node, HirSetLiteral):
            node.elements = [self._substitute_vararg_names(element, replacements) for element in node.elements]
            return node
        if isinstance(node, HirDictLiteral):
            node.entries = [
                (
                    self._substitute_vararg_names(key, replacements),
                    self._substitute_vararg_names(value, replacements),
                )
                for key, value in node.entries
            ]
            return node
        if isinstance(node, HirIf):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.then_body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.then_body]
            node.elif_clauses = [
                (
                    self._substitute_vararg_names(cond, replacements),
                    [self._substitute_vararg_names(stmt, replacements) for stmt in body],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.else_body]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_vararg_names(node.cond, replacements)
            node.body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.body]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_vararg_names(node.iterable, replacements)
            node.body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.body]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_vararg_names(node.subject, replacements)
            for case in node.cases:
                self._substitute_vararg_match_case(case, replacements)
            return node
        if isinstance(node, HirTry):
            node.body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.body]
            node.except_clauses = [
                (
                    exc_type,
                    as_name,
                    [self._substitute_vararg_names(stmt, replacements) for stmt in body],
                )
                for exc_type, as_name, body in node.except_clauses
            ]
            node.finally_body = [self._substitute_vararg_names(stmt, replacements) for stmt in node.finally_body]
            return node
        return node

    def _substitute_vararg_match_case(self, case, replacements: dict[str, HirExpression]) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_vararg_names(case.pattern_expr, replacements)
        if case.guard is not None:
            case.guard = self._substitute_vararg_names(case.guard, replacements)
        case.body = [self._substitute_vararg_names(stmt, replacements) for stmt in case.body]
        for element in getattr(case, "pattern_elements", []):
            self._substitute_vararg_match_case(element, replacements)
        for field in getattr(case, "pattern_fields", []):
            self._substitute_vararg_match_case(field, replacements)

    def _expr_key(self, expr: HirExpression) -> str:
        typ = getattr(expr, "resolved_type", None)
        return self._type_key(typ)

    def _rebind_varargs_instance_locals(self, func: HirFunction) -> None:
        env: dict[str, HirVarDecl] = {}
        for param in func.params:
            decl = getattr(param, "_var_decl", None)
            if isinstance(decl, HirVarDecl):
                env[param.name] = decl
        self._rebind_varargs_stmt_list(func.body, env)

    def _rebind_varargs_stmt_list(self, body: list, env: dict[str, HirVarDecl]) -> None:
        for stmt in body:
            self._rebind_varargs_stmt(stmt, env)

    def _rebind_varargs_stmt(self, stmt, env: dict[str, HirVarDecl]) -> None:
        if isinstance(stmt, HirVarDecl):
            if stmt.initializer is not None:
                self._rebind_varargs_expr(stmt.initializer, env)
            existing = env.get(stmt.name)
            if existing is not None and existing is not stmt:
                stmt._is_redefinition = True
                stmt._redefined_target = existing
            env[stmt.name] = stmt
            return
        if isinstance(stmt, HirAssign):
            self._rebind_varargs_expr(stmt.target, env)
            self._rebind_varargs_expr(stmt.value, env)
            return
        if isinstance(stmt, HirReturn):
            if stmt.value is not None:
                self._rebind_varargs_expr(stmt.value, env)
            return
        if isinstance(stmt, HirExprStmt):
            self._rebind_varargs_expr(stmt.expr, env)
            return
        if isinstance(stmt, HirIf):
            self._rebind_varargs_expr(stmt.cond, env)
            self._rebind_varargs_stmt_list(stmt.then_body, dict(env))
            for cond, body in stmt.elif_clauses:
                self._rebind_varargs_expr(cond, env)
                self._rebind_varargs_stmt_list(body, dict(env))
            if stmt.else_body is not None:
                self._rebind_varargs_stmt_list(stmt.else_body, dict(env))
            return
        if isinstance(stmt, HirWhile):
            self._rebind_varargs_expr(stmt.cond, env)
            self._rebind_varargs_stmt_list(stmt.body, dict(env))
            return
        if isinstance(stmt, HirFor):
            self._rebind_varargs_expr(stmt.iterable, env)
            loop_env = dict(env)
            for target in stmt.targets:
                loop_env[target] = HirVarDecl(name=target)
            self._rebind_varargs_stmt_list(stmt.body, loop_env)
            return
        if isinstance(stmt, HirMatch):
            self._rebind_varargs_expr(stmt.subject, env)
            for case in stmt.cases:
                if case.pattern_expr is not None:
                    self._rebind_varargs_expr(case.pattern_expr, env)
                if case.guard is not None:
                    self._rebind_varargs_expr(case.guard, env)
                self._rebind_varargs_stmt_list(case.body, dict(env))
            return

    def _rebind_varargs_expr(self, expr, env: dict[str, HirVarDecl]) -> None:
        if isinstance(expr, HirNameRef):
            target = env.get(expr.name)
            if target is not None:
                expr.resolved_def = target
                expr.resolved_type = target.resolved_type
            return
        if isinstance(expr, HirCall):
            self._rebind_varargs_expr(expr.callee, env)
            for arg in expr.args:
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kwargs.values():
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kw_unpack_args:
                self._rebind_varargs_expr(arg, env)
            return
        if isinstance(expr, HirStarArg):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirKwStarArg):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirBinOp):
            self._rebind_varargs_expr(expr.left, env)
            self._rebind_varargs_expr(expr.right, env)
            return
        if isinstance(expr, HirUnaryOp):
            self._rebind_varargs_expr(expr.operand, env)
            return
        if isinstance(expr, HirTernary):
            self._rebind_varargs_expr(expr.cond, env)
            self._rebind_varargs_expr(expr.true_val, env)
            self._rebind_varargs_expr(expr.false_val, env)
            return
        if isinstance(expr, HirAttr):
            self._rebind_varargs_expr(expr.obj, env)
            return
        if isinstance(expr, HirSubscript):
            self._rebind_varargs_expr(expr.obj, env)
            self._rebind_varargs_expr(expr.index, env)
            return
        if isinstance(expr, HirSlice):
            for part in (expr.start, expr.stop, expr.step):
                if part is not None:
                    self._rebind_varargs_expr(part, env)
            return
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            self._rebind_varargs_expr(expr.target, env)
            return
        if isinstance(expr, HirCrefLoadExpr):
            self._rebind_varargs_expr(expr.source, env)
            return
        if isinstance(expr, HirVrefExpr):
            self._rebind_varargs_expr(expr.target, env)
            return
        if isinstance(expr, HirUnsafeCastExpr):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirNewExpr):
            if expr.placement is not None:
                self._rebind_varargs_expr(expr.placement, env)
            for arg in expr.args:
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kwargs.values():
                self._rebind_varargs_expr(arg, env)
            return
        if isinstance(expr, HirArrayConsExpr):
            for element in expr.elements:
                self._rebind_varargs_expr(element, env)
            return
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            for element in expr.elements:
                self._rebind_varargs_expr(element, env)
            return
        if isinstance(expr, HirDictLiteral):
            for key, value in expr.entries:
                self._rebind_varargs_expr(key, env)
                self._rebind_varargs_expr(value, env)
            return
        if isinstance(expr, HirVariantConsExpr):
            self._rebind_varargs_expr(expr.value, env)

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

    def _infer_function_with_owner_class(self, func: HirFunction, owner_class: HirClass | None = None) -> None:
        if owner_class is None:
            self._infer_function(func)
            return
        prev_class = getattr(self, "_current_class", None)
        self._current_class = owner_class
        try:
            self._infer_function(func)
        finally:
            self._current_class = prev_class

    def _type_key(self, typ: HirType | None) -> str:
        if typ is None:
            return "unknown"
        text = repr(self._resolve_type(typ))
        for old, new in (
            ("Unresolved(", ""),
            ("(", "_"),
            (")", ""),
            ("[", "_"),
            ("]", "_"),
            (", ", "_"),
            (" ", ""),
            ("|", "_or_"),
            (".", "_"),
        ):
            text = text.replace(old, new)
        return text

    def _infer_generic_args(
        self,
        func: HirFunction,
        args: list,
        kwargs: dict | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """Infer concrete types for generic params from call arguments."""
        if len(func.generic_params) == 0:
            return None
        kwargs = kwargs or {}
        generic_names = {gp.name for gp in func.generic_params}
        type_args: dict[str, HirType] = {}
        raw_params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        params = [param for param in raw_params if not param.is_args and not param.is_kwargs]
        for param, arg in zip(params, args):
            if param.type_annotation is None:
                continue
            arg_type = getattr(arg, "resolved_type", None)
            if arg_type is None:
                continue
            self._bind_generic_arg_types(param.type_annotation, arg_type, generic_names, type_args)
        for param in params[len(args):]:
            arg = kwargs.get(param.name)
            if arg is None:
                continue
            if param.type_annotation is None:
                continue
            arg_type = getattr(arg, "resolved_type", None)
            if arg_type is None:
                continue
            self._bind_generic_arg_types(param.type_annotation, arg_type, generic_names, type_args)
        return type_args if len(type_args) == len(func.generic_params) else None

    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        annotation = self._resolve_type(annotation)
        actual = self._resolve_type(actual)
        if isinstance(annotation, HirUnresolvedType) and annotation.name in generic_names:
            existing = type_args.get(annotation.name)
            if existing is not None:
                self._check_assignable(existing, actual)
                self._check_assignable(actual, existing)
            else:
                type_args[annotation.name] = actual
            return
        if isinstance(annotation, HirListType) and isinstance(actual, HirListType):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return
        if isinstance(annotation, HirSetType) and isinstance(actual, HirSetType):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return
        if isinstance(annotation, HirDictType) and isinstance(actual, HirDictType):
            self._bind_generic_arg_types(annotation.key, actual.key, generic_names, type_args)
            self._bind_generic_arg_types(annotation.value, actual.value, generic_names, type_args)
            return
        if isinstance(annotation, HirTupleType) and isinstance(actual, HirTupleType):
            for ann_elem, actual_elem in zip(annotation.elements, actual.elements):
                self._bind_generic_arg_types(ann_elem, actual_elem, generic_names, type_args)
            return
        if isinstance(annotation, HirArrayType) and isinstance(actual, HirArrayType):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return
        if isinstance(annotation, (HirRefType, HirCrefType, HirVrefType)) and isinstance(actual, type(annotation)):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return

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
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
        instance.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in instance.body]
        instance._monomorphized = True
        self._clear_inferred_function(instance)
        return instance

    def _substitute_type_object_exprs(self, node, type_args: dict[str, HirType]):
        if hasattr(node, "resolved_type"):
            node.resolved_type = self._substitute_type_args(node.resolved_type, type_args)
        if hasattr(node, "_declared_target_type"):
            node._declared_target_type = self._substitute_type_args(node._declared_target_type, type_args)
        if isinstance(node, HirNameRef) and node.name in type_args:
            node._generic_type_object_type = copy.deepcopy(type_args[node.name])
            node.resolved_def = None
            node.resolved_type = HirTypeObjectType(inner=copy.deepcopy(type_args[node.name]))
            return node
        if isinstance(node, HirVarDecl):
            if node.type_annotation is not None:
                node.type_annotation = self._substitute_type_args(node.type_annotation, type_args)
                node.resolved_type = None
            if node.initializer is not None:
                node.initializer = self._substitute_type_object_exprs(node.initializer, type_args)
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirReturn):
            if node.value is not None:
                node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_type_object_exprs(node.expr, type_args)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_type_object_exprs(node.callee, type_args)
            node.args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.args]
            node.kwargs = {name: self._substitute_type_object_exprs(arg, type_args) for name, arg in node.kwargs.items()}
            node.kw_unpack_args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.kw_unpack_args]
            return node
        if isinstance(node, HirStarArg):
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirKwStarArg):
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_type_object_exprs(node.left, type_args)
            node.right = self._substitute_type_object_exprs(node.right, type_args)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_type_object_exprs(node.operand, type_args)
            return node
        if isinstance(node, HirTernary):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.true_val = self._substitute_type_object_exprs(node.true_val, type_args)
            node.false_val = self._substitute_type_object_exprs(node.false_val, type_args)
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_type_object_exprs(node.obj, type_args)
            return node
        if isinstance(node, HirSubscript):
            node.obj = self._substitute_type_object_exprs(node.obj, type_args)
            node.index = self._substitute_type_object_exprs(node.index, type_args)
            return node
        if isinstance(node, HirSlice):
            if node.start is not None:
                node.start = self._substitute_type_object_exprs(node.start, type_args)
            if node.stop is not None:
                node.stop = self._substitute_type_object_exprs(node.stop, type_args)
            if node.step is not None:
                node.step = self._substitute_type_object_exprs(node.step, type_args)
            return node
        if isinstance(node, (HirRefExpr, HirCrefExpr)):
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            return node
        if isinstance(node, HirCrefLoadExpr):
            node.source = self._substitute_type_object_exprs(node.source, type_args)
            return node
        if isinstance(node, HirVrefExpr):
            node.target_type = self._substitute_type_args(node.target_type, type_args)
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            return node
        if isinstance(node, HirUnsafeCastExpr):
            node.target_type = self._substitute_type_args(node.target_type, type_args)
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirNewExpr):
            node.target_type = self._substitute_type_args(node.target_type, type_args)
            if node.placement is not None:
                node.placement = self._substitute_type_object_exprs(node.placement, type_args)
            node.args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.args]
            node.kwargs = {name: self._substitute_type_object_exprs(arg, type_args) for name, arg in node.kwargs.items()}
            node.kw_unpack_args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.kw_unpack_args]
            return node
        if isinstance(node, HirVariantConsExpr):
            node.variant_type = self._substitute_type_args(node.variant_type, type_args)
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirArrayConsExpr):
            node.element_type = self._substitute_type_args(node.element_type, type_args)
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
            return node
        if isinstance(node, HirListLiteral):
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
            return node
        if isinstance(node, HirTupleLiteral):
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
            return node
        if isinstance(node, HirSetLiteral):
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
            return node
        if isinstance(node, HirDictLiteral):
            node.entries = [
                (
                    self._substitute_type_object_exprs(key, type_args),
                    self._substitute_type_object_exprs(value, type_args),
                )
                for key, value in node.entries
            ]
            return node
        if isinstance(node, HirIf):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.then_body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.then_body]
            node.elif_clauses = [
                (
                    self._substitute_type_object_exprs(cond, type_args),
                    [self._substitute_type_object_exprs(stmt, type_args) for stmt in body],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.else_body]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.body]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_type_object_exprs(node.iterable, type_args)
            node.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.body]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_type_object_exprs(node.subject, type_args)
            for case in node.cases:
                self._substitute_type_object_match_case(case, type_args)
            return node
        return node

    def _substitute_type_object_match_case(self, case, type_args: dict[str, HirType]) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_type_object_exprs(case.pattern_expr, type_args)
        if case.guard is not None:
            case.guard = self._substitute_type_object_exprs(case.guard, type_args)
        case.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in case.body]
        for element in getattr(case, "pattern_elements", []):
            self._substitute_type_object_match_case(element, type_args)
        for field in getattr(case, "pattern_fields", []):
            self._substitute_type_object_match_case(field, type_args)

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
        if isinstance(typ, HirTypeObjectType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._substitute_type_args(member, type_args) for member in typ.members]
            return typ
        return typ
