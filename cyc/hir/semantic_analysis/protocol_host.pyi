"""Declare static host capabilities required by the protocol inference role."""

from collections.abc import Callable, Mapping, Sequence

from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassType,
    HirNameRef,
    HirParam,
    HirProtocol,
    HirProtocolMethod,
    HirStatement,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVrefExpr,
)
from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["ProtocolInferenceMixinBase"]

class ProtocolInferenceMixinBase(SemanticInferenceHostBase):
    """Declare host capabilities consumed by the protocol inference role without runtime implementation."""

    @property
    def _inferred_protocols(self) -> set[int]: ...
    @_inferred_protocols.setter
    def _inferred_protocols(self, value: set[int]) -> None: ...
    @property
    def _inferring_protocols(self) -> set[int]: ...
    @_inferring_protocols.setter
    def _inferring_protocols(self, value: set[int]) -> None: ...
    _type_error_cls: type[Exception]

    def _add_protocol_associated_type(
        self,
        protocol: HirProtocol,
        associated_type: HirAssociatedTypeDecl,
        seen: set[str],
        all_associated_types: list[HirAssociatedTypeDecl],
        *,
        prefer_incoming: bool = False,
    ) -> None: ...
    def _add_protocol_requirement(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        seen: set[str],
        all_methods: list[HirProtocolMethod],
    ) -> None: ...
    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None: ...
    def _cache_class_interface_runtime_classes(self) -> None: ...
    def _cache_protocol_runtime_classes(self) -> None: ...
    def _check_explicit_protocol_impls(self, cls: HirClass) -> None: ...
    def _check_protocol_return_value(
        self,
        protocol_type: HirType,
        expr: HirExpression,
    ) -> None: ...
    def _check_unresolved_associated_type_default_conflicts(
        self,
        protocol: HirProtocol,
        associated_types: list[HirAssociatedTypeDecl],
    ) -> None: ...
    def _class_associated_type_base_bindings(
        self,
        cls: HirClass,
    ) -> dict[str, HirType]: ...
    def _class_associated_type_decls(
        self,
        cls: HirClass,
    ) -> list[HirAssociatedTypeDecl]: ...
    def _class_associated_type_defaults(
        self,
        cls: HirClass,
    ) -> dict[str, HirType]: ...
    def _class_concrete_method_for_requirement(
        self,
        cls: HirClass,
        requirement: HirFunction,
    ) -> HirFunction | None: ...
    def _class_hard_protocol_requirements(
        self,
        cls: HirClass,
    ) -> list[HirFunction]: ...
    def _class_hard_requirement_methods_for_type(
        self,
        interface_type: HirType,
    ) -> list[HirFunction]: ...
    def _class_instance_interface_methods(
        self,
        cls: HirClass,
    ) -> list[HirFunction]: ...
    def _class_interface_explicit_bindings_match_actual(
        self,
        actual_cls: HirClass,
        interface_type: HirType,
    ) -> bool: ...
    def _class_interface_methods_for_type(
        self,
        interface_type: HirType,
    ) -> list[HirFunction]: ...
    def _class_interface_requirement_methods(
        self,
        cls: HirClass,
    ) -> list[HirFunction]: ...
    def _class_interface_runtime_bindings(
        self,
        interface_type: HirType,
    ) -> dict[str, HirType]: ...
    def _class_interface_signature_associated_type_names(
        self,
        cls: HirClass,
    ) -> set[str]: ...
    def _class_interface_target_has_surface(
        self,
        interface_type: HirType,
    ) -> bool: ...
    def _class_interface_type_for_actual_bindings(
        self,
        interface_type: HirType,
        target_cls: HirClass,
        actual_cls: HirClass,
    ) -> HirType | None: ...
    def _class_interface_type_name(self, typ: HirType | None) -> str | None: ...
    def _class_interface_type_with_context_bindings(
        self,
        interface_type: HirType,
        context_cls: HirClass,
    ) -> HirType: ...
    def _class_methods_signature_associated_type_names(
        self,
        cls: HirClass,
        methods: list[HirFunction],
    ) -> set[str]: ...
    def _class_missing_associated_type_bindings_for_interface(
        self,
        interface_type: HirType,
        actual_cls: HirClass,
    ) -> list[str]: ...
    def _class_missing_interface_methods(
        self,
        target_cls: HirClass,
        actual_cls: HirClass,
    ) -> list[HirFunction]: ...
    def _class_missing_interface_methods_for_type(
        self,
        interface_type: HirType,
        actual_cls: HirClass,
    ) -> list[HirFunction]: ...
    def _class_of_type(self, typ: HirType) -> HirClass | None: ...
    def _class_raw_hard_requirement_methods(
        self,
        cls: HirClass,
    ) -> list[HirFunction]: ...
    def _class_requirement_key(self, method: HirFunction) -> tuple[object, ...]: ...
    def _class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction: ...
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
    def _class_satisfies_protocol_runtime(
        self,
        cls_type: HirUnresolvedType,
        protocol_type: HirType,
    ) -> bool: ...
    def _class_table_inferred(self) -> bool: ...
    def _class_unimplemented_hard_protocol_requirement_names(
        self,
        cls: HirClass,
    ) -> list[str]: ...
    def _class_unimplemented_hard_protocol_requirements(
        self,
        cls: HirClass,
    ) -> list[HirFunction]: ...
    def _classes_satisfying_class_interface(
        self,
        interface_type: HirType,
        names: Sequence[str] | None = None,
    ) -> list[str]: ...
    def _clear_inferred_function(self, func: HirFunction) -> None: ...
    def _closed_interface_value_mismatch(
        self,
        expected: HirType,
        actual: HirType,
    ) -> str | None: ...
    def _coerce_protocol_value(
        self,
        expected_type: HirType,
        expr: HirExpression,
    ) -> HirExpression: ...
    def _complete_generic_class_type_args(
        self,
        target: HirClass,
        type_args: list[HirType],
    ) -> list[HirType]: ...
    def _ensure_class_interface_can_be_runtime_vref(
        self,
        interface_type: HirType,
    ) -> None: ...
    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None: ...
    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None: ...
    def _generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass: ...
    def _infer_class(self, cls: HirClass) -> None: ...
    def _infer_function(self, func: HirFunction) -> None: ...
    def _infer_function_with_owner_class(
        self,
        func: HirFunction,
        owner_class: HirClass | None = None,
    ) -> None: ...
    def _infer_protocol(self, protocol: HirProtocol) -> None: ...
    def _infer_protocol_method(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
    ) -> None: ...
    def _infer_vref_expr(self, expr: HirVrefExpr) -> None: ...
    def _instantiate_method_for_interface_slot(
        self,
        owner_cls: HirClass,
        candidate: HirFunction,
        requirement: HirFunction,
        *,
        force_instance: bool = False,
    ) -> HirFunction | None: ...
    def _interface_receiver_key(self, method: HirFunction) -> str: ...
    def _interface_slot_candidate_type(
        self,
        typ: HirType,
        type_args: Mapping[str, HirType],
        *,
        associated_bindings: dict[str, HirType] | None = None,
    ) -> HirType: ...
    def _interface_slot_extra_default_open_type_reason(
        self,
        typ: HirType | None,
    ) -> str | None: ...
    def _interface_slot_type_is_closed_for_return_coercion(
        self,
        typ: HirType | None,
    ) -> bool: ...
    def _interface_type_contains_generic(
        self,
        typ: HirType | None,
        names: set[str],
    ) -> bool: ...
    def _interface_type_has_unbound_generics(
        self,
        typ: HirType,
        generic_names: set[str],
        type_args: Mapping[str, HirType],
    ) -> bool: ...
    def _is_class_interface_type(self, typ: HirType | None) -> bool: ...
    def _is_protocol_type(self, typ: HirType) -> bool: ...
    def _is_subclass(self, cls_name: str, base_name: str) -> bool: ...
    def _iterator_protocol_methods(
        self,
        typ: HirType,
    ) -> tuple[HirFunction, HirFunction] | None: ...
    def _iterator_protocol_for_dispatch(
        self,
        typ: HirType,
        iter_method: HirFunction,
        next_method: HirFunction,
    ) -> tuple[HirFunction, HirFunction | None]: ...
    def _map_type(
        self,
        typ: HirType,
        leaf_mapper: Callable[[HirType], HirType],
    ) -> HirType: ...
    def _merge_associated_type_decl(
        self,
        protocol: HirProtocol,
        existing: HirAssociatedTypeDecl,
        incoming: HirAssociatedTypeDecl,
        *,
        prefer_incoming: bool = False,
    ) -> HirAssociatedTypeDecl: ...
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType: ...
    def _normalize_class_protocol_impls(self, cls: HirClass) -> None: ...
    def _normalize_protocol_declaration_key(self, key: object) -> object: ...
    def _protocol_all_associated_types(
        self,
        protocol: HirProtocol,
    ) -> list[HirAssociatedTypeDecl]: ...
    def _protocol_all_methods(
        self,
        protocol: HirProtocol,
    ) -> list[HirProtocolMethod]: ...
    def _protocol_associated_type_bindings_for_class(
        self,
        protocol: HirProtocol,
        cls: HirClass,
    ) -> dict[str, HirType]: ...
    def _protocol_associated_type_defaults(
        self,
        protocol: HirProtocol,
    ) -> dict[str, HirType]: ...
    def _protocol_declaration_signature_key(self, typ: HirType | None) -> object: ...
    def _protocol_default_target(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
    ) -> HirFunction | None: ...
    def _protocol_default_target_for_interface_method(
        self,
        interface_method: HirFunction,
    ) -> HirFunction | None: ...
    def _protocol_dummy_arg(
        self,
        param: HirParam,
        bindings: dict[str, HirType],
    ) -> HirNameRef: ...
    def _protocol_explicit_bindings(
        self,
        protocol_type: HirType,
    ) -> dict[str, HirType]: ...
    def _protocol_has_complete_associated_type_defaults(
        self,
        protocol: HirProtocol,
    ) -> bool: ...
    def _protocol_has_signature_associated_types(
        self,
        protocol: HirProtocol,
    ) -> bool: ...
    def _protocol_interface_methods(
        self,
        protocol_type: HirType,
    ) -> list[HirFunction]: ...
    def _protocol_method_function(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        *,
        runtime_bindings: dict[str, HirType] | None = None,
        interface_key: str | None = None,
    ) -> HirFunction: ...
    def _protocol_method_function_signatures_compatible(
        self,
        candidate: HirFunction,
        requirement: HirFunction,
    ) -> bool: ...
    def _protocol_method_signatures_match(
        self,
        left: HirProtocolMethod,
        right: HirProtocolMethod,
    ) -> bool: ...
    def _protocol_owner_type(self, typ: HirType) -> HirType | None: ...
    def _protocol_runtime_bindings(
        self,
        protocol_type: HirType,
    ) -> dict[str, HirType]: ...
    def _protocol_runtime_interface_param(
        self,
        param: HirParam,
        bindings: dict[str, HirType],
    ) -> HirParam: ...
    def _protocol_runtime_key(self, protocol_type: HirType) -> str: ...
    def _protocol_signature_associated_type_names(
        self,
        protocol: HirProtocol,
    ) -> set[str]: ...
    def _protocol_signature_key(self, typ: HirType | None) -> object: ...
    def _protocol_storage_type(self, typ: HirType) -> HirType: ...
    def _protocol_type_key(self, typ: HirType) -> str: ...
    def _protocol_type_name(self, typ: HirType | None) -> str | None: ...
    def _record_class_interface_runtime_target(
        self,
        interface_type: HirType,
    ) -> None: ...
    def _resolve_method_by_call(
        self,
        cls: HirClass,
        method_name: str,
        call: HirCall,
    ) -> HirFunction | None: ...
    def _resolve_protocol_base_type(
        self,
        protocol: HirProtocol,
        base_type: HirType,
    ) -> HirUnresolvedType: ...
    def _resolve_protocol_requirement(
        self,
        cls: HirClass,
        requirement: HirProtocolMethod,
        bindings: dict[str, HirType],
    ) -> HirFunction | None: ...
    def _resolve_protocol_signature_type(
        self,
        protocol: HirProtocol,
        typ: HirType,
    ) -> HirType: ...
    def _resolve_protocol_signature_type_leaf(
        self,
        protocol: HirProtocol,
        typ: HirType,
        associated_names: set[str],
    ) -> HirType: ...
    def _resolve_sequence_getitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
    ) -> HirFunction | None: ...
    def _resolve_sequence_setitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
        value: HirExpression,
    ) -> HirFunction | None: ...
    def _sequence_item_type(self, return_type: HirType | None) -> HirType: ...
    def _sequence_protocol_methods(
        self,
        typ: HirType,
    ) -> tuple[HirFunction, HirFunction] | None: ...
    def _substitute_associated_type_leaf(
        self,
        typ: HirType,
        bindings: dict[str, HirType],
    ) -> HirType: ...
    def _substitute_associated_types(
        self,
        typ: HirType,
        bindings: dict[str, HirType],
    ) -> HirType: ...
    def _substitute_type_args(
        self,
        typ: HirType,
        type_args: Mapping[str, HirType],
    ) -> HirType: ...
    def _substitute_type_object_exprs[NodeT: (HirExpression, HirStatement)](
        self,
        node: NodeT,
        type_args: Mapping[str, HirType],
    ) -> NodeT: ...
    def _type_associated_type_ref_names(self, typ: HirType | None) -> set[str]: ...
    def _type_contains_associated_type_ref(self, typ: HirType | None) -> bool: ...
    def _type_mentions_associated_name(
        self,
        typ: HirType | None,
        names: set[str],
    ) -> bool: ...
    def _type_unresolved_associated_names(
        self,
        typ: HirType | None,
        associated_names: set[str],
    ) -> set[str]: ...
    def _validate_closed_interface_signature_defaults(
        self,
        method: HirFunction,
    ) -> None: ...
