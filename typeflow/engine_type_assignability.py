"""TypeFlow structural type assignability responsibilities."""

from __future__ import annotations

__all__ = ["TypeAssignability"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import TypeSet
from typeflow.engine_model import TypeFlowError
from typeflow.functions import EffectSet
from typeflow.type_key_analysis import type_key_contains, type_key_contains_storage_sum
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _TypeAssignabilityHost(Protocol):
    """Minimal host collaboration contract required for structured type assignability analysis."""

    max_variant_members: int
    _class_is_subclass: Callable[..., bool]
    _type_assignable_to_any: Callable[..., bool]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _is_soft_interface_class: Callable[..., bool]
    _class_satisfies_soft_interface: Callable[..., bool]
    _interface_constraint: Callable[..., tuple[str, dict[str, str]]]
    _lookup_interface_by_name: Callable[..., InterfaceDef | None]
    _class_satisfies_interface: Callable[..., bool]
    _class_type_name_has_explicit_args: Callable[..., bool]
    _class_type_surface_name: Callable[..., str]
    _interface_associated_types: Callable[..., dict[str, str | None]]
    _qualified_interface_name: Callable[..., str]
    _resolve_callable_signature_type: Callable[..., TypeKey]
    _callable_generic_name: Callable[..., str | None]
    _effect_subset: Callable[..., bool]
    _callable_effects: Callable[..., EffectSet]
    _bind_callable_generic_member: Callable[..., bool]
    _bind_callable_generic_annotation: Callable[..., bool]
    _substitute_callable_type_key: Callable[..., TypeKey]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _resolve_annotation_storage: Callable[..., str]
    _class_defs: Callable[..., tuple[ClassDef, ...]]
    _class_implements: Callable[..., bool]
    _type_assignable_to: Callable[..., bool]
    _type_object_assignable_to: Callable[..., bool]
    _type_identity_key: Callable[..., str]
    _canonical_class_identity_name: Callable[..., str]
    _types_have_equivalent_class_identity: Callable[..., bool]
    _generic_type_args_assignable: Callable[..., bool]
    _type_args_equivalent_for_invariant_storage: Callable[..., bool]
    _type_equivalent_for_invariant_storage: Callable[..., bool]
    _callable_assignable_to: Callable[..., bool]
    _generic_callable_assignable_to: Callable[..., bool]
    _narrow_type_set_to_annotation: Callable[..., TypeSet]
    _expand_target_type_set: Callable[..., TypeSet]
    _validate_interface_constraint_keys: Callable[..., None]


def _type_assignable_to_union_target(
    actual_type: TypeKey,
    expected_type: TypeKey,
    *,
    allow_storage_container_variance: bool,
    type_assignable_to: Callable[..., bool],
    type_assignable_to_any: Callable[..., bool],
) -> bool | None:
    """Handle recursive assignability checks when the expected type is a variant/union constraint."""

    if expected_type.kind not in {TypeKind.UNION_CONSTRAINT, TypeKind.VARIANT}:
        return None
    if actual_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
        return all(
            type_assignable_to(
                member,
                expected_type,
                allow_storage_container_variance=allow_storage_container_variance,
            )
            for member in actual_type.args
        )
    return type_assignable_to_any(
        actual_type,
        expected_type.args,
        allow_storage_container_variance=allow_storage_container_variance,
    )


def _type_assignable_to_shape_target(
    actual_type: TypeKey,
    expected_type: TypeKey,
    *,
    allow_storage_container_variance: bool,
    type_object_assignable_to: Callable[..., bool],
    callable_assignable_to: Callable[..., bool],
    generic_type_args_assignable: Callable[..., bool],
) -> bool | None:
    """Handle direct shape checks for type objects, arrays, callables, and isomorphic generics."""

    if (
        actual_type.kind == TypeKind.TYPE_OBJECT
        and expected_type.kind == TypeKind.TYPE_OBJECT
    ):
        return type_object_assignable_to(actual_type, expected_type)
    if (
        actual_type.kind == TypeKind.ARRAY
        and expected_type.kind == TypeKind.ARRAY
        and expected_type.name not in {None, "..."}
        and actual_type.name != expected_type.name
    ):
        return False
    if (
        actual_type.kind == TypeKind.CALLABLE
        and expected_type.kind == TypeKind.CALLABLE
    ):
        return callable_assignable_to(actual_type, expected_type)
    if (
        actual_type.kind == expected_type.kind
        and actual_type.args
        and len(actual_type.args) == len(expected_type.args)
    ):
        return generic_type_args_assignable(
            actual_type,
            expected_type,
            allow_storage_container_variance=allow_storage_container_variance,
        )
    return None


def _type_assignable_to_named_target(
    actual_type: TypeKey,
    expected_type: TypeKey,
    *,
    class_is_subclass: Callable[..., bool],
    lookup_class_by_name: Callable[..., ClassDef | None],
    is_soft_interface_class: Callable[..., bool],
    class_satisfies_soft_interface: Callable[..., bool],
    interface_constraint: Callable[..., tuple[str, dict[str, str]]],
    lookup_interface_by_name: Callable[..., InterfaceDef | None],
    validate_interface_constraint_keys: Callable[..., None],
    class_satisfies_interface: Callable[..., bool],
) -> bool:
    """Handle plain class names, soft interfaces, and interface constraints."""

    expected_name = str(expected_type)
    expected_class = lookup_class_by_name(expected_name)
    if expected_class is not None:
        if class_is_subclass(str(actual_type), expected_name):
            return True
        actual_class = lookup_class_by_name(str(actual_type))
        if (
            actual_class is not None
            and is_soft_interface_class(expected_class)
            and class_satisfies_soft_interface(
                actual_class, expected_class, expected_name, {}
            )
        ):
            return True
    interface_name, _ = interface_constraint(expected_name)
    if lookup_interface_by_name(interface_name) is not None:
        validate_interface_constraint_keys(expected_name)
        class_def = lookup_class_by_name(str(actual_type))
        if class_def is not None and class_satisfies_interface(
            class_def, expected_name, class_name=str(actual_type)
        ):
            return True
        return str(actual_type) == expected_name
    return False


class TypeAssignability:
    """Handle type identity, callable variance, and structured type assignability."""

    def _type_assignable_to(
        self: _TypeAssignabilityHost,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        type_args_equivalent_for_invariant_storage = (
            # Cross-responsibility host contract.
            self._type_args_equivalent_for_invariant_storage  # pyright: ignore[reportPrivateUsage]
        )
        types_have_equivalent_class_identity = (
            # Cross-responsibility host contract.
            self._types_have_equivalent_class_identity  # pyright: ignore[reportPrivateUsage]
        )
        class_is_subclass = (
            # Cross-responsibility host contract.
            self._class_is_subclass  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to_any = (
            # Cross-responsibility host contract.
            self._type_assignable_to_any  # pyright: ignore[reportPrivateUsage]
        )
        type_object_assignable_to = (
            # Cross-responsibility host contract.
            self._type_object_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        callable_assignable_to = (
            # Cross-responsibility host contract.
            self._callable_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        generic_type_args_assignable = (
            # Cross-responsibility host contract.
            self._generic_type_args_assignable  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        is_soft_interface_class = (
            # Cross-responsibility host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        class_satisfies_soft_interface = (
            # Cross-responsibility host contract.
            self._class_satisfies_soft_interface  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        validate_interface_constraint_keys = (
            # Cross-responsibility host contract.
            self._validate_interface_constraint_keys  # pyright: ignore[reportPrivateUsage]
        )
        class_satisfies_interface = (
            # Cross-responsibility host contract.
            self._class_satisfies_interface  # pyright: ignore[reportPrivateUsage]
        )
        if actual_type == expected_type:
            return True
        if (
            actual_type.kind in {TypeKind.LIST, TypeKind.ILIST}
            and expected_type.kind in {TypeKind.LIST, TypeKind.ILIST}
            and actual_type.kind != expected_type.kind
            and actual_type.args
            and len(actual_type.args) == len(expected_type.args)
        ):
            return type_args_equivalent_for_invariant_storage(
                actual_type.args, expected_type.args
            )
        if types_have_equivalent_class_identity(actual_type, expected_type):
            return True
        if str(expected_type) == "ExceptionRecord" and class_is_subclass(
            str(actual_type), "BaseException"
        ):
            return True
        if actual_type == parse_type("NoneType") and expected_type.kind in {
            TypeKind.REF,
            TypeKind.VREF,
            TypeKind.UREF,
        }:
            return True
        if expected_type.kind == TypeKind.UREF and not expected_type.args:
            return actual_type.kind in {
                TypeKind.REF,
                TypeKind.CREF,
                TypeKind.VREF,
                TypeKind.UREF,
            }
        union_result = _type_assignable_to_union_target(
            actual_type,
            expected_type,
            allow_storage_container_variance=allow_storage_container_variance,
            type_assignable_to=type_assignable_to,
            type_assignable_to_any=type_assignable_to_any,
        )
        if union_result is not None:
            return union_result
        shape_result = _type_assignable_to_shape_target(
            actual_type,
            expected_type,
            allow_storage_container_variance=allow_storage_container_variance,
            type_object_assignable_to=type_object_assignable_to,
            callable_assignable_to=callable_assignable_to,
            generic_type_args_assignable=generic_type_args_assignable,
        )
        if shape_result is not None:
            return shape_result
        return _type_assignable_to_named_target(
            actual_type,
            expected_type,
            class_is_subclass=class_is_subclass,
            lookup_class_by_name=lookup_class_by_name,
            is_soft_interface_class=is_soft_interface_class,
            class_satisfies_soft_interface=class_satisfies_soft_interface,
            interface_constraint=interface_constraint,
            lookup_interface_by_name=lookup_interface_by_name,
            validate_interface_constraint_keys=validate_interface_constraint_keys,
            class_satisfies_interface=class_satisfies_interface,
        )

    def _type_object_assignable_to(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        types_have_equivalent_class_identity = (
            # Cross-responsibility host contract.
            self._types_have_equivalent_class_identity  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_satisfies_interface = (
            # Cross-responsibility host contract.
            self._class_satisfies_interface  # pyright: ignore[reportPrivateUsage]
        )
        if not actual_type.args or not expected_type.args:
            return False
        actual_target = actual_type.args[0]
        expected_target = expected_type.args[0]
        if type_assignable_to(actual_target, expected_target):
            return True
        if types_have_equivalent_class_identity(actual_target, expected_target):
            return True
        if (
            actual_target.kind == TypeKind.CLASS
            and expected_target.kind == TypeKind.CLASS
            and lookup_class_by_name(str(actual_target))
            is lookup_class_by_name(str(expected_target))
        ):
            return True
        expected_name = str(expected_target)
        if (
            expected_target.kind == TypeKind.CLASS
            and lookup_class_by_name(expected_name) is not None
        ):
            return type_assignable_to(actual_target, expected_target)
        interface_name, _ = interface_constraint(expected_name)
        if lookup_interface_by_name(interface_name) is not None:
            class_def = lookup_class_by_name(str(actual_target))
            if class_def is not None and class_satisfies_interface(
                class_def, expected_name, class_name=str(actual_target)
            ):
                return True
            return str(actual_target) == expected_name
        return False

    def _type_identity_key(self: _TypeAssignabilityHost, typ: TypeKey) -> str:
        type_identity_key = (
            # Cross-responsibility host contract.
            self._type_identity_key  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_identity_name = (
            # Cross-responsibility host contract.
            self._canonical_class_identity_name  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind == TypeKind.TYPE_OBJECT and typ.args:
            return f"type[{type_identity_key(typ.args[0])}]"
        if typ.kind == TypeKind.CLASS and typ.name is not None:
            return canonical_class_identity_name(typ.name)
        if not typ.args:
            return str(typ)
        return (
            f"{typ.kind.value}[{', '.join(type_identity_key(arg) for arg in typ.args)}]"
        )

    def _canonical_class_identity_name(self: _TypeAssignabilityHost, name: str) -> str:
        if "[" not in name or not name.endswith("]"):
            return name
        base, raw_args = name.split("[", 1)
        args = raw_args[:-1]
        parts = [
            part.strip()
            .replace("[", "__")
            .replace("]", "")
            .replace(", ", "__")
            .replace(",", "__")
            .replace(".", "__")
            for part in args.split(",")
        ]
        return "__".join((base, *parts))

    def _types_have_equivalent_class_identity(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        types_have_equivalent_class_identity = (
            # Cross-responsibility host contract.
            self._types_have_equivalent_class_identity  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_name_has_explicit_args = (
            # Cross-responsibility host contract.
            self._class_type_name_has_explicit_args  # pyright: ignore[reportPrivateUsage]
        )
        class_type_surface_name = (
            # Cross-responsibility host contract.
            self._class_type_surface_name  # pyright: ignore[reportPrivateUsage]
        )
        type_identity_key = (
            # Cross-responsibility host contract.
            self._type_identity_key  # pyright: ignore[reportPrivateUsage]
        )
        identity_kinds = {TypeKind.CLASS, TypeKind.TYPE_OBJECT}
        if (
            actual_type.kind not in identity_kinds
            or expected_type.kind not in identity_kinds
        ):
            return False
        if (
            actual_type.kind == TypeKind.TYPE_OBJECT
            and expected_type.kind == TypeKind.TYPE_OBJECT
        ):
            if actual_type.args and expected_type.args:
                return types_have_equivalent_class_identity(
                    actual_type.args[0], expected_type.args[0]
                )
            return False
        if actual_type.kind == TypeKind.CLASS and expected_type.kind == TypeKind.CLASS:
            actual_class = lookup_class_by_name(str(actual_type))
            expected_class = lookup_class_by_name(str(expected_type))
            if actual_class is not None and actual_class is expected_class:
                if not actual_class.type_params:
                    return True
                if not class_type_name_has_explicit_args(
                    str(expected_type), expected_class
                ):
                    return True
                if not class_type_name_has_explicit_args(
                    str(actual_type), actual_class
                ):
                    return False
                return class_type_surface_name(
                    str(actual_type), actual_class
                ) == class_type_surface_name(str(expected_type), expected_class)
        return type_identity_key(actual_type) == type_identity_key(expected_type)

    def _validate_interface_constraint_keys(
        self: _TypeAssignabilityHost, interface_ref: str, module: str | None = None
    ) -> None:
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_associated_types = (
            # Cross-responsibility host contract.
            self._interface_associated_types  # pyright: ignore[reportPrivateUsage]
        )
        qualified_interface_name = (
            # Cross-responsibility host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_name, bindings = interface_constraint(interface_ref)
        interface = lookup_interface_by_name(interface_name, module=module)
        if interface is None or not bindings:
            return
        allowed = set(interface_associated_types(qualified_interface_name(interface)))
        unknown = sorted(name for name in bindings if name not in allowed)
        if unknown:
            raise TypeFlowError(
                f"interface '{interface_name}' has no associated "
                + f"type binding(s): {', '.join(unknown)}"
            )

    def _generic_type_args_assignable(
        self: _TypeAssignabilityHost,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        type_args_equivalent_for_invariant_storage = (
            # Cross-responsibility host contract.
            self._type_args_equivalent_for_invariant_storage  # pyright: ignore[reportPrivateUsage]
        )
        invariant_kinds = {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.REF,
            TypeKind.UREF,
        }
        storage_checked_container_kinds = {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.ARRAY,
        }
        if (
            allow_storage_container_variance
            and actual_type.kind in storage_checked_container_kinds
            and any(
                type_key_contains_storage_sum(expected_arg)
                for expected_arg in expected_type.args
            )
        ):
            return all(
                type_assignable_to(
                    actual_arg,
                    expected_arg,
                    allow_storage_container_variance=allow_storage_container_variance,
                )
                for actual_arg, expected_arg in zip(
                    actual_type.args, expected_type.args, strict=True
                )
            )
        if actual_type.kind in invariant_kinds:
            return type_args_equivalent_for_invariant_storage(
                actual_type.args, expected_type.args
            )
        return all(
            type_assignable_to(
                actual_arg,
                expected_arg,
                allow_storage_container_variance=allow_storage_container_variance,
            )
            for actual_arg, expected_arg in zip(
                actual_type.args, expected_type.args, strict=True
            )
        )

    def _type_args_equivalent_for_invariant_storage(
        self: _TypeAssignabilityHost,
        actual_args: tuple[TypeKey, ...],
        expected_args: tuple[TypeKey, ...],
    ) -> bool:
        type_equivalent_for_invariant_storage = (
            # Cross-responsibility host contract.
            self._type_equivalent_for_invariant_storage  # pyright: ignore[reportPrivateUsage]
        )
        return len(actual_args) == len(expected_args) and all(
            type_equivalent_for_invariant_storage(actual_arg, expected_arg)
            for actual_arg, expected_arg in zip(actual_args, expected_args, strict=True)
        )

    def _type_equivalent_for_invariant_storage(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        types_have_equivalent_class_identity = (
            # Cross-responsibility host contract.
            self._types_have_equivalent_class_identity  # pyright: ignore[reportPrivateUsage]
        )
        type_args_equivalent_for_invariant_storage = (
            # Cross-responsibility host contract.
            self._type_args_equivalent_for_invariant_storage  # pyright: ignore[reportPrivateUsage]
        )
        if actual_type == expected_type:
            return True
        if types_have_equivalent_class_identity(actual_type, expected_type):
            return True
        if (
            actual_type.kind == expected_type.kind
            and actual_type.args
            and len(actual_type.args) == len(expected_type.args)
        ):
            return type_args_equivalent_for_invariant_storage(
                actual_type.args, expected_type.args
            )
        return False

    def _callable_assignable_to(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        resolve_callable_signature_type = (
            # Cross-responsibility host contract.
            self._resolve_callable_signature_type  # pyright: ignore[reportPrivateUsage]
        )
        callable_generic_name = (
            # Cross-responsibility host contract.
            self._callable_generic_name  # pyright: ignore[reportPrivateUsage]
        )
        generic_callable_assignable_to = (
            # Cross-responsibility host contract.
            self._generic_callable_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        effect_subset = (
            # Cross-responsibility host contract.
            self._effect_subset  # pyright: ignore[reportPrivateUsage]
        )
        callable_effects = (
            # Cross-responsibility host contract.
            self._callable_effects  # pyright: ignore[reportPrivateUsage]
        )
        actual_type = resolve_callable_signature_type(actual_type)
        expected_type = resolve_callable_signature_type(expected_type)
        if len(actual_type.args) != len(expected_type.args):
            return False
        if type_key_contains(
            actual_type, lambda item: callable_generic_name(item) is not None
        ):
            return generic_callable_assignable_to(actual_type, expected_type)
        actual_params = actual_type.args[:-1]
        expected_params = expected_type.args[:-1]
        if not all(
            type_assignable_to(expected_param, actual_param)
            for actual_param, expected_param in zip(
                actual_params, expected_params, strict=True
            )
        ):
            return False
        if not type_assignable_to(actual_type.args[-1], expected_type.args[-1]):
            return False
        return effect_subset(
            callable_effects(actual_type), callable_effects(expected_type)
        )

    def _generic_callable_assignable_to(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        bind_callable_generic_member = (
            # Cross-responsibility host contract.
            self._bind_callable_generic_member  # pyright: ignore[reportPrivateUsage]
        )
        callable_generic_name = (
            # Cross-responsibility host contract.
            self._callable_generic_name  # pyright: ignore[reportPrivateUsage]
        )
        bind_callable_generic_annotation = (
            # Cross-responsibility host contract.
            self._bind_callable_generic_annotation  # pyright: ignore[reportPrivateUsage]
        )
        substitute_callable_type_key = (
            # Cross-responsibility host contract.
            self._substitute_callable_type_key  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        effect_subset = (
            # Cross-responsibility host contract.
            self._effect_subset  # pyright: ignore[reportPrivateUsage]
        )
        callable_effects = (
            # Cross-responsibility host contract.
            self._callable_effects  # pyright: ignore[reportPrivateUsage]
        )
        actual_params = actual_type.args[:-1]
        expected_params = expected_type.args[:-1]
        bindings: dict[str, TypeSet] = {}
        for actual_param, expected_param in zip(
            actual_params, expected_params, strict=True
        ):
            if not bind_callable_generic_member(
                actual_param, expected_param, bindings, invariant_context=False
            ):
                return False
        actual_return = actual_type.args[-1]
        if type_key_contains(
            actual_return, lambda item: callable_generic_name(item) is not None
        ):
            expected_return = TypeSet.from_iterable(
                type_members_from_storage_type(expected_type.args[-1])
            )
            if not bind_callable_generic_annotation(
                actual_return, expected_return, bindings
            ):
                return False
        storage_bindings = {
            name: binding.to_storage_type() for name, binding in bindings.items()
        }
        instantiated_params = tuple(
            substitute_callable_type_key(param, storage_bindings)
            for param in actual_params
        )
        instantiated_return = substitute_callable_type_key(
            actual_return, storage_bindings
        )
        if not all(
            type_assignable_to(expected_param, instantiated_param)
            for instantiated_param, expected_param in zip(
                instantiated_params, expected_params, strict=True
            )
        ):
            return False
        if not type_assignable_to(instantiated_return, expected_type.args[-1]):
            return False
        return effect_subset(
            callable_effects(actual_type), callable_effects(expected_type)
        )

    def _narrow_type_set_to_annotation(
        self: _TypeAssignabilityHost, actual: TypeSet, expected: str
    ) -> TypeSet:
        expand_target_type_set = (
            # Cross-responsibility host contract.
            self._expand_target_type_set  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation_storage = (
            # Cross-responsibility host contract.
            self._resolve_annotation_storage  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to_any = (
            # Cross-responsibility host contract.
            self._type_assignable_to_any  # pyright: ignore[reportPrivateUsage]
        )
        if actual.is_bottom:
            return TypeSet.bottom()
        if actual.is_top:
            return expand_target_type_set(
                TypeSet.from_iterable(annotation_members(expected))
            )
        expected_storage = parse_type(resolve_annotation_storage(expected))
        kept = [
            member
            for member in actual.members
            if type_assignable_to(member, expected_storage)
            or type_assignable_to_any(member, annotation_members(expected))
        ]
        return TypeSet.from_iterable(kept)

    def _expand_target_type_set(
        self: _TypeAssignabilityHost, target: TypeSet
    ) -> TypeSet:
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_defs = (
            # Cross-responsibility host contract.
            self._class_defs  # pyright: ignore[reportPrivateUsage]
        )
        class_implements = (
            # Cross-responsibility host contract.
            self._class_implements  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_is_subclass = (
            # Cross-responsibility host contract.
            self._class_is_subclass  # pyright: ignore[reportPrivateUsage]
        )
        if target.is_top or target.is_bottom:
            return target
        expanded = target
        for member in target.members:
            interface_name, _ = interface_constraint(str(member))
            interface = lookup_interface_by_name(interface_name)
            if interface is not None:
                implementors = [
                    class_def.name
                    for class_def in class_defs()
                    if class_implements(class_def, str(member))
                ]
                expanded = expanded.join(
                    TypeSet.from_iterable(implementors),
                    max_members=self.max_variant_members,
                )
                continue
            if lookup_class_by_name(str(member)) is not None:
                subclasses = [
                    class_def.name
                    for class_def in class_defs()
                    if class_is_subclass(class_def.name, str(member))
                ]
                expanded = expanded.join(
                    TypeSet.from_iterable(subclasses),
                    max_members=self.max_variant_members,
                )
        return expanded
