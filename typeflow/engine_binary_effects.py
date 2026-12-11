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
    """Minimal host collaboration contract required for binary/membership effect analysis."""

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
    _dynamic_entries_from_sized_iterable: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _lazy_iterator_static_membership_consumption_plans: Callable[
        ..., tuple[tuple[int, bool], ...]
    ]
    _replace_iter_prefix_value: Callable[..., AbstractValue]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]
    _assign_static_iterator_expr: Callable[..., TypeEnv]
    _infer_class_binop_overload: Callable[..., AbstractValue | None]
    _infer_class_reflected_binop_overload: Callable[..., AbstractValue | None]
    _apply_binop_effects: Callable[..., TypeEnv]
    _apply_membership_effects: Callable[..., TypeEnv]
    _apply_static_iterator_membership_cursor_effects: Callable[..., TypeEnv | None]


def _apply_protocol_membership_effects(
    host: _BinaryEffectsHost,
    container_expr: Expr,
    member_container: AbstractValue,
    container_type: TypeKey,
    current: TypeEnv,
    *,
    stop_iteration_only: bool,
) -> TypeEnv | None:
    """Apply membership effects of the sequence/iterator protocol."""

    # Cross-concern host contract.
    sequence_protocol_element_type_set = host._sequence_protocol_element_type_set  # pyright: ignore[reportPrivateUsage]
    # Cross-concern host contract.
    sequence_len_may_raise_stop_iteration = host._sequence_len_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    # Cross-concern host contract.
    apply_sequence_len_effects = host._apply_sequence_len_effects  # pyright: ignore[reportPrivateUsage]
    # Cross-concern host contract.
    sequence_getitem_may_raise_stop_iteration = (
        # Cross-concern host contract.
        host._sequence_getitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    )
    # Cross-concern host contract.
    apply_sequence_getitem_effects = host._apply_sequence_getitem_effects  # pyright: ignore[reportPrivateUsage]
    # Cross-concern host contract.
    iterator_protocol_iter_value = host._iterator_protocol_iter_value  # pyright: ignore[reportPrivateUsage]
    # Cross-concern host contract.
    iterator_iter_may_raise_stop_iteration = (
        # Cross-concern host contract.
        host._iterator_iter_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    )
    # Cross-concern host contract.
    apply_iterator_iter_effects = host._apply_iterator_iter_effects  # pyright: ignore[reportPrivateUsage]
    # Cross-concern host contract.
    iterator_next_may_raise_stop_iteration = (
        # Cross-concern host contract.
        host._iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    )
    # Cross-concern host contract.
    apply_iterator_next_effects = host._apply_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
    if sequence_protocol_element_type_set(member_container, container_type) is not None:
        index = AbstractValue.of_type("int64", origin="membership sequence index")
        index_expr = Literal(0)
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            if sequence_len_may_raise_stop_iteration(member_container, current):
                branch = branch.join(
                    apply_sequence_len_effects(
                        container_expr,
                        member_container,
                        current,
                        stop_iteration_only=True,
                    ),
                    max_members=host.max_variant_members,
                )
            len_current = apply_sequence_len_effects(
                container_expr, member_container, current
            )
            if sequence_getitem_may_raise_stop_iteration(
                member_container, index, len_current
            ):
                branch = branch.join(
                    apply_sequence_getitem_effects(
                        container_expr,
                        member_container,
                        index_expr,
                        index,
                        len_current,
                        stop_iteration_only=True,
                    ),
                    max_members=host.max_variant_members,
                )
            return branch if branch.reachable else current
        current = apply_sequence_len_effects(container_expr, member_container, current)
        return apply_sequence_getitem_effects(
            container_expr,
            member_container,
            index_expr,
            index,
            current,
        )

    iterator = iterator_protocol_iter_value(member_container, container_type)
    if iterator is None:
        return None
    if stop_iteration_only:
        branch = TypeEnv.unreachable()
        if iterator_iter_may_raise_stop_iteration(
            member_container, container_type, current
        ):
            branch = branch.join(
                apply_iterator_iter_effects(
                    container_expr,
                    member_container,
                    current,
                    stop_iteration_only=True,
                ),
                max_members=host.max_variant_members,
            )
        iter_current = apply_iterator_iter_effects(
            container_expr, member_container, current
        )
        if iterator_next_may_raise_stop_iteration(iterator, iter_current):
            branch = branch.join(
                apply_iterator_next_effects(
                    container_expr,
                    iterator,
                    iter_current,
                    stop_iteration_only=True,
                ),
                max_members=host.max_variant_members,
            )
        return branch if branch.reachable else current
    current = apply_iterator_iter_effects(container_expr, member_container, current)
    return apply_iterator_next_effects(container_expr, iterator, current)


class BinaryEffects:
    """Handle binary overload, membership, and iterator cursor effects."""

    def _infer_class_binop_overload(
        self: _BinaryEffectsHost,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        dispatch_classes_for_type = (
            # Cross-concern host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-concern host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-concern host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-concern host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-concern host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        method_names = operator_method_names(op)
        if not method_names:
            return None
        receiver = left.with_type_set(
            TypeSet.of(left_type), origin=f"operator {op} receiver"
        )
        argument = right.with_type_set(
            TypeSet.of(right_type), origin=f"operator {op} argument"
        )
        result = AbstractValue.bottom()
        matched = False
        for class_def in dispatch_classes_for_type(left_type):
            for method_name in method_names:
                methods = lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = narrow_args_for_params(
                        method, [receiver, argument], allow_owned_to_ref=True
                    )
                    if narrowed is None:
                        continue
                    matched = True
                    value = solve_method_summary(
                        class_def, method, narrowed[0], narrowed[1:]
                    )
                    if op in {
                        "==",
                        "!=",
                        "<",
                        "<=",
                        ">",
                        ">=",
                    } and not type_set_assignable_to(value.type_set, "bool"):
                        raise TypeFlowError(
                            f"operator '{op}' method '{method_name}' must return "
                            + f"bool, got {value.type_set.to_storage_type()}"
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
        dispatch_classes_for_type = (
            # Cross-concern host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-concern host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-concern host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-concern host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-concern host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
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
        for class_def in dispatch_classes_for_type(right_type):
            for method_name in method_names:
                methods = lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = narrow_args_for_params(
                        method, [receiver, argument], allow_owned_to_ref=True
                    )
                    if narrowed is None:
                        continue
                    matched = True
                    value = solve_method_summary(
                        class_def, method, narrowed[0], narrowed[1:]
                    )
                    if op in {
                        "==",
                        "!=",
                        "<",
                        "<=",
                        ">",
                        ">=",
                    } and not type_set_assignable_to(value.type_set, "bool"):
                        raise TypeFlowError(
                            f"operator '{op}' method '{method_name}' must return "
                            + f"bool, got {value.type_set.to_storage_type()}"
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
        apply_membership_effects = (
            # Cross-concern host contract.
            self._apply_membership_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_unknown_external_call_effects = (
            # Cross-concern host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        binop_candidate_types = (
            # Cross-concern host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        binop_result_type = (
            # Cross-concern host contract.
            self._binop_result_type  # pyright: ignore[reportPrivateUsage]
        )
        apply_class_operator_method_effects = (
            # Cross-concern host contract.
            self._apply_class_operator_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        if op in {"is", "is not"}:
            return env
        if op in {"in", "not in"}:
            return apply_membership_effects(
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
            return apply_unknown_external_call_effects(
                (left_expr, right_expr), [left, right], env
            )
        current = TypeEnv.unreachable()
        matched = False
        for left_type in left.type_set.members:
            for expanded_left_type in binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in binop_candidate_types(right_type):
                        primitive = binop_result_type(
                            op, expanded_left_type, expanded_right_type
                        )
                        if primitive is not None:
                            if not stop_iteration_only:
                                current = current.join(
                                    env, max_members=self.max_variant_members
                                )
                                matched = True
                            continue
                        branch = apply_class_operator_method_effects(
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
                            current = current.join(
                                branch, max_members=self.max_variant_members
                            )
                            matched = True
                            continue
                        branch = apply_class_operator_method_effects(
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
                            current = current.join(
                                branch, max_members=self.max_variant_members
                            )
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
        apply_lazy_iterator_membership_effects = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_membership_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_static_iterator_cursor_effects = (
            # Cross-concern host contract.
            self._apply_static_iterator_membership_cursor_effects  # pyright: ignore[reportPrivateUsage]
        )
        is_builtin_iterable_type = (
            # Cross-concern host contract.
            self._is_builtin_iterable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-concern host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-concern host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_membership_effects = (
            # Cross-concern host contract.
            self._apply_membership_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_unknown_external_call_effects = (
            # Cross-concern host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        if item.type_set.is_top or container.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            current = env.invalidate_value_fields(container, preserve_possible=True)
            return apply_unknown_external_call_effects(
                (item_expr, container_expr), [item, container], current
            )
        current = env
        for container_type in container.type_set.members:
            member_container = container.with_type_set(
                TypeSet.of(container_type), origin="membership container"
            )
            if member_container.lazy_iterator_effects:
                current = apply_lazy_iterator_membership_effects(
                    item,
                    container_expr,
                    member_container,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            if is_builtin_iterable_type(container_type):
                if container_type.kind == TypeKind.ITER and not stop_iteration_only:
                    cursor = apply_static_iterator_cursor_effects(
                        item,
                        container_expr,
                        member_container,
                        current,
                    )
                    if cursor is not None:
                        current = cursor
                continue
            if is_ref_like_type(container_type):
                inner = read_ref_like_value(member_container)
                current = apply_membership_effects(
                    item_expr,
                    item,
                    container_expr,
                    inner,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            protocol_current = _apply_protocol_membership_effects(
                self,
                container_expr,
                member_container,
                container_type,
                current,
                stop_iteration_only=stop_iteration_only,
            )
            if protocol_current is None:
                continue
            current = protocol_current
        return current

    def _apply_static_iterator_membership_cursor_effects(
        self: _BinaryEffectsHost,
        item: AbstractValue,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv | None:
        can_rewrite_static_iterator_cursor = (
            # Cross-concern host contract.
            self._can_rewrite_static_iterator_cursor  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_entries = (
            # Cross-concern host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_prefix_entries = (
            # Cross-concern host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_entries_from_sized_iterable = (
            # Cross-concern host contract.
            self._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        lazy_iterator_plans = (
            # Cross-concern host contract.
            self._lazy_iterator_static_membership_consumption_plans  # pyright: ignore[reportPrivateUsage]
        )
        replace_iter_prefix_value = (
            # Cross-concern host contract.
            self._replace_iter_prefix_value  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-concern host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-concern host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        assign_static_iterator_expr = (
            # Cross-concern host contract.
            self._assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        if not can_rewrite_static_iterator_cursor(iterator):
            return None
        entries = static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = static_iter_prefix_entries(iterator)
            if entries is None:
                entries = dynamic_entries_from_sized_iterable(
                    iterator, "membership iterator"
                )
                if entries is None:
                    return None
            else:
                prefix_mode = True
        plans = lazy_iterator_plans(item, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            updated = (
                replace_iter_prefix_value(iterator, remaining)
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=values_local_ref_targets(remaining),
                    contained_object_ids=values_contained_object_ids(remaining),
                )
            )
            branch = branch.join(
                assign_static_iterator_expr(iterator_expr, updated, env),
                max_members=self.max_variant_members,
            )
        return branch if branch.reachable else env
