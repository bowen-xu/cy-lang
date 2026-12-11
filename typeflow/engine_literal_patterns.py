"""TypeFlow literal and tuple-pattern refinement responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["LiteralPatterns"]

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    LiteralPatternMatch,
    MatchPattern,
    Name,
    TuplePatternMatch,
)


class _LiteralPatternsHost(Protocol):
    """Declare the minimal host interface required for literal/tuple pattern refinement."""

    infer_expr: Callable[..., AbstractValue]
    _deref_value: Callable[..., AbstractValue]
    _field_access_with_value: Callable[..., AbstractValue]
    _index_access_with_values: Callable[..., AbstractValue]
    _index_refinement_receiver: Callable[..., tuple[Expr | None, AbstractValue | None]]
    _bool_literal_equality_const: Callable[..., bool | None]
    _is_singleton_literal_type_set: Callable[..., bool]
    _refine_deref_access_env: Callable[..., TypeEnv]
    _refine_field_access_env: Callable[..., TypeEnv]
    _refine_static_index_access_env: Callable[..., TypeEnv]
    _refine_binding: Callable[..., TypeEnv]
    _literal_pattern_matching_type_set: Callable[..., TypeSet]
    _literal_pattern_excludes_whole_type_on_false: Callable[..., bool]
    _tuple_pattern_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]

    _refine_equality_deref_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_equality_field_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_equality_index_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_literal_pattern_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_literal_pattern_deref_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_literal_pattern_field_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_literal_pattern_index_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _literal_pattern_refined_type_sets: Callable[
        ..., tuple[TypeSet, TypeSet | None, object, object]
    ]
    _refine_tuple_pattern_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_tuple_pattern_deref_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_tuple_pattern_field_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_tuple_pattern_index_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]


class LiteralPatterns:
    """Handle literal and tuple patterns along with their access refinement."""

    def _refine_equality_deref_condition(
        self: _LiteralPatternsHost,
        expr: Deref,
        literal_expr: Expr,
        env: TypeEnv,
        op: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        deref_value = (
            # Cross-responsibility host contract.
            self._deref_value  # pyright: ignore[reportPrivateUsage]
        )
        bool_equality = (
            # Cross-responsibility host contract.
            self._bool_literal_equality_const  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref = (
            # Cross-responsibility host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        singleton = (
            # Cross-responsibility host contract.
            self._is_singleton_literal_type_set  # pyright: ignore[reportPrivateUsage]
        )
        literal_value = self.infer_expr(literal_expr, env)
        if (
            literal_value.const_value is UNKNOWN_CONST
            or literal_value.type_set.is_top
            or literal_value.type_set.is_bottom
        ):
            return None
        ref_value = self.infer_expr(expr.ref, env)
        current = deref_value(ref_value, env)
        literal_type_set = literal_value.type_set
        equal_set = current.type_set.meet(literal_type_set)
        bool_const = bool_equality(current, literal_value)
        equal_env = refine_deref(
            expr,
            ref_value,
            current,
            equal_set,
            env,
            "equality deref true",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if singleton(literal_type_set):
            not_equal_set = current.type_set.subtract(literal_type_set)
            not_equal_env = refine_deref(
                expr,
                ref_value,
                current,
                not_equal_set,
                env,
                "equality deref false",
            )
        elif bool_const is not None:
            not_equal_env = refine_deref(
                expr,
                ref_value,
                current,
                current.type_set,
                env,
                "equality deref false",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_equality_field_access_condition(
        self: _LiteralPatternsHost,
        expr: FieldAccess,
        literal_expr: Expr,
        env: TypeEnv,
        op: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        field_access = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        bool_equality = (
            # Cross-responsibility host contract.
            self._bool_literal_equality_const  # pyright: ignore[reportPrivateUsage]
        )
        refine_field = (
            # Cross-responsibility host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        singleton = (
            # Cross-responsibility host contract.
            self._is_singleton_literal_type_set  # pyright: ignore[reportPrivateUsage]
        )
        literal_value = self.infer_expr(literal_expr, env)
        if (
            literal_value.const_value is UNKNOWN_CONST
            or literal_value.type_set.is_top
            or literal_value.type_set.is_bottom
        ):
            return None
        receiver = self.infer_expr(expr.receiver, env)
        current = field_access(expr, receiver, env)
        literal_type_set = literal_value.type_set
        equal_set = current.type_set.meet(literal_type_set)
        bool_const = bool_equality(current, literal_value)
        equal_env = refine_field(
            expr,
            receiver,
            current,
            equal_set,
            env,
            "equality field true",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if singleton(literal_type_set):
            not_equal_set = current.type_set.subtract(literal_type_set)
            not_equal_env = refine_field(
                expr,
                receiver,
                current,
                not_equal_set,
                env,
                "equality field false",
            )
        elif bool_const is not None:
            not_equal_env = refine_field(
                expr,
                receiver,
                current,
                current.type_set,
                env,
                "equality field false",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_equality_index_access_condition(
        self: _LiteralPatternsHost,
        expr: IndexAccess,
        literal_expr: Expr,
        env: TypeEnv,
        op: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_receiver = (
            # Cross-responsibility host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        index_access = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        bool_equality = (
            # Cross-responsibility host contract.
            self._bool_literal_equality_const  # pyright: ignore[reportPrivateUsage]
        )
        refine_index = (
            # Cross-responsibility host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        singleton = (
            # Cross-responsibility host contract.
            self._is_singleton_literal_type_set  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        literal_value = self.infer_expr(literal_expr, env)
        if (
            literal_value.const_value is UNKNOWN_CONST
            or literal_value.type_set.is_top
            or literal_value.type_set.is_bottom
        ):
            return None
        index = self.infer_expr(expr.index, env)
        current = index_access(expr, receiver, index)
        literal_type_set = literal_value.type_set
        equal_set = current.type_set.meet(literal_type_set)
        bool_const = bool_equality(current, literal_value)
        equal_env = refine_index(
            receiver_expr,
            receiver,
            index,
            current,
            equal_set,
            env,
            "equality index true",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if singleton(literal_type_set):
            not_equal_set = current.type_set.subtract(literal_type_set)
            not_equal_env = refine_index(
                receiver_expr,
                receiver,
                index,
                current,
                not_equal_set,
                env,
                "equality index false",
            )
        elif bool_const is not None:
            not_equal_env = refine_index(
                receiver_expr,
                receiver,
                index,
                current,
                current.type_set,
                env,
                "equality index false",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_literal_pattern_condition(
        self: _LiteralPatternsHost,
        expr: LiteralPatternMatch,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_deref_condition = (
            # Cross-responsibility host contract.
            self._refine_literal_pattern_deref_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_condition = (
            # Cross-responsibility host contract.
            self._refine_literal_pattern_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_index_condition = (
            # Cross-responsibility host contract.
            self._refine_literal_pattern_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refined_sets = (
            # Cross-responsibility host contract.
            self._literal_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        literal = self.infer_expr(expr.literal, env)
        if isinstance(expr.subject, Deref):
            return refine_deref_condition(expr.subject, literal, env)
        if isinstance(expr.subject, FieldAccess):
            return refine_field_condition(expr.subject, literal, env)
        if isinstance(expr.subject, IndexAccess):
            return refine_index_condition(expr.subject, literal, env)
        if not isinstance(expr.subject, Name):
            return None
        binding = env.lookup(expr.subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{expr.subject.name}' is not definitely initialized"
            )
        true_set, false_set, true_const, false_const = refined_sets(
            binding.value.type_set, literal
        )
        true_env = refine_binding(
            env, binding, true_set, "literal match true", const_value=true_const
        )
        false_env = env
        if false_set is not None:
            false_env = refine_binding(
                env, binding, false_set, "literal match false", const_value=false_const
            )
        return true_env, false_env

    def _refine_literal_pattern_deref_condition(
        self: _LiteralPatternsHost,
        expr: Deref,
        literal: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        deref_value = (
            # Cross-responsibility host contract.
            self._deref_value  # pyright: ignore[reportPrivateUsage]
        )
        refined_sets = (
            # Cross-responsibility host contract.
            self._literal_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref = (
            # Cross-responsibility host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        ref_value = self.infer_expr(expr.ref, env)
        current = deref_value(ref_value, env)
        true_set, false_set, true_const, false_const = refined_sets(
            current.type_set, literal
        )
        true_env = refine_deref(
            expr,
            ref_value,
            current,
            true_set,
            env,
            "literal match deref true",
            const_value=true_const,
        )
        false_env = env
        if false_set is not None:
            false_env = refine_deref(
                expr,
                ref_value,
                current,
                false_set,
                env,
                "literal match deref false",
                const_value=false_const,
            )
        return true_env, false_env

    def _refine_literal_pattern_field_access_condition(
        self: _LiteralPatternsHost,
        expr: FieldAccess,
        literal: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        field_access = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        refined_sets = (
            # Cross-responsibility host contract.
            self._literal_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_field = (
            # Cross-responsibility host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver = self.infer_expr(expr.receiver, env)
        current = field_access(expr, receiver, env)
        true_set, false_set, true_const, false_const = refined_sets(
            current.type_set, literal
        )
        true_env = refine_field(
            expr,
            receiver,
            current,
            true_set,
            env,
            "literal match field true",
            const_value=true_const,
        )
        false_env = env
        if false_set is not None:
            false_env = refine_field(
                expr,
                receiver,
                current,
                false_set,
                env,
                "literal match field false",
                const_value=false_const,
            )
        return true_env, false_env

    def _refine_literal_pattern_index_access_condition(
        self: _LiteralPatternsHost,
        expr: IndexAccess,
        literal: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_receiver = (
            # Cross-responsibility host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        index_access = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        refined_sets = (
            # Cross-responsibility host contract.
            self._literal_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_index = (
            # Cross-responsibility host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = index_access(expr, receiver, index)
        true_set, false_set, true_const, false_const = refined_sets(
            current.type_set, literal
        )
        true_env = refine_index(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            "literal match index true",
            const_value=true_const,
        )
        false_env = env
        if false_set is not None:
            false_env = refine_index(
                receiver_expr,
                receiver,
                index,
                current,
                false_set,
                env,
                "literal match index false",
                const_value=false_const,
            )
        return true_env, false_env

    def _literal_pattern_refined_type_sets(
        self: _LiteralPatternsHost,
        subject: TypeSet,
        literal: AbstractValue,
    ) -> tuple[TypeSet, TypeSet | None, object, object]:
        matching_type_set = (
            # Cross-responsibility host contract.
            self._literal_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        excludes_whole_type = (
            # Cross-responsibility host contract.
            self._literal_pattern_excludes_whole_type_on_false  # pyright: ignore[reportPrivateUsage]
        )
        matching = matching_type_set(subject, literal)
        true_const = (
            literal.const_value
            if isinstance(literal.const_value, bool)
            else UNKNOWN_CONST
        )
        false_set: TypeSet | None = None
        false_const = UNKNOWN_CONST
        if excludes_whole_type(literal, matching):
            false_set = subject.subtract(matching)
        bool_set = TypeSet.of("bool")
        if isinstance(literal.const_value, bool) and subject.meet(bool_set) == subject:
            false_set = bool_set
            false_const = not literal.const_value
        return matching, false_set, true_const, false_const

    def _refine_tuple_pattern_condition(
        self: _LiteralPatternsHost,
        expr: TuplePatternMatch,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_deref_condition = (
            # Cross-responsibility host contract.
            self._refine_tuple_pattern_deref_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_condition = (
            # Cross-responsibility host contract.
            self._refine_tuple_pattern_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_index_condition = (
            # Cross-responsibility host contract.
            self._refine_tuple_pattern_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refined_sets = (
            # Cross-responsibility host contract.
            self._tuple_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr.subject, Deref):
            return refine_deref_condition(expr.subject, expr.elements, env)
        if isinstance(expr.subject, FieldAccess):
            return refine_field_condition(expr.subject, expr.elements, env)
        if isinstance(expr.subject, IndexAccess):
            return refine_index_condition(expr.subject, expr.elements, env)
        if not isinstance(expr.subject, Name):
            return None
        binding = env.lookup(expr.subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{expr.subject.name}' is not definitely initialized"
            )
        true_set, false_set = refined_sets(binding.value.type_set, expr.elements)
        true_env = refine_binding(env, binding, true_set, "tuple match true")
        false_env = refine_binding(env, binding, false_set, "tuple match false")
        return true_env, false_env

    def _refine_tuple_pattern_deref_condition(
        self: _LiteralPatternsHost,
        expr: Deref,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        deref_value = (
            # Cross-responsibility host contract.
            self._deref_value  # pyright: ignore[reportPrivateUsage]
        )
        refined_sets = (
            # Cross-responsibility host contract.
            self._tuple_pattern_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref = (
            # Cross-responsibility host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        ref_value = self.infer_expr(expr.ref, env)
        current = deref_value(ref_value, env)
        true_set, false_set = refined_sets(current.type_set, elements)
        true_env = refine_deref(
            expr,
            ref_value,
            current,
            true_set,
            env,
            "tuple match deref true",
        )
        false_env = refine_deref(
            expr,
            ref_value,
            current,
            false_set,
            env,
            "tuple match deref false",
        )
        return true_env, false_env
