"""Call resolution helpers for HIR type inference."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAttr,
    HirArrayType,
    HirCall,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirGenericParam,
    HirIListType,
    HirListLiteral,
    HirListType,
    HirModule,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirRefExpr,
    HirRefType,
    HirSetType,
    HirType,
    HirTupleType,
    HirUnresolvedType,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_resolution import (
    lookup_method_overloads,
    lookup_module_decl,
    resolve_call_overload,
)
from cyc.hir.semantic_analysis.generic_calls import GenericCallInferenceMixin
from cyc.hir.semantic_analysis.inference_state import InferenceStateResetMixin


class CallInferenceMixin(GenericCallInferenceMixin, InferenceStateResetMixin):
    """Resolve calls, complete arguments, and build monomorphized instances."""

    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        scope = getattr(expr, "scope", None) or getattr(expr.callee, "scope", None)
        if scope is None:
            return None
        name = expr.callee.name
        overloads = scope.lookup_overloads(name)
        if overloads is None:
            return None
        return resolve_call_overload(
            overloads,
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
        self, module, expr: HirCall, fallback: HirFunction
    ) -> HirFunction:
        scope = getattr(module, "scope", None)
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
            overloads,
            f"{module.name}.{expr.callee.name}",
            expr,
            resolve_type=self._resolve_type,
            check_assignable=self._check_explicit_numeric_conversion_assignable,
            error_type=self._type_error_cls,
        )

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
        return getattr(cls, "_method_defs", {}).get(method_name)

    def _check_call_kwargs(self, func: HirFunction, call: HirCall):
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
                self._check_explicit_numeric_conversion_assignable(
                    param_type, coerced.resolved_type
                )

    def _coerce_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ):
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

    def _complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ):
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
            name = sorted(unexpected)[0]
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

    def _check_interface_call_args_closed_abi(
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
            if (
                param.type_annotation is None
                or getattr(arg, "resolved_type", None) is None
            ):
                continue
            expected = self._resolve_type(param.type_annotation)
            actual = self._resolve_type(arg.resolved_type)
            reason = self._closed_interface_value_mismatch(expected, actual)
            if reason is not None:
                source_name = func.source_name or func.name
                raise self._type_error_cls(
                    f"{self._interface_callable_label(func)} {source_name} parameter {param.name} has closed ABI type {expected}; "
                    f"cannot pass {actual}: {reason}"
                )
            if isinstance(expected, HirVariantType) and (
                isinstance(arg, HirVariantConsExpr)
                or not isinstance(actual, HirVariantType)
            ):
                call.args[index] = self._box_closed_interface_variant_expr(
                    expected, arg
                )

    def _coerce_closed_interface_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        if not param.type_annotation or not arg.resolved_type:
            return arg
        param_type = self._resolve_type(
            getattr(param, "_surface_type_annotation", None) or param.type_annotation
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
        protocol_type = getattr(param, "_protocol_annotation", None)
        if protocol_type is not None:
            arg = self._coerce_protocol_value(protocol_type, arg)
            param_type = self._resolve_type(param.type_annotation)

        if isinstance(param_type, HirVariantType):
            reason = self._closed_interface_value_mismatch(
                param_type, arg.resolved_type
            )
            if reason is not None:
                self._raise_closed_interface_arg_error(
                    source_label,
                    source_name,
                    param,
                    param_type,
                    arg.resolved_type,
                    reason,
                )
            if isinstance(arg, HirVariantConsExpr) or not isinstance(
                self._resolve_type(arg.resolved_type), HirVariantType
            ):
                arg = self._box_closed_interface_variant_expr(param_type, arg)
        else:
            arg = self._coerce_argument_expr(arg, param_type)
            reason = self._closed_interface_value_mismatch(
                param_type, arg.resolved_type
            )
            if reason is not None:
                self._raise_closed_interface_arg_error(
                    source_label,
                    source_name,
                    param,
                    param_type,
                    arg.resolved_type,
                    reason,
                )

        self._check_function_value_runtime_escape(param_type, arg, context="argument")
        self._check_explicit_numeric_conversion_assignable(
            param_type, arg.resolved_type
        )
        return arg

    def _raise_closed_interface_arg_error(
        self,
        source_label: str,
        source_name: str,
        param: HirParam,
        expected: HirType,
        actual: HirType,
        reason: str,
    ) -> None:
        raise self._type_error_cls(
            f"{source_label} {source_name} parameter {param.name} has closed ABI type {expected}; "
            f"cannot pass {actual}: {reason}"
        )

    def _interface_callable_label(self, func: HirFunction | None) -> str:
        if (
            func is not None
            and getattr(func, "_interface_context", None) == "module function"
        ):
            return "Interface function"
        return "Interface method"

    def _box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        arg = self._box_variant_expr(expected, arg)
        selected_index = self._select_closed_interface_variant_member(
            expected, arg.value.resolved_type
        )
        if selected_index is None:
            return arg
        arg.selected_index = selected_index
        self._coerce_selected_ref_like_variant_member(arg)
        return arg

    def _select_closed_interface_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        value_type = self._resolve_type(value_type)
        for index, member in enumerate(variant_type.members):
            member = self._resolve_type(member)
            if self._is_class_value_type(member) and self._is_class_value_type(
                value_type
            ):
                if member.name == value_type.name:
                    return index
                continue
            try:
                self._check_assignable(member, value_type)
            except self._type_error_cls:
                continue
            if self._closed_interface_value_mismatch(member, value_type) is None:
                return index
        return None

    def _is_class_value_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name in getattr(
            self, "_classes", {}
        )

    def _closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        expected = self._resolve_type(expected)
        actual = self._resolve_type(actual)
        if isinstance(expected, HirConstType):
            return self._closed_interface_value_mismatch(expected.inner, actual)
        if isinstance(actual, HirConstType):
            return self._closed_interface_value_mismatch(expected, actual.inner)
        if isinstance(expected, HirUnresolvedType) and expected.name in getattr(
            self, "_classes", {}
        ):
            if isinstance(actual, HirUnresolvedType) and actual.name in getattr(
                self, "_classes", {}
            ):
                if expected.name != actual.name:
                    return "by-value class interface parameters require exact class storage; use vref/ref/cref or variant for derived values"
            return None
        if isinstance(expected, (HirRefType, HirCrefType, HirVrefType, HirFuncType)):
            return None
        if isinstance(expected, (HirListType, HirIListType)) and isinstance(
            actual, (HirListType, HirIListType)
        ):
            if isinstance(actual.inner, HirUnresolvedType) and actual.inner.name == "?":
                return None
            return self._closed_interface_value_mismatch(expected.inner, actual.inner)
        if isinstance(expected, HirSetType) and isinstance(actual, HirSetType):
            if isinstance(actual.inner, HirUnresolvedType) and actual.inner.name == "?":
                return None
            return self._closed_interface_value_mismatch(expected.inner, actual.inner)
        if isinstance(expected, HirDictType) and isinstance(actual, HirDictType):
            if isinstance(actual.key, HirUnresolvedType) and actual.key.name == "?":
                return None
            key_reason = self._closed_interface_value_mismatch(expected.key, actual.key)
            if key_reason is not None:
                return key_reason
            return self._closed_interface_value_mismatch(expected.value, actual.value)
        if isinstance(expected, HirTupleType) and isinstance(actual, HirTupleType):
            if len(expected.elements) != len(actual.elements):
                return None
            for expected_element, actual_element in zip(
                expected.elements, actual.elements
            ):
                reason = self._closed_interface_value_mismatch(
                    expected_element, actual_element
                )
                if reason is not None:
                    return reason
            return None
        if isinstance(expected, HirArrayType) and isinstance(actual, HirArrayType):
            return self._closed_interface_value_mismatch(expected.inner, actual.inner)
        if isinstance(expected, HirVariantType):
            if isinstance(actual, HirVariantType):
                if len(expected.members) != len(actual.members):
                    return None
                for expected_member, actual_member in zip(
                    expected.members, actual.members
                ):
                    reason = self._closed_interface_value_mismatch(
                        expected_member, actual_member
                    )
                    if reason is not None:
                        return reason
                return None
            for member in expected.members:
                try:
                    self._check_assignable(member, actual)
                except self._type_error_cls:
                    continue
                if self._closed_interface_value_mismatch(member, actual) is None:
                    return None
            return "variant interface parameters require the selected member to have exact closed storage"
        return None

    def _callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        params = func.params[param_offset:]
        captured_names = [
            captured.name for captured in getattr(func, "captured_vars", [])
        ]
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

    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        if param.type_annotation and arg.resolved_type:
            param_type = self._resolve_type(
                getattr(param, "_surface_type_annotation", None)
                or param.type_annotation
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
            protocol_type = getattr(param, "_protocol_annotation", None)
            if protocol_type is not None:
                arg = self._coerce_protocol_value(protocol_type, arg)
                param_type = self._resolve_type(param.type_annotation)
            arg = self._coerce_argument_expr(arg, param_type)
            self._check_function_value_runtime_escape(
                param_type, arg, context="argument"
            )
            self._check_explicit_numeric_conversion_assignable(
                param_type, arg.resolved_type
            )
        return arg

    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if isinstance(expected_type, HirIListType):
            list_type = HirListType(inner=expected_type.inner)
            if isinstance(expr, HirListLiteral):
                return self._infer_storage_expr(expr, list_type)
            raise self._type_error_cls("ilist[T] parameter expects a list literal")
        if self._is_protocol_type(expected_type):
            return self._coerce_protocol_value(expected_type, expr)
        if isinstance(expected_type, HirCrefType):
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
