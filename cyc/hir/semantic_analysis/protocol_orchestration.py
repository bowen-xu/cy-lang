"""Protocol inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, overload, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassType,
    HirModule,
    HirProtocol,
    HirStatement,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVrefExpr,
)
from cyc.hir.semantic_analysis.protocol import ProtocolInferenceMixin

__all__: list[str] = ["ProtocolInferenceAnalyzer", "ProtocolInferenceHost"]


class ProtocolInferenceHost(Protocol):
    """声明 protocol inference 所需的跨 feature 语义能力。"""

    @property
    def protocol_inference_module(self) -> HirModule | None:
        """返回当前推断模块。"""
        ...

    @protocol_inference_module.setter
    def protocol_inference_module(self, value: HirModule | None) -> None:
        """替换当前推断模块。"""
        ...

    @property
    def protocol_inference_classes(self) -> dict[str, HirClass]:
        """返回 class 索引。"""
        ...

    @protocol_inference_classes.setter
    def protocol_inference_classes(self, value: dict[str, HirClass]) -> None:
        """替换 class 索引。"""
        ...

    @property
    def protocol_inference_class_aliases(self) -> dict[str, HirClass]:
        """返回 class alias 索引。"""
        ...

    @protocol_inference_class_aliases.setter
    def protocol_inference_class_aliases(self, value: dict[str, HirClass]) -> None:
        """替换 class alias 索引。"""
        ...

    @property
    def protocol_inference_type_aliases(self) -> dict[str, HirType]:
        """返回 type alias 索引。"""
        ...

    @protocol_inference_type_aliases.setter
    def protocol_inference_type_aliases(self, value: dict[str, HirType]) -> None:
        """替换 type alias 索引。"""
        ...

    @property
    def protocol_inference_protocols(self) -> dict[str, HirProtocol]:
        """返回 protocol 索引。"""
        ...

    @protocol_inference_protocols.setter
    def protocol_inference_protocols(self, value: dict[str, HirProtocol]) -> None:
        """替换 protocol 索引。"""
        ...

    @property
    def protocol_inference_resolving_type_aliases(self) -> set[str]:
        """返回正在解析的 type alias 集合。"""
        ...

    @protocol_inference_resolving_type_aliases.setter
    def protocol_inference_resolving_type_aliases(self, value: set[str]) -> None:
        """替换正在解析的 type alias 集合。"""
        ...

    @property
    def protocol_inference_module_assigned(self) -> set[str]:
        """返回模块级确定赋值集合。"""
        ...

    @protocol_inference_module_assigned.setter
    def protocol_inference_module_assigned(self, value: set[str]) -> None:
        """替换模块级确定赋值集合。"""
        ...

    @property
    def protocol_inference_grounding(self) -> GroundingSpace:
        """返回当前模块的 grounding space。"""
        ...

    @protocol_inference_grounding.setter
    def protocol_inference_grounding(self, value: GroundingSpace) -> None:
        """替换当前模块的 grounding space。"""
        ...

    @property
    def protocol_inference_inferred_protocols(self) -> set[int]:
        """返回已完成推断的 protocol 标识。"""
        ...

    @protocol_inference_inferred_protocols.setter
    def protocol_inference_inferred_protocols(self, value: set[int]) -> None:
        """替换已完成推断的 protocol 标识。"""
        ...

    @property
    def protocol_inference_inferring_protocols(self) -> set[int]:
        """返回正在推断的 protocol 标识。"""
        ...

    @protocol_inference_inferring_protocols.setter
    def protocol_inference_inferring_protocols(self, value: set[int]) -> None:
        """替换正在推断的 protocol 标识。"""
        ...

    def protocol_inference_type_error_cls(self) -> type[Exception]:
        """返回类型错误类。"""
        ...

    def protocol_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查类型赋值性。"""
        ...

    def protocol_inference_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """替换 class 绑定并返回原索引。"""
        ...

    def protocol_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断子表达式。"""
        ...

    def protocol_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析类型。"""
        ...

    def protocol_inference_bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        """绑定 generic 实参类型。"""
        ...

    def protocol_inference_clear_inferred_function(self, func: HirFunction) -> None:
        """清理函数的已推断状态。"""
        ...

    def protocol_inference_closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """返回 closed-interface 值不匹配诊断。"""
        ...

    def protocol_inference_complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """补全 generic class 默认类型参数。"""
        ...

    def protocol_inference_generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """返回 generic class 类型的具体实例。"""
        ...

    def protocol_inference_infer_class(self, cls: HirClass) -> None:
        """推断 class。"""
        ...

    def protocol_inference_infer_function(self, func: HirFunction) -> None:
        """推断函数。"""
        ...

    def protocol_inference_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """在 owner class 上下文中推断函数。"""
        ...

    def protocol_inference_infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """推断 vref 表达式。"""
        ...

    def protocol_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """判断 class 继承关系。"""
        ...

    def protocol_inference_resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """按调用实参解析成员方法。"""
        ...

    def protocol_inference_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """替换类型中的 generic 参数。"""
        ...

    def protocol_inference_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """替换语句中的 type-object 表达式。"""
        ...

    def protocol_inference_validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """校验 closed-interface 签名默认值。"""
        ...


class ProtocolInferenceAnalyzer(ProtocolInferenceMixin):
    """拥有 protocol 声明、class interface 与 runtime surface 职责闭包。"""

    _host: ProtocolInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: ProtocolInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.protocol_inference_type_error_cls()

    @property
    @override
    def _module(self) -> HirModule | None:
        return self._host.protocol_inference_module

    @_module.setter
    def _module(self, value: HirModule | None) -> None:
        self._host.protocol_inference_module = value

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.protocol_inference_classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.protocol_inference_classes = value

    @property
    @override
    def _class_aliases(self) -> dict[str, HirClass]:
        return self._host.protocol_inference_class_aliases

    @_class_aliases.setter
    def _class_aliases(self, value: dict[str, HirClass]) -> None:
        self._host.protocol_inference_class_aliases = value

    @property
    @override
    def _type_aliases(self) -> dict[str, HirType]:
        return self._host.protocol_inference_type_aliases

    @_type_aliases.setter
    def _type_aliases(self, value: dict[str, HirType]) -> None:
        self._host.protocol_inference_type_aliases = value

    @property
    @override
    def _protocols(self) -> dict[str, HirProtocol]:
        return self._host.protocol_inference_protocols

    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None:
        self._host.protocol_inference_protocols = value

    @property
    @override
    def _resolving_type_aliases(self) -> set[str]:
        return self._host.protocol_inference_resolving_type_aliases

    @_resolving_type_aliases.setter
    def _resolving_type_aliases(self, value: set[str]) -> None:
        self._host.protocol_inference_resolving_type_aliases = value

    @property
    @override
    def _module_assigned(self) -> set[str]:
        return self._host.protocol_inference_module_assigned

    @_module_assigned.setter
    def _module_assigned(self, value: set[str]) -> None:
        self._host.protocol_inference_module_assigned = value

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        return self._host.protocol_inference_grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._host.protocol_inference_grounding = value

    @property
    @override
    def _inferred_protocols(self) -> set[int]:
        return self._host.protocol_inference_inferred_protocols

    @_inferred_protocols.setter
    def _inferred_protocols(self, value: set[int]) -> None:
        self._host.protocol_inference_inferred_protocols = value

    @property
    @override
    def _inferring_protocols(self) -> set[int]:
        return self._host.protocol_inference_inferring_protocols

    @_inferring_protocols.setter
    def _inferring_protocols(self, value: set[int]) -> None:
        self._host.protocol_inference_inferring_protocols = value

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.protocol_inference_check_assignable(declared, inferred)

    @override
    def _replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        return self._host.protocol_inference_replace_class_bindings(classes)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.protocol_inference_infer_expr(expr)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.protocol_inference_resolve_type(typ)

    @override
    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        self._host.protocol_inference_bind_generic_arg_types(
            annotation, actual, generic_names, type_args
        )

    @override
    def _clear_inferred_function(self, func: HirFunction) -> None:
        self._host.protocol_inference_clear_inferred_function(func)

    @override
    def _closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        return self._host.protocol_inference_closed_interface_value_mismatch(
            expected, actual
        )

    @override
    def _complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        return self._host.protocol_inference_complete_generic_class_type_args(
            target, type_args
        )

    @override
    def _generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        return self._host.protocol_inference_generic_class_instance_for_type(
            typ, target
        )

    @override
    def _infer_class(self, cls: HirClass) -> None:
        self._host.protocol_inference_infer_class(cls)

    @override
    def _infer_function(self, func: HirFunction) -> None:
        self._host.protocol_inference_infer_function(func)

    @override
    def _infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        self._host.protocol_inference_infer_function_with_owner_class(func, owner_class)

    @override
    def _infer_vref_expr(self, expr: HirVrefExpr) -> None:
        self._host.protocol_inference_infer_vref_expr(expr)

    @override
    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        return self._host.protocol_inference_is_subclass(cls_name, base_name)

    @override
    def _resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        return self._host.protocol_inference_resolve_method_by_call(
            cls, method_name, call
        )

    @override
    def _substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        return self._host.protocol_inference_substitute_type_args(typ, type_args)

    @override
    def _substitute_type_object_exprs[NodeT: (HirExpression, HirStatement)](
        self, node: NodeT, type_args: Mapping[str, HirType]
    ) -> NodeT:
        return self._host.protocol_inference_substitute_type_object_exprs(
            node, type_args
        )

    @override
    def _validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        self._host.protocol_inference_validate_closed_interface_signature_defaults(
            method
        )

    def class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        """判断 class interface 是否具有 method surface。"""

        return self._class_interface_target_has_surface(interface_type)

    def normalize_class_protocol_impls(self, cls: HirClass) -> None:
        """规范化 class 的 protocol 实现声明。"""

        self._normalize_class_protocol_impls(cls)

    def protocol_storage_type(self, typ: HirType) -> HirType:
        """返回 protocol 值的 storage 类型。"""

        return self._protocol_storage_type(typ)

    def substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        """替换 associated type 引用。"""

        return self._substitute_associated_types(typ, bindings)

    def type_associated_type_ref_names(self, typ: HirType | None) -> set[str]:
        """返回类型中的 associated type 引用名称。"""

        return self._type_associated_type_ref_names(typ)

    def type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        """返回类型中尚未解析的 associated type 名称。"""

        return self._type_unresolved_associated_names(typ, associated_names)

    def cache_protocol_runtime_classes(self) -> None:
        """缓存 protocol runtime class 映射。"""

        self._cache_protocol_runtime_classes()

    def check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """校验 class 的显式 protocol 实现。"""

        self._check_explicit_protocol_impls(cls)

    def check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        """校验 protocol 返回值。"""

        self._check_protocol_return_value(protocol_type, expr)

    def class_associated_type_base_bindings(self, cls: HirClass) -> dict[str, HirType]:
        """返回 class 基类提供的 associated type 绑定。"""

        return self._class_associated_type_base_bindings(cls)

    def class_associated_type_decls(self, cls: HirClass) -> list[HirAssociatedTypeDecl]:
        """返回 class interface 的 associated type 声明。"""

        return self._class_associated_type_decls(cls)

    def class_associated_type_defaults(self, cls: HirClass) -> dict[str, HirType]:
        """返回 class interface 的 associated type 默认值。"""

        return self._class_associated_type_defaults(cls)

    def class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """返回 requirement 对应的 concrete class 方法。"""

        return self._class_concrete_method_for_requirement(cls, requirement)

    def class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回 class interface 的 hard requirement 方法。"""

        return self._class_hard_requirement_methods_for_type(interface_type)

    def class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回 class interface 的 method surface。"""

        return self._class_interface_methods_for_type(interface_type)

    def class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """返回 class interface runtime 类型绑定。"""

        return self._class_interface_runtime_bindings(interface_type)

    def class_interface_type_name(self, typ: HirType | None) -> str | None:
        """返回 class interface 类型名称。"""

        return self._class_interface_type_name(typ)

    def class_missing_associated_type_bindings_for_interface(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """返回 class interface 缺失的 associated type 绑定。"""

        return self._class_missing_associated_type_bindings_for_interface(
            interface_type, actual_cls
        )

    def class_missing_interface_methods_for_type(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """返回 class interface 缺失的方法。"""

        return self._class_missing_interface_methods_for_type(
            interface_type, actual_cls
        )

    def class_requirement_key(self, method: HirFunction) -> tuple[object, ...]:
        """返回 class interface requirement 键。"""

        return self._class_requirement_key(method)

    def class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """物化 class runtime interface 方法。"""

        return self._class_runtime_interface_method(
            method, bindings, interface_key, owner_base_name
        )

    def class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """判断 concrete class 是否满足 class interface。"""

        return self._class_satisfies_class_interface(actual_type, interface_type)

    def class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """判断 class 是否结构满足 protocol。"""

        return self._class_satisfies_protocol(cls_type, protocol_type)

    def class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """判断 class 是否满足 runtime protocol。"""

        return self._class_satisfies_protocol_runtime(cls_type, protocol_type)

    def coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """转换 protocol 值。"""

        return self._coerce_protocol_value(expected_type, expr)

    def ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """校验 class interface 可用于 runtime vref。"""

        self._ensure_class_interface_can_be_runtime_vref(interface_type)

    def ensure_concrete_class(self, cls: HirClass, context: str) -> None:
        """校验 class 可具体实例化。"""

        self._ensure_concrete_class(cls, context)

    def ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        """校验 protocol 可用于 runtime vref。"""

        self._ensure_protocol_can_be_runtime_vref(protocol_type)

    def infer_protocol(self, protocol: HirProtocol) -> None:
        """推断 protocol 声明。"""

        self._infer_protocol(protocol)

    def is_class_interface_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 class interface。"""

        return self._is_class_interface_type(typ)

    def is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""

        return self._is_protocol_type(typ)

    def iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """返回 iterator protocol 方法对。"""

        return self._iterator_protocol_methods(typ)

    def normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        """规范化 class interface target 类型。"""

        return self._normalize_class_interface_target_type(typ)

    def protocol_interface_methods(self, protocol_type: HirType) -> list[HirFunction]:
        """返回 protocol interface 方法。"""

        return self._protocol_interface_methods(protocol_type)

    def protocol_runtime_key(self, protocol_type: HirType) -> str:
        """返回 protocol runtime 键。"""

        return self._protocol_runtime_key(protocol_type)

    def record_class_interface_runtime_target(self, interface_type: HirType) -> None:
        """记录 class interface runtime target。"""

        self._record_class_interface_runtime_target(interface_type)

    def resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """解析 sequence getitem 方法。"""

        return self._resolve_sequence_getitem(obj_type, expr)

    def resolve_sequence_setitem(
        self, obj_type: HirType, expr: HirSubscript, value: HirExpression
    ) -> HirFunction | None:
        """解析 sequence setitem 方法。"""

        return self._resolve_sequence_setitem(obj_type, expr, value)

    def sequence_item_type(self, return_type: HirType | None) -> HirType:
        """返回 sequence 协议方法的元素类型。"""

        return self._sequence_item_type(return_type)

    def sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """返回 sequence protocol 方法对。"""

        return self._sequence_protocol_methods(typ)
