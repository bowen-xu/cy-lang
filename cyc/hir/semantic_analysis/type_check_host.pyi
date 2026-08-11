"""声明类型检查职责依赖的静态宿主能力。"""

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

__all__: list[str] = ["TypeCheckMixinBase"]

type ArraySize = int | str | HirNode | None

class TypeCheckMixinBase:
    """声明类型检查职责消费的宿主能力，不提供运行时实现。"""

    _class_aliases: dict[str, HirClass]
    _classes: dict[str, HirClass]
    _mono_instances: list[HirFunction]
    _resolving_type_aliases: set[str]
    _type_aliases: dict[str, HirType]
    _type_error_cls: type[TypeError]

    def _callable_duck_instance(
        self,
        target: HirFunction,
        concrete_types: dict[str, HirType],
    ) -> HirFunction: ...
    def _callable_params(
        self,
        func: HirFunction,
        *,
        param_offset: int = 0,
    ) -> list[HirParam]: ...
    def _callable_runtime_param_type(self, param_type: HirType) -> HirType: ...
    def _callable_union_instance(
        self,
        target: HirFunction,
        concrete_types: dict[int, HirType],
    ) -> HirFunction: ...
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None: ...
    def _check_callable_argument_assignable(
        self,
        parameter_type: HirType,
        argument_type: HirType,
    ) -> None: ...
    def _check_callable_param_compatible(
        self,
        declared: HirType,
        inferred: HirType,
    ) -> None: ...
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None: ...
    def _class_concrete_method_for_requirement(
        self,
        cls: HirClass,
        requirement: HirFunction,
    ) -> HirFunction | None: ...
    def _class_hard_requirement_methods_for_type(
        self,
        interface_type: HirType,
    ) -> list[HirFunction]: ...
    def _class_interface_target_has_surface(
        self,
        interface_type: HirType,
    ) -> bool: ...
    def _class_interface_type_name(self, typ: HirType | None) -> str | None: ...
    def _class_satisfies_class_interface(
        self,
        actual_type: HirType,
        interface_type: HirType,
    ) -> bool | None: ...
    def _class_satisfies_protocol(
        self,
        cls_type: HirUnresolvedType,
        protocol_type: HirType,
    ) -> bool: ...
    def _class_static_interface_methods_for_type(
        self,
        interface_type: HirType,
    ) -> list[HirFunction]: ...
    def _clear_inferred_function(self, func: HirFunction) -> None: ...
    def _ensure_class_interface_can_be_runtime_vref(
        self,
        interface_type: HirType,
    ) -> None: ...
    def _ensure_function_inferred(self, func: HirFunction) -> None: ...
    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None: ...
    def _function_value_target(self, value: HirExpression) -> HirFunction | None: ...
    def _infer_class(self, cls: HirClass) -> None: ...
    def _is_class_interface_type(self, typ: HirType | None) -> bool: ...
    def _is_none_type(self, t: HirType) -> bool: ...
    def _is_protocol_type(self, typ: HirType) -> bool: ...
    def _is_subclass(self, cls_name: str, base_name: str) -> bool: ...
    def _kind_name(self, t: HirType) -> str: ...
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType: ...
    def _prepare_callable_union_dispatch(
        self,
        declared: HirType,
        target: HirFunction,
    ) -> None: ...
    def _resolve_array_size(self, size: ArraySize) -> int | str | None: ...
    def _resolve_generic_class_type(
        self,
        typ: HirGenericClassType,
    ) -> HirUnresolvedType: ...
    def _resolve_type(self, t: HirType) -> HirType: ...
    def _select_variant_member(
        self,
        variant_type: HirVariantType,
        value_type: HirType,
    ) -> int | None: ...
    def _type_object_static_interface_assignable(
        self,
        declared_inner: HirType,
        inferred_inner: HirType,
    ) -> bool: ...
    def _type_key(self, typ: HirType | None) -> str: ...
    def _variant_target_type(self, typ: HirType) -> HirVariantType: ...
