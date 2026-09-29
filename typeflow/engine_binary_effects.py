"""TypeFlow binary operator and membership effect responsibilities."""

from __future__ import annotations

__all__ = ["BinaryEffects"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    operator_method_names,
    reflected_operator_method_names,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Expr,
    Literal,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.types import (
    TypeKey,
    TypeKind,
)


class _BinaryEffectsHost(Protocol):
    """binary/membership effect 分析所需的最小宿主协作契约。"""

    policy: TypeFlowPolicy
    max_variant_members: int
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _solve_method_summary: Callable[..., AbstractValue]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _binop_candidate_types: Callable[[TypeKey], tuple[TypeKey, ...]]
    _binop_result_type: Callable[..., AbstractValue | None]
    _apply_class_operator_method_effects: Callable[..., TypeEnv | None]
    _apply_lazy_iterator_membership_effects: Callable[..., TypeEnv]
    _is_builtin_iterable_type: Callable[[TypeKey], bool]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _sequence_protocol_element_type_set: Callable[..., TypeSet | None]
    _sequence_len_may_raise_stop_iteration: Callable[..., bool]
    _apply_sequence_len_effects: Callable[..., TypeEnv]
    _sequence_getitem_may_raise_stop_iteration: Callable[..., bool]
    _apply_sequence_getitem_effects: Callable[..., TypeEnv]
    _iterator_protocol_iter_value: Callable[..., AbstractValue | None]
    _iterator_iter_may_raise_stop_iteration: Callable[..., bool]
    _apply_iterator_iter_effects: Callable[..., TypeEnv]
    _iterator_next_may_raise_stop_iteration: Callable[..., bool]
    _apply_iterator_next_effects: Callable[..., TypeEnv]
    _can_rewrite_static_iterator_cursor: Callable[[AbstractValue], bool]
    _static_iter_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iter_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _dynamic_entries_from_sized_iterable: Callable[..., tuple[AbstractValue, ...] | None]
    _lazy_iterator_static_membership_consumption_plans: Callable[..., tuple[tuple[int, bool], ...]]
    _replace_iter_prefix_value: Callable[..., AbstractValue]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]
    _assign_static_iterator_expr: Callable[..., TypeEnv]
    _infer_class_binop_overload: Callable[..., AbstractValue | None]
    _infer_class_reflected_binop_overload: Callable[..., AbstractValue | None]
    _apply_binop_effects: Callable[..., TypeEnv]
    _apply_membership_effects: Callable[..., TypeEnv]
    _apply_static_iterator_membership_cursor_effects: Callable[..., TypeEnv | None]


class BinaryEffects:
    """处理 binary overload、membership 和 iterator cursor effects。"""

    def _infer_class_binop_overload(
        self: _BinaryEffectsHost,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        method_names = operator_method_names(op)
        if not method_names:
            return None
        receiver = left.with_type_set(TypeSet.of(left_type), origin=f"operator {op} receiver")
        argument = right.with_type_set(TypeSet.of(right_type), origin=f"operator {op} argument")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(left_type):
            for method_name in method_names:
                methods = self._lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = self._narrow_args_for_params(
                        method, [receiver, argument], allow_owned_to_ref=True
                    )
                    if narrowed is None:
                        continue
                    matched = True
                    value = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
                    if op in {
                        "==",
                        "!=",
                        "<",
                        "<=",
                        ">",
                        ">=",
                    } and not self._type_set_assignable_to(value.type_set, "bool"):
                        raise TypeFlowError(
                            f"operator '{op}' method '{method_name}' must return "
                            f"bool, got {value.type_set.to_storage_type()}"
                        )
                    result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _infer_class_reflected_binop_overload(
        self: _BinaryEffectsHost,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        method_names = reflected_operator_method_names(op)
        if not method_names:
            return None
        receiver = right.with_type_set(
            TypeSet.of(right_type), origin=f"operator {op} reflected receiver"
        )
        argument = left.with_type_set(
            TypeSet.of(left_type), origin=f"operator {op} reflected argument"
        )
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(right_type):
            for method_name in method_names:
                methods = self._lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = self._narrow_args_for_params(
                        method, [receiver, argument], allow_owned_to_ref=True
                    )
                    if narrowed is None:
                        continue
                    matched = True
                    value = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
                    if op in {
                        "==",
                        "!=",
                        "<",
                        "<=",
                        ">",
                        ">=",
                    } and not self._type_set_assignable_to(value.type_set, "bool"):
                        raise TypeFlowError(
                            f"operator '{op}' method '{method_name}' must return "
                            f"bool, got {value.type_set.to_storage_type()}"
                        )
                    result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _apply_binop_effects(
        self: _BinaryEffectsHost,
        op: str,
        left_expr: Expr,
        left: AbstractValue,
        right_expr: Expr,
        right: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if op in {"is", "is not"}:
            return env
        if op in {"in", "not in"}:
            return self._apply_membership_effects(
                left_expr,
                left,
                right_expr,
                right,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        if left.type_set.is_top or right.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            return self._apply_unknown_external_call_effects(
                (left_expr, right_expr), [left, right], env
            )
        current = TypeEnv.unreachable()
        matched = False
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        primitive = self._binop_result_type(
                            op, expanded_left_type, expanded_right_type
                        )
                        if primitive is not None:
                            if not stop_iteration_only:
                                current = current.join(env, max_members=self.max_variant_members)
                                matched = True
                            continue
                        branch = self._apply_class_operator_method_effects(
                            operator_method_names(op),
                            left_expr,
                            left.with_type_set(
                                TypeSet.of(expanded_left_type),
                                origin=f"operator {op} receiver",
                            ),
                            right_expr,
                            right.with_type_set(
                                TypeSet.of(expanded_right_type),
                                origin=f"operator {op} argument",
                            ),
                            env,
                            call_site=call_site,
                            stop_iteration_only=stop_iteration_only,
                        )
                        if branch is not None:
                            current = current.join(branch, max_members=self.max_variant_members)
                            matched = True
                            continue
                        branch = self._apply_class_operator_method_effects(
                            reflected_operator_method_names(op),
                            right_expr,
                            right.with_type_set(
                                TypeSet.of(expanded_right_type),
                                origin=f"operator {op} reflected receiver",
                            ),
                            left_expr,
                            left.with_type_set(
                                TypeSet.of(expanded_left_type),
                                origin=f"operator {op} reflected argument",
                            ),
                            env,
                            call_site=call_site,
                            stop_iteration_only=stop_iteration_only,
                        )
                        if branch is not None:
                            current = current.join(branch, max_members=self.max_variant_members)
                            matched = True
        return current if matched else env

    def _apply_membership_effects(
        self: _BinaryEffectsHost,
        item_expr: Expr,
        item: AbstractValue,
        container_expr: Expr,
        container: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if item.type_set.is_top or container.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            current = env.invalidate_value_fields(container, preserve_possible=True)
            return self._apply_unknown_external_call_effects(
                (item_expr, container_expr), [item, container], current
            )
        current = env
        for container_type in container.type_set.members:
            member_container = container.with_type_set(
                TypeSet.of(container_type), origin="membership container"
            )
            if member_container.lazy_iterator_effects:
                current = self._apply_lazy_iterator_membership_effects(
                    item,
                    container_expr,
                    member_container,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            if self._is_builtin_iterable_type(container_type):
                if container_type.kind == TypeKind.ITER and not stop_iteration_only:
                    cursor = self._apply_static_iterator_membership_cursor_effects(
                        item,
                        container_expr,
                        member_container,
                        current,
                    )
                    if cursor is not None:
                        current = cursor
                continue
            if self._is_ref_like_type(container_type):
                inner = self._read_ref_like_value(member_container)
                current = self._apply_membership_effects(
                    item_expr,
                    item,
                    container_expr,
                    inner,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            if (
                self._sequence_protocol_element_type_set(member_container, container_type)
                is not None
            ):
                index = AbstractValue.of_type("int64", origin="membership sequence index")
                index_expr = Literal(0)
                if stop_iteration_only:
                    branch = TypeEnv.unreachable()
                    if self._sequence_len_may_raise_stop_iteration(member_container, current):
                        branch = branch.join(
                            self._apply_sequence_len_effects(
                                container_expr,
                                member_container,
                                current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    len_current = self._apply_sequence_len_effects(
                        container_expr, member_container, current
                    )
                    if self._sequence_getitem_may_raise_stop_iteration(
                        member_container, index, len_current
                    ):
                        branch = branch.join(
                            self._apply_sequence_getitem_effects(
                                container_expr,
                                member_container,
                                index_expr,
                                index,
                                len_current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    if branch.reachable:
                        current = branch
                    continue
                current = self._apply_sequence_len_effects(
                    container_expr, member_container, current
                )
                current = self._apply_sequence_getitem_effects(
                    container_expr,
                    member_container,
                    index_expr,
                    index,
                    current,
                )
                continue
            iterator = self._iterator_protocol_iter_value(member_container, container_type)
            if iterator is None:
                continue
            if stop_iteration_only:
                branch = TypeEnv.unreachable()
                if self._iterator_iter_may_raise_stop_iteration(
                    member_container, container_type, current
                ):
                    branch = branch.join(
                        self._apply_iterator_iter_effects(
                            container_expr,
                            member_container,
                            current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                iter_current = self._apply_iterator_iter_effects(
                    container_expr, member_container, current
                )
                if self._iterator_next_may_raise_stop_iteration(iterator, iter_current):
                    branch = branch.join(
                        self._apply_iterator_next_effects(
                            container_expr,
                            iterator,
                            iter_current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                if branch.reachable:
                    current = branch
                continue
            current = self._apply_iterator_iter_effects(container_expr, member_container, current)
            current = self._apply_iterator_next_effects(container_expr, iterator, current)
        return current

    def _apply_static_iterator_membership_cursor_effects(
        self: _BinaryEffectsHost,
        item: AbstractValue,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv | None:
        if not self._can_rewrite_static_iterator_cursor(iterator):
            return None
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            if entries is None:
                entries = self._dynamic_entries_from_sized_iterable(iterator, "membership iterator")
                if entries is None:
                    return None
            else:
                prefix_mode = True
        plans = self._lazy_iterator_static_membership_consumption_plans(item, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            updated = (
                self._replace_iter_prefix_value(iterator, remaining)
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=self._values_local_ref_targets(remaining),
                    contained_object_ids=self._values_contained_object_ids(remaining),
                )
            )
            branch = branch.join(
                self._assign_static_iterator_expr(iterator_expr, updated, env),
                max_members=self.max_variant_members,
            )
        return branch if branch.reachable else env
