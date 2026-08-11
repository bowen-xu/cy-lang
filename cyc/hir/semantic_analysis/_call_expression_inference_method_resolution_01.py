"""Call inference 的 method_resolution 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.nodes import HirImport, HirVarDecl
from cyc.hir.semantic_analysis.call_expressions import (
    HirCall,
    HirClass,
    HirFunction,
    HirModule,
    HirNameRef,
    HirPrimitiveType,
    HirProtocol,
    HirRefType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
    decorators_mark_const_method,
    decorators_mark_staticmethod,
    lookup_method_overloads,
    resolve_call_overload,
)

class _CallExpressionInferenceMethodResolution01:
    """封装 method_resolution 相关的 HIR 调用语义。"""

    def _infer_class_method_call(self, expr: HirCall, obj_type: HirType) -> None:
        method_owner_type = obj_type.inner if isinstance(obj_type, (HirVrefType, HirRefType)) else obj_type
        if isinstance(obj_type, HirVrefType) and self._is_protocol_type(method_owner_type):
            self._infer_protocol_vref_method_call(expr, method_owner_type)
            return
        if isinstance(obj_type, HirVrefType) and self._is_class_interface_type(method_owner_type):
            if self._infer_class_vref_method_call(expr, method_owner_type):
                return
        cls = self._classes.get(method_owner_type.name) if isinstance(method_owner_type, HirUnresolvedType) else None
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
                    decorators_mark_const_method(getattr(func, "decorator_calls", []))
                    or decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
                )
            ) if const_receiver else None,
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
                resolve_type=self._resolve_type,
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                skip_self=True,
                error_type=self._type_error_cls,
            )
        if method is None:
            method = getattr(cls, "_method_defs", {}).get(expr.callee.name)
        if method is None:
            return
        if isinstance(obj_type, HirVrefType) and (
            not getattr(method, "is_interface_abi", False)
            or decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
        ):
            raise self._type_error_cls(
                f"vref[{method_owner_type.name}] has no instance interface method {expr.callee.name}"
            )
        if (
            not isinstance(obj_type, HirVrefType)
            and getattr(method, "is_interface_abi", False)
            and getattr(method, "is_ellipsis_body", False)
        ):
            owner_name = getattr(method, "_owner_class_name", None) or method_owner_type.name
            raise self._type_error_cls(
                f"Interface method {owner_name}.{expr.callee.name} is signature-only and has no direct implementation"
            )
        binds_receiver = self._method_binds_receiver(method)
        if expr.kw_unpack_args:
            self._expand_runtime_kw_star_call_args_for_function(expr, method, skip_self=binds_receiver)

        if (
            const_receiver
            and binds_receiver
            and not decorators_mark_const_method(getattr(method, "decorator_calls", []))
        ):
            raise self._type_error_cls("Cannot call non-const method through cref")
        method = self._monomorphize_generic_method_call(method, expr, cls, skip_self=binds_receiver)
        if self._function_has_varargs(method, skip_self=binds_receiver):
            method = self._monomorphize_varargs(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_kwargs(method, skip_self=binds_receiver):
            method = self._monomorphize_kwargs(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls, call_expr=expr) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_class_constraint_params(method, skip_self=binds_receiver):
            method = self._monomorphize_class_constraint_params(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_duck_params(method, skip_self=binds_receiver):
            method = self._monomorphize_duck_params(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_union_params(method, skip_self=binds_receiver):
            method = self._monomorphize_union_params(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        expr.resolved_func = method
        is_interface_call = getattr(method, "is_interface_abi", False)
        self._complete_and_coerce_call_args(
            expr,
            method,
            skip_self=binds_receiver,
            closed_interface=is_interface_call,
        )
        if is_interface_call:
            self._check_interface_call_args_closed_abi(expr, method, skip_self=binds_receiver)
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(
            method,
            allow_self_method=self._destructor_call_uses_self_receiver(expr, method),
            allow_self_field_method=self._destructor_call_uses_self_field_receiver(expr, method),
            allow_local_constructor_method=self._destructor_call_uses_local_constructor_receiver(expr, method),
        )

    def _method_binds_receiver(self, method: HirFunction | None) -> bool:
        return method is not None and not decorators_mark_staticmethod(getattr(method, "decorator_calls", []))

    def _infer_class_staticmethod_call(self, expr: HirCall) -> bool:
        cls = self._class_staticmethod_owner(expr.callee.obj)
        if cls is None:
            return False
        method_overloads = lookup_method_overloads(
            cls,
            expr.callee.name,
            self._classes,
            predicate=lambda func: (
                decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
                and not getattr(func, "is_ellipsis_body", False)
            ),
        )
        if method_overloads is None:
            method = getattr(cls, "_method_defs", {}).get(expr.callee.name)
            if (
                method is None
                or not decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
                or getattr(method, "is_ellipsis_body", False)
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
                self._expand_runtime_kw_star_call_args_for_function(expr, runtime_kw_target)
            method = resolve_call_overload(
                method_overloads,
                f"{cls.name}.{expr.callee.name}",
                expr,
                resolve_type=self._resolve_type,
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                error_type=self._type_error_cls,
            )
        if expr.kw_unpack_args:
            self._expand_runtime_kw_star_call_args_for_function(expr, method)

        method = self._monomorphize_generic_method_call(method, expr, cls)
        if self._function_has_varargs(method):
            method = self._monomorphize_varargs(method, expr.args, expr.kwargs, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_kwargs(method):
            method = self._monomorphize_kwargs(method, expr.args, expr.kwargs, owner_class=cls, call_expr=expr) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_duck_params(method):
            method = self._monomorphize_duck_params(method, expr.args, expr.kwargs, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_union_params(method):
            method = self._monomorphize_union_params(method, expr.args, expr.kwargs, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        expr.resolved_func = method
        expr.runtime_dispatch.class_static_method_call = True
        is_interface_call = getattr(method, "is_interface_abi", False)
        self._complete_and_coerce_call_args(expr, method, closed_interface=is_interface_call)
        if is_interface_call:
            self._check_interface_call_args_closed_abi(expr, method)
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)
        return True

    def _infer_interface_type_object_staticmethod_call(self, expr: HirCall) -> bool:
        obj_type = self._resolve_type(getattr(expr.callee.obj, "resolved_type", None))
        if not isinstance(obj_type, HirTypeObjectType):
            return False
        if isinstance(expr.callee.obj, HirNameRef):
            resolved = getattr(expr.callee.obj, "resolved_def", None)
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
        target_cls = witness_classes.get(target_name) if target_name is not None else None
        if target_cls is None or not self._class_type_object_needs_witness_table(target_cls):
            return False

        original_classes = self._classes
        self._classes = witness_classes
        try:
            requirement = self._select_interface_type_object_static_requirement(expr, target_type, target_cls)
            if requirement is None:
                return False

            cases: list[tuple[HirType, HirFunction]] = []
            return_type = self._resolve_type(requirement.return_type) if requirement.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            expected_type_object = HirTypeObjectType(inner=target_type)
            for class_name, actual_cls in sorted(witness_classes.items()):
                actual_type = HirUnresolvedType(name=class_name)
                try:
                    self._check_assignable(expected_type_object, HirTypeObjectType(inner=actual_type))
                except self._type_error_cls:
                    continue
                actual_method = self._class_concrete_method_for_requirement(actual_cls, requirement)
                if actual_method is None:
                    continue
                cases.append((actual_type, actual_method))
        finally:
            self._classes = original_classes

        if not cases:
            raise self._type_error_cls(f"type[{target_name}] has no runtime static method cases for {expr.callee.name}")
        expr.runtime_dispatch.type_object_static_method_cases = tuple(cases)
        expr._type_object_static_requirement = requirement
        expr._type_object_static_target_name = target_name
        expr.resolved_type = return_type
        return True

    def _type_object_static_witness_class_bindings(self) -> dict[str, HirClass]:
        bindings = dict(getattr(self, "_classes", {}))
        for module in self._type_object_static_witness_modules():
            for decl in getattr(module, "declarations", []) or []:
                if isinstance(decl, HirClass):
                    bindings.setdefault(decl.name, decl)
        return bindings

    def _type_object_static_witness_modules(self) -> list[HirModule]:
        root = getattr(self, "_module", None)
        if root is None:
            return []
        modules: list[HirModule] = []
        seen: set[int] = set()

        def add(module: HirModule) -> None:
            if id(module) in seen:
                return
            seen.add(id(module))
            modules.append(module)

        for decl in list(getattr(root, "body", []) or []) + list(getattr(root, "declarations", []) or []):
            if isinstance(decl, HirModule):
                add(decl)
            if not isinstance(decl, HirImport):
                continue
            for namespace in decl.import_metadata.resolved_modules:
                if isinstance(namespace, HirModule):
                    add(namespace)
            for import_info in decl.import_metadata.resolved_imports:
                imported = getattr(import_info, "imported_module", None)
                if isinstance(imported, HirModule):
                    add(imported)
        return modules
