"""HIR variant/union target normalization owned by semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirConstType,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirIListType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import normalize_variant_type

__all__: list[str] = [
    "VariantTargetAnalyzer",
    "VariantTargetAnalyzerHost",
]


class VariantTargetAnalyzerHost(Protocol):
    """声明 variant target analyzer 所需的最小语义能力。"""

    @property
    def type_error_cls(self) -> type[Exception]:
        """返回类型错误异常类。"""
        ...

    def resolve_variant_target_type(self, typ: HirType) -> HirType | None:
        """解析 variant target 类型。"""
        ...

    def check_variant_member_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查 variant member 的可赋值性。"""
        ...

    def coerce_variant_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换 variant 参数表达式。"""
        ...

    def resolve_variant_array_size(self, size: object) -> int | str | None:
        """解析 variant 数组尺寸。"""
        ...

    def check_variant_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """检查 variant runtime 类型的可哈希性。"""
        ...

    def infer_variant_expr(self, expr: HirExpression) -> None:
        """推断 variant 表达式。"""
        ...

    def coerce_variant_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换 variant 类型对象值。"""
        ...

    def coerce_variant_member_type_object_value(
        self, expr: HirExpression, expected_type: HirTypeObjectType
    ) -> HirExpression:
        """按单个 type-object member 转换 variant 值。"""
        ...

    def bind_variant_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """绑定 variant cref 参数。"""
        ...

    def check_variant_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查 variant 目标的可赋值性。"""
        ...

    @property
    def variant_classes(self) -> dict[str, HirClass]:
        """返回当前模块的 variant class 索引。"""
        ...

    def coerce_variant_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """转换 variant 调用参数。"""
        ...

    def check_variant_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """检查 variant 调用关键字参数。"""
        ...

    def check_variant_interface_call_args(
        self, call: HirCall, func: HirFunction
    ) -> None:
        """检查 variant interface 调用参数。"""
        ...

    def resolve_variant_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """解析 variant 调用对应的方法。"""
        ...


@dataclass(slots=True)
class VariantTargetAnalyzer:
    """拥有 variant/union target 的识别与规范化。"""

    host: VariantTargetAnalyzerHost

    def _normalize_type(self, typ: HirType) -> HirType:
        """返回 variant normalization 所需的非空解析类型。"""

        resolved = self.host.resolve_variant_target_type(typ)
        if resolved is None:
            raise self.host.type_error_cls(f"Unresolved variant target type: {typ}")
        return resolved

    def is_variant_target(self, typ: HirType) -> bool:
        """判断类型是否为 variant family 的可存储目标。"""

        resolved = self.host.resolve_variant_target_type(typ)
        return isinstance(resolved, (HirVariantType, HirUnionType))

    def target_type(self, typ: HirType) -> HirVariantType:
        """将 variant 或 union 目标规范化为 ``HirVariantType``。"""

        resolved = self.host.resolve_variant_target_type(typ)
        if isinstance(resolved, HirVariantType):
            return normalize_variant_type(resolved, self._normalize_type)
        if isinstance(resolved, HirUnionType):
            return normalize_variant_type(
                HirVariantType(members=resolved.members),
                self._normalize_type,
            )
        raise self.host.type_error_cls(f"Expected variant target type, got {resolved}")

    def select_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        """返回首个可接收值类型的 variant member 下标。"""

        for index, member in enumerate(variant_type.members):
            try:
                self.host.check_variant_member_assignable(member, value_type)
            except self.host.type_error_cls:
                continue
            return index
        return None

    def storage_type_context(self, typ: HirType) -> HirType:
        """递归将 variant family 与容器元素转换为 storage context。"""

        if isinstance(typ, HirIListType):
            raise self.host.type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        typ = self._normalize_type(typ)
        if isinstance(typ, HirIListType):
            raise self.host.type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        if isinstance(typ, HirUnionType):
            return normalize_variant_type(
                HirVariantType(
                    members=[self.storage_type_context(member) for member in typ.members]
                ),
                self._normalize_type,
            )
        if isinstance(typ, HirVariantType):
            typ.members = [self.storage_type_context(member) for member in typ.members]
            return normalize_variant_type(typ, self._normalize_type)
        if isinstance(typ, HirListType):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self.storage_type_context(typ.key)
            typ.value = self.storage_type_context(typ.value)
            return typ
        if isinstance(typ, HirSetType):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self.storage_type_context(element) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType)):
            typ.inner = self.storage_type_context(typ.inner)
            return typ
        if isinstance(typ, HirFuncType):
            typ.return_type = (
                self.storage_type_context(typ.return_type)
                if typ.return_type is not None
                else None
            )
            return typ
        return typ

    def coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """按 storage target 递归改写容器、引用与数组表达式。"""

        expected_type = self._normalize_type(expected_type)
        if isinstance(expr, HirListLiteral) and isinstance(expected_type, HirListType):
            expr.elements = [
                self.coerce_storage_value(element, expected_type.inner)
                for element in expr.elements
            ]
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirListLiteral) and isinstance(expected_type, HirIListType):
            list_type = HirListType(inner=expected_type.inner)
            expr.elements = [
                self.coerce_storage_value(element, list_type.inner)
                for element in expr.elements
            ]
            expr.resolved_type = list_type
            return expr
        if isinstance(expr, HirDictLiteral) and isinstance(expected_type, HirDictType):
            expr.entries = [
                (
                    self.coerce_storage_value(key, expected_type.key),
                    self.coerce_storage_value(value, expected_type.value),
                )
                for key, value in expr.entries
            ]
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirSetLiteral) and isinstance(expected_type, HirSetType):
            expr.elements = [
                self.coerce_storage_value(element, expected_type.inner)
                for element in expr.elements
            ]
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirTupleLiteral) and isinstance(expected_type, HirTupleType):
            if len(expr.elements) == len(expected_type.elements):
                expr.elements = [
                    self.coerce_storage_value(element, element_type)
                    for element, element_type in zip(
                        expr.elements, expected_type.elements
                    )
                ]
                expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirArrayConsExpr) and isinstance(expected_type, HirArrayType):
            expr.elements = [
                self.coerce_storage_value(element, expected_type.inner)
                for element in expr.elements
            ]
            expr.element_type = expected_type.inner
            actual_type = (
                self._normalize_type(expr.resolved_type)
                if expr.resolved_type is not None
                else None
            )
            if (
                isinstance(actual_type, HirArrayType)
                and self.host.resolve_variant_array_size(expected_type.size) == "..."
            ):
                expected_type.size = actual_type.size
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirRefExpr) and isinstance(expected_type, HirRefType):
            expr.expected_reference_type = expected_type
        if isinstance(expr, HirCrefExpr) and isinstance(expected_type, HirCrefType):
            expr.expected_reference_type = expected_type
        return self.host.coerce_variant_argument_expr(expr, expected_type)

    def infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """先推断再递归 coercion 一个 storage expression。"""

        expected_type = self._normalize_type(expected_type)
        if isinstance(expr, HirListLiteral) and isinstance(expected_type, HirListType):
            expr.elements = [
                self.infer_and_coerce_storage_child(element, expected_type.inner)
                for element in expr.elements
            ]
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirListLiteral) and isinstance(expected_type, HirIListType):
            list_type = HirListType(inner=expected_type.inner)
            expr.elements = [
                self.infer_and_coerce_storage_child(element, list_type.inner)
                for element in expr.elements
            ]
            expr.resolved_type = list_type
            return expr
        if isinstance(expr, HirDictLiteral) and isinstance(expected_type, HirDictType):
            self.host.check_variant_hashable_runtime_type(expected_type.key, "dict key")
            expr.entries = [
                (
                    self.infer_and_coerce_storage_child(key, expected_type.key),
                    self.infer_and_coerce_storage_child(value, expected_type.value),
                )
                for key, value in expr.entries
            ]
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirSetLiteral) and isinstance(expected_type, HirSetType):
            self.host.check_variant_hashable_runtime_type(
                expected_type.inner, "set element"
            )
            expr.elements = [
                self.infer_and_coerce_storage_child(element, expected_type.inner)
                for element in expr.elements
            ]
            expr.resolved_type = expected_type
            return expr
        self.host.infer_variant_expr(expr)
        return self.coerce_storage_value(expr, expected_type)

    def infer_and_coerce_storage_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """推断一个 storage child 并验证其最终 resolved type。"""

        expected_type = self._normalize_type(expected_type)
        if isinstance(expr, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            expr = self.infer_storage_expr(expr, expected_type)
        else:
            self.host.infer_variant_expr(expr)
        expr = self.coerce_storage_value(expr, expected_type)
        if expr.resolved_type is None:
            raise self.host.type_error_cls("Variant storage value has no resolved type")
        resolved_type = self._normalize_type(expr.resolved_type)
        self.host.check_variant_member_assignable(expected_type, resolved_type)
        return expr

    def box_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """将表达式包装为目标 variant，并修正 ref-like member。"""

        value = self._coerce_variant_type_object_members(value, target_type)
        resolved_type = value.resolved_type
        if resolved_type is None:
            raise self.host.type_error_cls("Variant value has no resolved type")
        value_type = self._normalize_type(resolved_type)
        if isinstance(value_type, HirVariantType):
            self.host.check_variant_assignable(self.target_type(target_type), value_type)
            return cast(HirVariantConsExpr, value)

        boxed = HirVariantConsExpr(
            variant_type=self.target_type(target_type),
            value=value,
        )
        self.host.infer_variant_expr(boxed)
        self.coerce_selected_ref_like_variant_member(boxed)
        return boxed

    def _coerce_variant_type_object_members(
        self, value: HirExpression, target_type: HirType
    ) -> HirExpression:
        """按 variant 的每个 type-object member 尝试转换 class alias 值。"""

        variant_type = self.target_type(target_type)
        if not any(
            isinstance(self._normalize_type(member), HirTypeObjectType)
            for member in variant_type.members
        ):
            return value
        for member in variant_type.members:
            member_type = self._normalize_type(member)
            if not isinstance(member_type, HirTypeObjectType):
                continue
            coerced = self.host.coerce_variant_member_type_object_value(
                value, member_type
            )
            if coerced is not value:
                value = coerced
            resolved_type = value.resolved_type
            if resolved_type is not None and isinstance(
                self._normalize_type(resolved_type), HirTypeObjectType
            ):
                return value
        return value

    def coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """为选中的 ref/cref member 设置 expected type 并重新推断。"""

        selected_index = expr.selected_index
        if selected_index is None:
            raise self.host.type_error_cls("Variant constructor has no selected member")
        selected_member_type = self._normalize_type(
            expr.variant_type.members[selected_index]
        )
        if isinstance(expr.value, HirRefExpr) and isinstance(
            selected_member_type, HirRefType
        ):
            expr.value.expected_reference_type = selected_member_type
        if not isinstance(selected_member_type, HirCrefType):
            return
        if isinstance(expr.value, HirCrefExpr):
            expr.value.expected_reference_type = selected_member_type
            return
        expr.value = self.host.bind_variant_cref_argument(
            expr.value, selected_member_type
        )
        if isinstance(expr.value, (HirRefExpr, HirCrefExpr)):
            expr.value.expected_reference_type = selected_member_type
        expr.resolved_type = None
        self.host.infer_variant_expr(expr)

    def resolve_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """解析 variant 各成员上的同名方法并验证共同返回类型。"""

        if not isinstance(expr.callee, (HirNameRef, HirAttr)):
            return None
        variant_type = (
            self.host.resolve_variant_target_type(obj_type)
            if obj_type is not None
            else None
        )
        if not isinstance(variant_type, HirVariantType):
            return None
        cases: list[tuple[int, HirType, HirFunction]] = []
        return_type: HirType | None = None
        for index, raw_member_type in enumerate(variant_type.members):
            member_type = self._normalize_type(raw_member_type)
            owner_type = member_type
            if isinstance(owner_type, HirTypeObjectType):
                inner_type = self._normalize_type(owner_type.inner)
                if not isinstance(inner_type, HirUnresolvedType) or (
                    inner_type.name not in self.host.variant_classes
                ):
                    raise self.host.type_error_cls(
                        f"variant member {member_type} has no static method {expr.callee.name}"
                    )
                cls = self.host.variant_classes[inner_type.name]
                call = HirCall(
                    callee=HirNameRef(name=expr.callee.name),
                    args=expr.args,
                    kwargs=expr.kwargs,
                )
                method_overloads = lookup_method_overloads(
                    cls,
                    expr.callee.name,
                    self.host.variant_classes,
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
                        raise self.host.type_error_cls(
                            f"variant member {member_type} has no static method {expr.callee.name}"
                        )
                else:
                    method = resolve_call_overload(
                        method_overloads,
                        f"{inner_type.name}.{expr.callee.name}",
                        call,
                        resolve_type=self._normalize_type,
                        check_assignable=self.host.check_variant_assignable,
                        error_type=self.host.type_error_cls,
                    )
                self.host.coerce_variant_call_args(call, method)
                self.host.check_variant_call_kwargs(method, call)
                if method.is_interface_abi:
                    self.host.check_variant_interface_call_args(call, method)
            else:
                if isinstance(owner_type, (HirRefType, HirCrefType, HirVrefType)):
                    owner_type = self._normalize_type(owner_type.inner)
                if not isinstance(owner_type, HirUnresolvedType) or (
                    owner_type.name not in self.host.variant_classes
                ):
                    raise self.host.type_error_cls(
                        f"variant member {member_type} has no method {expr.callee.name}"
                    )
                cls = self.host.variant_classes[owner_type.name]
                call = HirCall(
                    callee=HirNameRef(name=expr.callee.name),
                    args=expr.args,
                    kwargs=expr.kwargs,
                )
                method = self.host.resolve_variant_method_by_call(
                    cls, expr.callee.name, call
                )
                if method is None:
                    raise self.host.type_error_cls(
                        f"variant member {member_type} has no method {expr.callee.name}"
                    )
                self.host.coerce_variant_call_args(call, method, skip_self=True)
                self.host.check_variant_call_kwargs(method, call)
            method_return = (
                self._normalize_type(method.return_type)
                if method.return_type is not None
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            if return_type is None:
                return_type = method_return
            else:
                self.host.check_variant_assignable(return_type, method_return)
                self.host.check_variant_assignable(method_return, return_type)
            cases.append((index, member_type, method))
        return cases
