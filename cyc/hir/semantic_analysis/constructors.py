"""Constructor expression inference helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

from cyc.hir.call_resolution import (
    lookup_method_overloads,
    resolve_call_overload,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirClass,
    HirFunction,
    HirGenericClassType,
    HirListLiteral,
    HirNameRef,
    HirNewExpr,
    HirRefType,
    HirType,
    HirUnresolvedType,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.constructor_host import ConstructorInferenceHost

    _ConstructorInferenceHostBase = ConstructorInferenceHost
else:

    class _ConstructorInferenceHostBase:
        pass

__all__: list[str] = ["ConstructorInferenceMixin"]


class ConstructorInferenceMixin(_ConstructorInferenceHostBase):
    """Infer ``new`` expressions and resolve class constructor overloads."""

    def _infer_new_expr(self, expr: HirNewExpr) -> None:
        target_type = self._storage_type_context(expr.target_type)
        if expr.placement is not None:
            self._infer_placement_new_expr(expr, target_type)
            return
        if isinstance(target_type, HirArrayType):
            self._infer_new_array_expr(expr, target_type)
            return
        if (
            not isinstance(target_type, HirUnresolvedType)
            or target_type.name not in self._classes
        ):
            raise self._type_error_cls(
                "new currently supports only class types or array[T, N]"
            )

        cls = self._classes[target_type.name]
        self._ensure_concrete_class(cls, "new")
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)
        for arg in expr.kw_unpack_args:
            self._infer_expr(arg)
        self._expand_kw_star_call_args(cast(HirCall, cast(object, expr)))

        try:
            ctor = self._resolve_constructor(cls, target_type.name, expr)
        except self._type_error_cls:
            ctor = None
            if not expr.kw_unpack_args:
                raise
            ctor = self._single_constructor_candidate(cls)
        if ctor is not None:
            self._expand_runtime_kw_star_call_args_for_function(
                cast(HirCall, cast(object, expr)), ctor, skip_self=True
            )
            ctor = self._resolve_constructor(cls, target_type.name, expr)
        if ctor:
            expr.resolved_ctor = ctor
        elif expr.args or expr.kwargs or expr.kw_unpack_args:
            raise self._type_error_cls(
                f"{target_type.name} has no __init__ accepting arguments"
            )
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)

    def _infer_placement_new_expr(self, expr: HirNewExpr, target_type: HirType) -> None:
        if isinstance(target_type, HirArrayType):
            self._infer_placement_new_array_expr(expr, target_type)
            return
        if (
            not isinstance(target_type, HirUnresolvedType)
            or target_type.name not in self._classes
        ):
            raise self._type_error_cls(
                "placement new currently supports only class types or array[T, N]"
            )

        placement = expr.placement
        if placement is None:
            raise self._type_error_cls("placement new target is missing")
        self._infer_expr(placement)
        placement_type = self._resolve_type(placement.resolved_type)
        if isinstance(placement_type, HirRefType):
            placement_inner = self._resolve_type(placement_type.inner)
            placement_ref_name = f"ref[{placement_inner}]"
        elif self._is_lvalue_expr(placement):
            if self._is_readonly_expr(placement):
                raise self._type_error_cls("placement new target cannot be readonly")
            placement_inner = placement_type
            placement_ref_name = repr(placement_inner)
        else:
            raise self._type_error_cls(
                "placement new target must be ref[class] or class lvalue"
            )
        if (
            not isinstance(placement_inner, HirUnresolvedType)
            or placement_inner.name not in self._classes
        ):
            raise self._type_error_cls(
                "placement new target must be ref[class] or class lvalue"
            )
        if placement_inner.name != target_type.name:
            raise self._type_error_cls(
                f"placement new target {placement_ref_name} does not match {target_type.name}"
            )

        cls = self._classes[target_type.name]
        self._ensure_concrete_class(cls, "placement new")
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)
        for arg in expr.kw_unpack_args:
            self._infer_expr(arg)
        self._expand_kw_star_call_args(cast(HirCall, cast(object, expr)))

        try:
            ctor = self._resolve_constructor(cls, target_type.name, expr)
        except self._type_error_cls:
            ctor = None
            if not expr.kw_unpack_args:
                raise
            ctor = self._single_constructor_candidate(cls)
        if ctor is not None:
            self._expand_runtime_kw_star_call_args_for_function(
                cast(HirCall, cast(object, expr)), ctor, skip_self=True
            )
            ctor = self._resolve_constructor(cls, target_type.name, expr)
        if ctor:
            expr.resolved_ctor = ctor
        elif expr.args or expr.kwargs or expr.kw_unpack_args:
            raise self._type_error_cls(
                f"{target_type.name} has no __init__ accepting arguments"
            )
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)

    @override
    def _infer_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None:
        placement = expr.placement
        if placement is None:
            raise self._type_error_cls("array placement new target is missing")
        self._infer_expr(placement)
        placement_type = self._resolve_type(placement.resolved_type)
        if isinstance(placement_type, HirRefType):
            placement_inner = self._resolve_type(placement_type.inner)
        elif self._is_lvalue_expr(placement):
            if self._is_readonly_expr(placement):
                raise self._type_error_cls(
                    "array placement new target cannot be readonly"
                )
            placement_inner = placement_type
        else:
            raise self._type_error_cls(
                "array placement new target must be ref[array[T, N]] or array lvalue"
            )
        if not isinstance(placement_inner, HirArrayType):
            raise self._type_error_cls(
                "array placement new target must be ref[array[T, N]] or array lvalue"
            )

        self._infer_new_array_expr(expr, target_type)
        self._check_assignable(target_type, placement_inner)

    @override
    def _resolve_constructor(
        self,
        cls: HirClass,
        class_name: str,
        expr: HirCall | HirNewExpr,
    ) -> HirFunction | None:
        fake_call = HirCall(
            callee=HirNameRef(name="__init__"), args=expr.args, kwargs=expr.kwargs
        )
        ctor = None
        overloads = lookup_method_overloads(cls, "__init__", self._classes)
        if overloads:
            ctor = resolve_call_overload(
                overloads,
                f"{class_name}.__init__",
                fake_call,
                resolve_type=self._resolve_type,
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                skip_self=True,
                error_type=self._type_error_cls,
            )
        if ctor is None:
            ctor = cls.method_definitions.get("__init__")
        if ctor is None:
            return None

        params = (
            ctor.params[1:]
            if ctor.params and ctor.params[0].name == "self"
            else ctor.params
        )
        for arg_index, (param, arg) in enumerate(zip(params, expr.args)):
            if param.type_annotation and arg.resolved_type:
                param_type = self._resolve_type(
                    param.surface_type_annotation or param.type_annotation
                )
                arg = self._coerce_argument_for_param(
                    arg, param, generic_params=ctor.generic_params
                )
                expr.args[arg_index] = arg
                fake_call.args[arg_index] = arg
                if arg.resolved_type is not None:
                    self._check_explicit_numeric_conversion_assignable(
                        param_type, arg.resolved_type
                    )
        self._check_call_kwargs(ctor, fake_call)
        if self._function_has_class_constraint_params(ctor, skip_self=True):
            ctor = (
                self._monomorphize_class_constraint_params(
                    ctor,
                    expr.args,
                    expr.kwargs,
                    skip_self=True,
                    owner_class=cls,
                )
                or ctor
            )
            self._infer_function_with_owner_class(ctor, cls)
        return ctor

    @override
    def _infer_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None:
        if expr.kwargs:
            raise self._type_error_cls(
                "new array[T, N] does not accept keyword arguments"
            )
        if len(expr.args) > 1:
            raise self._type_error_cls(
                "new array[T, N] expects either no arguments or one list literal"
            )
        initializer_elements = None
        if expr.args:
            if not isinstance(expr.args[0], HirListLiteral):
                raise self._type_error_cls(
                    "new array[T, N] initializer must be a list literal"
                )
            expr.args[0].elements = [
                self._infer_and_coerce_storage_child(element, target_type.inner)
                for element in expr.args[0].elements
            ]
            initializer_elements = expr.args[0].elements
            expr.args[0].resolved_type = HirGenericClassType(
                name="list", type_args=[target_type.inner]
            )
        size = self._resolve_array_size(target_type.size)
        if size == "..." and initializer_elements is not None:
            size = len(initializer_elements)
        target_type.size = size
        if size == "..." or size is None:
            raise self._type_error_cls(
                "new array[T, N]() requires a concrete compile-time size"
            )
        if not isinstance(size, int):
            raise self._type_error_cls(
                "new array[T, N]() requires a concrete compile-time size"
            )
        if size < 0:
            raise self._type_error_cls("Array size cannot be negative")
        if initializer_elements is not None and len(initializer_elements) != size:
            raise self._type_error_cls(
                f"Array constructor expected {size} elements, got {len(initializer_elements)}"
            )

        elem_type = self._resolve_type(target_type.inner)
        if (
            isinstance(elem_type, HirUnresolvedType)
            and elem_type.name in self._classes
            and initializer_elements is None
        ):
            cls = self._classes[elem_type.name]
            ctor = cls.method_definitions.get("__init__")
            if ctor:
                params = (
                    ctor.params[1:]
                    if ctor.params and ctor.params[0].name == "self"
                    else ctor.params
                )
                required = [
                    param
                    for param in params
                    if not param.is_args
                    and not param.is_kwargs
                    and param.default is None
                ]
                if required:
                    raise self._type_error_cls(
                        f"new array[{elem_type.name}, N]() requires elements "
                        + "with a default constructor"
                    )
                expr.resolved_element_constructor = ctor
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)
