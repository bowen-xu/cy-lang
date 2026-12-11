"""TypeFlow access-based condition refinement responsibilities."""

from __future__ import annotations

__all__ = ["AccessConditions"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Call,
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    IsInstance,
    Name,
    TypeIs,
)
from typeflow.types import TypeKey


class _AccessConditionsHost(Protocol):
    """Minimal host collaboration contract required for access condition refinement."""

    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _field_access_with_value: Callable[..., AbstractValue]
    _isinstance_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _type_is_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _hasattr_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _callable_refined_type_sets: Callable[[AbstractValue], tuple[TypeSet, TypeSet]]
    _deref_value: Callable[..., AbstractValue]
    _read_ref_like_value: Callable[..., AbstractValue]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _expand_target_type_set: Callable[[TypeSet], TypeSet]
    _refine_binding: Callable[..., TypeEnv]
    _index_access_with_values: Callable[..., AbstractValue]
    _index_refinement_receiver: Callable[..., tuple[Expr | None, AbstractValue | None]]
    _static_list_index_value: Callable[..., AbstractValue | None]
    _update_static_index_fact: Callable[..., TypeEnv]
    _assign_ref_lvalue_target: Callable[..., TypeEnv]
    _has_derefable_ref_type: Callable[[AbstractValue], bool]
    _refine_field_access_isinstance_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_deref_isinstance_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_isinstance_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_type_is_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_type_is_index_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_type_is_field_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_index_access_isinstance_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_static_index_access_env: Callable[..., TypeEnv]
    _refine_deref_access_env: Callable[..., TypeEnv]
    _refine_field_access_env: Callable[..., TypeEnv]
    _refine_hasattr_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_hasattr_deref_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_hasattr_index_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_hasattr_field_access_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_hasattr_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_callable_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]


class AccessConditions:
    """Perform condition refinement based on field/index/deref/hasattr accesses."""

    def _refine_field_access_isinstance_condition(
        self: _AccessConditionsHost,
        expr: FieldAccess,
        target: TypeSet,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        isinstance_refined_type_sets = (
            # Cross-responsibility host contract.
            self._isinstance_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_env = (
            # Cross-responsibility host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver = self.infer_expr(expr.receiver, env)
        current = field_access_with_value(expr, receiver, env)
        true_set, false_set = isinstance_refined_type_sets(current, target, env)
        true_env = refine_field_access_env(
            expr, receiver, current, true_set, env, "isinstance field true"
        )
        false_env = refine_field_access_env(
            expr, receiver, current, false_set, env, "isinstance field false"
        )
        return true_env, false_env

    def _refine_deref_isinstance_condition(
        self: _AccessConditionsHost,
        expr: Deref,
        target: TypeSet,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        # Cross-responsibility host contract.
        deref_value = self._deref_value  # pyright: ignore[reportPrivateUsage]
        isinstance_refined_type_sets = (
            # Cross-responsibility host contract.
            self._isinstance_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_access_env = (
            # Cross-responsibility host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        ref_value = self.infer_expr(expr.ref, env)
        current = deref_value(ref_value, env)
        true_set, false_set = isinstance_refined_type_sets(current, target, env)
        true_env = refine_deref_access_env(
            expr, ref_value, current, true_set, env, "isinstance deref true"
        )
        false_env = refine_deref_access_env(
            expr, ref_value, current, false_set, env, "isinstance deref false"
        )
        return true_env, false_env

    def _refine_isinstance_condition(
        self: _AccessConditionsHost, expr: IsInstance, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        expand_target_type_set = (
            # Cross-responsibility host contract.
            self._expand_target_type_set  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_isinstance_condition = (
            # Cross-responsibility host contract.
            self._refine_deref_isinstance_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_isinstance_condition = (
            # Cross-responsibility host contract.
            self._refine_field_access_isinstance_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_index_access_isinstance_condition = (
            # Cross-responsibility host contract.
            self._refine_index_access_isinstance_condition  # pyright: ignore[reportPrivateUsage]
        )
        isinstance_refined_type_sets = (
            # Cross-responsibility host contract.
            self._isinstance_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        target = TypeSet.from_iterable(annotation_members(expr.type_name))
        target = expand_target_type_set(target)
        if isinstance(expr.expr, Deref):
            return refine_deref_isinstance_condition(expr.expr, target, env)
        if isinstance(expr.expr, FieldAccess):
            return refine_field_access_isinstance_condition(expr.expr, target, env)
        if isinstance(expr.expr, IndexAccess):
            return refine_index_access_isinstance_condition(expr.expr, target, env)
        if not isinstance(expr.expr, Name):
            return None
        binding = env.lookup(expr.expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{expr.expr.name}' is not definitely initialized"
            )
        true_set, false_set = isinstance_refined_type_sets(binding.value, target, env)
        true_env = refine_binding(
            env, binding, true_set, f"isinstance true {expr.type_name}"
        )
        false_env = refine_binding(
            env, binding, false_set, f"isinstance false {expr.type_name}"
        )
        return true_env, false_env

    def _refine_type_is_condition(
        self: _AccessConditionsHost, expr: TypeIs, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        deref_value = self._deref_value  # pyright: ignore[reportPrivateUsage]
        type_is_refined_type_sets = (
            # Cross-responsibility host contract.
            self._type_is_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_access_env = (
            # Cross-responsibility host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        refine_type_is_field_access_condition = (
            # Cross-responsibility host contract.
            self._refine_type_is_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_type_is_index_access_condition = (
            # Cross-responsibility host contract.
            self._refine_type_is_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        target = TypeSet.from_iterable(annotation_members(expr.type_name))
        if isinstance(expr.expr, Deref):
            ref_value = self.infer_expr(expr.expr.ref, env)
            current = deref_value(ref_value, env)
            true_set, false_set = type_is_refined_type_sets(current, target, env)
            true_env = refine_deref_access_env(
                expr.expr,
                ref_value,
                current,
                true_set,
                env,
                f"type is deref true {expr.type_name}",
            )
            false_env = refine_deref_access_env(
                expr.expr,
                ref_value,
                current,
                false_set,
                env,
                f"type is deref false {expr.type_name}",
            )
            return true_env, false_env
        if isinstance(expr.expr, FieldAccess):
            return refine_type_is_field_access_condition(
                expr.expr, target, env, expr.type_name
            )
        if isinstance(expr.expr, IndexAccess):
            return refine_type_is_index_access_condition(
                expr.expr, target, env, expr.type_name
            )
        if not isinstance(expr.expr, Name):
            return None
        binding = env.lookup(expr.expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{expr.expr.name}' is not definitely initialized"
            )
        true_set, false_set = type_is_refined_type_sets(binding.value, target, env)
        true_env = refine_binding(
            env, binding, true_set, f"type is true {expr.type_name}"
        )
        false_env = refine_binding(
            env, binding, false_set, f"type is false {expr.type_name}"
        )
        return true_env, false_env

    def _refine_type_is_index_access_condition(
        self: _AccessConditionsHost,
        expr: IndexAccess,
        target: TypeSet,
        env: TypeEnv,
        type_name: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_refinement_receiver = (
            # Cross-responsibility host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        type_is_refined_type_sets = (
            # Cross-responsibility host contract.
            self._type_is_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_static_index_access_env = (
            # Cross-responsibility host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = index_access_with_values(expr, receiver, index)
        true_set, false_set = type_is_refined_type_sets(current, target, env)
        true_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            f"type is index true {type_name}",
        )
        false_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            f"type is index false {type_name}",
        )
        return true_env, false_env

    def _refine_type_is_field_access_condition(
        self: _AccessConditionsHost,
        expr: FieldAccess,
        target: TypeSet,
        env: TypeEnv,
        type_name: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        type_is_refined_type_sets = (
            # Cross-responsibility host contract.
            self._type_is_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_env = (
            # Cross-concern host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver = self.infer_expr(expr.receiver, env)
        current = field_access_with_value(expr, receiver, env)
        true_set, false_set = type_is_refined_type_sets(current, target, env)
        true_env = refine_field_access_env(
            expr, receiver, current, true_set, env, f"type is field true {type_name}"
        )
        false_env = refine_field_access_env(
            expr, receiver, current, false_set, env, f"type is field false {type_name}"
        )
        return true_env, false_env

    def _index_refinement_receiver(
        self: _AccessConditionsHost, receiver_expr: Expr, env: TypeEnv
    ) -> tuple[Expr | None, AbstractValue | None]:
        has_derefable_ref_type = (
            # Cross-concern host contract.
            self._has_derefable_ref_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-concern host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-concern host contract.
        deref_value = self._deref_value  # pyright: ignore[reportPrivateUsage]
        if isinstance(receiver_expr, Name):
            binding = env.lookup(receiver_expr.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(
                    f"name '{receiver_expr.name}' is not definitely initialized"
                )
            receiver = binding.value
            if has_derefable_ref_type(receiver):
                receiver = read_ref_like_value(receiver, env)
            return receiver_expr, receiver
        if isinstance(receiver_expr, Deref) and isinstance(receiver_expr.ref, Name):
            binding = env.lookup(receiver_expr.ref.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(
                    f"name '{receiver_expr.ref.name}' is not definitely initialized"
                )
            return receiver_expr.ref, deref_value(binding.value, env)
        if isinstance(receiver_expr, IndexAccess):
            return receiver_expr, self.infer_expr(receiver_expr, env)
        if isinstance(receiver_expr, FieldAccess):
            return receiver_expr, self.infer_expr(receiver_expr, env)
        return None, None

    def _refine_static_index_access_env(
        self: _AccessConditionsHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        current: AbstractValue,
        refined_set: TypeSet,
        env: TypeEnv,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        static_list_index_value = (
            # Cross-concern host contract.
            self._static_list_index_value  # pyright: ignore[reportPrivateUsage]
        )
        update_static_index_fact = (
            # Cross-concern host contract.
            self._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        if refined_set.is_bottom:
            return TypeEnv.unreachable()
        refined_value = current.with_type_set(refined_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            refined_value = replace(refined_value, const_value=const_value)
        if static_list_index_value(receiver, index) is None:
            return env
        return update_static_index_fact(
            receiver_expr, receiver, index, refined_value, env
        )

    def _refine_deref_access_env(
        self: _AccessConditionsHost,
        expr: Deref,
        ref_value: AbstractValue,
        current: AbstractValue,
        refined_set: TypeSet,
        env: TypeEnv,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        assign_ref_lvalue_target = (
            # Cross-concern host contract.
            self._assign_ref_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        if refined_set.is_bottom:
            return TypeEnv.unreachable()
        refined_value = current.with_type_set(refined_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            refined_value = replace(refined_value, const_value=const_value)
        if len(ref_value.ref_targets) == 1:
            target = next(iter(ref_value.ref_targets))
            binding = env.lookup(target)
            if binding is None or not binding.initialized:
                raise TypeFlowError(
                    f"reference target '{target}' is not definitely initialized"
                )
            return env.assign(
                target,
                refined_value,
                declared_type=binding.declared_type,
                storage_type=binding.storage_type,
                initialized=True,
            )
        if len(ref_value.lvalue_targets) == 1:
            target = next(iter(ref_value.lvalue_targets))
            return assign_ref_lvalue_target(target, refined_value, env)
        if isinstance(expr.ref, Name):
            binding = env.lookup(expr.ref.name)
            if (
                binding is not None
                and binding.initialized
                and len(binding.value.ref_targets) == 1
            ):
                target = next(iter(binding.value.ref_targets))
                target_binding = env.lookup(target)
                if target_binding is None or not target_binding.initialized:
                    raise TypeFlowError(
                        f"reference target '{target}' is not definitely initialized"
                    )
                return env.assign(
                    target,
                    refined_value,
                    declared_type=target_binding.declared_type,
                    storage_type=target_binding.storage_type,
                    initialized=True,
                )
        return env

    def _refine_field_access_env(
        self: _AccessConditionsHost,
        expr: FieldAccess,
        receiver: AbstractValue,
        current: AbstractValue,
        refined_set: TypeSet,
        env: TypeEnv,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        if refined_set.is_bottom:
            return TypeEnv.unreachable()
        refined_value = current.with_type_set(refined_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            refined_value = replace(refined_value, const_value=const_value)
        if isinstance(expr.receiver, Name):
            return env.with_field(expr.receiver.name, expr.field_name, refined_value)
        return env.with_value_field(receiver, expr.field_name, refined_value)

    def _refine_hasattr_condition(
        self: _AccessConditionsHost, subject: Expr, attr_name: str, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_hasattr_deref_condition = (
            # Cross-concern host contract.
            self._refine_hasattr_deref_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_hasattr_field_access_condition = (
            # Cross-concern host contract.
            self._refine_hasattr_field_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_hasattr_index_access_condition = (
            # Cross-concern host contract.
            self._refine_hasattr_index_access_condition  # pyright: ignore[reportPrivateUsage]
        )
        hasattr_refined_type_sets = (
            # Cross-concern host contract.
            self._hasattr_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-concern host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(subject, Deref):
            return refine_hasattr_deref_condition(subject, attr_name, env)
        if isinstance(subject, FieldAccess):
            return refine_hasattr_field_access_condition(subject, attr_name, env)
        if isinstance(subject, IndexAccess):
            return refine_hasattr_index_access_condition(subject, attr_name, env)
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = hasattr_refined_type_sets(binding.value, attr_name)
        true_env = refine_binding(env, binding, true_set, f"hasattr true {attr_name}")
        false_env = refine_binding(
            env, binding, false_set, f"hasattr false {attr_name}"
        )
        return true_env, false_env

    def _refine_hasattr_deref_condition(
        self: _AccessConditionsHost,
        expr: Deref,
        attr_name: str,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        # Cross-concern host contract.
        deref_value = self._deref_value  # pyright: ignore[reportPrivateUsage]
        hasattr_refined_type_sets = (
            # Cross-concern host contract.
            self._hasattr_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_access_env = (
            # Cross-concern host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        ref_value = self.infer_expr(expr.ref, env)
        current = deref_value(ref_value, env)
        true_set, false_set = hasattr_refined_type_sets(current, attr_name)
        true_env = refine_deref_access_env(
            expr, ref_value, current, true_set, env, f"hasattr deref true {attr_name}"
        )
        false_env = refine_deref_access_env(
            expr, ref_value, current, false_set, env, f"hasattr deref false {attr_name}"
        )
        return true_env, false_env

    def _refine_hasattr_index_access_condition(
        self: _AccessConditionsHost,
        expr: IndexAccess,
        attr_name: str,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_refinement_receiver = (
            # Cross-concern host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-concern host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        hasattr_refined_type_sets = (
            # Cross-concern host contract.
            self._hasattr_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_static_index_access_env = (
            # Cross-concern host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = index_access_with_values(expr, receiver, index)
        true_set, false_set = hasattr_refined_type_sets(current, attr_name)
        true_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            f"hasattr index true {attr_name}",
        )
        false_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            f"hasattr index false {attr_name}",
        )
        return true_env, false_env

    def _refine_hasattr_field_access_condition(
        self: _AccessConditionsHost,
        expr: FieldAccess,
        attr_name: str,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        field_access_with_value = (
            # Cross-concern host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        hasattr_refined_type_sets = (
            # Cross-concern host contract.
            self._hasattr_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_env = (
            # Cross-concern host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver = self.infer_expr(expr.receiver, env)
        current = field_access_with_value(expr, receiver, env)
        true_set, false_set = hasattr_refined_type_sets(current, attr_name)
        true_env = refine_field_access_env(
            expr, receiver, current, true_set, env, f"hasattr field true {attr_name}"
        )
        false_env = refine_field_access_env(
            expr, receiver, current, false_set, env, f"hasattr field false {attr_name}"
        )
        return true_env, false_env

    def _refine_hasattr_call_condition(
        self: _AccessConditionsHost, expr: Call, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_hasattr_condition = (
            # Cross-concern host contract.
            self._refine_hasattr_condition  # pyright: ignore[reportPrivateUsage]
        )
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, attr_expr = expr.args
        attr_value = self.infer_expr(attr_expr, env)
        attr_name = attr_value.const_value
        if not isinstance(attr_name, str):
            raise TypeFlowError(
                "hasattr(...) expects a statically known string attribute name"
            )
        return refine_hasattr_condition(subject, attr_name, env)

    def _refine_callable_call_condition(
        self: _AccessConditionsHost, expr: Call, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        # Cross-concern host contract.
        deref_value = self._deref_value  # pyright: ignore[reportPrivateUsage]
        callable_refined_type_sets = (
            # Cross-concern host contract.
            self._callable_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_access_env = (
            # Cross-concern host contract.
            self._refine_deref_access_env  # pyright: ignore[reportPrivateUsage]
        )
        field_access_with_value = (
            # Cross-concern host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_env = (
            # Cross-concern host contract.
            self._refine_field_access_env  # pyright: ignore[reportPrivateUsage]
        )
        index_refinement_receiver = (
            # Cross-concern host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-concern host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        refine_static_index_access_env = (
            # Cross-concern host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-concern host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        subject = expr.args[0]
        if isinstance(subject, Deref):
            ref_value = self.infer_expr(subject.ref, env)
            current = deref_value(ref_value, env)
            true_set, false_set = callable_refined_type_sets(current)
            true_env = refine_deref_access_env(
                subject, ref_value, current, true_set, env, "callable deref true"
            )
            false_env = refine_deref_access_env(
                subject, ref_value, current, false_set, env, "callable deref false"
            )
            return true_env, false_env
        if isinstance(subject, FieldAccess):
            receiver = self.infer_expr(subject.receiver, env)
            current = field_access_with_value(subject, receiver, env)
            true_set, false_set = callable_refined_type_sets(current)
            true_env = refine_field_access_env(
                subject, receiver, current, true_set, env, "callable field true"
            )
            false_env = refine_field_access_env(
                subject, receiver, current, false_set, env, "callable field false"
            )
            return true_env, false_env
        if isinstance(subject, IndexAccess):
            receiver_expr, receiver = index_refinement_receiver(subject.receiver, env)
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(subject.index, env)
            current = index_access_with_values(subject, receiver, index)
            true_set, false_set = callable_refined_type_sets(current)
            true_env = refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                true_set,
                env,
                "callable index true",
            )
            false_env = refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                false_set,
                env,
                "callable index false",
            )
            return true_env, false_env
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = callable_refined_type_sets(binding.value)
        true_env = refine_binding(env, binding, true_set, "callable true")
        false_env = refine_binding(env, binding, false_set, "callable false")
        return true_env, false_env
