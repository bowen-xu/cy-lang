"""TypeFlow generic binding and assignability responsibilities."""

from __future__ import annotations

__all__ = ["Assignability"]

from dataclasses import replace
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.type_key_analysis import type_key_contains
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
)


class _AssignabilityHost(Protocol):
    """generic binding/assignability 所需的最小宿主协作契约。"""

    max_variant_members: int
    type_resolver: TypeAliasResolver
    current_module: str | None

    def _callable_generic_name(self, typ: TypeKey) -> str | None: ...

    def _type_assignable_to(self, *args: object, **kwargs: object) -> bool: ...

    def _resolve_import_alias_type(self, typ: TypeKey) -> TypeKey: ...

    def _lookup_class_by_name(self, name: str) -> ClassDef | None: ...

    def _canonical_class_value_name(self, name: str, class_def: ClassDef) -> str: ...

    def _class_type_arg_bindings(
        self, name: str, class_def: ClassDef
    ) -> dict[str, str]: ...

    def _closed_class_value_name(
        self, name: str, class_def: ClassDef, bindings: dict[str, str]
    ) -> str: ...

    def _check_storage_hashability(self, expected: str) -> None: ...

    def _empty_container_assignable_to(
        self, actual: AbstractValue, expected: str
    ) -> bool: ...

    def _coerce_numeric_value_to_declared_primitive(
        self, expected_members: tuple[TypeKey, ...], actual: AbstractValue
    ) -> AbstractValue | None: ...

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _owned_value_assignable_to_ref(
        self, expected: str, actual: AbstractValue
    ) -> bool: ...

    def _callable_value_assignable_to_expected(
        self, actual: AbstractValue, expected: str
    ) -> bool: ...

    def _type_set_assignable_to(self, *args: object, **kwargs: object) -> bool: ...

    def _static_iterable_entries(
        self, actual: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _iter_element_value_from_storage(
        self, actual: AbstractValue, context: str
    ) -> AbstractValue: ...

    def _coerce_type_object_to_declared_storage(
        self, expected: str, actual: AbstractValue
    ) -> AbstractValue | None: ...

    def _coerce_ilist_list_storage(
        self, expected: str, actual: AbstractValue
    ) -> AbstractValue | None: ...

    def _callable_signature_members(
        self, actual: AbstractValue
    ) -> tuple[TypeKey, ...]: ...

    def _ref_type_storage_upcastable(
        self, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool: ...

    def _generic_actual_members(self, actual: TypeSet) -> tuple[TypeKey, ...]: ...

    def _bind_generic_member(self, *args: object, **kwargs: object) -> bool: ...

    def _generic_name_for_type(
        self: _AssignabilityHost, typ: TypeKey, type_params: set[str] | None = None
    ) -> str | None: ...

    def _substitute_type_key(
        self, typ: TypeKey, bindings: dict[str, str]
    ) -> TypeKey: ...

    def _coerce_ref_like_storage_upcast(
        self: _AssignabilityHost, actual: AbstractValue, expected: str
    ) -> AbstractValue | None: ...

    def _substitute_annotation(
        self, annotation: str | None, bindings: dict[str, str]
    ) -> str | None: ...

    def _value_assignable_to_storage(
        self, actual: AbstractValue, expected: str
    ) -> bool: ...


class Assignability:
    """处理泛型绑定、storage assignability 和值强制转换。"""

    def _bind_generic_annotation(
        self: _AssignabilityHost,
        pattern: TypeKey,
        actual: TypeSet,
        type_params: set[str],
        bindings: dict[str, TypeSet],
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        if actual.is_bottom:
            return True
        if actual.is_top:
            return True
        merged = dict(bindings)
        merged_invariant_bindings: set[str] = set(invariant_bindings or ())
        for actual_member in self._generic_actual_members(actual):
            trial = dict(bindings)
            trial_invariant_bindings = set(invariant_bindings or ())
            if not self._bind_generic_member(
                pattern,
                actual_member,
                type_params,
                trial,
                invariant_context=False,
                invariant_bindings=trial_invariant_bindings,
            ):
                return False
            for name, value in trial.items():
                merged[name] = (
                    merged[name].join(value, max_members=self.max_variant_members)
                    if name in merged
                    else value
                )
            merged_invariant_bindings.update(trial_invariant_bindings)
        bindings.update(merged)
        if invariant_bindings is not None:
            invariant_bindings.update(merged_invariant_bindings)
        return True

    def _generic_actual_members(
        self: _AssignabilityHost, actual: TypeSet
    ) -> tuple[TypeKey, ...]:
        members: list[TypeKey] = []
        for member in actual.members:
            if member.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                members.extend(member.args)
            else:
                members.append(member)
        return tuple(members)

    def _bind_generic_member(
        self: _AssignabilityHost,
        pattern: TypeKey,
        actual: TypeKey,
        type_params: set[str],
        bindings: dict[str, TypeSet],
        *,
        invariant_context: bool,
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        generic_name = self._generic_name_for_type(pattern, type_params)
        if generic_name is not None:
            if self._callable_generic_name(actual) is not None:
                return True
            value = TypeSet.of(actual)
            if (
                (
                    invariant_context
                    or (invariant_bindings is not None and generic_name in invariant_bindings)
                )
                and generic_name in bindings
                and bindings[generic_name] != value
            ):
                return False
            if invariant_context and invariant_bindings is not None:
                invariant_bindings.add(generic_name)
            bindings[generic_name] = (
                bindings[generic_name].join(value, max_members=self.max_variant_members)
                if generic_name in bindings
                else value
            )
            return True
        if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for option in pattern.args:
                trial = dict(bindings)
                trial_invariant_bindings = set(invariant_bindings or ())
                if self._bind_generic_member(
                    option,
                    actual,
                    type_params,
                    trial,
                    invariant_context=invariant_context,
                    invariant_bindings=trial_invariant_bindings,
                ):
                    bindings.update(trial)
                    if invariant_bindings is not None:
                        invariant_bindings.update(trial_invariant_bindings)
                    return True
            return False
        if pattern.args:
            if pattern.kind != actual.kind or len(pattern.args) != len(actual.args):
                return False
            nested_invariant = invariant_context or pattern.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.DICT,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.REF,
                TypeKind.UREF,
            }
            for pattern_arg, actual_arg in zip(pattern.args, actual.args, strict=True):
                if not self._bind_generic_member(
                    pattern_arg,
                    actual_arg,
                    type_params,
                    bindings,
                    invariant_context=nested_invariant,
                    invariant_bindings=invariant_bindings,
                ):
                    return False
            return True
        return self._type_assignable_to(actual, pattern)

    def _generic_name_for_type(
        self: _AssignabilityHost, typ: TypeKey, type_params: set[str] | None = None
    ) -> str | None:
        if typ.kind != TypeKind.CLASS or not typ.name:
            return None
        if type_params is not None:
            return typ.name if typ.name in type_params else None
        return self._callable_generic_name(typ)

    def _substitute_annotation(
        self: _AssignabilityHost, annotation: str | None, bindings: dict[str, str]
    ) -> str | None:
        if annotation is None:
            return None
        return str(
            self._substitute_type_key(
                self._resolve_import_alias_type(
                    self.type_resolver.resolve(annotation, module=self.current_module)
                ),
                bindings,
            )
        )

    def _substitute_type_key(
        self: _AssignabilityHost, typ: TypeKey, bindings: dict[str, str]
    ) -> TypeKey:
        generic_name = self._generic_name_for_type(typ, set(bindings))
        if generic_name is not None:
            return parse_type(bindings[generic_name])
        if typ.kind == TypeKind.CLASS and typ.name:
            class_def = self._lookup_class_by_name(typ.name)
            if class_def is not None and class_def.type_params:
                class_name = self._canonical_class_value_name(typ.name, class_def)
                class_bindings = self._class_type_arg_bindings(class_name, class_def)
                if class_bindings:
                    substituted = {
                        name: self._substitute_annotation(annotation, bindings) or annotation
                        for name, annotation in class_bindings.items()
                    }
                    return parse_type(
                        self._closed_class_value_name(class_name, class_def, substituted)
                    )
        if not typ.args:
            return typ
        return TypeKey(
            typ.kind,
            name=typ.name,
            args=tuple(self._substitute_type_key(arg, bindings) for arg in typ.args),
            module=typ.module,
        )

    def _check_assignable(
        self: _AssignabilityHost, expected: str, actual: AbstractValue
    ) -> None:
        self._check_storage_hashability(expected)
        if actual.type_set.is_top:
            return
        if self._empty_container_assignable_to(actual, expected):
            return
        if (
            self._coerce_numeric_value_to_declared_primitive(
                self._annotation_members(expected), actual
            )
            is not None
        ):
            return
        if self._owned_value_assignable_to_ref(expected, actual):
            return
        if self._coerce_ref_like_storage_upcast(actual, expected) is not None:
            return
        if self._callable_value_assignable_to_expected(actual, expected):
            return
        if not self._type_set_assignable_to(
            actual.type_set, expected, allow_storage_container_variance=True
        ):
            raise TypeFlowError(f"cannot assign {actual.type_set.to_storage_type()} to {expected}")

    def _value_assignable_to_storage(
        self: _AssignabilityHost, actual: AbstractValue, expected: str
    ) -> bool:
        if actual.type_set.is_top:
            return True
        if self._empty_container_assignable_to(actual, expected):
            return True
        if (
            self._coerce_numeric_value_to_declared_primitive(
                self._annotation_members(expected), actual
            )
            is not None
        ):
            return True
        if self._owned_value_assignable_to_ref(expected, actual):
            return True
        if self._coerce_ref_like_storage_upcast(actual, expected) is not None:
            return True
        if self._callable_value_assignable_to_expected(actual, expected):
            return True
        return self._type_set_assignable_to(actual.type_set, expected)

    def _iterable_value_assignable_to_storage(
        self: _AssignabilityHost, actual: AbstractValue, expected_element: str
    ) -> bool:
        entries = self._static_iterable_entries(actual)
        if entries is not None:
            return all(
                self._value_assignable_to_storage(entry, expected_element) for entry in entries
            )
        if self._empty_container_assignable_to(actual, f"list[{expected_element}]"):
            return True
        element_value = self._iter_element_value_from_storage(actual, "iterable item")
        return self._value_assignable_to_storage(element_value, expected_element)

    def _coerce_value_for_declared_storage(
        self: _AssignabilityHost, expected: str, actual: AbstractValue
    ) -> AbstractValue:
        if self._empty_container_assignable_to(actual, expected):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(expected)),
                storage_type=expected,
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        expected_members = self._annotation_members(expected)
        primitive = self._coerce_numeric_value_to_declared_primitive(expected_members, actual)
        if primitive is not None:
            return primitive
        type_object = self._coerce_type_object_to_declared_storage(expected, actual)
        if type_object is not None:
            return type_object
        ilist = self._coerce_ilist_list_storage(expected, actual)
        if ilist is not None:
            return ilist
        ref_upcast = self._coerce_ref_like_storage_upcast(actual, expected)
        if ref_upcast is not None:
            return ref_upcast
        if self._owned_value_assignable_to_ref(expected, actual):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(expected_members),
                storage_type=expected,
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        if self._callable_value_assignable_to_expected(actual, expected):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(expected_members),
                storage_type=expected,
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared callable storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        if (
            expected_members
            and all(member.kind == TypeKind.CALLABLE for member in expected_members)
            and any(
                member.kind == TypeKind.CALLABLE
                and type_key_contains(
                    member, lambda item: self._callable_generic_name(item) is not None
                )
                for member in self._callable_signature_members(actual)
            )
            and self._type_set_assignable_to(actual.type_set, expected)
        ):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(expected_members),
                storage_type=expected,
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared callable storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        if not expected_members or not all(
            member.kind == TypeKind.VREF for member in expected_members
        ):
            if (
                len(expected_members) == 1
                and expected_members[0].kind == TypeKind.UREF
                and not expected_members[0].args
            ):
                return AbstractValue.from_type_set(
                    TypeSet.of("uref"),
                    storage_type="uref",
                    object_ids=actual.object_ids,
                    contained_object_ids=actual.contained_object_ids,
                    ref_targets=actual.ref_targets,
                    borrow_targets=actual.borrow_targets,
                    lvalue_targets=actual.lvalue_targets,
                    local_ref_targets=actual.local_ref_targets,
                    param_ref_targets=actual.param_ref_targets,
                    origin="declared storage uref",
                )
            return actual
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(expected_members),
            storage_type=expected,
            object_ids=actual.object_ids,
            contained_object_ids=actual.contained_object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"declared storage {expected}",
        )

    def _coerce_ref_like_storage_upcast(
        self: _AssignabilityHost, actual: AbstractValue, expected: str
    ) -> AbstractValue | None:
        expected_members = self._annotation_members(expected)
        if len(expected_members) != 1:
            return None
        expected_type = expected_members[0]
        if (
            expected_type.kind not in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF}
            or not expected_type.args
        ):
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if not all(
            self._ref_type_storage_upcastable(member, expected_type)
            for member in actual.type_set.members
        ):
            return None
        coerced = AbstractValue.from_type_set(
            TypeSet.of(expected_type),
            storage_type=expected,
            object_ids=actual.object_ids,
            contained_object_ids=actual.contained_object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"ref storage upcast {expected}",
        )
        return replace(coerced, const_value=actual.const_value)
