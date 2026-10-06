"""Type-checking responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import Protocol, override

from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassType,
    HirNode,
    HirParam,
    HirType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.semantic_analysis.type_checks import TypeCheckSupportMixin

__all__ = ["TypeCheckAnalyzer", "TypeCheckHost"]


class TypeCheckHost(Protocol):
    """Type-checking closure 的显式外部协作边界。"""

    def type_check_classes(self) -> dict[str, HirClass]:
        """返回当前模块的 class 索引。"""
        ...

    def type_check_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换当前模块的 class 索引。"""
        ...

    def type_check_class_aliases(self) -> dict[str, HirClass]:
        """返回当前模块的 class alias 索引。"""
        ...

    def type_check_replace_class_aliases(self, value: dict[str, HirClass]) -> None:
        """替换当前模块的 class alias 索引。"""
        ...

    def type_check_type_aliases(self) -> dict[str, HirType]:
        """返回当前模块的 type alias 索引。"""
        ...

    def type_check_replace_type_aliases(self, value: dict[str, HirType]) -> None:
        """替换当前模块的 type alias 索引。"""
        ...

    def type_check_resolving_type_aliases(self) -> set[str]:
        """返回当前正在解析的 alias 集合。"""
        ...

    def type_check_replace_resolving_type_aliases(self, value: set[str]) -> None:
        """替换当前正在解析的 alias 集合。"""
        ...

    def type_check_mono_instances(self) -> list[HirFunction]:
        """返回待追加的单态化函数。"""
        ...

    def type_check_replace_mono_instances(self, value: list[HirFunction]) -> None:
        """替换待追加的单态化函数。"""
        ...

    def type_check_error_cls(self) -> type[Exception]:
        """返回类型检查异常类。"""
        ...

    def type_check_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """校验 class interface 的运行时 vref 能力。"""
        ...

    def type_check_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """校验 protocol 的运行时 vref 能力。"""
        ...

    def type_check_is_class_interface_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 class interface。"""
        ...

    def type_check_normalize_class_interface_target_type(
        self, typ: HirType
    ) -> HirType:
        """规范化 class interface 目标类型。"""
        ...

    def type_check_infer_class(self, cls: HirClass) -> None:
        """推断类型检查需要的 class。"""
        ...

    def type_check_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回 hard protocol 的要求方法。"""
        ...

    def type_check_class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回静态 interface 的要求方法。"""
        ...

    def type_check_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """查找 class 对 requirement 的具体实现。"""
        ...

    def type_check_class_interface_type_name(self, typ: HirType | None) -> str | None:
        """返回 class interface 名称。"""
        ...

    def type_check_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """判断 class interface 是否有可检查 surface。"""
        ...

    def type_check_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """判断实际类型是否满足 class interface。"""
        ...

    def type_check_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """判断 class 是否满足 protocol。"""
        ...

    def type_check_is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""
        ...

    def type_check_kind_name(self, typ: HirType) -> str:
        """返回类型诊断名称。"""
        ...

    def type_check_select_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        """选择匹配的 variant 成员。"""
        ...

    def type_check_variant_target_type(self, typ: HirType) -> HirVariantType:
        """规范化 variant 目标类型。"""
        ...

    def type_check_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """返回 callable 参数列表。"""
        ...

    def type_check_ensure_function_inferred(self, func: HirFunction) -> None:
        """确保函数已完成推断。"""
        ...

    def type_check_clear_inferred_function(self, func: HirFunction) -> None:
        """清除函数推断标记。"""
        ...

    def type_check_type_key(self, typ: HirType | None) -> str:
        """生成稳定的类型 key。"""
        ...

    def type_check_resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        """解析泛型 class 类型。"""
        ...


class TypeCheckAnalyzer(TypeCheckSupportMixin):
    """拥有解析、赋值、运行时形状与 callable ABI 的完整职责闭包。

    该对象内部仍可使用五个紧密递归的 type-check mixin；跨职责依赖统一
    通过 ``TypeCheckHost`` 显式访问，不再把这些方法注入 composition root。
    """

    _host: TypeCheckHost
    _type_error_cls: type[Exception]

    def __init__(self, host: TypeCheckHost) -> None:
        self._host = host
        self._type_error_cls = host.type_check_error_cls()

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.type_check_classes()

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.type_check_replace_classes(value)

    @property
    @override
    def _class_aliases(self) -> dict[str, HirClass]:
        return self._host.type_check_class_aliases()

    @_class_aliases.setter
    def _class_aliases(self, value: dict[str, HirClass]) -> None:
        self._host.type_check_replace_class_aliases(value)

    @property
    @override
    def _type_aliases(self) -> dict[str, HirType]:
        return self._host.type_check_type_aliases()

    @_type_aliases.setter
    def _type_aliases(self, value: dict[str, HirType]) -> None:
        self._host.type_check_replace_type_aliases(value)

    @property
    @override
    def _resolving_type_aliases(self) -> set[str]:
        return self._host.type_check_resolving_type_aliases()

    @_resolving_type_aliases.setter
    def _resolving_type_aliases(self, value: set[str]) -> None:
        self._host.type_check_replace_resolving_type_aliases(value)

    @property
    @override
    def _mono_instances(self) -> list[HirFunction]:
        return self._host.type_check_mono_instances()

    @_mono_instances.setter
    def _mono_instances(self, value: list[HirFunction]) -> None:
        self._host.type_check_replace_mono_instances(value)

    @override
    def _ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        self._host.type_check_ensure_class_interface_can_be_runtime_vref(interface_type)

    @override
    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        self._host.type_check_ensure_protocol_can_be_runtime_vref(protocol_type)

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        return self._host.type_check_is_class_interface_type(typ)

    @override
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        return self._host.type_check_normalize_class_interface_target_type(typ)

    @override
    def _infer_class(self, cls: HirClass) -> None:
        self._host.type_check_infer_class(cls)

    @override
    def _class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        return self._host.type_check_class_hard_requirement_methods_for_type(interface_type)

    @override
    def _class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        return self._host.type_check_class_static_interface_methods_for_type(interface_type)

    @override
    def _class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        return self._host.type_check_class_concrete_method_for_requirement(
            cls, requirement
        )

    @override
    def _class_interface_type_name(self, typ: HirType | None) -> str | None:
        return self._host.type_check_class_interface_type_name(typ)

    @override
    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        return self._host.type_check_class_interface_target_has_surface(interface_type)

    @override
    def _class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        return self._host.type_check_class_satisfies_class_interface(
            actual_type, interface_type
        )

    @override
    def _class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        return self._host.type_check_class_satisfies_protocol(cls_type, protocol_type)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.type_check_is_protocol_type(typ)

    @override
    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = self._classes.get(current_name)
            if current is None:
                continue
            for parent in direct_nominal_base_names(current):
                if parent == base_name:
                    return True
                stack.append(parent)
        return False

    @override
    def _kind_name(self, t: HirType) -> str:
        return self._host.type_check_kind_name(t)

    @override
    def _select_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        return self._host.type_check_select_variant_member(variant_type, value_type)

    @override
    def _variant_target_type(self, typ: HirType) -> HirVariantType:
        return self._host.type_check_variant_target_type(typ)

    @override
    def _callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        return self._host.type_check_callable_params(func, param_offset=param_offset)

    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None:
        self._host.type_check_ensure_function_inferred(func)

    @override
    def _clear_inferred_function(self, func: HirFunction) -> None:
        self._host.type_check_clear_inferred_function(func)

    @override
    def _type_key(self, typ: HirType | None) -> str:
        return self._host.type_check_type_key(typ)

    @override
    def _resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        return self._host.type_check_resolve_generic_class_type(typ)

    def resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析类型别名、泛型实例与运行时包装。"""

        return self._resolve_type(typ)

    def check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """检查两个 HIR 类型的赋值兼容性。"""

        self._check_assignable(declared, inferred)

    def check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查显式数值转换是否允许。"""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def check_callable_param_compatible(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查 callable 参数的逆变兼容性。"""

        self._check_callable_param_compatible(declared, inferred)

    def check_callable_argument_assignable(
        self, parameter_type: HirType, argument_type: HirType
    ) -> None:
        """按 callable 参数方向检查实参与形参。"""

        self._check_callable_argument_assignable(parameter_type, argument_type)

    def check_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """检查运行时容器键或元素是否可哈希。"""

        self._check_hashable_runtime_type(typ, role)

    def type_object_static_interface_assignable(
        self, declared_inner: HirType, inferred_inner: HirType
    ) -> bool:
        """检查 type object 的静态 interface 赋值关系。"""

        return self._type_object_static_interface_assignable(
            declared_inner, inferred_inner
        )

    def check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """检查 function value 逃逸到稳定 runtime ABI 的合法性。"""

        self._check_function_value_runtime_escape(
            declared, value, context=context
        )

    def class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        """判断 class interface 是否具有可用 surface。"""

        return self._class_interface_target_has_surface(interface_type)

    def clear_inferred_function(self, func: HirFunction) -> None:
        """清理单态化函数的推断状态。"""

        self._clear_inferred_function(func)

    def type_key(self, typ: HirType | None) -> str:
        """返回用于函数特化命名的稳定类型键。"""

        return self._type_key(typ)

    def is_subclass(self, cls_name: str, base_name: str) -> bool:
        """判断 nominal class 继承关系。"""

        return self._is_subclass(cls_name, base_name)

    def is_none_type(self, typ: HirType) -> bool:
        """判断解析后的类型是否为 None。"""

        return self._is_none_type(typ)

    def is_slice_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 slice。"""

        return self._is_slice_type(typ)

    def is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        """判断类型是否为可参与数值提升的 primitive。"""

        return self._is_numeric_primitive_type(typ)

    def resolve_array_size(self, size: object) -> int | str | None:
        """解析固定数组长度表达式。"""

        if size is not None and not isinstance(size, (int, str, HirNode)):
            raise TypeError("unsupported array size value")
        return self._resolve_array_size(size)

    def resolve_generic_class_type(self, typ: HirGenericClassType) -> HirUnresolvedType:
        """解析泛型 class 类型到具体 unresolved class。"""

        return self._resolve_generic_class_type(typ)

    def callable_runtime_param_type(self, param_type: HirType) -> HirType:
        """返回 callable 参数的运行时 ABI 类型。"""

        return self._callable_runtime_param_type(param_type)

    def callable_duck_instance(
        self, target: HirFunction, concrete_types: dict[str, HirType]
    ) -> HirFunction:
        """创建或复用 duck callable 特化实例。"""

        return self._callable_duck_instance(target, concrete_types)

    def callable_union_instance(
        self, target: HirFunction, concrete_types: dict[int, HirType]
    ) -> HirFunction:
        """创建或复用 union callable 特化实例。"""

        return self._callable_union_instance(target, concrete_types)

    def prepare_callable_union_dispatch(
        self, declared: HirType, target: HirFunction
    ) -> None:
        """准备 callable union 的运行时 dispatch 表。"""

        self._prepare_callable_union_dispatch(declared, target)

    def specialize_function_value_for_callable_type(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """按 callable 类型特化函数值。"""

        return self._specialize_function_value_for_callable_type(target, declared)

    def function_value_target(self, value: HirExpression) -> HirFunction | None:
        """解析表达式对应的 function value 目标。"""

        return self._function_value_target(value)
