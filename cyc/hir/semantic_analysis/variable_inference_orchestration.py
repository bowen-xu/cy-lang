"""Variable inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import Protocol, overload, override

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirType,
    HirTypeAlias,
    HirVarDecl,
    HirVariantConsExpr,
)
from cyc.hir.semantic_analysis.variables import VariableInferenceMixin

__all__ = ["VariableInferenceAnalyzer", "VariableInferenceHost"]


class VariableInferenceHost(Protocol):
    """Declare the minimal external semantic capabilities required by variable inference."""

    def variable_inference_assigned(self) -> set[str]:
        """Return the definite assignment set."""
        ...

    def variable_inference_replace_assigned(self, value: set[str]) -> None:
        """Replace the definite assignment set."""
        ...

    def variable_inference_deleted_refs(self) -> set[str]:
        """Return the deleted reference set."""
        ...

    def variable_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """Replace the deleted reference set."""
        ...

    def variable_inference_destructor_local_receivers(self) -> set[str]:
        """Return the local destructor receiver set."""
        ...

    def variable_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the local destructor receiver set."""
        ...

    def variable_inference_destructor_self_receivers(self) -> set[str]:
        """Return the self-ref destructor receiver set."""
        ...

    def variable_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the self-ref destructor receiver set."""
        ...

    def variable_inference_match_narrowing_stack(
        self,
    ) -> list[dict[str, HirType]]:
        """Return the match narrowing stack."""
        ...

    def variable_inference_replace_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Replace the match narrowing stack."""
        ...

    def variable_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index."""
        ...

    def variable_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index."""
        ...

    def variable_inference_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index."""
        ...

    def variable_inference_replace_class_aliases(
        self, value: dict[str, HirClass]
    ) -> None:
        """Replace the class alias index."""
        ...

    def variable_inference_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index."""
        ...

    def variable_inference_replace_type_aliases(
        self, value: dict[str, HirType]
    ) -> None:
        """Replace the type alias index."""
        ...

    def variable_inference_type_error_cls(self) -> type[Exception]:
        """Return the variable inference type error class."""
        ...

    def variable_inference_attach_type_alias_metadata(self, alias: HirTypeAlias) -> None:
        """Attach type alias constructor metadata."""
        ...

    def variable_inference_bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """Bind a cref parameter."""
        ...

    def variable_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """Box a value into a variant."""
        ...

    def variable_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability."""
        ...

    def variable_inference_check_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability for explicit numeric conversion."""
        ...

    def variable_inference_check_function_value_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """Check runtime escape of a callable value."""
        ...

    def variable_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Convert a protocol storage value."""
        ...

    def variable_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a storage value."""
        ...

    def variable_inference_current_function_is_destructor(self) -> bool:
        """Return whether the current function is a destructor."""
        ...

    def variable_inference_destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """Return whether the destructor class has cleanup risk."""
        ...

    def variable_inference_destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        """Return whether a constructor call is static and does not unwind."""
        ...

    def variable_inference_destructor_constructor_expr_class(
        self, expr: HirCall
    ) -> HirClass | None:
        """Return the class of a constructor expression."""
        ...

    def variable_inference_destructor_expr_is_safe_local_constructor_field_receiver(
        self, expr: HirExpression | None, local_receivers: set[str]
    ) -> bool:
        """Return whether a destructor receiver is a safely locally constructed field."""
        ...

    def variable_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure that the function has completed inference."""
        ...

    def variable_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer a variable initializer expression."""
        ...

    def variable_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Infer an expression according to the storage type."""
        ...

    def variable_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Return whether the type is a protocol."""
        ...

    def variable_inference_is_variant_target(self, typ: HirType) -> bool:
        """Return whether the type is a variant target."""
        ...

    def variable_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """Return the protocol storage type."""
        ...

    def variable_inference_resolve_class_assign_initializer(
        self, decl: HirVarDecl
    ) -> None:
        """Resolve a class assignment initializer."""
        ...

    def variable_inference_specialize_function_value(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """Specialize a function value by callable type."""
        ...

    def variable_inference_storage_type_context(self, typ: HirType) -> HirType:
        """Return the storage context type."""
        ...

    def variable_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a variable type."""
        ...


class VariableInferenceAnalyzer(VariableInferenceMixin):
    """Responsibility closure owning variable declaration, initialization, assignment, and destructor receiver analysis."""

    _host: VariableInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: VariableInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.variable_inference_type_error_cls()

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.variable_inference_assigned()

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.variable_inference_replace_assigned(value)

    @property
    @override
    def _deleted_refs(self) -> set[str]:
        return self._host.variable_inference_deleted_refs()

    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None:
        self._host.variable_inference_replace_deleted_refs(value)

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._host.variable_inference_destructor_local_receivers()

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._host.variable_inference_replace_destructor_local_receivers(value)

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._host.variable_inference_destructor_self_receivers()

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._host.variable_inference_replace_destructor_self_receivers(value)

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._host.variable_inference_match_narrowing_stack()

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._host.variable_inference_replace_match_narrowing_stack(value)

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.variable_inference_classes()

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.variable_inference_replace_classes(value)

    @property
    @override
    def _class_aliases(self) -> dict[str, HirClass]:
        return self._host.variable_inference_class_aliases()

    @_class_aliases.setter
    def _class_aliases(self, value: dict[str, HirClass]) -> None:
        self._host.variable_inference_replace_class_aliases(value)

    @property
    @override
    def _type_aliases(self) -> dict[str, HirType]:
        return self._host.variable_inference_type_aliases()

    @_type_aliases.setter
    def _type_aliases(self, value: dict[str, HirType]) -> None:
        self._host.variable_inference_replace_type_aliases(value)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.variable_inference_resolve_type(typ)

    @override
    def _attach_type_alias_constructor_metadata(self, alias: HirTypeAlias) -> None:
        self._host.variable_inference_attach_type_alias_metadata(alias)

    @override
    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        return self._host.variable_inference_bind_cref_argument(expr, expected_type)

    @override
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        return self._host.variable_inference_box_variant_expr(target_type, value)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.variable_inference_check_assignable(declared, inferred)

    @override
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        self._host.variable_inference_check_numeric_assignable(declared, inferred)

    @override
    def _check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        self._host.variable_inference_check_function_value_escape(
            declared, value, context=context
        )

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        return self._host.variable_inference_coerce_protocol_value(expected_type, expr)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.variable_inference_coerce_storage_value(expr, expected_type)

    @override
    def _current_function_is_destructor(self) -> bool:
        return self._host.variable_inference_current_function_is_destructor()

    @override
    def _destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        return self._host.variable_inference_destructor_class_has_cleanup_risk(
            cls, visiting
        )

    @override
    def _destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        return self._host.variable_inference_destructor_constructor_call_is_static_no_unwind(
            target, ctor, require_current_destructor=require_current_destructor
        )

    @override
    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        return self._host.variable_inference_destructor_constructor_expr_class(expr)

    @override
    def _destructor_expr_is_safe_local_constructor_field_receiver(
        self, expr: HirExpression | None, local_receivers: set[str]
    ) -> bool:
        checker = (
            self._host
            .variable_inference_destructor_expr_is_safe_local_constructor_field_receiver
        )
        return checker(expr, local_receivers)

    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None:
        self._host.variable_inference_ensure_function_inferred(func)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.variable_inference_infer_expr(expr)

    @override
    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.variable_inference_infer_storage_expr(expr, expected_type)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.variable_inference_is_protocol_type(typ)

    @override
    def _is_variant_target(self, typ: HirType) -> bool:
        return self._host.variable_inference_is_variant_target(typ)

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        return self._host.variable_inference_protocol_storage_type(typ)

    @override
    def _resolve_class_assign_initializer(self, decl: HirVarDecl) -> None:
        self._host.variable_inference_resolve_class_assign_initializer(decl)

    @override
    def _specialize_function_value_for_callable_type(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        return self._host.variable_inference_specialize_function_value(target, declared)

    @override
    def _storage_type_context(self, typ: HirType) -> HirType:
        return self._host.variable_inference_storage_type_context(typ)

    def infer_var_decl(self, decl: HirVarDecl) -> None:
        """Infer a variable declaration."""

        self._infer_var_decl(decl)

    def coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a type-object variable value."""

        return self._coerce_type_object_value(expr, expected_type)

    def mark_ref_reassigned(self, name: str) -> None:
        """Mark a ref variable as reassigned."""

        self._mark_ref_reassigned(name)

    def mark_deleted_ref_name(self, target: HirExpression) -> None:
        """Mark a variable reference as deleted."""

        self._mark_deleted_ref_name(target)
