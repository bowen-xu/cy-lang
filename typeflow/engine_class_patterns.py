"""TypeFlow class-pattern and typeof refinement responsibilities."""

from __future__ import annotations

__all__ = ["ClassPatterns"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    BinOp,
    Call,
    ClassPatternMatch,
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    MatchPattern,
    Name,
    TypeOf,
)
from typeflow.types import TypeKey, TypeKind


class _ClassPatternsHost(Protocol):
    """Minimal host collaboration contract required for class pattern and typeof refinement."""

    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _field_access_with_value: Callable[..., AbstractValue]
    _refine_field_access_env: Callable[..., TypeEnv]
    _index_refinement_receiver: Callable[..., tuple[Expr | None, AbstractValue | None]]
    _index_access_with_values: Callable[..., AbstractValue]
    _refine_static_index_access_env: Callable[..., TypeEnv]
    _runtime_storage_candidate_members: Callable[..., tuple[TypeKey, ...]]
    _tuple_pattern_matching_type_set: Callable[..., TypeSet]
    _class_pattern_matching_type_set: Callable[..., TypeSet]
    _refine_binding: Callable[..., TypeEnv]
    _deref_value: Callable[..., AbstractValue]
    _refine_deref_access_env: Callable[..., TypeEnv]
    _typeof_equality_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]

    _refine_tuple_pattern_field_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_tuple_pattern_index_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _tuple_pattern_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _refine_class_pattern_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_class_pattern_deref_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_class_pattern_field_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_class_pattern_index_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _class_pattern_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _refine_typeof_equality_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_typeof_subject_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_typeof_identity_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _type_reflection_subject_expr: Callable[..., Expr | None]
    _refine_typeof_index_access_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_typeof_field_access_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_typeof_deref_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _type_object_target_type_set_if_known: Callable[..., TypeSet | None]


class ClassPatterns:
    """Handle class pattern, typeof, and type-object target refinement."""

    def _refine_tuple_pattern_field_access_condition(
        self: _ClassPatternsHost,
        expr: FieldAccess,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        infer_expr = self.infer_expr
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_refined_type_sets = (
            # Cross-responsibility host contract.
            self._tuple_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_env = (
            # Cross-responsibility host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver = infer_expr(expr.receiver, env)
        current = field_access_with_value(expr, receiver, env)
        true_set, false_set = tuple_pattern_refined_type_sets(
            current.type_set, elements
        )
        true_env = refine_field_access_env(
            expr,
            receiver,
            current,
            true_set,
            env,
            "tuple match field true",
        )
        false_env = refine_field_access_env(
            expr,
            receiver,
            current,
            false_set,
            env,
            "tuple match field false",
        )
        return true_env, false_env

    def _refine_tuple_pattern_index_access_condition(
        self: _ClassPatternsHost,
        expr: IndexAccess,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_refinement_receiver = (
            # Cross-responsibility host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = self.infer_expr
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_refined_type_sets = (
            # Cross-responsibility host contract.
            self._tuple_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_static_index_access_env = (
            # Cross-responsibility host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = infer_expr(expr.index, env)
        current = index_access_with_values(expr, receiver, index)
        true_set, false_set = tuple_pattern_refined_type_sets(
            current.type_set, elements
        )
        true_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            "tuple match index true",
        )
        false_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            "tuple match index false",
        )
        return true_env, false_env

    def _tuple_pattern_refined_type_sets(
        self: _ClassPatternsHost,
        subject: TypeSet,
        elements: tuple[MatchPattern, ...],
    ) -> tuple[TypeSet, TypeSet]:
        if subject.is_top:
            return subject, subject
        if subject.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        runtime_storage_candidate_members = (
            # Cross-responsibility host contract.
            self._runtime_storage_candidate_members  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        candidates = TypeSet.from_iterable(runtime_storage_candidate_members(subject))
        matching = tuple_pattern_matching_type_set(candidates, elements)
        return matching, candidates.subtract(matching)

    def _refine_class_pattern_condition(
        self: _ClassPatternsHost,
        expr: ClassPatternMatch,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_class_pattern_deref_condition = (
            # Cross-responsibility host contract.
            self._refine_class_pattern_deref_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_class_pattern_field_access_condition = (
            # Cross-responsibility host contract.
            self._refine_class_pattern_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_class_pattern_index_access_condition = (
            # Cross-responsibility host contract.
            self._refine_class_pattern_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_refined_type_sets = (
            # Cross-responsibility host contract.
            self._class_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr.subject, Deref):
            return refine_class_pattern_deref_condition(expr.subject, expr.pattern, env)
        if isinstance(expr.subject, FieldAccess):
            return refine_class_pattern_field_access_condition(
                expr.subject, expr.pattern, env
            )
        if isinstance(expr.subject, IndexAccess):
            return refine_class_pattern_index_access_condition(
                expr.subject, expr.pattern, env
            )
        if not isinstance(expr.subject, Name):
            return None
        binding = env.lookup(expr.subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{expr.subject.name}' is not definitely initialized"
            )
        true_set, false_set = class_pattern_refined_type_sets(
            binding.value.type_set, expr.pattern
        )
        true_env = refine_binding(env, binding, true_set, "class match true")
        false_env = refine_binding(env, binding, false_set, "class match false")
        return true_env, false_env

    def _refine_class_pattern_deref_condition(
        self: _ClassPatternsHost,
        expr: Deref,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        infer_expr = self.infer_expr
        deref_value = (
            # Cross-responsibility host contract.
            self._deref_value  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_refined_type_sets = (
            # Cross-responsibility host contract.
            self._class_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_access_env = (
            # Cross-responsibility host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        ref_value = infer_expr(expr.ref, env)
        current = deref_value(ref_value, env)
        true_set, false_set = class_pattern_refined_type_sets(current.type_set, pattern)
        true_env = refine_deref_access_env(
            expr,
            ref_value,
            current,
            true_set,
            env,
            "class match deref true",
        )
        false_env = refine_deref_access_env(
            expr,
            ref_value,
            current,
            false_set,
            env,
            "class match deref false",
        )
        return true_env, false_env

    def _refine_class_pattern_field_access_condition(
        self: _ClassPatternsHost,
        expr: FieldAccess,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        infer_expr = self.infer_expr
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_refined_type_sets = (
            # Cross-responsibility host contract.
            self._class_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_env = (
            # Cross-responsibility host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver = infer_expr(expr.receiver, env)
        current = field_access_with_value(expr, receiver, env)
        true_set, false_set = class_pattern_refined_type_sets(current.type_set, pattern)
        true_env = refine_field_access_env(
            expr,
            receiver,
            current,
            true_set,
            env,
            "class match field true",
        )
        false_env = refine_field_access_env(
            expr,
            receiver,
            current,
            false_set,
            env,
            "class match field false",
        )
        return true_env, false_env

    def _refine_class_pattern_index_access_condition(
        self: _ClassPatternsHost,
        expr: IndexAccess,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_refinement_receiver = (
            # Cross-responsibility host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = self.infer_expr
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_refined_type_sets = (
            # Cross-responsibility host contract.
            self._class_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_static_index_access_env = (
            # Cross-responsibility host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = infer_expr(expr.index, env)
        current = index_access_with_values(expr, receiver, index)
        true_set, false_set = class_pattern_refined_type_sets(current.type_set, pattern)
        true_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            "class match index true",
        )
        false_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            "class match index false",
        )
        return true_env, false_env

    def _class_pattern_refined_type_sets(
        self: _ClassPatternsHost,
        subject: TypeSet,
        pattern: MatchPattern,
    ) -> tuple[TypeSet, TypeSet]:
        if subject.is_top:
            return subject, subject
        if subject.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        runtime_storage_candidate_members = (
            # Cross-responsibility host contract.
            self._runtime_storage_candidate_members  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._class_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        candidates = TypeSet.from_iterable(runtime_storage_candidate_members(subject))
        matching = class_pattern_matching_type_set(candidates, pattern)
        return matching, candidates.subtract(matching)

    def _refine_typeof_equality_condition(
        self: _ClassPatternsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        type_reflection_subject_expr = (
            # Cross-responsibility host contract.
            self._type_reflection_subject_expr  # pyright: ignore[reportPrivateUsage]
        )
        type_object_target_type_set_if_known = (
            # Cross-responsibility host contract.
            self._type_object_target_type_set_if_known  # pyright: ignore[reportPrivateUsage]
        )
        refine_typeof_subject_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_subject_condition  # pyright: ignore[reportPrivateUsage]
        )
        subject: Expr | None = None
        target_expr: Expr | None = None
        left_type_subject = type_reflection_subject_expr(expr.left)
        right_type_subject = type_reflection_subject_expr(expr.right)
        if left_type_subject is not None:
            subject = left_type_subject
            target_expr = expr.right
        elif right_type_subject is not None:
            subject = right_type_subject
            target_expr = expr.left
        if subject is None or target_expr is None:
            return None

        target_value = self.infer_expr(target_expr, env)
        target = type_object_target_type_set_if_known(target_value)
        if target is None:
            return None

        return refine_typeof_subject_condition(subject, target, env, expr.op)

    def _refine_typeof_subject_condition(
        self: _ClassPatternsHost,
        subject: Expr,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_typeof_deref_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_deref_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_typeof_field_access_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_typeof_index_access_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        typeof_equality_refined_type_sets = (
            # Cross-responsibility host contract.
            self._typeof_equality_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(subject, Deref):
            return refine_typeof_deref_condition(
                subject, target, env, op, exact_target_set=exact_target_set
            )
        if isinstance(subject, FieldAccess):
            return refine_typeof_field_access_condition(
                subject, target, env, op, exact_target_set=exact_target_set
            )
        if isinstance(subject, IndexAccess):
            return refine_typeof_index_access_condition(
                subject, target, env, op, exact_target_set=exact_target_set
            )
        if not isinstance(subject, Name):
            return None

        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        equal_set, not_equal_set = typeof_equality_refined_type_sets(
            binding.value,
            target,
            env,
            exact_target_set=exact_target_set,
        )
        equal_env = refine_binding(
            env, binding, equal_set, f"type equality true {subject.name}"
        )
        not_equal_env = refine_binding(
            env, binding, not_equal_set, f"type equality false {subject.name}"
        )
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_typeof_identity_condition(
        self: _ClassPatternsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.op not in {"is", "is not"}:
            return None
        equality_op = "==" if expr.op == "is" else "!="
        refine_typeof_equality_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_equality_condition  # pyright: ignore[reportPrivateUsage]
        )
        return refine_typeof_equality_condition(
            BinOp(equality_op, expr.left, expr.right), env
        )

    def _type_reflection_subject_expr(
        self: _ClassPatternsHost, expr: Expr
    ) -> Expr | None:
        if isinstance(expr, TypeOf):
            return expr.expr
        if (
            isinstance(expr, Call)
            and expr.name == "type"
            and not expr.kwargs
            and not expr.kwarg_unpacks
            and len(expr.args) == 1
        ):
            return expr.args[0]
        return None

    def _refine_typeof_index_access_condition(
        self: _ClassPatternsHost,
        expr: IndexAccess,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_refinement_receiver = (
            # Cross-responsibility host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = self.infer_expr
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        typeof_equality_refined_type_sets = (
            # Cross-responsibility host contract.
            self._typeof_equality_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_static_index_access_env = (
            # Cross-responsibility host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = infer_expr(expr.index, env)
        current = index_access_with_values(expr, receiver, index)
        equal_set, not_equal_set = typeof_equality_refined_type_sets(
            current, target, env, exact_target_set=exact_target_set
        )
        equal_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            equal_set,
            env,
            "type index equality true",
        )
        not_equal_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            not_equal_set,
            env,
            "type index equality false",
        )
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_typeof_field_access_condition(
        self: _ClassPatternsHost,
        expr: FieldAccess,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        infer_expr = self.infer_expr
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        typeof_equality_refined_type_sets = (
            # Cross-responsibility host contract.
            self._typeof_equality_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_env = (
            # Cross-responsibility host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver = infer_expr(expr.receiver, env)
        current = field_access_with_value(expr, receiver, env)
        equal_set, not_equal_set = typeof_equality_refined_type_sets(
            current, target, env, exact_target_set=exact_target_set
        )
        equal_env = refine_field_access_env(
            expr, receiver, current, equal_set, env, "type field equality true"
        )
        not_equal_env = refine_field_access_env(
            expr, receiver, current, not_equal_set, env, "type field equality false"
        )
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_typeof_deref_condition(
        self: _ClassPatternsHost,
        expr: Deref,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        infer_expr = self.infer_expr
        deref_value = (
            # Cross-responsibility host contract.
            self._deref_value  # pyright: ignore[reportPrivateUsage]
        )
        typeof_equality_refined_type_sets = (
            # Cross-responsibility host contract.
            self._typeof_equality_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_access_env = (
            # Cross-responsibility host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        ref_value = infer_expr(expr.ref, env)
        current = deref_value(ref_value, env)
        equal_set, not_equal_set = typeof_equality_refined_type_sets(
            current, target, env, exact_target_set=exact_target_set
        )
        equal_env = refine_deref_access_env(
            expr, ref_value, current, equal_set, env, "type deref equality true"
        )
        not_equal_env = refine_deref_access_env(
            expr,
            ref_value,
            current,
            not_equal_set,
            env,
            "type deref equality false",
        )
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _type_object_target_type_set_if_known(
        self: _ClassPatternsHost, value: AbstractValue
    ) -> TypeSet | None:
        if value.type_set.is_top:
            return None
        if value.type_set.is_bottom:
            return TypeSet.bottom()
        if any(
            member.kind != TypeKind.TYPE_OBJECT or not member.args
            for member in value.type_set.members
        ):
            return None
        return TypeSet.from_iterable(
            member.args[0] for member in value.type_set.members
        )
