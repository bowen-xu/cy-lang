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
    """Explicit external collaboration boundary for the type-checking closure."""

    def type_check_classes(self) -> dict[str, HirClass]:
        """Return the class index for the current module."""
        ...

    def type_check_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index for the current module."""
        ...

    def type_check_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index for the current module."""
        ...

    def type_check_replace_class_aliases(self, value: dict[str, HirClass]) -> None:
        """Replace the class alias index for the current module."""
        ...

    def type_check_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index for the current module."""
        ...

    def type_check_replace_type_aliases(self, value: dict[str, HirType]) -> None:
        """Replace the type alias index for the current module."""
        ...

    def type_check_resolving_type_aliases(self) -> set[str]:
        """Return the set of aliases currently being resolved."""
        ...

    def type_check_replace_resolving_type_aliases(self, value: set[str]) -> None:
        """Replace the set of aliases currently being resolved."""
        ...

    def type_check_mono_instances(self) -> list[HirFunction]:
        """Return the monomorphized functions pending append."""
        ...

    def type_check_replace_mono_instances(self, value: list[HirFunction]) -> None:
        """Replace the monomorphized functions pending append."""
        ...

    def type_check_error_cls(self) -> type[Exception]:
        """Return the type-checking exception class."""
        ...

    def type_check_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """Validate runtime vref capability for a class interface."""
        ...

    def type_check_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """Validate runtime vref capability for a protocol."""
        ...

    def type_check_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Return whether a type is a class interface."""
        ...

    def type_check_normalize_class_interface_target_type(
        self, typ: HirType
    ) -> HirType:
        """Normalize the target type of a class interface."""
        ...

    def type_check_infer_class(self, cls: HirClass) -> None:
        """Infer the class required for type checking."""
        ...

    def type_check_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the required methods of a hard protocol."""
        ...

    def type_check_class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the required methods of a static interface."""
        ...

    def type_check_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Look up a class's concrete implementation of a requirement."""
        ...

    def type_check_class_interface_type_name(self, typ: HirType | None) -> str | None:
        """Return the class interface name."""
        ...

    def type_check_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """Return whether a class interface has a checkable surface."""
        ...

    def type_check_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """Return whether an actual type satisfies a class interface."""
        ...

    def type_check_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Return whether a class satisfies a protocol."""
        ...

    def type_check_is_protocol_type(self, typ: HirType) -> bool:
        """Return whether a type is a protocol."""
        ...

    def type_check_kind_name(self, typ: HirType) -> str:
        """Return the diagnostic name of a type."""
        ...

    def type_check_select_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        """Select the matching variant member."""
        ...

    def type_check_variant_target_type(self, typ: HirType) -> HirVariantType:
        """Normalize the variant target type."""
        ...

    def type_check_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """Return the callable parameter list."""
        ...

    def type_check_ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure that the function has completed inference."""
        ...

    def type_check_clear_inferred_function(self, func: HirFunction) -> None:
        """Clear the function inference marker."""
        ...

    def type_check_type_key(self, typ: HirType | None) -> str:
        """Generate a stable type key."""
        ...

    def type_check_resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        """Resolve a generic class type."""
        ...


class TypeCheckAnalyzer(TypeCheckSupportMixin):
    """Owns the complete responsibility closure for resolution, assignment, runtime shape, and callable ABI.

    Internally, this object may still use five tightly recursive type-check mixins;
    cross-responsibility dependencies are explicitly accessed through ``TypeCheckHost``
    rather than injecting these methods into the composition root.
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
        """Resolve type aliases, generic instantiations, and runtime wrappers."""

        return self._resolve_type(typ)

    def check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Check assignment compatibility between two HIR types."""

        self._check_assignable(declared, inferred)

    def check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check whether an explicit numeric conversion is allowed."""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def check_callable_param_compatible(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check contravariant compatibility of callable parameters."""

        self._check_callable_param_compatible(declared, inferred)

    def check_callable_argument_assignable(
        self, parameter_type: HirType, argument_type: HirType
    ) -> None:
        """Check argument against parameter according to callable parameter direction."""

        self._check_callable_argument_assignable(parameter_type, argument_type)

    def check_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """Check whether a runtime container key or element is hashable."""

        self._check_hashable_runtime_type(typ, role)

    def type_object_static_interface_assignable(
        self, declared_inner: HirType, inferred_inner: HirType
    ) -> bool:
        """Check static interface assignment compatibility for a type object."""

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
        """Check whether a function value can legally escape to a stable runtime ABI."""

        self._check_function_value_runtime_escape(
            declared, value, context=context
        )

    def class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        """Determine whether a class interface has a usable surface."""

        return self._class_interface_target_has_surface(interface_type)

    def clear_inferred_function(self, func: HirFunction) -> None:
        """Clean up inference state for monomorphized functions."""

        self._clear_inferred_function(func)

    def type_key(self, typ: HirType | None) -> str:
        """Return a stable type key for naming function specializations."""

        return self._type_key(typ)

    def is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Determine nominal class inheritance relationships."""

        return self._is_subclass(cls_name, base_name)

    def is_none_type(self, typ: HirType) -> bool:
        """Determine whether a resolved type is None."""

        return self._is_none_type(typ)

    def is_slice_type(self, typ: HirType | None) -> bool:
        """Determine whether a type is a slice."""

        return self._is_slice_type(typ)

    def is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        """Determine whether a type is a primitive eligible for numeric promotion."""

        return self._is_numeric_primitive_type(typ)

    def resolve_array_size(self, size: object) -> int | str | None:
        """Resolve a fixed-size array length expression."""

        if size is not None and not isinstance(size, (int, str, HirNode)):
            raise TypeError("unsupported array size value")
        return self._resolve_array_size(size)

    def resolve_generic_class_type(self, typ: HirGenericClassType) -> HirUnresolvedType:
        """Resolve a generic class type to a concrete unresolved class."""

        return self._resolve_generic_class_type(typ)

    def callable_runtime_param_type(self, param_type: HirType) -> HirType:
        """Return the runtime ABI type for a callable parameter."""

        return self._callable_runtime_param_type(param_type)

    def callable_duck_instance(
        self, target: HirFunction, concrete_types: dict[str, HirType]
    ) -> HirFunction:
        """Create or reuse a duck callable specialization instance."""

        return self._callable_duck_instance(target, concrete_types)

    def callable_union_instance(
        self, target: HirFunction, concrete_types: dict[int, HirType]
    ) -> HirFunction:
        """Create or reuse a union callable specialization instance."""

        return self._callable_union_instance(target, concrete_types)

    def prepare_callable_union_dispatch(
        self, declared: HirType, target: HirFunction
    ) -> None:
        """Prepare the runtime dispatch table for a callable union."""

        self._prepare_callable_union_dispatch(declared, target)

    def specialize_function_value_for_callable_type(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """Specialize a function value by its callable type."""

        return self._specialize_function_value_for_callable_type(target, declared)

    def function_value_target(self, value: HirExpression) -> HirFunction | None:
        """Resolve the target function value corresponding to an expression."""

        return self._function_value_target(value)
