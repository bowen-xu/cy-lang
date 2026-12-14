"""Call resolution for class methods, static methods, and type-object witnesses."""

from __future__ import annotations

from typing import override

from cyc.hir.call_resolution import (
    lookup_method_overloads,
    resolve_call_overload,
)
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirFunction,
    HirImport,
    HirModule,
    HirNameRef,
    HirPrimitiveType,
    HirProtocol,
    HirRefType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallMethodResolutionMixin"]


class CallMethodResolutionMixin(CallExpressionInferenceMixinBase):
    """Resolve instance, static, and type-object witness method calls."""

    @override
    def _infer_class_method_call(self, expr: HirCall, obj_type: HirType) -> None:
        if not isinstance(expr.callee, HirAttr):
            raise TypeError("method inference requires an attribute callee")
        method_owner_type = (
            obj_type.inner
            if isinstance(obj_type, (HirVrefType, HirRefType))
            else obj_type
        )
        if (
            isinstance(obj_type, HirVrefType)
            and isinstance(method_owner_type, HirUnresolvedType)
            and self._is_protocol_type(method_owner_type)
        ):
            self._infer_protocol_vref_method_call(expr, method_owner_type)
            return
        if (
            isinstance(obj_type, HirVrefType)
            and self._is_class_interface_type(method_owner_type)
            and self._infer_class_vref_method_call(expr, method_owner_type)
        ):
            return
        if not isinstance(method_owner_type, HirUnresolvedType):
            return
        cls = self._classes.get(method_owner_type.name)
        if cls is None:
            return

        const_receiver = (
            expr.runtime_dispatch.cref_method_receiver is not None
            or self._is_readonly_expr(expr.callee.obj)
        )
        method_overloads = lookup_method_overloads(
            cls,
            expr.callee.name,
            self._classes,
            predicate=(
                lambda func: (
                    decorators_mark_const_method(func.decorator_calls)
                    or decorators_mark_staticmethod(func.decorator_calls)
                )
            )
            if const_receiver
            else None,
        )
        runtime_kw_target = self._runtime_kw_unpack_overload_target(
            expr,
            method_overloads,
            f"{method_owner_type.name}.{expr.callee.name}",
        )
        if runtime_kw_target is not None:
            self._expand_runtime_kw_star_call_args_for_function(
                expr,
                runtime_kw_target,
                skip_self=self._method_binds_receiver(runtime_kw_target),
            )
        method = None
        if method_overloads:
            method = resolve_call_overload(
                method_overloads,
                f"{method_owner_type.name}.{expr.callee.name}",
                expr,
                resolve_type=lambda typ: self._resolve_type(typ),
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                skip_self=True,
                prefer_mutable_method=not const_receiver,
                error_type=self._type_error_cls,
            )
        if method is None:
            method = cls.method_definitions.get(expr.callee.name)
        if method is None:
            return
        if isinstance(obj_type, HirVrefType) and (
            not method.is_interface_abi
            or decorators_mark_staticmethod(method.decorator_calls)
        ):
            raise self._type_error_cls(
                f"vref[{method_owner_type.name}] has no instance interface method "
                + f"{expr.callee.name}"
            )
        if (
            not isinstance(obj_type, HirVrefType)
            and method.is_interface_abi
            and method.is_ellipsis_body
        ):
            # Call diagnostics point to the user's actual receiver; the declared owner is used for symbol identity.
            raise self._type_error_cls(
                f"Interface method {method_owner_type.name}.{expr.callee.name} is signature-only "
                + "and has no direct implementation"
            )
        binds_receiver = self._method_binds_receiver(method)
        if expr.kw_unpack_args:
            self._expand_runtime_kw_star_call_args_for_function(
                expr, method, skip_self=binds_receiver
            )

        if (
            const_receiver
            and binds_receiver
            and not decorators_mark_const_method(method.decorator_calls)
        ):
            raise self._type_error_cls("Cannot call non-const method through cref")
        method = self._monomorphize_class_method_call(
            method, expr, cls, skip_self=binds_receiver
        )
        expr.resolved_func = method
        is_interface_call = method.is_interface_abi
        self._complete_and_coerce_call_args(
            expr,
            method,
            skip_self=binds_receiver,
            closed_interface=is_interface_call,
        )
        if is_interface_call:
            self._check_interface_call_args_closed_abi(
                expr, method, skip_self=binds_receiver
            )
        return_type = self._function_effective_return_type(method)
        expr.resolved_type = (
            self._resolve_type(return_type)
            if return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(
            method,
            allow_self_method=self._destructor_call_uses_self_receiver(expr, method),
            allow_self_field_method=self._destructor_call_uses_self_field_receiver(
                expr, method
            ),
            allow_local_constructor_method=self._destructor_call_uses_local_constructor_receiver(
                expr, method
            ),
        )

    @override
    def _monomorphize_class_method_call(
        self,
        method: HirFunction,
        expr: HirCall,
        owner_class: HirClass,
        *,
        skip_self: bool,
    ) -> HirFunction:
        """Run all optional monomorphization steps in the parameter specialization order of a class method."""

        method = self._monomorphize_generic_method_call(
            method, expr, owner_class, skip_self=skip_self
        )
        if self._function_has_varargs(method, skip_self=skip_self):
            method = (
                self._monomorphize_varargs(
                    method,
                    expr.args,
                    expr.kwargs,
                    skip_self=skip_self,
                    owner_class=owner_class,
                )
                or method
            )
            self._infer_function_with_owner_class(method, owner_class)
        if self._function_has_kwargs(method, skip_self=skip_self):
            method = (
                self._monomorphize_kwargs(
                    method,
                    expr.args,
                    expr.kwargs,
                    skip_self=skip_self,
                    owner_class=owner_class,
                    call_expr=expr,
                )
                or method
            )
            self._infer_function_with_owner_class(method, owner_class)
        if self._function_has_class_constraint_params(method, skip_self=skip_self):
            method = (
                self._monomorphize_class_constraint_params(
                    method,
                    expr.args,
                    expr.kwargs,
                    skip_self=skip_self,
                    owner_class=owner_class,
                )
                or method
            )
            self._infer_function_with_owner_class(method, owner_class)
        if self._function_has_duck_params(method, skip_self=skip_self):
            method = (
                self._monomorphize_duck_params(
                    method,
                    expr.args,
                    expr.kwargs,
                    skip_self=skip_self,
                    owner_class=owner_class,
                )
                or method
            )
            self._infer_function_with_owner_class(method, owner_class)
        if self._function_has_union_params(method, skip_self=skip_self):
            method = (
                self._monomorphize_union_params(
                    method,
                    expr.args,
                    expr.kwargs,
                    skip_self=skip_self,
                    owner_class=owner_class,
                )
                or method
            )
            self._infer_function_with_owner_class(method, owner_class)
        return method

    def _method_binds_receiver(self, method: HirFunction | None) -> bool:
        return method is not None and not decorators_mark_staticmethod(
            method.decorator_calls
        )

    @override
    def _infer_class_staticmethod_call(self, expr: HirCall) -> bool:
        if not isinstance(expr.callee, HirAttr):
            raise TypeError("staticmethod inference requires an attribute callee")
        cls = self._class_staticmethod_owner(expr.callee.obj)
        if cls is None:
            return False
        method_overloads = lookup_method_overloads(
            cls,
            expr.callee.name,
            self._classes,
            predicate=lambda func: (
                decorators_mark_staticmethod(func.decorator_calls)
                and not func.is_ellipsis_body
            ),
        )
        if method_overloads is None:
            method = cls.method_definitions.get(expr.callee.name)
            if (
                method is None
                or not decorators_mark_staticmethod(method.decorator_calls)
                or method.is_ellipsis_body
            ):
                raise self._type_error_cls(
                    f"{cls.name}.{expr.callee.name} is not a staticmethod"
                )
        else:
            runtime_kw_target = self._runtime_kw_unpack_overload_target(
                expr,
                method_overloads,
                f"{cls.name}.{expr.callee.name}",
            )
            if runtime_kw_target is not None:
                self._expand_runtime_kw_star_call_args_for_function(
                    expr, runtime_kw_target
                )
            method = resolve_call_overload(
                method_overloads,
                f"{cls.name}.{expr.callee.name}",
                expr,
                resolve_type=lambda typ: self._resolve_type(typ),
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                error_type=self._type_error_cls,
            )
        if expr.kw_unpack_args:
            self._expand_runtime_kw_star_call_args_for_function(expr, method)

        method = self._monomorphize_generic_method_call(method, expr, cls)
        if self._function_has_varargs(method):
            method = (
                self._monomorphize_varargs(
                    method, expr.args, expr.kwargs, owner_class=cls
                )
                or method
            )
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_kwargs(method):
            method = (
                self._monomorphize_kwargs(
                    method, expr.args, expr.kwargs, owner_class=cls, call_expr=expr
                )
                or method
            )
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_duck_params(method):
            method = (
                self._monomorphize_duck_params(
                    method, expr.args, expr.kwargs, owner_class=cls
                )
                or method
            )
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_union_params(method):
            method = (
                self._monomorphize_union_params(
                    method, expr.args, expr.kwargs, owner_class=cls
                )
                or method
            )
            self._infer_function_with_owner_class(method, cls)
        expr.resolved_func = method
        expr.runtime_dispatch.class_static_method_call = True
        is_interface_call = method.is_interface_abi
        self._complete_and_coerce_call_args(
            expr, method, closed_interface=is_interface_call
        )
        if is_interface_call:
            self._check_interface_call_args_closed_abi(expr, method)
        return_type = self._function_effective_return_type(method)
        expr.resolved_type = (
            self._resolve_type(return_type)
            if return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)
        return True

    @override
    def _infer_interface_type_object_staticmethod_call(self, expr: HirCall) -> bool:
        if not isinstance(expr.callee, HirAttr):
            raise TypeError("type-object static dispatch requires an attribute callee")
        obj_type = self._resolve_type(expr.callee.obj.resolved_type)
        if not isinstance(obj_type, HirTypeObjectType):
            return False
        if isinstance(expr.callee.obj, HirNameRef):
            resolved = expr.callee.obj.resolved_def
            if isinstance(resolved, (HirClass, HirProtocol)):
                return False
            if isinstance(resolved, HirVarDecl) and isinstance(
                resolved.class_alias_target,
                HirClass,
            ):
                return False
        target_type = self._resolve_type(obj_type.inner)
        target_name = self._class_interface_type_name(target_type)
        witness_classes = self._type_object_static_witness_class_bindings()
        target_cls = (
            witness_classes.get(target_name) if target_name is not None else None
        )
        if target_cls is None or not self._class_type_object_needs_witness_table(
            target_cls
        ):
            return False

        original_classes = self._replace_class_bindings(witness_classes)
        try:
            requirement = self._select_interface_type_object_static_requirement(
                expr, target_type, target_cls
            )
            if requirement is None:
                return False

            cases: list[tuple[HirType, HirFunction]] = []
            return_type = (
                self._resolve_type(requirement.return_type)
                if requirement.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            expected_type_object = HirTypeObjectType(inner=target_type)
            for class_name, actual_cls in sorted(witness_classes.items()):
                actual_type = HirUnresolvedType(name=class_name)
                try:
                    self._check_assignable(
                        expected_type_object, HirTypeObjectType(inner=actual_type)
                    )
                except self._type_error_cls:
                    continue
                actual_method = self._class_concrete_method_for_requirement(
                    actual_cls, requirement
                )
                if actual_method is None:
                    continue
                cases.append((actual_type, actual_method))
        finally:
            _ = self._replace_class_bindings(original_classes)

        if not cases:
            raise self._type_error_cls(
                f"type[{target_name}] has no runtime static method cases for {expr.callee.name}"
            )
        expr.runtime_dispatch.type_object_static_method_cases = tuple(cases)
        expr.runtime_dispatch.type_object_static_requirement = requirement
        expr.runtime_dispatch.type_object_static_target_name = target_name
        expr.resolved_type = return_type
        return True

    @override
    def _type_object_static_witness_class_bindings(self) -> dict[str, HirClass]:
        bindings = dict(self._classes)
        for module in self._type_object_static_witness_modules():
            for decl in module.declarations:
                if isinstance(decl, HirClass):
                    _ = bindings.setdefault(decl.name, decl)
        return bindings

    def _type_object_static_witness_modules(self) -> list[HirModule]:
        root = self._module
        if root is None:
            return []
        modules: list[HirModule] = []
        seen: set[int] = set()

        def add(module: HirModule) -> None:
            if id(module) in seen:
                return
            seen.add(id(module))
            modules.append(module)

        for decl in [*root.body, *root.declarations]:
            if isinstance(decl, HirModule):
                add(decl)
            if not isinstance(decl, HirImport):
                continue
            for namespace in decl.import_metadata.resolved_modules:
                add(namespace)
            for import_info in decl.import_metadata.resolved_imports:
                add(import_info.imported_module)
        return modules
