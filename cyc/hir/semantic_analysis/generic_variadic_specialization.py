"""Variadic function specialization responsibility for generic call inference."""

from __future__ import annotations

import copy
from typing import override

from cyc.hir.declaration_nodes import HirClass, HirFunction, HirParam
from cyc.hir.expression_nodes import (
    HirCall,
    HirExpression,
    HirNameRef,
)
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.semantic_analysis.generated_names import GeneratedNameAllocator
from cyc.hir.semantic_analysis.generic_call_host import GenericCallInferenceMixinBase
from cyc.hir.statement_nodes import HirVarDecl
from cyc.hir.symbol_identity import FunctionCapability, FunctionInstanceKind
from cyc.hir.type_nodes import HirGenericClassType, HirType, HirUnresolvedType

__all__: list[str] = ["VariadicSpecializationMixin"]


class VariadicSpecializationMixin(GenericCallInferenceMixinBase):
    """Encapsulate specialization and substitution rules for the variadic_rewrite phase."""

    def _function_has_varargs(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool:
        params = (
            func.params[1:]
            if skip_self and func.params and func.params[0].name == "self"
            else func.params
        )
        return any(param.is_args for param in params)

    def _function_has_kwargs(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool:
        params = (
            func.params[1:]
            if skip_self and func.params and func.params[0].name == "self"
            else func.params
        )
        return any(param.is_kwargs for param in params)

    def _monomorphize_varargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        _ = call_expr
        kwargs = kwargs if kwargs is not None else {}
        param_offset = (
            1 if skip_self and func.params and func.params[0].name == "self" else 0
        )
        vararg_index = next(
            (
                i
                for i, param in enumerate(
                    func.params[param_offset:], start=param_offset
                )
                if param.is_args
            ),
            None,
        )
        if vararg_index is None:
            return None
        kwarg_template = next(
            (param for param in func.params[param_offset:] if param.is_kwargs), None
        )

        call_vararg_start = max(0, vararg_index - param_offset)
        fixed_prefix = func.params[:vararg_index]
        vararg_template = func.params[vararg_index]
        post_params = [
            param for param in func.params[vararg_index + 1 :] if not param.is_kwargs
        ]
        vararg_args = list(args[call_vararg_start:])
        post_defaults = {
            param.name: self._clone_vararg_replacement(param.default)
            for param in post_params
            if param.default is not None
        }
        remaining_kwargs = dict(kwargs)
        consumed_post_kwargs: list[str] = []
        for name, value in kwargs.items():
            if name in post_defaults:
                post_defaults[name] = self._clone_vararg_replacement(value)
                _ = remaining_kwargs.pop(name, None)
                consumed_post_kwargs.append(name)
            elif any(param.name == name for param in fixed_prefix[param_offset:]):
                _ = remaining_kwargs.pop(name, None)
            elif kwarg_template is None:
                raise self._type_error_cls(
                    f"Unknown keyword argument {name} for {func.name}"
                )

        arg_types: list[HirType] = []
        for arg in vararg_args:
            arg_type = arg.resolved_type
            if arg_type is None:
                raise self._type_error_cls(
                    f"Cannot infer type for *{vararg_template.name} argument"
                )
            arg_types.append(self._resolve_type(arg_type))
        type_key = "_".join(self._type_key(typ) for typ in arg_types) or "empty"
        kw_key = "_".join(
            f"{name}_{self._expr_key(value)}" for name, value in sorted(kwargs.items())
        )
        key = f"{func.name}__va_{len(vararg_args)}_{type_key}" + (
            f"__kw_{kw_key}" if kw_key else ""
        )

        existing = next(
            (item for item in self._mono_instances if item.name == key), None
        )
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next(
                (
                    item
                    for item in owner_class.members
                    if isinstance(item, HirFunction) and item.name == key
                ),
                None,
            )
            if existing is not None:
                return existing

        allocator = GeneratedNameAllocator(func, kwargs)
        generated_params = [
            HirParam(
                name=allocator.allocate(f"_{vararg_template.name}_{index}"),
                type_annotation=copy.deepcopy(arg_type),
            )
            for index, arg_type in enumerate(arg_types)
        ]
        kw_replacements: dict[str, HirExpression] = {}
        kw_params: list[HirParam] = []
        if kwarg_template is not None:
            kw_replacements, kw_params = self._kwargs_replacements(
                func, kwarg_template, remaining_kwargs, allocator
            )
        for param in generated_params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param.declaration = decl
        instance = copy.deepcopy(func)
        instance.name = key
        instance.symbol_identity.instance_kind = FunctionInstanceKind.VARARGS
        if func.symbol_identity.source_name == "print":
            instance.symbol_identity.add(FunctionCapability.VARIADIC_PRINT)
            instance.symbol_identity.grounding_module = "print"
        instance.params = copy.deepcopy(fixed_prefix) + generated_params
        instance.generic_params = []
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.VARARGS,
            template=func,
        )
        self._clear_inferred_function(instance)
        instance.body = self._rewrite_varargs_body(
            instance.body,
            vararg_template.name,
            generated_params,
            post_defaults,
            func.name,
        )
        for name in consumed_post_kwargs:
            _ = kwargs.pop(name, None)
        if kwarg_template is not None:
            self._rewrite_call_kwargs_for_generated_params(kwargs, kw_replacements)
            instance.params.extend(kw_params)
            instance.body = [
                self._substitute_kwargs_access(
                    stmt, kwarg_template.name, kw_replacements
                )
                for stmt in instance.body
            ]
        instance.scope = None
        for param in instance.params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param.declaration = decl
        self._rebind_varargs_instance_locals(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance

    def _monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        _ = args
        kwargs = kwargs if kwargs is not None else {}
        param_offset = (
            1 if skip_self and func.params and func.params[0].name == "self" else 0
        )
        kwarg_template = next(
            (param for param in func.params[param_offset:] if param.is_kwargs), None
        )
        if kwarg_template is None:
            return None
        if any(param.is_args for param in func.params[param_offset:]):
            return None
        fixed_params = [param for param in func.params if not param.is_kwargs]
        known_names = {param.name for param in fixed_params[param_offset:]}
        catchall_kwargs = {
            name: value for name, value in kwargs.items() if name not in known_names
        }
        runtime_sources = (
            [] if call_expr is None else list(call_expr.runtime_kwarg_sources)
        )
        kw_key_parts = [
            f"{name}_{self._expr_key(value)}"
            for name, value in sorted(catchall_kwargs.items())
        ]
        kw_key_parts.extend(
            f"rt_{self._expr_key(source)}" for source in runtime_sources
        )
        kw_key = "_".join(kw_key_parts) or "empty"
        key = f"{func.name}__kw_{kw_key}"
        existing = next(
            (item for item in self._mono_instances if item.name == key), None
        )
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next(
                (
                    item
                    for item in owner_class.members
                    if isinstance(item, HirFunction) and item.name == key
                ),
                None,
            )
            if existing is not None:
                return existing

        instance = copy.deepcopy(func)
        instance.name = key
        instance.params = copy.deepcopy(fixed_params)
        instance.generic_params = []
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.KWARGS,
            template=func,
        )
        allocator = GeneratedNameAllocator(func, kwargs)
        kw_replacements, kw_params = self._kwargs_replacements(
            func, kwarg_template, catchall_kwargs, allocator
        )
        self._rewrite_call_kwargs_for_generated_params(kwargs, kw_replacements)
        if call_expr is not None and call_expr.source_entries:
            rename_map = {
                original: replacement.name
                for original, replacement in kw_replacements.items()
                if isinstance(replacement, HirNameRef)
            }
            for entry in call_expr.source_entries:
                if entry.kind == "kw" and entry.keyword in rename_map:
                    entry.keyword = rename_map[entry.keyword]
        runtime_param = self._runtime_kwargs_param(
            kwarg_template, runtime_sources, allocator
        )
        if runtime_param is not None:
            kw_params.append(runtime_param)
            self._rewrite_call_runtime_kwargs_for_generated_param(
                kwargs, runtime_sources[0], runtime_param
            )

        instance.params.extend(kw_params)
        self._clear_inferred_function(instance)
        runtime_replacement = self._runtime_kwargs_replacement(runtime_param)
        instance.body = [
            self._substitute_kwargs_access(
                copy.deepcopy(stmt),
                kwarg_template.name,
                kw_replacements,
                runtime_replacement,
            )
            for stmt in instance.body
        ]
        instance.scope = None
        for param in instance.params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param.declaration = decl
        self._rebind_varargs_instance_locals(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance

    @override
    def _kwargs_replacements(
        self,
        func: HirFunction,
        kwarg_template: HirParam,
        kwargs: dict[str, HirExpression],
        allocator: GeneratedNameAllocator,
    ) -> tuple[dict[str, HirExpression], list[HirParam]]:
        if kwarg_template.type_annotation is None:
            raise self._type_error_cls(
                f"**{kwarg_template.name} requires a value type annotation"
            )
        value_type = self._resolve_type(kwarg_template.type_annotation)
        replacements: dict[str, HirExpression] = {}
        generated_params: list[HirParam] = []
        for name, value in sorted(kwargs.items()):
            if value.resolved_type is None:
                raise self._type_error_cls(
                    f"Cannot infer type for **{kwarg_template.name} keyword {name}"
                )
            self._check_assignable(value_type, value.resolved_type)
            param_name = allocator.allocate(f"_{kwarg_template.name}_{name}")
            param = HirParam(name=param_name, type_annotation=copy.deepcopy(value_type))
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param.declaration = decl
            generated_params.append(param)
            replacement = HirNameRef(name=param.name, resolved_def=decl)
            replacement.resolved_type = param.type_annotation
            replacements[name] = replacement
        return replacements, generated_params

    @override
    def _runtime_kwargs_param(
        self,
        kwarg_template: HirParam,
        runtime_sources: list[HirExpression],
        allocator: GeneratedNameAllocator,
    ) -> HirParam | None:
        if not runtime_sources:
            return None
        if len(runtime_sources) != 1:
            raise self._type_error_cls(
                "runtime **dict unpacking into **kwargs currently supports one runtime dict source"
            )
        value_annotation = kwarg_template.type_annotation
        if value_annotation is None:
            raise self._type_error_cls(
                "runtime **kwargs parameter requires a value type"
            )
        value_type = self._resolve_type(value_annotation)
        dict_type = self._resolve_type(
            HirGenericClassType(
                name="dict",
                type_args=[
                    HirUnresolvedType(name="str"),
                    copy.deepcopy(value_type),
                ],
            )
        )
        param = HirParam(
            name=allocator.allocate(f"_{kwarg_template.name}_runtime_dict"),
            type_annotation=dict_type,
        )
        decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
        decl.resolved_type = param.type_annotation
        param.declaration = decl
        return param

    @override
    def _runtime_kwargs_replacement(
        self,
        param: HirParam | None,
    ) -> HirNameRef | None:
        if param is None:
            return None
        replacement = HirNameRef(name=param.name, resolved_def=param.declaration)
        replacement.resolved_type = param.type_annotation
        return replacement

    @override
    def _rewrite_call_kwargs_for_generated_params(
        self,
        kwargs: dict[str, HirExpression],
        replacements: dict[str, HirExpression],
    ) -> None:
        entries: list[tuple[str, HirExpression]] = []
        for original, replacement in replacements.items():
            if not isinstance(replacement, HirNameRef):
                raise TypeError("生成的关键字形参必须为名称引用")
            if original in kwargs:
                entries.append((replacement.name, kwargs.pop(original)))
        kwargs.update(entries)

    @override
    def _rewrite_call_runtime_kwargs_for_generated_param(
        self,
        kwargs: dict[str, HirExpression],
        runtime_source: HirExpression,
        generated_param: HirParam,
    ) -> None:
        kwargs[generated_param.name] = runtime_source
