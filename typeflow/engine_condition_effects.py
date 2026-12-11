"""TypeFlow condition truthiness and equality-effect responsibilities."""

from __future__ import annotations

__all__ = ["ConditionEffects"]

from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    BindingFact,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    BinOp,
    BoolLiteral,
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
    UnaryOp,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _ConditionEffectsHost(Protocol):
    """Minimal host collaboration contract required for condition truthiness/equality effects."""

    max_variant_members: int

    def _infer_expr_for_statement(
        self, expr: Expr, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _check_bool_like(self, value: AbstractValue, context: str) -> None: ...

    def _refine_condition(
        self, expr: Expr, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _refine_condition_for_statement(
        self, expr: Expr, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _refine_condition_after_statement(
        self, expr: Expr, value: AbstractValue, effect_env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _apply_dunder_backed_builtin_call_effects(
        self,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv: ...

    def _dunder_backed_builtin_value_may_raise_stop_iteration(
        self, name: str, value: AbstractValue, env: TypeEnv | None
    ) -> bool: ...

    def _iterable_consumption_may_raise_stop_iteration(
        self, iterable: AbstractValue, env: TypeEnv | None
    ) -> bool: ...

    def _apply_iterable_consumption_effects(
        self,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv: ...

    def _type_assignable_to_any(
        self, actual_type: TypeKey, expected_members: tuple[TypeKey, ...]
    ) -> bool: ...

    def _expand_target_type_set(self, target: TypeSet) -> TypeSet: ...

    def _vref_runtime_target_type_set(
        self, value: AbstractValue, env: TypeEnv | None
    ) -> TypeSet | None: ...

    def _refine_typeof_equality_condition(
        self, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None: ...

    def _refine_equality_field_access_condition(
        self, expr: FieldAccess, literal_expr: Expr, env: TypeEnv, op: str
    ) -> tuple[TypeEnv, TypeEnv] | None: ...

    def _refine_equality_index_access_condition(
        self, expr: IndexAccess, literal_expr: Expr, env: TypeEnv, op: str
    ) -> tuple[TypeEnv, TypeEnv] | None: ...

    def _refine_equality_deref_condition(
        self, expr: Deref, literal_expr: Expr, env: TypeEnv, op: str
    ) -> tuple[TypeEnv, TypeEnv] | None: ...

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer expression value for condition effect analysis."""

        ...

    def _refine_binding(
        self,
        env: TypeEnv,
        binding: BindingFact,
        type_set: TypeSet,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv: ...

    def _is_singleton_literal_type_set(self, type_set: TypeSet) -> bool: ...

    def _expr_is_static_none_literal(self, expr: Expr, env: TypeEnv) -> bool: ...

    def _apply_condition_truthiness_effects(
        self, expr: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv: ...

    def _apply_bool_like_value_effects(
        self,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv: ...

    def _arg_expr_for_value_slot(
        self,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        value: AbstractValue | None,
    ) -> Expr: ...

    def _apply_bool_like_stop_prefix_and_normal_effects(
        self,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _apply_iterable_consumption_stop_prefix_and_normal_effects(
        self, iterable_expr: Expr, iterable: AbstractValue, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _isinstance_refined_type_sets(
        self, value: AbstractValue, target: TypeSet, env: TypeEnv | None
    ) -> tuple[TypeSet, TypeSet]: ...

    def _classify_isinstance_candidate(
        self,
        value: AbstractValue,
        member: TypeKey,
        target: TypeSet,
        env: TypeEnv | None,
        true_set: TypeSet,
        false_set: TypeSet,
    ) -> tuple[TypeSet, TypeSet]: ...

    def _isinstance_reflection_type_set(
        self, value: AbstractValue, member: TypeKey, env: TypeEnv | None
    ) -> TypeSet: ...

    def _refine_equality_condition(
        self, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None: ...

    def _refine_identity_none_condition(
        self, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None: ...

    def _bool_literal_equality_const(
        self, current: AbstractValue, literal: AbstractValue
    ) -> bool | None: ...


class ConditionEffects:
    """Apply condition truthiness, stop-iteration, and equality refinement effects."""

    def _refine_condition_for_statement(
        self: _ConditionEffectsHost, expr: Expr, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]:
        refine_condition = (
            # Cross-responsibility host contract.
            self._refine_condition_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        check_bool = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        refine_after = (
            # Cross-responsibility host contract.
            self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        )
        if not env.reachable:
            return env, env
        if isinstance(expr, BoolLiteral):
            return (
                (env, TypeEnv.unreachable())
                if expr.value
                else (TypeEnv.unreachable(), env)
            )
        if isinstance(expr, Literal) and isinstance(expr.value, bool):
            return (
                (env, TypeEnv.unreachable())
                if expr.value
                else (TypeEnv.unreachable(), env)
            )
        if isinstance(expr, BinOp) and expr.op == "and":
            left_true, left_false = refine_condition(expr.left, env)
            right_true, right_false = refine_condition(expr.right, left_true)
            return right_true, left_false.join(
                right_false, max_members=self.max_variant_members
            )
        if isinstance(expr, BinOp) and expr.op == "or":
            left_true, left_false = refine_condition(expr.left, env)
            right_true, right_false = refine_condition(expr.right, left_false)
            return left_true.join(
                right_true, max_members=self.max_variant_members
            ), right_false
        if isinstance(expr, UnaryOp) and expr.op == "not":
            operand_true, operand_false = refine_condition(expr.operand, env)
            return operand_false, operand_true
        value, effect_env = infer_expr(expr, env)
        check_bool(value, "condition")
        return refine_after(expr, value, effect_env)

    def _refine_condition_after_statement(
        self: _ConditionEffectsHost,
        expr: Expr,
        value: AbstractValue,
        effect_env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv]:
        apply_truthiness = (
            # Cross-responsibility host contract.
            self._apply_condition_truthiness_effects  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition = (
            # Cross-responsibility host contract.
            self._refine_condition  # pyright: ignore[reportPrivateUsage]
        )
        effect_env = apply_truthiness(expr, value, effect_env)
        if value.const_value is True:
            return effect_env, TypeEnv.unreachable()
        if value.const_value is False:
            return TypeEnv.unreachable(), effect_env
        return refine_condition(expr, effect_env)

    def _apply_condition_truthiness_effects(
        self: _ConditionEffectsHost,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        apply_bool = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        return apply_bool(
            expr,
            value,
            env,
            call_site=f"condition:{id(expr)}",
        )

    def _apply_bool_like_value_effects(
        self: _ConditionEffectsHost,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_builtin = (
            # Cross-responsibility host contract.
            self._apply_dunder_backed_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        return apply_builtin(
            "bool",
            (expr,),
            [value],
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )

    def _arg_expr_for_value_slot(
        self: _ConditionEffectsHost,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        value: AbstractValue | None,
    ) -> Expr:
        if value is None:
            return Literal(0)
        for index, arg in enumerate(args):
            if arg is value and index < len(arg_exprs):
                return arg_exprs[index]
        return Literal(0)

    def _apply_bool_like_stop_prefix_and_normal_effects(
        self: _ConditionEffectsHost,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> tuple[TypeEnv, TypeEnv]:
        value_may_raise = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        branch = TypeEnv.unreachable()
        if value_may_raise("bool", value, env):
            branch = apply_bool(
                expr,
                value,
                env,
                call_site=call_site,
                stop_iteration_only=True,
            )
        normal = apply_bool(
            expr,
            value,
            env,
            call_site=call_site,
        )
        return branch, normal

    def _apply_iterable_consumption_stop_prefix_and_normal_effects(
        self: _ConditionEffectsHost,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv]:
        consumption_may_raise = (
            # Cross-responsibility host contract.
            self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_consumption = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        branch = TypeEnv.unreachable()
        if consumption_may_raise(iterable, env):
            branch = apply_consumption(
                iterable_expr,
                iterable,
                env,
                stop_iteration_only=True,
            )
        normal = apply_consumption(
            iterable_expr,
            iterable,
            env,
        )
        return branch, normal

    def _isinstance_refined_type_sets(
        self: _ConditionEffectsHost,
        value: AbstractValue,
        target: TypeSet,
        env: TypeEnv | None,
    ) -> tuple[TypeSet, TypeSet]:
        classify = (
            # Cross-responsibility host contract.
            self._classify_isinstance_candidate  # pyright: ignore[reportPrivateUsage]
        )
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
                true_set, false_set = classify(
                    value,
                    member,
                    target,
                    env,
                    true_set,
                    false_set,
                )
        return true_set, false_set

    def _classify_isinstance_candidate(
        self: _ConditionEffectsHost,
        value: AbstractValue,
        member: TypeKey,
        target: TypeSet,
        env: TypeEnv | None,
        true_set: TypeSet,
        false_set: TypeSet,
    ) -> tuple[TypeSet, TypeSet]:
        assignable_to_any = (
            # Cross-responsibility host contract.
            self._type_assignable_to_any  # pyright: ignore[reportPrivateUsage]
        )
        reflection = (
            # Cross-responsibility host contract.
            self._isinstance_reflection_type_set  # pyright: ignore[reportPrivateUsage]
        )
        assignable_to_target = (
            False if target.is_top else assignable_to_any(member, tuple(target.members))
        )
        if assignable_to_target:
            true_set = true_set.join(
                TypeSet.of(member), max_members=self.max_variant_members
            )
            return true_set, false_set
        reflected = reflection(value, member, env)
        if reflected.meet(target).is_bottom:
            false_set = false_set.join(
                TypeSet.of(member), max_members=self.max_variant_members
            )
        else:
            true_set = true_set.join(
                TypeSet.of(member), max_members=self.max_variant_members
            )
        return true_set, false_set

    def _isinstance_reflection_type_set(
        self: _ConditionEffectsHost,
        value: AbstractValue,
        member: TypeKey,
        env: TypeEnv | None,
    ) -> TypeSet:
        expand_target = (
            # Cross-responsibility host contract.
            self._expand_target_type_set  # pyright: ignore[reportPrivateUsage]
        )
        vref_target = (
            # Cross-responsibility host contract.
            self._vref_runtime_target_type_set  # pyright: ignore[reportPrivateUsage]
        )
        if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
            return expand_target(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[0]))
            )
        if member.kind == TypeKind.VREF and member.args:
            target_set = vref_target(value, env)
            if target_set is not None:
                return expand_target(target_set)
            return expand_target(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[0]))
            )
        return expand_target(TypeSet.of(member))

    def _refine_equality_condition(
        self: _ConditionEffectsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_typeof = (
            # Cross-responsibility host contract.
            self._refine_typeof_equality_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_field = (
            # Cross-responsibility host contract.
            self._refine_equality_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_index = (
            # Cross-responsibility host contract.
            self._refine_equality_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref = (
            # Cross-responsibility host contract.
            self._refine_equality_deref_condition  # pyright: ignore[reportPrivateUsage]
        )
        bool_const_fn = (
            # Cross-responsibility host contract.
            self._bool_literal_equality_const  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        singleton = (
            # Cross-responsibility host contract.
            self._is_singleton_literal_type_set  # pyright: ignore[reportPrivateUsage]
        )
        if expr.op not in {"==", "!="}:
            return None
        refined_typeof = refine_typeof(expr, env)
        if refined_typeof is not None:
            return refined_typeof
        name_expr: Name | None = None
        index_expr: IndexAccess | None = None
        field_expr: FieldAccess | None = None
        deref_expr: Deref | None = None
        literal_expr: Expr | None = None
        if isinstance(expr.left, Name):
            name_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.left, IndexAccess):
            index_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.left, FieldAccess):
            field_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.left, Deref):
            deref_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.right, Name):
            name_expr = expr.right
            literal_expr = expr.left
        elif isinstance(expr.right, IndexAccess):
            index_expr = expr.right
            literal_expr = expr.left
        elif isinstance(expr.right, FieldAccess):
            field_expr = expr.right
            literal_expr = expr.left
        elif isinstance(expr.right, Deref):
            deref_expr = expr.right
            literal_expr = expr.left
        if literal_expr is None:
            return None

        if field_expr is not None:
            return refine_field(field_expr, literal_expr, env, expr.op)
        if index_expr is not None:
            return refine_index(index_expr, literal_expr, env, expr.op)
        if deref_expr is not None:
            return refine_deref(deref_expr, literal_expr, env, expr.op)
        if name_expr is None:
            return None
        binding = env.lookup(name_expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{name_expr.name}' is not definitely initialized"
            )
        literal_value = self.infer_expr(literal_expr, env)
        if (
            literal_value.const_value is UNKNOWN_CONST
            or literal_value.type_set.is_top
            or literal_value.type_set.is_bottom
        ):
            return None

        literal_type_set = literal_value.type_set
        bool_const = bool_const_fn(binding.value, literal_value)
        equal_env = refine_binding(
            env,
            binding,
            binding.value.type_set.meet(literal_type_set),
            f"equality true {name_expr.name}",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if singleton(literal_type_set):
            not_equal_set = binding.value.type_set.subtract(literal_type_set)
            not_equal_env = refine_binding(
                env, binding, not_equal_set, f"equality false {name_expr.name}"
            )
        elif bool_const is not None:
            not_equal_env = refine_binding(
                env,
                binding,
                binding.value.type_set,
                f"equality false {name_expr.name}",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (
            (equal_env, not_equal_env)
            if expr.op == "=="
            else (not_equal_env, equal_env)
        )

    def _refine_identity_none_condition(
        self: _ConditionEffectsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        is_none = (
            # Cross-responsibility host contract.
            self._expr_is_static_none_literal  # pyright: ignore[reportPrivateUsage]
        )
        refine_field = (
            # Cross-responsibility host contract.
            self._refine_equality_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_index = (
            # Cross-responsibility host contract.
            self._refine_equality_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref = (
            # Cross-responsibility host contract.
            self._refine_equality_deref_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_equality = (
            # Cross-responsibility host contract.
            self._refine_equality_condition  # pyright: ignore[reportPrivateUsage]
        )
        subject: Expr | None = None
        literal_expr: Expr | None = None
        if is_none(expr.left, env):
            subject = expr.right
            literal_expr = expr.left
        elif is_none(expr.right, env):
            subject = expr.left
            literal_expr = expr.right
        if subject is None or literal_expr is None:
            return None
        equality_op = "==" if expr.op == "is" else "!="
        if isinstance(subject, FieldAccess):
            return refine_field(subject, literal_expr, env, equality_op)
        if isinstance(subject, IndexAccess):
            return refine_index(subject, literal_expr, env, equality_op)
        if isinstance(subject, Deref):
            return refine_deref(subject, literal_expr, env, equality_op)
        if isinstance(subject, Name):
            return refine_equality(BinOp(equality_op, subject, literal_expr), env)
        return None

    def _expr_is_static_none_literal(
        self: _ConditionEffectsHost, expr: Expr, env: TypeEnv
    ) -> bool:
        value = self.infer_expr(expr, env)
        return value.const_value is None and value.type_set == TypeSet.of("NoneType")

    def _bool_literal_equality_const(
        self: _ConditionEffectsHost, current: AbstractValue, literal: AbstractValue
    ) -> bool | None:
        if current.type_set != TypeSet.of("bool"):
            return None
        if literal.type_set != TypeSet.of("bool") or not isinstance(
            literal.const_value, bool
        ):
            return None
        return literal.const_value
