"""Call target resolution for names, functions, and type-objects."""

from __future__ import annotations

from typing import override

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.class_layout import is_interface_only_class
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.metadata import HirTypeObjectConstructorCase
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirNameRef,
    HirNode,
    HirPrimitiveType,
    HirProtocol,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_contract import BUILTIN_CALL_NAMES
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallTargetResolutionMixin"]


class CallTargetResolutionMixin(CallExpressionInferenceMixinBase):
    """Resolve call targets for names, function values, and type-objects."""

    @override
    def _infer_name_call_expr(self, expr: HirCall) -> None:
        if not isinstance(expr.callee, HirNameRef):
            raise TypeError("name call inference requires a name callee")
        target = expr.callee.resolved_def
        if self._infer_builtin_name_call(expr):
            return
        if (
            isinstance(target, HirVarDecl)
            and target.function_alias_target is not None
            and not (
                target.type_annotation is not None
                and isinstance(self._resolve_type(target.type_annotation), HirFuncType)
            )
        ):
            target = target.function_alias_target
        if isinstance(target, HirVarDecl) and isinstance(
            target.class_alias_target,
            HirClass,
        ):
            target = target.class_alias_target
            expr.callee.resolved_def = target
        if isinstance(target, HirFunction):
            if (
                target.is_local_function
                and expr.callee.scope is not None
                and expr.callee.scope.binding_scope().symbols.get(expr.callee.name)
                is target
                and expr.callee.name not in self._assigned
            ):
                raise self._type_error_cls(
                    f"Local function used before definition: {expr.callee.name}"
                )
            self._infer_function_call_expr(expr, target)
        elif isinstance(target, HirClass):
            if target.generic_params:
                target = self._generic_class_instance_for_type(
                    HirGenericClassType(name=target.name, type_args=[]),
                    target=target,
                )
                expr.callee.resolved_def = target
            self._infer_constructor_call_expr(expr, target)
        elif isinstance(target, HirVarDecl):
            type_object_class = self._type_object_constructor_class(target)
            if type_object_class is not None:
                expr.type_object_constructor_class = type_object_class
                self._infer_constructor_call_expr(expr, type_object_class)
            else:
                target_type = self._resolve_type(target.resolved_type)
                if isinstance(target_type, HirFuncType):
                    self._infer_function_value_call_expr(expr, target_type)
        elif (
            target is None
            and expr.callee.name not in BUILTIN_CALL_NAMES
            and expr.callee.name not in BUILTIN_EXCEPTIONS
            and not self._grounding.is_function(expr.callee.name)
        ):
            raise self._type_error_cls(f"Undefined function: {expr.callee.name}")

    @override
    def _type_object_constructor_class(self, target: HirVarDecl) -> HirClass | None:
        target_type = self._resolve_type(target.resolved_type)
        return self._type_object_type_constructor_class(target_type)

    @override
    def _type_object_expr_constructor_class(
        self, expr: HirExpression
    ) -> HirClass | None:
        target_type = self._resolve_type(expr.resolved_type)
        return self._type_object_type_constructor_class(target_type)

    def _type_object_type_constructor_class(
        self, target_type: HirType | None
    ) -> HirClass | None:
        if not isinstance(target_type, HirTypeObjectType):
            return None
        inner = self._resolve_type(target_type.inner)
        if isinstance(inner, HirUnresolvedType):
            return self._classes.get(inner.name)
        return None

    def _type_object_expr_interface_class(self, expr: HirExpression) -> HirClass | None:
        if isinstance(expr, HirNameRef) and expr.generic_type_object_type is None:
            resolved = expr.resolved_def
            if isinstance(resolved, (HirClass, HirProtocol)):
                return None
            if isinstance(resolved, HirVarDecl) and isinstance(
                resolved.class_alias_target,
                HirClass,
            ):
                return None
        target_type = self._resolve_type(expr.resolved_type)
        if not isinstance(target_type, HirTypeObjectType):
            return None
        inner = self._resolve_type(target_type.inner)
        if not isinstance(inner, HirUnresolvedType):
            return None
        cls = self._classes.get(inner.name)
        if cls is not None and self._class_type_object_needs_witness_table(cls):
            return cls
        return None

    @override
    def _class_type_object_needs_witness_table(self, cls: HirClass) -> bool:
        if cls.is_hard_protocol:
            return True
        for member in cls.members:
            if isinstance(member, HirAssociatedTypeDecl):
                return True
            if isinstance(member, HirFunction) and member.is_interface_abi:
                return True
        return False

    @override
    def _variant_type_object_constructor_cases(
        self,
        expr: HirCall,
    ) -> (
        tuple[HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression], ...] | None
    ):
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if not isinstance(callee_type, HirVariantType):
            return None

        result_members: list[HirType] = []
        pending_cases: list[
            tuple[
                int,
                HirClass,
                HirFunction | None,
                tuple[HirExpression, ...],
                dict[str, HirExpression],
            ]
        ] = []
        for type_object_index, member in enumerate(callee_type.members):
            member = self._resolve_type(member)
            target_class = self._type_object_type_constructor_class(member)
            if target_class is None:
                return None
            fake_call = HirCall(
                callee=HirNameRef(name=target_class.name, resolved_def=target_class),
                args=list(expr.args),
                kwargs=dict(expr.kwargs),
            )
            ctor = self._resolve_constructor(target_class, target_class.name, fake_call)
            if ctor:
                self._check_destructor_call_boundary(ctor)
            elif fake_call.args or fake_call.kwargs:
                raise self._type_error_cls(
                    f"{target_class.name} has no __init__ accepting arguments"
                )
            result_type = HirUnresolvedType(name=target_class.name)
            result_members.append(result_type)
            pending_cases.append(
                (
                    type_object_index,
                    target_class,
                    ctor,
                    tuple(fake_call.args),
                    dict(fake_call.kwargs),
                )
            )

        if not pending_cases:
            return None

        result_variant_type = HirVariantType(members=result_members)
        cases: list[HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression]] = []
        for pending_case, result_type in zip(
            pending_cases, result_members, strict=True
        ):
            result_index = self._select_variant_member(result_variant_type, result_type)
            if result_index is None:
                raise self._type_error_cls(
                    f"Cannot construct {result_variant_type} from {result_type}"
                )
            type_object_index, target_class, ctor, args, kwargs = pending_case
            cases.append(
                HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression](
                    class_definition=target_class,
                    constructor=ctor,
                    arguments=args,
                    keyword_arguments=kwargs,
                    result_index=result_index,
                    result_variant_type=result_variant_type,
                    type_object_index=type_object_index,
                )
            )
        return tuple(cases)

    @override
    def _interface_type_object_constructor_cases(
        self,
        expr: HirCall,
    ) -> (
        tuple[HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression], ...] | None
    ):
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if not isinstance(callee_type, HirTypeObjectType):
            return None
        if isinstance(expr.callee, HirNameRef):
            resolved = expr.callee.resolved_def
            if isinstance(resolved, (HirClass, HirProtocol)):
                return None
            if isinstance(resolved, HirVarDecl) and isinstance(
                resolved.class_alias_target,
                HirClass,
            ):
                return None
        target_type = self._resolve_type(callee_type.inner)
        target_name = self._class_interface_type_name(target_type)
        if target_name is None:
            return None
        witness_classes = self._type_object_static_witness_class_bindings()
        target_cls = witness_classes.get(target_name)
        if target_cls is None or not self._class_type_object_needs_witness_table(
            target_cls
        ):
            return None

        original_classes = self._replace_class_bindings(witness_classes)
        try:
            expected_type_object = HirTypeObjectType(inner=target_type)
            result_members: list[HirType] = []
            pending_cases: list[
                tuple[
                    HirType,
                    HirClass,
                    HirFunction | None,
                    tuple[HirExpression, ...],
                    dict[str, HirExpression],
                ]
            ] = []
            for class_name, actual_cls in sorted(witness_classes.items()):
                if actual_cls.is_hard_protocol:
                    continue
                if is_interface_only_class(actual_cls, witness_classes):
                    continue
                actual_type = HirUnresolvedType(name=class_name)
                try:
                    self._check_assignable(
                        expected_type_object, HirTypeObjectType(inner=actual_type)
                    )
                except self._type_error_cls:
                    continue
                fake_call = HirCall(
                    callee=HirNameRef(name=actual_cls.name, resolved_def=actual_cls),
                    args=list(expr.args),
                    kwargs=dict(expr.kwargs),
                )
                ctor = self._resolve_constructor(actual_cls, actual_cls.name, fake_call)
                if ctor:
                    self._check_destructor_call_boundary(ctor)
                elif fake_call.args or fake_call.kwargs:
                    raise self._type_error_cls(
                        f"{actual_cls.name} has no __init__ accepting arguments"
                    )
                result_type = HirUnresolvedType(name=actual_cls.name)
                result_members.append(result_type)
                pending_cases.append(
                    (
                        actual_type,
                        actual_cls,
                        ctor,
                        tuple(fake_call.args),
                        dict(fake_call.kwargs),
                    )
                )
        finally:
            _ = self._replace_class_bindings(original_classes)

        if not pending_cases:
            raise self._type_error_cls(
                f"type[{target_name}] has no runtime constructor cases"
            )
        expr.runtime_dispatch.type_object_constructor_target_name = target_name

        for _, actual_cls, _, _, _ in pending_cases:
            _ = self._classes.setdefault(actual_cls.name, actual_cls)

        result_variant_type = HirVariantType(members=result_members)
        cases: list[HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression]] = []
        for pending_case, result_type in zip(
            pending_cases, result_members, strict=True
        ):
            result_index = self._select_variant_member(result_variant_type, result_type)
            if result_index is None:
                raise self._type_error_cls(
                    f"Cannot construct {result_variant_type} from {result_type}"
                )
            actual_type, actual_cls, ctor, args, kwargs = pending_case
            cases.append(
                HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression](
                    class_definition=actual_cls,
                    constructor=ctor,
                    arguments=args,
                    keyword_arguments=kwargs,
                    result_index=result_index,
                    result_variant_type=result_variant_type,
                    actual_type=actual_type,
                )
            )
        return tuple(cases)

    @override
    def _infer_function_value_call_expr(
        self, expr: HirCall, func_type: HirFuncType
    ) -> None:
        if expr.kwargs:
            raise self._type_error_cls(
                "function value calls do not support keyword arguments"
            )
        if len(expr.args) != len(func_type.params):
            raise self._type_error_cls(
                f"function value expects {len(func_type.params)} arguments, got {len(expr.args)}"
            )
        coerced_args: list[HirExpression] = []
        for arg, param_type in zip(expr.args, func_type.params):
            self._infer_expr(arg)
            runtime_param_type = self._callable_runtime_param_type(param_type)
            arg = self._coerce_argument_expr(arg, runtime_param_type)
            if arg.resolved_type is None:
                raise self._type_error_cls("function value argument type is unresolved")
            self._check_explicit_numeric_conversion_assignable(
                runtime_param_type, arg.resolved_type
            )
            coerced_args.append(arg)
        expr.args = coerced_args
        expr.resolved_type = (
            self._resolve_type(func_type.return_type)
            if func_type.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )

    @override
    def _infer_function_call_expr(self, expr: HirCall, target: HirFunction) -> None:
        if not target.is_local_function:
            target = self._runtime_kw_unpack_name_call_target(expr, target)
            self._expand_runtime_kw_star_call_args_for_function(expr, target)
        selected = (
            target
            if target.is_local_function
            else self._resolve_function_call(expr) or target
        )
        initial_selected = selected
        self._expand_runtime_kw_star_call_args_for_function(expr, selected)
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
        if selected.generic_params:
            type_args = self._infer_generic_args(selected, expr.args, expr.kwargs)
            if type_args and not selected.specialization.is_instance(
                FunctionSpecializationKind.GENERIC
            ):
                mono = self._monomorphize(selected, type_args)
                if mono:
                    self._mono_instances.append(mono)
                    selected = mono
        if selected.specialization.is_instance(FunctionSpecializationKind.GENERIC):
            self._infer_function(selected)
        if self._function_has_class_constraint_params(selected):
            selected = (
                self._monomorphize_class_constraint_params(
                    selected, expr.args, expr.kwargs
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
        if (
            selected is not initial_selected
            and selected.provenance.instantiation_span is None
        ):
            selected.provenance.instantiation_span = expr.provenance.span
        expr.resolved_func = selected
        expr.callee.resolved_def = selected
        is_interface_call = selected.is_interface_abi
        self._complete_and_coerce_call_args(
            expr, selected, closed_interface=is_interface_call
        )
        if is_interface_call:
            self._check_interface_call_args_closed_abi(expr, selected)
        return_type = self._function_effective_return_type(selected)
        expr.resolved_type = (
            self._resolve_type(return_type)
            if return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(selected)
