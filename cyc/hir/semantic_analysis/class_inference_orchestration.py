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
    """Declare minimal external semantic capabilities required by class inference."""

    def class_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index of the current module."""
        ...

    def class_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index of the current module."""
        ...

    def class_inference_state(self) -> TypeInferenceState:
        """Return the current function-level inference state."""
        ...

    def class_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class used by class inference."""
        ...

    def class_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve types appearing in class inference."""
        ...

    def class_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check whether types produced by class inference are assignable."""
        ...

    def class_inference_associated_type_decls(
        self, cls: HirClass
    ) -> list[HirAssociatedTypeDecl]:
        """Return associated type declarations of a class."""
        ...

    def class_inference_associated_type_defaults(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """Return default associated type bindings of a class."""
        ...

    def class_inference_associated_type_base_bindings(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """Return inherited associated type bindings of a class."""
        ...

    def class_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert an expression to the parameter type required by class inference."""
        ...

    def class_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Convert an expression to a protocol storage value."""
        ...

    def class_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer class default argument expressions."""
        ...

    def class_inference_infer_function(self, func: HirFunction) -> None:
        """Infer functions within a class."""
        ...

    def class_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Return whether a type is a protocol."""
        ...

    def class_inference_normalize_protocol_impls(self, cls: HirClass) -> None:
        """Normalize protocol implementation declarations of a class."""
        ...

    def class_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """Return the storage type of a protocol value."""
        ...

    def class_inference_storage_type_context(self, typ: HirType) -> HirType:
        """Return the storage context type of a field declaration."""
        ...

    def class_inference_substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        """Substitute associated types in a type."""
        ...

    def class_inference_type_associated_type_ref_names(
        self, typ: HirType | None
    ) -> set[str]:
        """Collect referenced associated type names in a type."""
        ...

    def class_inference_type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        """Collect unresolved associated type names."""
        ...


class ClassInferenceAnalyzer(ClassInferenceMixin):
    """Owns the complete responsibility closure for class field, method, and associated type inference."""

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
        """Infer a class."""

        self._infer_class(cls)

    def close_concrete_class_method_associated_types(
        self, cls: HirClass, bindings: dict[str, HirType]
    ) -> None:
        """Close associated types in member functions."""

        self._close_concrete_class_method_associated_types(cls, bindings)

    def close_type_with_class_associated_bindings(
        self, typ: HirType, associated_names: set[str], bindings: dict[str, HirType]
    ) -> HirType:
        """Substitute class associated types in a type."""

        return self._close_type_with_class_associated_bindings(
            typ, associated_names, bindings
        )

    def validate_hard_protocol_class(
        self, cls: HirClass, base_classes: list[HirClass]
    ) -> None:
        """Validate a hard protocol class."""

        self._validate_hard_protocol_class(cls, base_classes)

    def validate_interface_signature_defaults(
        self, cls: HirClass, method: HirFunction
    ) -> None:
        """Validate default parameters of an interface method."""

        self._validate_interface_signature_defaults(cls, method)

    def validate_interface_default_against_type(
        self, param: HirParam, param_type: HirType
    ) -> None:
        """Validate interface default value types."""

        self._validate_interface_default_against_type(param, param_type)

    def validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """Validate closed interface default parameters."""

        self._validate_closed_interface_signature_defaults(method)

    def record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        """Record external class fields inferred from the function body."""

        return self._record_external_class_field(cls, name, typ)
