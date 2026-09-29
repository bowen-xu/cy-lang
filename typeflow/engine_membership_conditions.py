"""TypeFlow membership and type-object condition refinement responsibilities."""

from __future__ import annotations

__all__ = ["MembershipConditions"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    BinOp,
    Call,
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    MethodCall,
    Name,
    TypeLiteral,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _MembershipConditionsHost(Protocol):
    """membership/type-object 条件收窄所需的最小宿主协作契约。"""

    max_variant_members: int

    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _deref_value: Callable[[AbstractValue, TypeEnv], AbstractValue]
    _field_access_with_value: Callable[
        [FieldAccess, AbstractValue, TypeEnv], AbstractValue
    ]
    _index_access_with_values: Callable[..., AbstractValue]
    _index_refinement_receiver: Callable[
        [Expr, TypeEnv], tuple[Expr | None, AbstractValue | None]
    ]
    _refine_binding: Callable[..., TypeEnv]
    _refine_deref_access_env: Callable[..., TypeEnv]
    _refine_field_access_env: Callable[..., TypeEnv]
    _refine_static_index_access_env: Callable[..., TypeEnv]

    _membership_expected_item_type_set: Callable[[AbstractValue], TypeSet | None]
    _membership_item_type_set: Callable[[AbstractValue, TypeKey], TypeSet | None]
    _membership_refined_item_type_set: Callable[[AbstractValue, TypeSet], TypeSet]
    _runtime_storage_candidate_members: Callable[[TypeSet], tuple[TypeKey, ...]]
    _type_sets_may_overlap: Callable[[TypeSet, TypeSet], bool]
    _type_object_target_type_set_if_known: Callable[[AbstractValue], TypeSet | None]
    _type_object_target_type_set: Callable[..., TypeSet | None]
    _type_reflection_subject_expr: Callable[[Expr], Expr | None]
    _refine_typeof_subject_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _issubclass_refined_type_object_sets: Callable[
        [AbstractValue, TypeSet], tuple[TypeSet, TypeSet]
    ]
    _type_object_identity_refined_type_sets: Callable[
        [AbstractValue, TypeSet], tuple[TypeSet, TypeSet]
    ]
    _static_type_object_identity_target: Callable[[Expr, TypeEnv], TypeSet | None]
    _type_object_target_identity_matches: Callable[[TypeKey, TypeKey], bool]
    _type_identity_key: Callable[[TypeKey], str]
    _types_have_equivalent_class_identity: Callable[[TypeKey, TypeKey], bool]

    _refine_bool_subject_condition: Callable[
        [Expr, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_bool_call_condition: Callable[
        [Call, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_membership_condition: Callable[
        [BinOp, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_contains_method_condition: Callable[
        [MethodCall, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_membership_item_expr: Callable[..., TypeEnv | None]
    _refine_typeof_membership_condition: Callable[
        [BinOp, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_typeof_contains_method_condition: Callable[
        [MethodCall, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_issubclass_call_condition: Callable[
        [Call, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_type_object_identity_condition: Callable[
        [BinOp, TypeEnv], tuple[TypeEnv, TypeEnv] | None
    ]
    _membership_type_object_target_type_set: Callable[[AbstractValue], TypeSet | None]


class MembershipConditions:
    """处理 membership、issubclass 和 type-object identity refinement。"""

    def _refine_bool_subject_condition(
        self: _MembershipConditionsHost, expr: Expr, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        bool_set = TypeSet.of("bool")
        if isinstance(expr, Deref):
            ref_value = self.infer_expr(expr.ref, env)
            current = self._deref_value(ref_value, env)
            if current.type_set != bool_set:
                return None
            true_env = self._refine_deref_access_env(
                expr,
                ref_value,
                current,
                bool_set,
                env,
                "bool deref true",
                const_value=True,
            )
            false_env = self._refine_deref_access_env(
                expr,
                ref_value,
                current,
                bool_set,
                env,
                "bool deref false",
                const_value=False,
            )
            return true_env, false_env
        if isinstance(expr, FieldAccess):
            receiver = self.infer_expr(expr.receiver, env)
            current = self._field_access_with_value(expr, receiver, env)
            if current.type_set != bool_set:
                return None
            true_env = self._refine_field_access_env(
                expr,
                receiver,
                current,
                bool_set,
                env,
                "bool field true",
                const_value=True,
            )
            false_env = self._refine_field_access_env(
                expr,
                receiver,
                current,
                bool_set,
                env,
                "bool field false",
                const_value=False,
            )
            return true_env, false_env
        if isinstance(expr, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(
                expr.receiver, env
            )
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(expr.index, env)
            current = self._index_access_with_values(expr, receiver, index)
            if current.type_set != bool_set:
                return None
            true_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                bool_set,
                env,
                "bool index true",
                const_value=True,
            )
            false_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                bool_set,
                env,
                "bool index false",
                const_value=False,
            )
            return true_env, false_env
        if not isinstance(expr, Name):
            return None
        binding = env.lookup(expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.name}' is not definitely initialized")
        if binding.value.type_set != bool_set:
            return None
        true_env = self._refine_binding(
            env, binding, bool_set, "bool true", const_value=True
        )
        false_env = self._refine_binding(
            env, binding, bool_set, "bool false", const_value=False
        )
        return true_env, false_env

    def _refine_bool_call_condition(
        self: _MembershipConditionsHost, expr: Call, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        return self._refine_bool_subject_condition(expr.args[0], env)

    def _refine_membership_condition(
        self: _MembershipConditionsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        expected = self._membership_expected_item_type_set(
            self.infer_expr(expr.right, env)
        )
        if expected is None:
            return None
        membership_true_env = self._refine_membership_item_expr(
            expr.left, expected, env, "membership"
        )
        if membership_true_env is None:
            return None
        return (
            (membership_true_env, env)
            if expr.op == "in"
            else (env, membership_true_env)
        )

    def _refine_contains_method_condition(
        self: _MembershipConditionsHost, expr: MethodCall, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        receiver = self.infer_expr(expr.receiver, env)
        expected = self._membership_expected_item_type_set(receiver)
        if expected is None:
            return None
        true_env = self._refine_membership_item_expr(
            expr.args[0], expected, env, "contains"
        )
        if true_env is None:
            return None
        return true_env, env

    def _refine_membership_item_expr(
        self: _MembershipConditionsHost,
        item: Expr,
        expected: TypeSet,
        env: TypeEnv,
        origin: str,
    ) -> TypeEnv | None:
        if isinstance(item, Deref):
            ref_value = self.infer_expr(item.ref, env)
            current = self._deref_value(ref_value, env)
            true_set = self._membership_refined_item_type_set(current, expected)
            return self._refine_deref_access_env(
                item, ref_value, current, true_set, env, f"{origin} deref true"
            )
        elif isinstance(item, FieldAccess):
            receiver = self.infer_expr(item.receiver, env)
            current = self._field_access_with_value(item, receiver, env)
            true_set = self._membership_refined_item_type_set(current, expected)
            return self._refine_field_access_env(
                item, receiver, current, true_set, env, f"{origin} field true"
            )
        elif isinstance(item, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(
                item.receiver, env
            )
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(item.index, env)
            current = self._index_access_with_values(item, receiver, index)
            true_set = self._membership_refined_item_type_set(current, expected)
            return self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                true_set,
                env,
                f"{origin} index true",
            )
        elif isinstance(item, Name):
            binding = env.lookup(item.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{item.name}' is not definitely initialized")
            true_set = self._membership_refined_item_type_set(binding.value, expected)
            return self._refine_binding(
                env, binding, true_set, f"{origin} true {item.name}"
            )
        return None

    def _refine_typeof_membership_condition(
        self: _MembershipConditionsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        subject = self._type_reflection_subject_expr(expr.left)
        if subject is None:
            return None
        target = self._membership_type_object_target_type_set(
            self.infer_expr(expr.right, env)
        )
        if target is None:
            return None
        return self._refine_typeof_subject_condition(
            subject,
            target,
            env,
            "==" if expr.op == "in" else "!=",
            exact_target_set=True,
        )

    def _refine_typeof_contains_method_condition(
        self: _MembershipConditionsHost, expr: MethodCall, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        subject = self._type_reflection_subject_expr(expr.args[0])
        if subject is None:
            return None
        target = self._membership_type_object_target_type_set(
            self.infer_expr(expr.receiver, env)
        )
        if target is None:
            return None
        return self._refine_typeof_subject_condition(
            subject, target, env, "==", exact_target_set=True
        )

    def _membership_type_object_target_type_set(
        self: _MembershipConditionsHost, container: AbstractValue
    ) -> TypeSet | None:
        expected = self._membership_expected_item_type_set(container)
        if expected is None:
            return None
        return self._type_object_target_type_set_if_known(
            AbstractValue.from_type_set(expected)
        )

    def _membership_expected_item_type_set(
        self: _MembershipConditionsHost, container: AbstractValue
    ) -> TypeSet | None:
        if container.type_set.is_top or container.type_set.is_bottom:
            return None
        result = TypeSet.bottom()
        matched = False
        for container_type in sorted(container.type_set.members):
            expected = self._membership_item_type_set(container, container_type)
            if expected is None:
                continue
            matched = True
            result = result.join(expected, max_members=self.max_variant_members)
        return result if matched and not result.is_top else None

    def _membership_refined_item_type_set(
        self: _MembershipConditionsHost, item: AbstractValue, expected: TypeSet
    ) -> TypeSet:
        if item.type_set.is_top:
            return item.type_set
        if item.type_set.is_bottom or expected.is_bottom:
            return TypeSet.bottom()
        true_set = TypeSet.bottom()
        for member in self._runtime_storage_candidate_members(item.type_set):
            if self._type_sets_may_overlap(TypeSet.of(member), expected):
                true_set = true_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        return true_set

    def _refine_issubclass_call_condition(
        self: _MembershipConditionsHost, expr: Call, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, expected_expr = expr.args
        expected_value = self.infer_expr(expected_expr, env)
        expected = self._type_object_target_type_set(
            expected_value, "issubclass", allow_container=True
        )
        if expected is None:
            return env, env
        if isinstance(subject, Deref):
            ref_value = self.infer_expr(subject.ref, env)
            current = self._deref_value(ref_value, env)
            true_set, false_set = self._issubclass_refined_type_object_sets(
                current, expected
            )
            true_env = self._refine_deref_access_env(
                subject, ref_value, current, true_set, env, "issubclass deref true"
            )
            false_env = self._refine_deref_access_env(
                subject, ref_value, current, false_set, env, "issubclass deref false"
            )
            return true_env, false_env
        if isinstance(subject, FieldAccess):
            receiver = self.infer_expr(subject.receiver, env)
            current = self._field_access_with_value(subject, receiver, env)
            true_set, false_set = self._issubclass_refined_type_object_sets(
                current, expected
            )
            true_env = self._refine_field_access_env(
                subject, receiver, current, true_set, env, "issubclass field true"
            )
            false_env = self._refine_field_access_env(
                subject, receiver, current, false_set, env, "issubclass field false"
            )
            return true_env, false_env
        if isinstance(subject, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(
                subject.receiver, env
            )
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(subject.index, env)
            current = self._index_access_with_values(subject, receiver, index)
            true_set, false_set = self._issubclass_refined_type_object_sets(
                current, expected
            )
            true_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                true_set,
                env,
                "issubclass index true",
            )
            false_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                false_set,
                env,
                "issubclass index false",
            )
            return true_env, false_env
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = self._issubclass_refined_type_object_sets(
            binding.value, expected
        )
        true_env = self._refine_binding(env, binding, true_set, "issubclass true")
        false_env = self._refine_binding(env, binding, false_set, "issubclass false")
        return true_env, false_env

    def _refine_type_object_identity_condition(
        self: _MembershipConditionsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        subject: Expr | None = None
        target = self._static_type_object_identity_target(expr.right, env)
        if target is not None and isinstance(
            expr.left, (Name, IndexAccess, FieldAccess, Deref)
        ):
            subject = expr.left
        else:
            target = self._static_type_object_identity_target(expr.left, env)
            if target is not None and isinstance(
                expr.right, (Name, IndexAccess, FieldAccess, Deref)
            ):
                subject = expr.right
        if subject is None or target is None:
            return None
        if isinstance(subject, FieldAccess):
            receiver = self.infer_expr(subject.receiver, env)
            current = self._field_access_with_value(subject, receiver, env)
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(
                current, target
            )
            equal_env = self._refine_field_access_env(
                subject,
                receiver,
                current,
                equal_set,
                env,
                "type object identity field true",
            )
            not_equal_env = self._refine_field_access_env(
                subject,
                receiver,
                current,
                not_equal_set,
                env,
                "type object identity field false",
            )
        elif isinstance(subject, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(
                subject.receiver, env
            )
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(subject.index, env)
            current = self._index_access_with_values(subject, receiver, index)
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(
                current, target
            )
            equal_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                equal_set,
                env,
                "type object identity index true",
            )
            not_equal_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                not_equal_set,
                env,
                "type object identity index false",
            )
        elif isinstance(subject, Deref):
            ref_value = self.infer_expr(subject.ref, env)
            current = self._deref_value(ref_value, env)
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(
                current, target
            )
            equal_env = self._refine_deref_access_env(
                subject,
                ref_value,
                current,
                equal_set,
                env,
                "type object identity deref true",
            )
            not_equal_env = self._refine_deref_access_env(
                subject,
                ref_value,
                current,
                not_equal_set,
                env,
                "type object identity deref false",
            )
        else:
            binding = env.lookup(subject.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(
                    f"name '{subject.name}' is not definitely initialized"
                )
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(
                binding.value, target
            )
            equal_env = self._refine_binding(
                env, binding, equal_set, f"type object identity true {subject.name}"
            )
            not_equal_env = self._refine_binding(
                env,
                binding,
                not_equal_set,
                f"type object identity false {subject.name}",
            )
        return (
            (equal_env, not_equal_env)
            if expr.op == "is"
            else (not_equal_env, equal_env)
        )

    def _static_type_object_identity_target(
        self: _MembershipConditionsHost, expr: Expr, env: TypeEnv
    ) -> TypeSet | None:
        value = self.infer_expr(expr, env)
        target = self._type_object_target_type_set_if_known(value)
        if target is None or not target.is_singleton:
            return None
        if isinstance(expr, TypeLiteral) or value.const_value is not UNKNOWN_CONST:
            return target
        return None

    def _type_object_identity_refined_type_sets(
        self: _MembershipConditionsHost, value: AbstractValue, target: TypeSet
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        if target.is_bottom:
            return TypeSet.bottom(), value.type_set
        if target.is_top:
            return value.type_set, value.type_set

        equal_set = TypeSet.bottom()
        not_equal_set = TypeSet.bottom()
        for storage_member in value.type_set.members:
            members = type_members_from_storage_type(storage_member)
            if not members:
                members = (storage_member,)
            for member in members:
                if (
                    member.kind == TypeKind.TYPE_OBJECT
                    and member.args
                    and any(
                        self._type_object_target_identity_matches(
                            member.args[0], target_member
                        )
                        for target_member in target.members
                    )
                ):
                    equal_set = equal_set.join(
                        TypeSet.of(member), max_members=self.max_variant_members
                    )
                else:
                    not_equal_set = not_equal_set.join(
                        TypeSet.of(member), max_members=self.max_variant_members
                    )
        return equal_set, not_equal_set

    def _type_object_target_identity_matches(
        self: _MembershipConditionsHost, actual: TypeKey, expected: TypeKey
    ) -> bool:
        return self._types_have_equivalent_class_identity(
            actual, expected
        ) or self._type_identity_key(actual) == self._type_identity_key(expected)
