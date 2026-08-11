"""Call inference 的 method_resolution 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.semantic_analysis.call_expressions import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirPrimitiveType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
    class_linearization,
    decorators_mark_staticmethod,
)

class _CallExpressionInferenceMethodResolution02:
    """封装 method_resolution 相关的 HIR 调用语义。"""

    def _select_interface_type_object_static_requirement(
        self,
        expr: HirCall,
        target_type: HirType,
        target_cls: HirClass,
    ) -> HirFunction | None:
        if getattr(target_cls, "_is_hard_protocol", False):
            requirements = self._class_hard_requirement_methods_for_type(target_type)
        else:
            requirements = [
                method for method in self._class_static_interface_methods_for_type(target_type)
                if getattr(method, "is_ellipsis_body", False)
            ]
        requirements = [
            method for method in requirements
            if (
                (method.source_name or method.name) == expr.callee.name
                and decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
            )
        ]
        last_error = None
        for candidate in reversed(requirements):
            fake_call = HirCall(
                callee=HirNameRef(name=expr.callee.name),
                args=list(expr.args),
                kwargs=dict(expr.kwargs),
            )
            try:
                self._complete_and_coerce_call_args(fake_call, candidate, closed_interface=True)
                self._check_interface_call_args_closed_abi(fake_call, candidate)
                self._check_call_kwargs(candidate, fake_call)
            except self._type_error_cls as exc:
                last_error = exc
                continue
            return candidate
        if last_error is not None:
            raise last_error
        return None

    def _class_static_interface_methods_for_type(self, interface_type: HirType) -> list[HirFunction]:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        if cls is None:
            return []
        self._infer_class(cls)
        bindings = self._class_interface_runtime_bindings(interface_type)
        interface_key = self._protocol_runtime_key(interface_type)
        methods: list[HirFunction] = []
        index_by_key: dict[tuple, int] = {}
        for current in class_linearization(cls, self._classes):
            for member in getattr(current, "members", []):
                if (
                    isinstance(member, HirFunction)
                    and getattr(member, "is_interface_abi", False)
                    and decorators_mark_staticmethod(getattr(member, "decorator_calls", []))
                ):
                    method = self._class_runtime_interface_method(
                        member,
                        bindings,
                        interface_key,
                        current.name,
                    )
                    key = self._class_requirement_key(method)
                    if key in index_by_key:
                        methods[index_by_key[key]] = method
                    else:
                        index_by_key[key] = len(methods)
                        methods.append(method)
        return methods

    def _monomorphize_generic_method_call(
        self,
        method: HirFunction,
        expr: HirCall,
        cls: HirClass,
        *,
        skip_self: bool = False,
    ) -> HirFunction:
        if not method.generic_params:
            return method
        type_args = self._infer_generic_args(method, expr.args, expr.kwargs, skip_self=skip_self)
        if not type_args or method.specialization.is_instance(
            FunctionSpecializationKind.GENERIC
        ):
            return method
        mono = self._monomorphize(method, type_args)
        if mono is None:
            return method
        existing = next(
            (item for item in cls.members if isinstance(item, HirFunction) and item.name == mono.name),
            None,
        )
        if existing is not None:
            return existing
        cls.members.append(mono)
        self._infer_function_with_owner_class(mono, cls)
        return mono

    def _class_staticmethod_owner(self, obj: HirExpression) -> HirClass | None:
        if isinstance(obj, HirNameRef):
            target = getattr(obj, "resolved_def", None)
            if isinstance(target, HirClass):
                return target
            if isinstance(target, HirVarDecl):
                alias = getattr(target, "_class_alias", None)
                if isinstance(alias, HirClass):
                    return alias
        obj_type = self._resolve_type(getattr(obj, "resolved_type", None))
        if isinstance(obj_type, HirTypeObjectType):
            inner = self._resolve_type(obj_type.inner)
            if isinstance(inner, HirUnresolvedType):
                return self._classes.get(inner.name)
        return None

    def _infer_protocol_vref_method_call(self, expr: HirCall, protocol_type: HirUnresolvedType) -> None:
        methods = [
            method for method in self._protocol_interface_methods(protocol_type)
            if (method.source_name or method.name) == expr.callee.name
        ]
        method = None
        for candidate in reversed(methods):
            try:
                self._complete_and_coerce_call_args(expr, candidate, skip_self=True, closed_interface=True)
            except self._type_error_cls:
                continue
            self._check_interface_call_args_closed_abi(expr, candidate, skip_self=True)
            method = candidate
            break
        if method is None:
            return
        expr.resolved_func = method
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)

    def _infer_class_vref_method_call(self, expr: HirCall, interface_type: HirType) -> bool:
        methods = [
            method for method in self._class_interface_methods_for_type(interface_type)
            if (method.source_name or method.name) == expr.callee.name
        ]
        method = None
        for candidate in reversed(methods):
            try:
                self._complete_and_coerce_call_args(expr, candidate, skip_self=True, closed_interface=True)
            except self._type_error_cls:
                continue
            self._check_interface_call_args_closed_abi(expr, candidate, skip_self=True)
            method = candidate
            break
        if method is None:
            return False
        expr.resolved_func = method
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)
        return True
