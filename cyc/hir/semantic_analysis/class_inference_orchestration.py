"""Class inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, overload, override

from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirExpression,
    HirFunction,
    HirParam,
    HirType,
)
from cyc.hir.semantic_analysis.classes import ClassInferenceMixin

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.type_inference_session import TypeInferenceState

__all__ = ["ClassInferenceAnalyzer", "ClassInferenceHost"]


class ClassInferenceHost(Protocol):
    """声明 class inference 所需的最小外部语义能力。"""

    def class_inference_classes(self) -> dict[str, HirClass]:
        """返回当前模块的 class 索引。"""
        ...

    def class_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换当前模块的 class 索引。"""
        ...

    def class_inference_state(self) -> TypeInferenceState:
        """返回当前函数级推断状态。"""
        ...

    def class_inference_type_error_cls(self) -> type[Exception]:
        """返回 class inference 使用的类型错误类。"""
        ...

    def class_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析 class inference 中出现的类型。"""
        ...

    def class_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查 class inference 产生的类型是否可赋值。"""
        ...

    def class_inference_associated_type_decls(
        self, cls: HirClass
    ) -> list[HirAssociatedTypeDecl]:
        """返回 class 的 associated type 声明。"""
        ...

    def class_inference_associated_type_defaults(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """返回 class 的 associated type 默认绑定。"""
        ...

    def class_inference_associated_type_base_bindings(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """返回 class 继承的 associated type 绑定。"""
        ...

    def class_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """将表达式转换为 class inference 需要的参数类型。"""
        ...

    def class_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """将表达式转换为 protocol storage 值。"""
        ...

    def class_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断 class 默认参数表达式。"""
        ...

    def class_inference_infer_function(self, func: HirFunction) -> None:
        """推断 class 中的函数。"""
        ...

    def class_inference_is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""
        ...

    def class_inference_normalize_protocol_impls(self, cls: HirClass) -> None:
        """规范化 class 的 protocol 实现声明。"""
        ...

    def class_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """返回 protocol 值的 storage 类型。"""
        ...

    def class_inference_storage_type_context(self, typ: HirType) -> HirType:
        """返回字段声明的 storage context 类型。"""
        ...

    def class_inference_substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        """替换类型中的 associated type。"""
        ...

    def class_inference_type_associated_type_ref_names(
        self, typ: HirType | None
    ) -> set[str]:
        """收集类型中的 associated type 引用名称。"""
        ...

    def class_inference_type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        """收集尚未解析的 associated type 名称。"""
        ...


class ClassInferenceAnalyzer(ClassInferenceMixin):
    """拥有 class 字段、方法和 associated type 推断的完整职责闭包。"""

    _host: ClassInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: ClassInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.class_inference_type_error_cls()

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.class_inference_classes()

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.class_inference_replace_classes(value)

    @property
    @override
    def _state(self) -> TypeInferenceState:
        return self._host.class_inference_state()

    @property
    @override
    def _inferred_classes(self) -> set[int]:
        return self._state.inferred_classes

    @_inferred_classes.setter
    def _inferred_classes(self, value: set[int]) -> None:
        self._state.inferred_classes = value

    @property
    @override
    def _inferring_classes(self) -> set[int]:
        return self._state.inferring_classes

    @_inferring_classes.setter
    def _inferring_classes(self, value: set[int]) -> None:
        self._state.inferring_classes = value

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.class_inference_resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.class_inference_check_assignable(declared, inferred)

    @override
    def _class_associated_type_decls(
        self, cls: HirClass
    ) -> list[HirAssociatedTypeDecl]:
        return self._host.class_inference_associated_type_decls(cls)

    @override
    def _class_associated_type_defaults(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        return self._host.class_inference_associated_type_defaults(cls)

    @override
    def _class_associated_type_base_bindings(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        return self._host.class_inference_associated_type_base_bindings(cls)

    @override
    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.class_inference_coerce_argument_expr(expr, expected_type)

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        return self._host.class_inference_coerce_protocol_value(expected_type, expr)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.class_inference_infer_expr(expr)

    @override
    def _infer_function(self, func: HirFunction) -> None:
        self._host.class_inference_infer_function(func)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.class_inference_is_protocol_type(typ)

    @override
    def _normalize_class_protocol_impls(self, cls: HirClass) -> None:
        self._host.class_inference_normalize_protocol_impls(cls)

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        return self._host.class_inference_protocol_storage_type(typ)

    @override
    def _storage_type_context(self, typ: HirType) -> HirType:
        return self._host.class_inference_storage_type_context(typ)

    @override
    def _substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        return self._host.class_inference_substitute_associated_types(typ, bindings)

    @override
    def _type_associated_type_ref_names(self, typ: HirType | None) -> set[str]:
        return self._host.class_inference_type_associated_type_ref_names(typ)

    @override
    def _type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        return self._host.class_inference_type_unresolved_associated_names(
            typ, associated_names
        )

    def infer_class(self, cls: HirClass) -> None:
        """推断一个 class。"""

        self._infer_class(cls)

    def close_concrete_class_method_associated_types(
        self, cls: HirClass, bindings: dict[str, HirType]
    ) -> None:
        """闭合成员函数中的 associated type。"""

        self._close_concrete_class_method_associated_types(cls, bindings)

    def close_type_with_class_associated_bindings(
        self, typ: HirType, associated_names: set[str], bindings: dict[str, HirType]
    ) -> HirType:
        """替换类型中的 class associated type。"""

        return self._close_type_with_class_associated_bindings(
            typ, associated_names, bindings
        )

    def validate_hard_protocol_class(
        self, cls: HirClass, base_classes: list[HirClass]
    ) -> None:
        """校验 hard protocol class。"""

        self._validate_hard_protocol_class(cls, base_classes)

    def validate_interface_signature_defaults(
        self, cls: HirClass, method: HirFunction
    ) -> None:
        """校验 interface 方法默认参数。"""

        self._validate_interface_signature_defaults(cls, method)

    def validate_interface_default_against_type(
        self, param: HirParam, param_type: HirType
    ) -> None:
        """校验 interface 默认值类型。"""

        self._validate_interface_default_against_type(param, param_type)

    def validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """校验闭合 interface 默认参数。"""

        self._validate_closed_interface_signature_defaults(method)

    def record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        """记录由函数体推断出的外部 class 字段。"""

        return self._record_external_class_field(cls, name, typ)
