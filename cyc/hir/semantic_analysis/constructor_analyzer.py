"""HIR constructor expression inference owned by the semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericParam,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirRefType,
    HirType,
    HirUnresolvedType,
)

__all__: list[str] = ["ConstructorInferenceAnalyzer", "ConstructorInferenceHost"]


class ConstructorInferenceHost(Protocol):
    """声明 constructor analyzer 所需的最小语义能力。"""

    @property
    def type_error_cls(self) -> type[Exception]:
        """返回类型错误异常类。"""
        ...

    @property
    def constructor_classes(self) -> dict[str, HirClass]:
        """返回当前模块的 class 索引。"""
        ...

    def storage_constructor_type(self, typ: HirType) -> HirType:
        """解析构造目标的 storage 类型。"""
        ...

    def infer_constructor_expr(self, expr: HirExpression) -> None:
        """推断构造参数表达式。"""
        ...

    def resolve_constructor_type(self, typ: HirType | None) -> HirType | None:
        """解析构造相关类型。"""
        ...

    def is_constructor_lvalue(self, expr: HirExpression) -> bool:
        """判断构造目标是否为 lvalue。"""
        ...

    def is_constructor_readonly(self, expr: HirExpression) -> bool:
        """判断构造目标是否只读。"""
        ...

    def ensure_concrete_constructor_class(self, cls: HirClass, context: str) -> None:
        """校验构造目标为具体 class。"""
        ...
    def expand_constructor_kw_star_args(
        self, expr: HirCall | HirGenericClassConsExpr
    ) -> None:
        """展开构造调用的关键字星号参数。"""
        ...
    def expand_runtime_constructor_kw_star_args(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None:
        """展开运行时构造器的关键字星号参数。"""
        ...
    def infer_and_coerce_constructor_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """推断并转换构造器子表达式。"""
        ...
    def infer_constructor_function(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """推断构造器函数签名。"""
        ...

    def check_constructor_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查构造参数的可赋值性。"""
        ...

    def check_constructor_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """检查构造调用关键字参数。"""
        ...
    def check_constructor_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查数值构造参数的可赋值性。"""
        ...
    def coerce_constructor_argument(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        """转换构造器参数表达式。"""
        ...
    def function_has_constructor_class_constraints(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断构造器是否含 class 约束参数。"""
        ...
    def monomorphize_constructor_class_constraints(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """特化构造器的 class 约束参数。"""
        ...

    def resolve_constructor_array_size(self, size: object) -> int | str | None:
        """解析数组构造尺寸。"""
        ...

    def single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        """返回单一构造器候选。"""
        ...


@dataclass(slots=True)
class ConstructorInferenceAnalyzer:
    """拥有 ``new``、placement-new 与数组构造的类型推断。"""

    host: ConstructorInferenceHost

    def infer_new_expr(self, expr: HirNewExpr) -> None:
        """推断 class、array 与 placement-new 表达式。"""

        target_type = self.host.storage_constructor_type(expr.target_type)
        if expr.placement is not None:
            self.infer_placement_new_expr(expr, target_type)
            return
        if isinstance(target_type, HirArrayType):
            self.infer_new_array_expr(expr, target_type)
            return
        if (
            not isinstance(target_type, HirUnresolvedType)
            or target_type.name not in self.host.constructor_classes
        ):
            raise self.host.type_error_cls(
                "new currently supports only class types or array[T, N]"
            )

        cls = self.host.constructor_classes[target_type.name]
        self.host.ensure_concrete_constructor_class(cls, "new")
        for arg in expr.args:
            self.host.infer_constructor_expr(arg)
        for arg in expr.kwargs.values():
            self.host.infer_constructor_expr(arg)
        for arg in expr.kw_unpack_args:
            self.host.infer_constructor_expr(arg)
        self.host.expand_constructor_kw_star_args(cast(HirCall, cast(object, expr)))
        try:
            ctor = self.resolve_constructor_for_expr(cls, target_type.name, expr)
        except self.host.type_error_cls:
            ctor = None
            if not expr.kw_unpack_args:
                raise
            ctor = self.host.single_constructor_candidate(cls)
        if ctor is not None:
            self.host.expand_runtime_constructor_kw_star_args(
                cast(HirCall, cast(object, expr)), ctor, skip_self=True
            )
            ctor = self.resolve_constructor_for_expr(cls, target_type.name, expr)
        if ctor:
            expr.resolved_ctor = ctor
        elif expr.args or expr.kwargs or expr.kw_unpack_args:
            raise self.host.type_error_cls(
                f"{target_type.name} has no __init__ accepting arguments"
            )
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)

    def infer_placement_new_expr(self, expr: HirNewExpr, target_type: HirType) -> None:
        """推断 class 或 array placement-new 的目标与构造器。"""

        if isinstance(target_type, HirArrayType):
            self.infer_placement_new_array_expr(expr, target_type)
            return
        if (
            not isinstance(target_type, HirUnresolvedType)
            or target_type.name not in self.host.constructor_classes
        ):
            raise self.host.type_error_cls(
                "placement new currently supports only class types or array[T, N]"
            )
        placement = expr.placement
        if placement is None:
            raise self.host.type_error_cls("placement new target is missing")
        self.host.infer_constructor_expr(placement)
        placement_type = self._resolve_type(placement.resolved_type)
        if isinstance(placement_type, HirRefType):
            placement_inner = self._resolve_type(placement_type.inner)
            placement_ref_name = f"ref[{placement_inner}]"
        elif self.host.is_constructor_lvalue(placement):
            if self.host.is_constructor_readonly(placement):
                raise self.host.type_error_cls("placement new target cannot be readonly")
            placement_inner = placement_type
            placement_ref_name = repr(placement_inner)
        else:
            raise self.host.type_error_cls(
                "placement new target must be ref[class] or class lvalue"
            )
        if (
            not isinstance(placement_inner, HirUnresolvedType)
            or placement_inner.name not in self.host.constructor_classes
        ):
            raise self.host.type_error_cls(
                "placement new target must be ref[class] or class lvalue"
            )
        if placement_inner.name != target_type.name:
            raise self.host.type_error_cls(
                f"placement new target {placement_ref_name} does not match {target_type.name}"
            )
        cls = self.host.constructor_classes[target_type.name]
        self.host.ensure_concrete_constructor_class(cls, "placement new")
        for arg in expr.args:
            self.host.infer_constructor_expr(arg)
        for arg in expr.kwargs.values():
            self.host.infer_constructor_expr(arg)
        for arg in expr.kw_unpack_args:
            self.host.infer_constructor_expr(arg)
        self.host.expand_constructor_kw_star_args(cast(HirCall, cast(object, expr)))
        try:
            ctor = self.resolve_constructor_for_expr(cls, target_type.name, expr)
        except self.host.type_error_cls:
            ctor = None
            if not expr.kw_unpack_args:
                raise
            ctor = self.host.single_constructor_candidate(cls)
        if ctor is not None:
            self.host.expand_runtime_constructor_kw_star_args(
                cast(HirCall, cast(object, expr)), ctor, skip_self=True
            )
            ctor = self.resolve_constructor_for_expr(cls, target_type.name, expr)
        if ctor:
            expr.resolved_ctor = ctor
        elif expr.args or expr.kwargs or expr.kw_unpack_args:
            raise self.host.type_error_cls(
                f"{target_type.name} has no __init__ accepting arguments"
            )
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)

    def infer_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None:
        """推断数组 placement-new 并校验目标数组类型。"""

        placement = expr.placement
        if placement is None:
            raise self.host.type_error_cls("array placement new target is missing")
        self.host.infer_constructor_expr(placement)
        placement_type = self._resolve_type(placement.resolved_type)
        if isinstance(placement_type, HirRefType):
            placement_inner = self._resolve_type(placement_type.inner)
        elif self.host.is_constructor_lvalue(placement):
            if self.host.is_constructor_readonly(placement):
                raise self.host.type_error_cls(
                    "array placement new target cannot be readonly"
                )
            placement_inner = placement_type
        else:
            raise self.host.type_error_cls(
                "array placement new target must be ref[array[T, N]] or array lvalue"
            )
        if not isinstance(placement_inner, HirArrayType):
            raise self.host.type_error_cls(
                "array placement new target must be ref[array[T, N]] or array lvalue"
            )
        self.infer_new_array_expr(expr, target_type)
        self.host.check_constructor_assignable(target_type, placement_inner)

    def resolve_constructor_for_expr(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """解析构造器 overload 并写回参数 coercion metadata。"""

        fake_call = HirCall(
            callee=HirNameRef(name="__init__"), args=expr.args, kwargs=expr.kwargs
        )
        ctor = None
        overloads = lookup_method_overloads(
            cls, "__init__", self.host.constructor_classes
        )
        if overloads:
            ctor = resolve_call_overload(
                overloads,
                f"{class_name}.__init__",
                fake_call,
                resolve_type=self._resolve_type,
                check_assignable=self.host.check_constructor_numeric_assignable,
                skip_self=True,
                error_type=self.host.type_error_cls,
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
                arg = self.host.coerce_constructor_argument(
                    arg, param, generic_params=ctor.generic_params
                )
                expr.args[arg_index] = arg
                fake_call.args[arg_index] = arg
                if arg.resolved_type is not None:
                    self.host.check_constructor_numeric_assignable(
                        param_type, arg.resolved_type
                    )
        self.host.check_constructor_kwargs(ctor, fake_call)
        if self.host.function_has_constructor_class_constraints(ctor, skip_self=True):
            ctor = (
                self.host.monomorphize_constructor_class_constraints(
                    ctor,
                    expr.args,
                    expr.kwargs,
                    skip_self=True,
                    owner_class=cls,
                )
                or ctor
            )
            self.host.infer_constructor_function(ctor, cls)
        return ctor

    def infer_new_array_expr(self, expr: HirNewExpr, target_type: HirArrayType) -> None:
        """推断数组构造器的尺寸、初始化元素和默认构造器。"""

        if expr.kwargs:
            raise self.host.type_error_cls("new array[T, N] does not accept keyword arguments")
        if len(expr.args) > 1:
            raise self.host.type_error_cls(
                "new array[T, N] expects either no arguments or one list literal"
            )
        initializer_elements = None
        if expr.args:
            if not isinstance(expr.args[0], HirListLiteral):
                raise self.host.type_error_cls(
                    "new array[T, N] initializer must be a list literal"
                )
            expr.args[0].elements = [
                self.host.infer_and_coerce_constructor_child(element, target_type.inner)
                for element in expr.args[0].elements
            ]
            initializer_elements = expr.args[0].elements
            expr.args[0].resolved_type = HirListType(inner=target_type.inner)
        size = self.host.resolve_constructor_array_size(target_type.size)
        if size == "..." and initializer_elements is not None:
            size = len(initializer_elements)
        target_type.size = size
        if size == "..." or size is None or not isinstance(size, int):
            raise self.host.type_error_cls(
                "new array[T, N]() requires a concrete compile-time size"
            )
        if size < 0:
            raise self.host.type_error_cls("Array size cannot be negative")
        if initializer_elements is not None and len(initializer_elements) != size:
            raise self.host.type_error_cls(
                f"Array constructor expected {size} elements, got {len(initializer_elements)}"
            )
        elem_type = self._resolve_type(target_type.inner)
        if (
            isinstance(elem_type, HirUnresolvedType)
            and elem_type.name in self.host.constructor_classes
            and initializer_elements is None
        ):
            cls = self.host.constructor_classes[elem_type.name]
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
                    raise self.host.type_error_cls(
                        f"new array[{elem_type.name}, N]() requires elements "
                        + "with a default constructor"
                    )
                expr.resolved_element_constructor = ctor
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)

    def _resolve_type(self, typ: HirType | None) -> HirType:
        resolved = self.host.resolve_constructor_type(typ)
        if resolved is None:
            raise self.host.type_error_cls("constructor type has no resolution")
        return resolved
