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
    """Declare cross-feature semantic capabilities required by protocol inference."""

    @property
    def protocol_inference_module(self) -> HirModule | None:
        """Return the current inference module."""
        ...

    @protocol_inference_module.setter
    def protocol_inference_module(self, value: HirModule | None) -> None:
        """Replace the current inference module."""
        ...

    @property
    def protocol_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index."""
        ...

    @protocol_inference_classes.setter
    def protocol_inference_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index."""
        ...

    @property
    def protocol_inference_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index."""
        ...

    @protocol_inference_class_aliases.setter
    def protocol_inference_class_aliases(self, value: dict[str, HirClass]) -> None:
        """Replace the class alias index."""
        ...

    @property
    def protocol_inference_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index."""
        ...

    @protocol_inference_type_aliases.setter
    def protocol_inference_type_aliases(self, value: dict[str, HirType]) -> None:
        """Replace the type alias index."""
        ...

    @property
    def protocol_inference_protocols(self) -> dict[str, HirProtocol]:
        """Return the protocol index."""
        ...

    @protocol_inference_protocols.setter
    def protocol_inference_protocols(self, value: dict[str, HirProtocol]) -> None:
        """Replace the protocol index."""
        ...

    @property
    def protocol_inference_resolving_type_aliases(self) -> set[str]:
        """Return the set of type aliases currently being resolved."""
        ...

    @protocol_inference_resolving_type_aliases.setter
    def protocol_inference_resolving_type_aliases(self, value: set[str]) -> None:
        """Replace the set of type aliases currently being resolved."""
        ...

    @property
    def protocol_inference_module_assigned(self) -> set[str]:
        """Return the module-level definite assignment set."""
        ...

    @protocol_inference_module_assigned.setter
    def protocol_inference_module_assigned(self, value: set[str]) -> None:
        """Replace the module-level definite assignment set."""
        ...

    @property
    def protocol_inference_grounding(self) -> GroundingSpace:
        """Return the grounding space of the current module."""
        ...

    @protocol_inference_grounding.setter
    def protocol_inference_grounding(self, value: GroundingSpace) -> None:
        """Replace the grounding space of the current module."""
        ...

    @property
    def protocol_inference_inferred_protocols(self) -> set[int]:
        """Return the inferred protocol identifiers."""
        ...

    @protocol_inference_inferred_protocols.setter
    def protocol_inference_inferred_protocols(self, value: set[int]) -> None:
        """Replace the inferred protocol identifiers."""
        ...

    @property
    def protocol_inference_inferring_protocols(self) -> set[int]:
        """Return the protocol identifiers currently being inferred."""
        ...

    @protocol_inference_inferring_protocols.setter
    def protocol_inference_inferring_protocols(self, value: set[int]) -> None:
        """Replace the protocol identifiers currently being inferred."""
        ...

    def protocol_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class."""
        ...

    def protocol_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check type assignability."""
        ...

    def protocol_inference_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """Replace class bindings and return the previous index."""
        ...

    def protocol_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer a subexpression."""
        ...

    def protocol_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type."""
        ...

    def protocol_inference_bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        """Bind generic argument types."""
        ...

    def protocol_inference_clear_inferred_function(self, func: HirFunction) -> None:
        """Clear inferred state of a function."""
        ...

    def protocol_inference_closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """Return a diagnostic for closed-interface value mismatch."""
        ...

    def protocol_inference_complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """Fill in default type parameters for a generic class."""
        ...

    def protocol_inference_generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """Return a concrete instance of a generic class type."""
        ...

    def protocol_inference_infer_class(self, cls: HirClass) -> None:
        """Infer a class."""
        ...

    def protocol_inference_class_table_inferred(self) -> bool:
        """Return whether every class of the class table has been inferred."""
        ...

    def protocol_inference_infer_function(self, func: HirFunction) -> None:
        """Infer a function."""
        ...

    def protocol_inference_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """Infer function in owner class context."""
        ...

    def protocol_inference_infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """Infer vref expression."""
        ...

    def protocol_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Check class inheritance relationship."""
        ...

    def protocol_inference_resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """Resolve member method by call arguments."""
        ...

    def protocol_inference_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """Substitute generic parameters in type."""
        ...

    def protocol_inference_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """Substitute type-object expressions in statement."""
        ...

    def protocol_inference_validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """Validate closed-interface signature defaults."""
        ...


class ProtocolInferenceAnalyzer(ProtocolInferenceMixin):
    """Owns protocol declarations, class interfaces, and runtime surface responsibilities."""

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
    def _class_table_inferred(self) -> bool:
        return self._host.protocol_inference_class_table_inferred()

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
        """Check whether class interface has a method surface."""

        return self._class_interface_target_has_surface(interface_type)

    def normalize_class_protocol_impls(self, cls: HirClass) -> None:
        """Normalize class protocol implementation declarations."""

        self._normalize_class_protocol_impls(cls)

    def protocol_storage_type(self, typ: HirType) -> HirType:
        """Return storage type of protocol value."""

        return self._protocol_storage_type(typ)

    def substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        """Substitute associated type references."""

        return self._substitute_associated_types(typ, bindings)

    def type_associated_type_ref_names(self, typ: HirType | None) -> set[str]:
        """Return associated type reference names in type."""

        return self._type_associated_type_ref_names(typ)

    def type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        """Return unresolved associated type names in type."""

        return self._type_unresolved_associated_names(typ, associated_names)

    def cache_protocol_runtime_classes(self) -> None:
        """Cache protocol runtime class mapping."""

        self._cache_protocol_runtime_classes()

    def check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """Validate explicit protocol implementations of class."""

        self._check_explicit_protocol_impls(cls)

    def check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        """Validate protocol return value."""

        self._check_protocol_return_value(protocol_type, expr)

    def class_associated_type_base_bindings(self, cls: HirClass) -> dict[str, HirType]:
        """Return associated type bindings provided by class bases."""

        return self._class_associated_type_base_bindings(cls)

    def class_associated_type_decls(self, cls: HirClass) -> list[HirAssociatedTypeDecl]:
        """Return associated type declarations of class interface."""

        return self._class_associated_type_decls(cls)

    def class_associated_type_defaults(self, cls: HirClass) -> dict[str, HirType]:
        """Return associated type defaults of class interface."""

        return self._class_associated_type_defaults(cls)

    def class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Return concrete class method corresponding to requirement."""

        return self._class_concrete_method_for_requirement(cls, requirement)

    def class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return hard requirement methods of class interface."""

        return self._class_hard_requirement_methods_for_type(interface_type)

    def class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return method surface of class interface."""

        return self._class_interface_methods_for_type(interface_type)

    def class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """Return class interface runtime type bindings."""

        return self._class_interface_runtime_bindings(interface_type)

    def class_interface_type_name(self, typ: HirType | None) -> str | None:
        """Return class interface type name."""

        return self._class_interface_type_name(typ)

    def class_missing_associated_type_bindings_for_interface(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """Return missing associated type bindings of class interface."""

        return self._class_missing_associated_type_bindings_for_interface(
            interface_type, actual_cls
        )

    def class_missing_interface_methods_for_type(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """Return missing methods of class interface."""

        return self._class_missing_interface_methods_for_type(
            interface_type, actual_cls
        )

    def class_requirement_key(self, method: HirFunction) -> tuple[object, ...]:
        """Return class interface requirement keys."""

        return self._class_requirement_key(method)

    def class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """Materialize class runtime interface methods."""

        return self._class_runtime_interface_method(
            method, bindings, interface_key, owner_base_name
        )

    def class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """Check whether concrete class satisfies class interface."""

        return self._class_satisfies_class_interface(actual_type, interface_type)

    def class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Check whether class structurally satisfies protocol."""

        return self._class_satisfies_protocol(cls_type, protocol_type)

    def class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Check whether class satisfies runtime protocol."""

        return self._class_satisfies_protocol_runtime(cls_type, protocol_type)

    def coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Convert protocol value."""

        return self._coerce_protocol_value(expected_type, expr)

    def ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """Validate that class interface can be used for runtime vref."""

        self._ensure_class_interface_can_be_runtime_vref(interface_type)

    def ensure_concrete_class(self, cls: HirClass, context: str) -> None:
        """Validate that class is concretely instantiable."""

        self._ensure_concrete_class(cls, context)

    def ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        """Validate that protocol can be used for runtime vref."""

        self._ensure_protocol_can_be_runtime_vref(protocol_type)

    def infer_protocol(self, protocol: HirProtocol) -> None:
        """Infer protocol declaration."""

        self._infer_protocol(protocol)

    def is_class_interface_type(self, typ: HirType | None) -> bool:
        """Check whether type is a class interface."""

        return self._is_class_interface_type(typ)

    def is_protocol_type(self, typ: HirType) -> bool:
        """Check whether type is a protocol."""

        return self._is_protocol_type(typ)

    def iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return iterator protocol method pair."""

        return self._iterator_protocol_methods(typ)

    def iterator_protocol_for_dispatch(
        self,
        typ: HirType,
        iter_method: HirFunction,
        next_method: HirFunction,
    ) -> tuple[HirFunction, HirFunction | None]:
        """Return effective (iter_fn, next_opt_fn) for zero-EH for-loop lowering."""

        return self._iterator_protocol_for_dispatch(typ, iter_method, next_method)

    def normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        """Normalize the class interface target type."""

        return self._normalize_class_interface_target_type(typ)

    def protocol_interface_methods(self, protocol_type: HirType) -> list[HirFunction]:
        """Return the protocol interface method."""

        return self._protocol_interface_methods(protocol_type)

    def protocol_runtime_key(self, protocol_type: HirType) -> str:
        """Return the protocol runtime key."""

        return self._protocol_runtime_key(protocol_type)

    def record_class_interface_runtime_target(self, interface_type: HirType) -> None:
        """Record the class interface runtime target."""

        self._record_class_interface_runtime_target(interface_type)

    def resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """Resolve the sequence getitem method."""

        return self._resolve_sequence_getitem(obj_type, expr)

    def resolve_sequence_setitem(
        self, obj_type: HirType, expr: HirSubscript, value: HirExpression
    ) -> HirFunction | None:
        """Resolve the sequence setitem method."""

        return self._resolve_sequence_setitem(obj_type, expr, value)

    def sequence_item_type(self, return_type: HirType | None) -> HirType:
        """Return the element type of the sequence protocol method."""

        return self._sequence_item_type(return_type)

    def sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the sequence protocol method pair."""

        return self._sequence_protocol_methods(typ)
