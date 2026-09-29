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
    """结构化 type assignability 分析所需的最小宿主协作契约。"""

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


class TypeAssignability:
    """处理 type identity、callable variance 和结构化类型可赋值性。"""

    def _type_assignable_to(
        self: _TypeAssignabilityHost,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        if actual_type == expected_type:
            return True
        if (
            actual_type.kind in {TypeKind.LIST, TypeKind.ILIST}
            and expected_type.kind in {TypeKind.LIST, TypeKind.ILIST}
            and actual_type.kind != expected_type.kind
            and actual_type.args
            and len(actual_type.args) == len(expected_type.args)
        ):
            return self._type_args_equivalent_for_invariant_storage(
                actual_type.args, expected_type.args
            )
        if self._types_have_equivalent_class_identity(actual_type, expected_type):
            return True
        if str(expected_type) == "ExceptionRecord" and self._class_is_subclass(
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
        if expected_type.kind == TypeKind.UNION_CONSTRAINT:
            if actual_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                return all(
                    self._type_assignable_to(
                        member,
                        expected_type,
                        allow_storage_container_variance=allow_storage_container_variance,
                    )
                    for member in actual_type.args
                )
            return self._type_assignable_to_any(
                actual_type,
                expected_type.args,
                allow_storage_container_variance=allow_storage_container_variance,
            )
        if expected_type.kind == TypeKind.VARIANT:
            if actual_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                return all(
                    self._type_assignable_to(
                        member,
                        expected_type,
                        allow_storage_container_variance=allow_storage_container_variance,
                    )
                    for member in actual_type.args
                )
            return self._type_assignable_to_any(
                actual_type,
                expected_type.args,
                allow_storage_container_variance=allow_storage_container_variance,
            )
        if actual_type.kind == TypeKind.TYPE_OBJECT and expected_type.kind == TypeKind.TYPE_OBJECT:
            return self._type_object_assignable_to(actual_type, expected_type)
        if (
            actual_type.kind == TypeKind.ARRAY
            and expected_type.kind == TypeKind.ARRAY
            and expected_type.name not in {None, "..."}
            and actual_type.name != expected_type.name
        ):
            return False
        if actual_type.kind == TypeKind.CALLABLE and expected_type.kind == TypeKind.CALLABLE:
            return self._callable_assignable_to(actual_type, expected_type)
        if (
            actual_type.kind == expected_type.kind
            and actual_type.args
            and len(actual_type.args) == len(expected_type.args)
        ):
            return self._generic_type_args_assignable(
                actual_type,
                expected_type,
                allow_storage_container_variance=allow_storage_container_variance,
            )
        expected_name = str(expected_type)
        expected_class = self._lookup_class_by_name(expected_name)
        if expected_class is not None:
            if self._class_is_subclass(str(actual_type), expected_name):
                return True
            actual_class = self._lookup_class_by_name(str(actual_type))
            if (
                actual_class is not None
                and self._is_soft_interface_class(expected_class)
                and self._class_satisfies_soft_interface(
                    actual_class, expected_class, expected_name, {}
                )
            ):
                return True
        interface_name, _ = self._interface_constraint(expected_name)
        if self._lookup_interface_by_name(interface_name) is not None:
            self._validate_interface_constraint_keys(expected_name)
            class_def = self._lookup_class_by_name(str(actual_type))
            if class_def is not None and self._class_satisfies_interface(
                class_def, expected_name, class_name=str(actual_type)
            ):
                return True
            return str(actual_type) == expected_name
        return False

    def _type_object_assignable_to(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        if not actual_type.args or not expected_type.args:
            return False
        actual_target = actual_type.args[0]
        expected_target = expected_type.args[0]
        if self._type_assignable_to(actual_target, expected_target):
            return True
        if self._types_have_equivalent_class_identity(actual_target, expected_target):
            return True
        if (
            actual_target.kind == TypeKind.CLASS
            and expected_target.kind == TypeKind.CLASS
            and self._lookup_class_by_name(str(actual_target))
            is self._lookup_class_by_name(str(expected_target))
        ):
            return True
        expected_name = str(expected_target)
        if (
            expected_target.kind == TypeKind.CLASS
            and self._lookup_class_by_name(expected_name) is not None
        ):
            return self._type_assignable_to(actual_target, expected_target)
        interface_name, _ = self._interface_constraint(expected_name)
        if self._lookup_interface_by_name(interface_name) is not None:
            class_def = self._lookup_class_by_name(str(actual_target))
            if class_def is not None and self._class_satisfies_interface(
                class_def, expected_name, class_name=str(actual_target)
            ):
                return True
            return str(actual_target) == expected_name
        return False

    def _type_identity_key(self: _TypeAssignabilityHost, typ: TypeKey) -> str:
        if typ.kind == TypeKind.TYPE_OBJECT and typ.args:
            return f"type[{self._type_identity_key(typ.args[0])}]"
        if typ.kind == TypeKind.CLASS and typ.name is not None:
            return self._canonical_class_identity_name(typ.name)
        if not typ.args:
            return str(typ)
        return f"{typ.kind.value}[{', '.join(self._type_identity_key(arg) for arg in typ.args)}]"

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
        identity_kinds = {TypeKind.CLASS, TypeKind.TYPE_OBJECT}
        if actual_type.kind not in identity_kinds or expected_type.kind not in identity_kinds:
            return False
        if actual_type.kind == TypeKind.TYPE_OBJECT and expected_type.kind == TypeKind.TYPE_OBJECT:
            if actual_type.args and expected_type.args:
                return self._types_have_equivalent_class_identity(
                    actual_type.args[0], expected_type.args[0]
                )
            return False
        if actual_type.kind == TypeKind.CLASS and expected_type.kind == TypeKind.CLASS:
            actual_class = self._lookup_class_by_name(str(actual_type))
            expected_class = self._lookup_class_by_name(str(expected_type))
            if actual_class is not None and actual_class is expected_class:
                if not actual_class.type_params:
                    return True
                if not self._class_type_name_has_explicit_args(str(expected_type), expected_class):
                    return True
                if not self._class_type_name_has_explicit_args(str(actual_type), actual_class):
                    return False
                return self._class_type_surface_name(
                    str(actual_type), actual_class
                ) == self._class_type_surface_name(str(expected_type), expected_class)
        return self._type_identity_key(actual_type) == self._type_identity_key(expected_type)

    def _validate_interface_constraint_keys(
        self: _TypeAssignabilityHost, interface_ref: str, module: str | None = None
    ) -> None:
        interface_name, bindings = self._interface_constraint(interface_ref)
        interface = self._lookup_interface_by_name(interface_name, module=module)
        if interface is None or not bindings:
            return
        allowed = set(self._interface_associated_types(self._qualified_interface_name(interface)))
        unknown = sorted(name for name in bindings if name not in allowed)
        if unknown:
            raise TypeFlowError(
                f"interface '{interface_name}' has no associated "
                f"type binding(s): {', '.join(unknown)}"
            )

    def _generic_type_args_assignable(
        self: _TypeAssignabilityHost,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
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
                type_key_contains_storage_sum(expected_arg) for expected_arg in expected_type.args
            )
        ):
            return all(
                self._type_assignable_to(
                    actual_arg,
                    expected_arg,
                    allow_storage_container_variance=allow_storage_container_variance,
                )
                for actual_arg, expected_arg in zip(
                    actual_type.args, expected_type.args, strict=True
                )
            )
        if actual_type.kind in invariant_kinds:
            return self._type_args_equivalent_for_invariant_storage(
                actual_type.args, expected_type.args
            )
        return all(
            self._type_assignable_to(
                actual_arg,
                expected_arg,
                allow_storage_container_variance=allow_storage_container_variance,
            )
            for actual_arg, expected_arg in zip(actual_type.args, expected_type.args, strict=True)
        )

    def _type_args_equivalent_for_invariant_storage(
        self: _TypeAssignabilityHost,
        actual_args: tuple[TypeKey, ...],
        expected_args: tuple[TypeKey, ...],
    ) -> bool:
        return len(actual_args) == len(expected_args) and all(
            self._type_equivalent_for_invariant_storage(actual_arg, expected_arg)
            for actual_arg, expected_arg in zip(actual_args, expected_args, strict=True)
        )

    def _type_equivalent_for_invariant_storage(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        if actual_type == expected_type:
            return True
        if self._types_have_equivalent_class_identity(actual_type, expected_type):
            return True
        if (
            actual_type.kind == expected_type.kind
            and actual_type.args
            and len(actual_type.args) == len(expected_type.args)
        ):
            return self._type_args_equivalent_for_invariant_storage(
                actual_type.args, expected_type.args
            )
        return False

    def _callable_assignable_to(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        actual_type = self._resolve_callable_signature_type(actual_type)
        expected_type = self._resolve_callable_signature_type(expected_type)
        if len(actual_type.args) != len(expected_type.args):
            return False
        if type_key_contains(
            actual_type, lambda item: self._callable_generic_name(item) is not None
        ):
            return self._generic_callable_assignable_to(actual_type, expected_type)
        actual_params = actual_type.args[:-1]
        expected_params = expected_type.args[:-1]
        if not all(
            self._type_assignable_to(expected_param, actual_param)
            for actual_param, expected_param in zip(actual_params, expected_params, strict=True)
        ):
            return False
        if not self._type_assignable_to(actual_type.args[-1], expected_type.args[-1]):
            return False
        return self._effect_subset(
            self._callable_effects(actual_type), self._callable_effects(expected_type)
        )

    def _generic_callable_assignable_to(
        self: _TypeAssignabilityHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        actual_params = actual_type.args[:-1]
        expected_params = expected_type.args[:-1]
        bindings: dict[str, TypeSet] = {}
        for actual_param, expected_param in zip(actual_params, expected_params, strict=True):
            if not self._bind_callable_generic_member(
                actual_param, expected_param, bindings, invariant_context=False
            ):
                return False
        actual_return = actual_type.args[-1]
        if type_key_contains(
            actual_return, lambda item: self._callable_generic_name(item) is not None
        ):
            expected_return = TypeSet.from_iterable(
                type_members_from_storage_type(expected_type.args[-1])
            )
            if not self._bind_callable_generic_annotation(actual_return, expected_return, bindings):
                return False
        storage_bindings = {name: binding.to_storage_type() for name, binding in bindings.items()}
        instantiated_params = tuple(
            self._substitute_callable_type_key(param, storage_bindings) for param in actual_params
        )
        instantiated_return = self._substitute_callable_type_key(actual_return, storage_bindings)
        if not all(
            self._type_assignable_to(expected_param, instantiated_param)
            for instantiated_param, expected_param in zip(
                instantiated_params, expected_params, strict=True
            )
        ):
            return False
        if not self._type_assignable_to(instantiated_return, expected_type.args[-1]):
            return False
        return self._effect_subset(
            self._callable_effects(actual_type), self._callable_effects(expected_type)
        )

    def _narrow_type_set_to_annotation(
        self: _TypeAssignabilityHost, actual: TypeSet, expected: str
    ) -> TypeSet:
        if actual.is_bottom:
            return TypeSet.bottom()
        if actual.is_top:
            return self._expand_target_type_set(
                TypeSet.from_iterable(self._annotation_members(expected))
            )
        expected_storage = parse_type(self._resolve_annotation_storage(expected))
        kept = [
            member
            for member in actual.members
            if self._type_assignable_to(member, expected_storage)
            or self._type_assignable_to_any(member, self._annotation_members(expected))
        ]
        return TypeSet.from_iterable(kept)

    def _expand_target_type_set(
        self: _TypeAssignabilityHost, target: TypeSet
    ) -> TypeSet:
        if target.is_top or target.is_bottom:
            return target
        expanded = target
        for member in target.members:
            interface_name, _ = self._interface_constraint(str(member))
            interface = self._lookup_interface_by_name(interface_name)
            if interface is not None:
                implementors = [
                    class_def.name
                    for class_def in self._class_defs()
                    if self._class_implements(class_def, str(member))
                ]
                expanded = expanded.join(
                    TypeSet.from_iterable(implementors),
                    max_members=self.max_variant_members,
                )
                continue
            if self._lookup_class_by_name(str(member)) is not None:
                subclasses = [
                    class_def.name
                    for class_def in self._class_defs()
                    if self._class_is_subclass(class_def.name, str(member))
                ]
                expanded = expanded.join(
                    TypeSet.from_iterable(subclasses),
                    max_members=self.max_variant_members,
                )
        return expanded
