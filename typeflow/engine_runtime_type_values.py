"""TypeFlow runtime type-query value responsibilities."""

from __future__ import annotations

__all__ = ["RuntimeTypeValues"]

from dataclasses import replace

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    HasAttr,
    IsInstance,
    LiteralPatternMatch,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class RuntimeTypeValues:
    """推导 isinstance/issubclass/callable/hasattr runtime values。"""

    def _type_is_subject_type_set(
        self, value: AbstractValue, env: TypeEnv | None
    ) -> TypeSet:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value.type_set
        reflected = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.VARIANT and member.args:
                reflected = reflected.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member)),
                    max_members=self.max_variant_members,
                )
                continue
            if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
                reflected = reflected.join(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(member.args[0])
                    ),
                    max_members=self.max_variant_members,
                )
                continue
            if member.kind == TypeKind.VREF and member.args:
                target_set = self._vref_runtime_target_type_set(value, env)
                reflected = reflected.join(
                    target_set
                    or TypeSet.from_iterable(
                        type_members_from_storage_type(member.args[0])
                    ),
                    max_members=self.max_variant_members,
                )
                continue
            reflected = reflected.join(
                TypeSet.of(member), max_members=self.max_variant_members
            )
        return reflected

    def _type_of_value(
        self, value: AbstractValue, env: TypeEnv | None = None
    ) -> AbstractValue:
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="type(...)")
        reflected = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.VARIANT and member.args:
                reflected = reflected.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member)),
                    max_members=self.max_variant_members,
                )
                continue
            if member.kind == TypeKind.TYPE_OBJECT:
                reflected = reflected.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
                continue
            if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
                reflected = reflected.join(
                    TypeSet.of(member.args[0]), max_members=self.max_variant_members
                )
                continue
            if member.kind == TypeKind.VREF and member.args:
                target_set = self._vref_runtime_target_type_set(value, env)
                reflected = reflected.join(
                    target_set or TypeSet.of(member.args[0]),
                    max_members=self.max_variant_members,
                )
                continue
            reflected = reflected.join(
                TypeSet.of(member), max_members=self.max_variant_members
            )
        if reflected.is_top:
            return AbstractValue.unknown(origin="type(...)")
        type_objects = tuple(
            TypeKey(TypeKind.TYPE_OBJECT, args=(member,))
            for member in reflected.members
        )
        result = AbstractValue.from_type_set(
            TypeSet.from_iterable(type_objects), origin="type(...)"
        )
        if len(type_objects) == 1:
            return replace(result, const_value=str(type_objects[0].args[0]))
        return result

    def _vref_runtime_target_type_set(
        self, value: AbstractValue, env: TypeEnv | None
    ) -> TypeSet | None:
        if env is None or not value.ref_targets:
            return None
        result = TypeSet.bottom()
        for target in sorted(value.ref_targets):
            binding = env.lookup(target)
            if (
                binding is None
                or not binding.initialized
                or binding.deleted
                or binding.moved
            ):
                continue
            result = result.join(
                binding.value.type_set, max_members=self.max_variant_members
            )
        return None if result.is_bottom else result

    def _infer_has_attr(self, expr: HasAttr, env: TypeEnv) -> AbstractValue:
        value = self.infer_expr(expr.expr, env)
        return self._has_attr_value(value, expr.attr_name)

    def _infer_isinstance_call(
        self, args: list[AbstractValue], env: TypeEnv
    ) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("isinstance(...) expects value and type object")
        value, type_arg = args
        target = self._type_object_target_type_set(
            type_arg, "isinstance", allow_container=True
        )
        if target is None:
            return AbstractValue.of_type("bool", origin="isinstance")
        if target.is_bottom:
            return AbstractValue.bottom()
        true_set, false_set = self._isinstance_refined_type_sets(value, target, env)
        if true_set.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="isinstance")
        if false_set.is_bottom:
            return AbstractValue.of_type("bool", const_value=True, origin="isinstance")
        return AbstractValue.of_type("bool", origin="isinstance")

    def _infer_isinstance_expr(
        self, expr: IsInstance, value: AbstractValue, env: TypeEnv
    ) -> AbstractValue:
        target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
        target = self._expand_target_type_set(target)
        if target.is_bottom:
            return AbstractValue.bottom()
        true_set, false_set = self._isinstance_refined_type_sets(value, target, env)
        if true_set.is_bottom:
            return AbstractValue.of_type(
                "bool", const_value=False, origin=f"isinstance({expr.type_name})"
            )
        if false_set.is_bottom:
            return AbstractValue.of_type(
                "bool", const_value=True, origin=f"isinstance({expr.type_name})"
            )
        return AbstractValue.of_type("bool", origin=f"isinstance({expr.type_name})")

    def _isinstance_target_type_set(self, type_arg: AbstractValue) -> TypeSet | None:
        return self._type_object_target_type_set(
            type_arg, "isinstance", allow_container=True
        )

    def _type_object_target_type_set(
        self,
        type_arg: AbstractValue,
        call_name: str,
        *,
        allow_container: bool = False,
    ) -> TypeSet | None:
        if type_arg.type_set.is_top:
            return None
        if type_arg.type_set.is_bottom:
            return TypeSet.bottom()
        if allow_container:
            container_target = self._static_type_object_container_target_type_set(
                type_arg
            )
            if container_target is not None:
                return container_target
        invalid = [
            member
            for member in type_arg.type_set.members
            if member.kind != TypeKind.TYPE_OBJECT or not member.args
        ]
        if invalid:
            raise TypeFlowError(
                f"{call_name}(...) expects a statically known type object, got "
                + ", ".join(str(item) for item in sorted(invalid))
            )
        return TypeSet.from_iterable(
            member.args[0] for member in type_arg.type_set.members
        )

    def _static_type_object_container_target_type_set(
        self, container: AbstractValue
    ) -> TypeSet | None:
        entries = self._static_classinfo_container_entries(container)
        if entries is None:
            return None
        target = TypeSet.bottom()
        for entry in entries:
            entry_target = self._type_object_target_type_set_if_known(entry)
            if entry_target is None:
                return None
            target = target.join(entry_target, max_members=self.max_variant_members)
        return target

    def _static_classinfo_container_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        if (
            value.type_set.is_top
            or value.type_set.is_bottom
            or len(value.type_set.members) != 1
        ):
            return None
        typ = next(iter(value.type_set.members))
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY}:
            entries = self._static_list_entries(value)
            return entries if self._static_entries_within_limit(entries) else None
        if typ.kind == TypeKind.TUPLE:
            entries = self._static_tuple_entries(value)
            if entries is not None:
                return entries if self._static_entries_within_limit(entries) else None
            runtime_const = self._tuple_runtime_const(value)
            if isinstance(runtime_const, tuple) and len(runtime_const) == len(typ.args):
                if len(runtime_const) > self.max_static_iter_entries:
                    return None
                return tuple(
                    AbstractValue.of_type(
                        str(arg_type), const_value=item, origin="tuple classinfo item"
                    )
                    for arg_type, item in zip(typ.args, runtime_const, strict=True)
                )
        return None

    def _infer_issubclass_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("issubclass(...) expects type object and type object")
        actual = self._type_object_target_type_set(args[0], "issubclass")
        expected = self._type_object_target_type_set(
            args[1], "issubclass", allow_container=True
        )
        if actual is None or expected is None:
            return AbstractValue.of_type("bool", origin="issubclass")
        if actual.is_bottom or expected.is_bottom:
            return AbstractValue.bottom()
        states = tuple(
            any(
                self._static_subclass_relation(actual_type, expected_type)
                for expected_type in expected.members
            )
            for actual_type in actual.members
        )
        if all(states):
            return AbstractValue.of_type("bool", const_value=True, origin="issubclass")
        if not any(states):
            return AbstractValue.of_type("bool", const_value=False, origin="issubclass")
        return AbstractValue.of_type("bool", origin="issubclass")

    def _issubclass_refined_type_object_sets(
        self, value: AbstractValue, expected: TypeSet
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom or expected.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        invalid = [
            member
            for member in value.type_set.members
            if member.kind != TypeKind.TYPE_OBJECT or not member.args
        ]
        if invalid:
            raise TypeFlowError(
                "issubclass(...) expects a statically known type object, got "
                + ", ".join(str(item) for item in sorted(invalid))
            )
        for member in value.type_set.members:
            actual_type = member.args[0]
            if any(
                self._static_subclass_relation(actual_type, expected_type)
                for expected_type in expected.members
            ):
                true_set = true_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
            else:
                false_set = false_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        return true_set, false_set

    def _static_subclass_relation(
        self, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        if self._type_assignable_to(actual_type, expected_type):
            return True
        actual_name, _ = self._interface_constraint(str(actual_type))
        expected_name, _ = self._interface_constraint(str(expected_type))
        if (
            self._lookup_interface_by_name(actual_name) is not None
            and self._lookup_interface_by_name(expected_name) is not None
            and self._interface_satisfies(actual_name, expected_name)
        ):
            return True
        actual_class = self._lookup_class_by_name(str(actual_type))
        if actual_class is not None:
            if self._class_satisfies_interface(
                actual_class, str(expected_type), class_name=str(actual_type)
            ):
                return True
            expected_class = self._lookup_class_by_name(str(expected_type))
            if expected_class is not None and self._is_soft_interface_class(
                expected_class
            ):
                return self._class_satisfies_soft_interface(
                    actual_class, expected_class, str(expected_type), {}
                )
        return False

    def _infer_callable_builtin_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("callable(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="callable")
        states = tuple(
            self._type_member_callable_state(member)
            for member in value.type_set.members
        )
        if all(state is True for state in states):
            return AbstractValue.of_type("bool", const_value=True, origin="callable")
        if all(state is False for state in states):
            return AbstractValue.of_type("bool", const_value=False, origin="callable")
        return AbstractValue.of_type("bool", origin="callable")

    def _callable_refined_type_sets(
        self, value: AbstractValue
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        for storage_member in value.type_set.members:
            members = type_members_from_storage_type(storage_member)
            if not members:
                members = (storage_member,)
            for member in members:
                state = self._type_member_callable_state(member)
                if state is True:
                    true_set = true_set.join(
                        TypeSet.of(member), max_members=self.max_variant_members
                    )
                elif state is False:
                    false_set = false_set.join(
                        TypeSet.of(member), max_members=self.max_variant_members
                    )
                else:
                    true_set = true_set.join(
                        TypeSet.of(member), max_members=self.max_variant_members
                    )
                    false_set = false_set.join(
                        TypeSet.of(member), max_members=self.max_variant_members
                    )
        return true_set, false_set

    def _type_member_callable_state(self, typ: TypeKey) -> bool | None:
        if typ.kind in {TypeKind.CALLABLE, TypeKind.TYPE_OBJECT}:
            return True
        if typ.kind != TypeKind.VARIANT or not typ.args:
            return False
        states = tuple(self._type_member_callable_state(member) for member in typ.args)
        if all(state is True for state in states):
            return True
        if all(state is False for state in states):
            return False
        return None

    def _infer_hash_call(
        self, args: list[AbstractValue], env: TypeEnv | None = None
    ) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("hash(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        self._check_hashable_value(value, "hash argument")
        if value.type_set.is_top:
            return AbstractValue.of_type("int64", origin="hash")
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.CLASS:
                result = result.join(
                    self._infer_class_hash_call(
                        value.with_type_set(TypeSet.of(member), origin="hash receiver"),
                        member,
                        env,
                    ),
                    max_members=self.max_variant_members,
                )
            else:
                result = result.join(
                    AbstractValue.of_type("int64", origin="hash"),
                    max_members=self.max_variant_members,
                )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_class_hash_call(
        self, receiver: AbstractValue, receiver_type: TypeKey, env: TypeEnv | None
    ) -> AbstractValue:
        class_def = self._lookup_class_by_name(str(receiver_type))
        if class_def is None:
            return AbstractValue.of_type("int64", origin="hash")
        result = AbstractValue.bottom()
        matched = False
        for method in self._lookup_methods(class_def, "__hash__"):
            narrowed = self._narrow_args_for_params(method, [receiver])
            if narrowed is None:
                continue
            matched = True
            value = self._solve_method_summary(
                class_def, method, narrowed[0], [], env=env
            )
            if not self._type_set_assignable_to(value.type_set, "int64"):
                raise TypeFlowError(
                    f"hash(...) method '__hash__' must return int64, got {value.type_set.to_storage_type()}"
                )
            result = result.join(
                self._coerce_value_for_declared_storage("int64", value).with_type_set(
                    TypeSet.of("int64"), origin="hash"
                ),
                max_members=self.max_variant_members,
            )
        if not matched:
            raise TypeFlowError(
                f"class {class_def.name} used as hash argument must define __hash__(self) -> int64"
            )
        return result

    def _has_attr_value(self, value: AbstractValue, attr_name: str) -> AbstractValue:
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin=f"hasattr({attr_name})")
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        states = tuple(
            self._type_has_attr_state(member, attr_name)
            for member in self._runtime_storage_candidate_members(value.type_set)
        )
        if all(state is True for state in states):
            return AbstractValue.of_type(
                "bool", const_value=True, origin=f"hasattr({attr_name})"
            )
        if all(state is False for state in states):
            return AbstractValue.of_type(
                "bool", const_value=False, origin=f"hasattr({attr_name})"
            )
        return AbstractValue.of_type("bool", origin=f"hasattr({attr_name})")

    def _infer_literal_pattern_match(
        self, expr: LiteralPatternMatch, env: TypeEnv
    ) -> AbstractValue:
        subject = self.infer_expr(expr.subject, env)
        literal = self.infer_expr(expr.literal, env)
        return self._literal_pattern_match_value(subject, literal)

    def _literal_pattern_match_value(
        self, subject: AbstractValue, literal: AbstractValue
    ) -> AbstractValue:
        if subject.type_set.is_bottom or literal.type_set.is_bottom:
            return AbstractValue.bottom()
        if (
            subject.const_value is not UNKNOWN_CONST
            and literal.const_value is not UNKNOWN_CONST
        ):
            return AbstractValue.of_type(
                "bool",
                const_value=subject.const_value == literal.const_value,
                origin="literal match",
            )
        matching = self._literal_pattern_matching_type_set(subject.type_set, literal)
        if matching.is_bottom:
            return AbstractValue.of_type(
                "bool", const_value=False, origin="literal match"
            )
        return AbstractValue.of_type("bool", origin="literal match")
