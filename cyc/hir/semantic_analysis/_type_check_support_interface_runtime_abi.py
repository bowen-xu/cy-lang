"""Type-check support 的 interface_runtime_abi 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.type_checks import (
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirFunction,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    PrimitiveKind,
    decorators_mark_staticmethod,
)


class _TypeCheckSupportInterfaceRuntimeAbi:
    """封装类型检查的 interface_runtime_abi 能力。"""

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
