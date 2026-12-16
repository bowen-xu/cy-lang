"""Call resolution helpers for HIR type inference."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

from cyc.hir.call_resolution import (
    lookup_method_overloads,
    lookup_module_decl,
    resolve_call_overload,
)
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirGenericParam,
    HirListLiteral,
    HirModule,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSlice,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVariantConsExpr,
    PrimitiveKind,
)
from cyc.hir.overloader import Overloads
from cyc.hir.semantic_analysis.generic_calls import GenericCallInferenceMixin
from cyc.hir.semantic_analysis.inference_state import InferenceStateResetMixin
from cyc.hir.type_identity import std_container_type_args

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.call_host import CallInferenceHost

    _CallInferenceHostBase = CallInferenceHost
else:

    class _CallInferenceHostBase:
        pass

__all__: list[str] = ["CallInferenceMixin"]


class CallInferenceMixin(
    _CallInferenceHostBase, GenericCallInferenceMixin, InferenceStateResetMixin
):
    """Resolve calls, complete arguments, and build monomorphized instances."""

    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        scope = expr.scope or expr.callee.scope
        if scope is None:
            return None
        name = expr.callee.name
        overloads = scope.lookup_overloads(name)
        if overloads is None:
            return None
        return resolve_call_overload(
            cast(Overloads, cast(object, overloads)),
            name,
            expr,
            resolve_type=self._resolve_type,
            check_assignable=self._check_explicit_numeric_conversion_assignable,
            error_type=self._type_error_cls,
        )

    def _resolve_module_attr_call(self, expr: HirCall) -> bool:
        if not isinstance(expr.callee, HirAttr):
            return False
        obj = expr.callee.obj
        if not isinstance(obj, HirNameRef) or not isinstance(
            obj.resolved_def, HirModule
        ):
            return False
        target = lookup_module_decl(obj.resolved_def, expr.callee.name)
        if not isinstance(target, HirFunction):
            raise self._type_error_cls(
                f"Undefined function: {obj.name}.{expr.callee.name}"
            )

        selected = self._resolve_module_function_call(obj.resolved_def, expr, target)
        if self._function_has_varargs(selected):
            selected = (
                self._monomorphize_varargs(selected, expr.args, expr.kwargs) or selected
            )
            self._infer_function(selected)
        if self._function_has_kwargs(selected):
            selected = (
                self._monomorphize_kwargs(
                    selected, expr.args, expr.kwargs, call_expr=expr
                )
                or selected
            )
            self._infer_function(selected)
        if self._function_has_duck_params(selected):
            selected = (
                self._monomorphize_duck_params(selected, expr.args, expr.kwargs)
                or selected
            )
            self._infer_function(selected)
        if self._function_has_union_params(selected):
            selected = (
                self._monomorphize_union_params(selected, expr.args, expr.kwargs)
                or selected
            )
            self._infer_function(selected)
        expr.resolved_func = selected
        return_type = self._function_effective_return_type(selected)
        expr.resolved_type = (
            self._resolve_type(return_type)
            if return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._complete_and_coerce_call_args(expr, selected)
        self._check_destructor_call_boundary(selected)
        return True

    def _resolve_module_function_call(
        self, module: HirModule, expr: HirCall, fallback: HirFunction
    ) -> HirFunction:
        if not isinstance(expr.callee, HirAttr):
            return fallback
        scope = module.scope
        if scope is None:
            return fallback
        overloads = scope.lookup_overloads(expr.callee.name)
        if overloads is None:
            return fallback
        runtime_kw_target = self._runtime_kw_unpack_overload_target(
            expr,
            overloads,
            f"{module.name}.{expr.callee.name}",
        )
        if runtime_kw_target is not None:
            self._expand_runtime_kw_star_call_args_for_function(expr, runtime_kw_target)
        return resolve_call_overload(
            cast(Overloads, cast(object, overloads)),
            f"{module.name}.{expr.callee.name}",
            expr,
            resolve_type=self._resolve_type,
            check_assignable=self._check_explicit_numeric_conversion_assignable,
            error_type=self._type_error_cls,
        )

    @override
    def _resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        overloads = lookup_method_overloads(cls, method_name, self._classes)
        if overloads:
            return resolve_call_overload(
                overloads,
                f"{cls.name}.{method_name}",
                call,
                resolve_type=self._resolve_type,
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                skip_self=True,
                error_type=self._type_error_cls,
            )
        return cls.method_definitions.get(method_name)

    def _check_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        if not call.kwargs:
            return
        params = {
            p.name: p
            for p in self._callable_params(func)
            if not p.is_args and not p.is_kwargs
        }
        for name, value in call.kwargs.items():
            param = params.get(name)
            if param is None:
                raise self._type_error_cls(
                    f"Unknown keyword argument {name} for {func.name}"
                )
            if param.type_annotation and value.resolved_type:
                param_type = self._resolve_type(param.type_annotation)
                coerced = self._coerce_argument_expr(value, param_type)
                call.kwargs[name] = coerced
                if coerced.resolved_type is None:
                    raise self._type_error_cls(
                        f"Argument {name} has no resolved type"
                    )
                self._check_explicit_numeric_conversion_assignable(
                    param_type, coerced.resolved_type
                )

    @override
    def _coerce_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        param_offset = (
            1 if skip_self and func.params and func.params[0].name == "self" else 0
        )
        params = [
            p
            for p in self._callable_params(func, param_offset=param_offset)
            if not p.is_args and not p.is_kwargs
        ]
        for index, (param, arg) in enumerate(zip(params, call.args)):
            if param.type_annotation and arg.resolved_type:
                param_type = self._resolve_type(param.type_annotation)
                call.args[index] = self._coerce_argument_expr(arg, param_type)

    @override
    def _complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        param_offset = (
            1 if skip_self and func.params and func.params[0].name == "self" else 0
        )
        params = [
            p
            for p in self._callable_params(func, param_offset=param_offset)
            if not p.is_args and not p.is_kwargs
        ]
        generic_params = func.generic_params
        if len(call.args) > len(params):
            return

        completed: list[HirExpression] = []
        used_kwargs: set[str] = set()
        source_name = func.source_name or func.name
        source_label = self._interface_callable_label(func)
        for index, arg in enumerate(call.args):
            param = params[index]
            if param.name in call.kwargs:
                raise self._type_error_cls(
                    f"Argument {param.name} passed both positionally and by keyword"
                )
            completed.append(
                self._coerce_call_arg_for_param(
                    arg,
                    param,
                    generic_params=generic_params,
                    closed_interface=closed_interface,
                    source_name=source_name,
                    source_label=source_label,
                )
            )

        for param in params[len(call.args) :]:
            if param.name in call.kwargs:
                completed.append(
                    self._coerce_call_arg_for_param(
                        call.kwargs[param.name],
                        param,
                        generic_params=generic_params,
                        closed_interface=closed_interface,
                        source_name=source_name,
                        source_label=source_label,
                    )
                )
                used_kwargs.add(param.name)
            elif param.default is not None:
                completed.append(
                    self._coerce_call_arg_for_param(
                        param.default,
                        param,
                        generic_params=generic_params,
                        closed_interface=closed_interface,
                        source_name=source_name,
                        source_label=source_label,
                    )
                )
            else:
                break

        unexpected = set(call.kwargs) - used_kwargs
        if unexpected:
            name = min(unexpected)
            if name not in {param.name for param in params}:
                raise self._type_error_cls(
                    f"Unknown keyword argument {name} for {func.name}"
                )

        call.args = completed
        call.kwargs = {}

    def _coerce_call_arg_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None,
        closed_interface: bool,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        if closed_interface:
            return self._coerce_closed_interface_argument_for_param(
                arg,
                param,
                generic_params=generic_params,
                source_name=source_name,
                source_label=source_label,
            )
        return self._coerce_argument_for_param(
            arg, param, generic_params=generic_params
        )


    def _callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        params = func.params[param_offset:]
        captured_names = [captured.name for captured in func.captured_vars]
        strip_count = 0
        while (
            strip_count < len(params)
            and strip_count < len(captured_names)
            and params[-1 - strip_count].name == captured_names[-1 - strip_count]
        ):
            strip_count += 1
        if strip_count:
            return params[:-strip_count]
        return params

    @override
    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        if param.type_annotation and arg.resolved_type:
            param_type = self._resolve_type(
                param.surface_type_annotation or param.type_annotation
            )
            generic_params = (
                generic_params
                if generic_params is not None
                else self._current_generic_params
            )
            if isinstance(param_type, HirUnresolvedType) and any(
                generic.name == param_type.name for generic in generic_params
            ):
                return arg
            protocol_type = param.protocol_annotation
            if protocol_type is not None:
                arg = self._coerce_protocol_value(protocol_type, arg)
                param_type = self._resolve_type(param.type_annotation)
            allow_rvalue_cref = (
                param.provenance.is_std_prelude
                or param.provenance.origin_module_name == "std"
            )
            is_addressable_lvalue = isinstance(arg, (HirNameRef, HirAttr)) or (
                isinstance(arg, HirSubscript)
                and not isinstance(arg.index, HirSlice)
                and not (
                    isinstance(self._resolve_type(arg.index.resolved_type), HirUnresolvedType)
                    and cast(HirUnresolvedType, self._resolve_type(arg.index.resolved_type)).name == "slice"
                )
            )
            if param.literal_list_only:
                if not isinstance(arg, HirListLiteral):
                    raise self._type_error_cls("ilist[T] parameter expects a list literal")
                expected_list_type = (
                    param_type.inner
                    if isinstance(param_type, HirCrefType)
                    else param_type
                )
                arg = self._infer_storage_expr(arg, expected_list_type)
                check_param_type: HirType = expected_list_type
            elif (
                allow_rvalue_cref
                and isinstance(param_type, HirCrefType)
                and not isinstance(self._resolve_type(arg.resolved_type), HirCrefType)
                and not is_addressable_lvalue
            ):
                arg = self._coerce_argument_expr(arg, param_type.inner)
                check_param_type = param_type.inner
            else:
                arg = self._coerce_argument_expr(arg, param_type)
                check_param_type = param_type
            self._check_function_value_runtime_escape(
                check_param_type, arg, context="argument"
            )
            if arg.resolved_type is None:
                raise self._type_error_cls(
                    f"Argument for {param.name} has no resolved type"
                )
            self._check_explicit_numeric_conversion_assignable(
                check_param_type, arg.resolved_type
            )
        return arg

    @override
    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if (
            isinstance(expr, HirListLiteral)
            and std_container_type_args(expected_type, self._classes, "list") is not None
        ):
            return self._infer_storage_expr(expr, expected_type)
        if (
            isinstance(expr, HirDictLiteral)
            and std_container_type_args(expected_type, self._classes, "dict") is not None
        ):
            return self._infer_storage_expr(expr, expected_type)
        if (
            isinstance(expr, HirSetLiteral)
            and std_container_type_args(expected_type, self._classes, "set") is not None
        ):
            return self._infer_storage_expr(expr, expected_type)
        if self._is_protocol_type(expected_type):
            return self._coerce_protocol_value(expected_type, expr)
        if isinstance(expected_type, HirCrefType):
            if (
                isinstance(expr, HirListLiteral)
                and std_container_type_args(expected_type.inner, self._classes, "list")
                is not None
            ) or (
                isinstance(expr, HirDictLiteral)
                and std_container_type_args(expected_type.inner, self._classes, "dict")
                is not None
            ) or (
                isinstance(expr, HirSetLiteral)
                and std_container_type_args(expected_type.inner, self._classes, "set")
                is not None
            ):
                expr = self._infer_storage_expr(expr, expected_type.inner)
            return self._bind_cref_argument(expr, expected_type)
        expr = self._coerce_type_object_value(expr, expected_type)
        expr = self._coerce_cref_rvalue(expr, expected_type)
        if isinstance(expr, HirRefExpr) and isinstance(expected_type, HirRefType):
            expr.expected_reference_type = expected_type
        if self._is_variant_target(expected_type) and not isinstance(
            expr, HirVariantConsExpr
        ):
            return self._box_variant_expr(expected_type, expr)
        return expr
