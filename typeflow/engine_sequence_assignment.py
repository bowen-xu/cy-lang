"""TypeFlow sequence assignment and lvalue responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

__all__ = ["SequenceAssignment"]

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionSummary,
)
from typeflow.model import (
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
)
from typeflow.policy import TypeFlowPolicy


class _SequenceAssignmentHost(Protocol):
    """Minimal host contract required for sequence assignment and mapped summary write-back."""

    policy: TypeFlowPolicy
    _summaries: dict[FunctionKey, FunctionSummary]

    _is_builtin_indexable_type: Callable[[object], bool]
    _is_ref_like_type: Callable[[object], bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _value_may_support_index_access: Callable[..., bool]
    _dispatch_classes_for_type: Callable[[object], tuple[ClassDef, ...]]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _prepare_method_call: Callable[
        ...,
        tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None,
    ]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _apply_prepared_protocol_method_effects: Callable[..., TypeEnv]
    _arg_storage_signature: Callable[[list[AbstractValue]], tuple[str, ...]]
    _solve_prepared_method_summary: Callable[..., AbstractValue]
    _materialize_summary_return: Callable[..., AbstractValue]
    _writable_ref_value_type_set: Callable[..., TypeSet | None]
    _assign_known_ref_value: Callable[..., TypeEnv]
    _assign_field_value: Callable[..., TypeEnv]
    _assign_index_value: Callable[..., TypeEnv]
    infer_expr: Callable[..., AbstractValue]
    _clear_static_container_facts: Callable[..., TypeEnv]
    _check_assignable: Callable[..., None]
    _assign_ref_value: Callable[..., TypeEnv]

    def _sequence_setitem_may_raise_stop_iteration(
        self: _SequenceAssignmentHost,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv | None,
    ) -> bool: ...

    def _assign_sequence_getitem_ref_return(
        self: _SequenceAssignmentHost,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        value: AbstractValue,
        env: TypeEnv,
        *,
        materialization_site: str,
    ) -> TypeEnv: ...

    def _mapped_summary_lvalue_owner_expr(
        self: _SequenceAssignmentHost, owner: object, param_exprs: dict[str, Expr]
    ) -> Expr | None: ...

    def _apply_sequence_setitem_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _assign_mapped_summary_lvalue_target(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _mapped_summary_dynamic_index_value(
        self, marker: object, param_values: dict[str, AbstractValue]
    ) -> AbstractValue | None: ...

    def _assign_lvalue_expr_value(
        self, target: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv: ...


def _apply_protocol_setitem_effects(
    *,
    receiver_expr: Expr,
    receiver: AbstractValue,
    index_expr: Expr,
    index: AbstractValue,
    value_expr: Expr,
    value: AbstractValue,
    env: TypeEnv,
    dispatch_classes_for_type: Callable[[object], tuple[ClassDef, ...]],
    lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]],
    prepare_method_call: Callable[
        ...,
        tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None,
    ],
    apply_prepared_protocol_method_effects: Callable[..., TypeEnv],
    assign_sequence_getitem_ref_return: Callable[..., TypeEnv],
) -> TypeEnv:
    """Apply set/get item write-back effects for the user-defined sequence protocol."""

    current = env
    for receiver_type in receiver.type_set.members:
        receiver_value = receiver.with_type_set(
            TypeSet.of(receiver_type), origin="sequence __setitem__ receiver"
        )
        for class_def in dispatch_classes_for_type(receiver_type):
            matched_setitem = False
            for method in lookup_methods(class_def, "__setitem__"):
                prepared = prepare_method_call(
                    method,
                    receiver_value,
                    [index, value],
                    (index_expr, value_expr),
                    current,
                    class_def=class_def,
                )
                if prepared is None:
                    continue
                matched_setitem = True
                specialized, narrowed_receiver, narrowed_tail = prepared
                current = apply_prepared_protocol_method_effects(
                    class_def,
                    specialized,
                    [narrowed_receiver, *narrowed_tail],
                    (receiver_expr, index_expr, value_expr),
                    current,
                    materialization_site=(
                        f"setitem:{id(receiver_expr)}:{id(index_expr)}:{id(value_expr)}"
                    ),
                )
            if matched_setitem:
                continue
            for method in lookup_methods(class_def, "__getitem__"):
                prepared = prepare_method_call(
                    method,
                    receiver_value,
                    [index],
                    (index_expr,),
                    current,
                    class_def=class_def,
                )
                if prepared is None:
                    continue
                specialized, narrowed_receiver, narrowed_tail = prepared
                call_args = [narrowed_receiver, *narrowed_tail]
                call_exprs = (receiver_expr, index_expr)
                current = apply_prepared_protocol_method_effects(
                    class_def,
                    specialized,
                    call_args,
                    call_exprs,
                    current,
                    materialization_site=(
                        f"getitem:setitem:{id(receiver_expr)}:{id(index_expr)}"
                    ),
                )
                current = assign_sequence_getitem_ref_return(
                    class_def,
                    specialized,
                    call_args,
                    call_exprs,
                    value,
                    current,
                    materialization_site=(
                        f"getitem:setitem:{id(receiver_expr)}:{id(index_expr)}"
                    ),
                )
    return current


class SequenceAssignment:
    """Handle sequence get/set item, mapped summary, and lvalue writes."""

    def _sequence_setitem_may_raise_stop_iteration(
        self: _SequenceAssignmentHost,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        is_builtin_indexable_type = (
            # Cross-responsibility host contract.
            self._is_builtin_indexable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        sequence_setitem_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._sequence_setitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        value_may_support_index_access = (
            # Cross-responsibility host contract.
            self._value_may_support_index_access  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method_call = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            return True
        current = env or TypeEnv()
        saw_applicable = False
        for receiver_type in receiver.type_set.members:
            if is_builtin_indexable_type(receiver_type):
                saw_applicable = True
                continue
            if is_ref_like_type(receiver_type):
                inner = read_ref_like_value(
                    receiver.with_type_set(
                        TypeSet.of(receiver_type),
                        origin="sequence __setitem__ ref receiver",
                    )
                )
                inner_result = sequence_setitem_may_raise_stop_iteration(
                    inner, index, value, env
                )
                saw_applicable = (
                    saw_applicable
                    or inner_result
                    or value_may_support_index_access(inner)
                )
                if inner_result:
                    return True
                continue
            receiver_value = receiver.with_type_set(
                TypeSet.of(receiver_type), origin="sequence __setitem__ receiver"
            )
            for class_def in dispatch_classes_for_type(receiver_type):
                for method in lookup_methods(class_def, "__setitem__"):
                    prepared = prepare_method_call(
                        method,
                        receiver_value,
                        [index, value],
                        None,
                        current,
                        class_def=class_def,
                    )
                    if prepared is None:
                        continue
                    specialized, _, _ = prepared
                    saw_applicable = True
                    if function_may_raise_stop_iteration(specialized):
                        return True
                for method in lookup_methods(class_def, "__getitem__"):
                    prepared = prepare_method_call(
                        method,
                        receiver_value,
                        [index],
                        None,
                        current,
                        class_def=class_def,
                    )
                    if prepared is None:
                        continue
                    saw_applicable = True
                    specialized, _, _ = prepared
                    if function_may_raise_stop_iteration(specialized):
                        return True
        return env is None and not saw_applicable

    def _apply_sequence_setitem_effects(
        self: _SequenceAssignmentHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index_expr: Expr,
        index: AbstractValue,
        value_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        apply_unknown_external_call_effects = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        is_builtin_indexable_type = (
            # Cross-responsibility host contract.
            self._is_builtin_indexable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_sequence_setitem_effects = (
            # Cross-responsibility host contract.
            self._apply_sequence_setitem_effects  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method_call = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        apply_prepared_protocol_method_effects = (
            # Cross-responsibility host contract.
            self._apply_prepared_protocol_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        assign_sequence_getitem_ref_return = (
            # Cross-responsibility host contract.
            self._assign_sequence_getitem_ref_return  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                current = apply_unknown_external_call_effects(
                    (index_expr, value_expr), [index, value], current
                )
            return current
        current = env
        for receiver_type in receiver.type_set.members:
            if is_builtin_indexable_type(receiver_type):
                continue
            if is_ref_like_type(receiver_type):
                inner = read_ref_like_value(
                    receiver.with_type_set(
                        TypeSet.of(receiver_type),
                        origin="sequence __setitem__ ref receiver",
                    )
                )
                current = apply_sequence_setitem_effects(
                    receiver_expr, inner, index_expr, index, value_expr, value, current
                )
                continue
            current = _apply_protocol_setitem_effects(
                receiver_expr=receiver_expr,
                receiver=receiver,
                index_expr=index_expr,
                index=index,
                value_expr=value_expr,
                value=value,
                env=current,
                dispatch_classes_for_type=dispatch_classes_for_type,
                lookup_methods=lookup_methods,
                prepare_method_call=prepare_method_call,
                apply_prepared_protocol_method_effects=apply_prepared_protocol_method_effects,
                assign_sequence_getitem_ref_return=assign_sequence_getitem_ref_return,
            )
        return current

    def _assign_sequence_getitem_ref_return(
        self: _SequenceAssignmentHost,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        value: AbstractValue,
        env: TypeEnv,
        *,
        materialization_site: str,
    ) -> TypeEnv:
        arg_storage_signature = (
            # Cross-responsibility host contract.
            self._arg_storage_signature  # pyright: ignore[reportPrivateUsage]
        )
        solve_prepared_method_summary = (
            # Cross-responsibility host contract.
            self._solve_prepared_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        materialize_summary_return = (
            # Cross-responsibility host contract.
            self._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
        )
        writable_ref_value_type_set = (
            # Cross-responsibility host contract.
            self._writable_ref_value_type_set  # pyright: ignore[reportPrivateUsage]
        )
        assign_lvalue_expr_value = (
            # Cross-responsibility host contract.
            self._assign_lvalue_expr_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_mapped_summary_lvalue_target = (
            # Cross-responsibility host contract.
            self._assign_mapped_summary_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        assign_known_ref_value = (
            # Cross-responsibility host contract.
            self._assign_known_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        key = FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=arg_storage_signature(call_args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )
        summary = summaries.get(key)
        if summary is None:
            _ = solve_prepared_method_summary(class_def, method, call_args)
            summary = summaries.get(key)
        if summary is None:
            return env
        ref_value = materialize_summary_return(
            summary.return_value,
            key,
            call_args,
            materialization_site=materialization_site,
        )
        if writable_ref_value_type_set(ref_value) is None:
            return env
        current = env
        handled = False
        param_exprs = {
            param.name: arg_exprs[index]
            for index, param in enumerate(method.params[: len(arg_exprs)])
        }
        param_values = {
            param.name: call_args[index]
            for index, param in enumerate(method.params[: len(call_args)])
        }
        for target in sorted(summary.return_value.ref_targets):
            target_expr = param_exprs.get(target)
            if target_expr is None:
                continue
            current = assign_lvalue_expr_value(target_expr, value, current)
            handled = True
        for target in sorted(summary.return_value.lvalue_targets, key=repr):
            next_env = assign_mapped_summary_lvalue_target(
                target, param_exprs, param_values, value, current
            )
            if next_env is current:
                continue
            current = next_env
            handled = True
        if handled:
            return current
        return assign_known_ref_value(ref_value, None, value, current)

    def _assign_mapped_summary_lvalue_target(
        self: _SequenceAssignmentHost,
        target: tuple[object, ...],
        param_exprs: dict[str, Expr],
        param_values: dict[str, AbstractValue],
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        mapped_summary_lvalue_owner_expr = (
            # Cross-responsibility host contract.
            self._mapped_summary_lvalue_owner_expr  # pyright: ignore[reportPrivateUsage]
        )
        assign_field_value = (
            # Cross-responsibility host contract.
            self._assign_field_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_index_value = (
            # Cross-responsibility host contract.
            self._assign_index_value  # pyright: ignore[reportPrivateUsage]
        )
        mapped_summary_dynamic_index_value = (
            # Cross-responsibility host contract.
            self._mapped_summary_dynamic_index_value  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        target_items = target
        if not target_items:
            return env
        kind = target_items[0] if isinstance(target_items[0], str) else None
        if (
            kind == "field"
            and len(target_items) == 3
            and isinstance(target_items[2], str)
        ):
            receiver_expr = mapped_summary_lvalue_owner_expr(
                target_items[1], param_exprs
            )
            return (
                assign_field_value(receiver_expr, target_items[2], value, env)
                if receiver_expr is not None
                else env
            )
        if kind == "index" and len(target_items) == 3:
            receiver_expr = mapped_summary_lvalue_owner_expr(
                target_items[1], param_exprs
            )
            if receiver_expr is None:
                return env
            return assign_index_value(
                receiver_expr,
                Literal(target_items[2]),
                value,
                env,
                allow_tuple_index_assignment=True,
            )
        if kind == "index_dynamic" and len(target_items) in {2, 3}:
            receiver_expr = mapped_summary_lvalue_owner_expr(
                target_items[1], param_exprs
            )
            if receiver_expr is None:
                return env
            if len(target_items) == 3:
                index_value = mapped_summary_dynamic_index_value(
                    target_items[2], param_values
                )
                if index_value is not None:
                    return assign_index_value(
                        receiver_expr,
                        Literal(index_value.const_value),
                        value,
                        env,
                        allow_tuple_index_assignment=True,
                    )
            receiver = self.infer_expr(receiver_expr, env)
            current = env.invalidate_value_fields(receiver)
            return clear_static_container_facts(
                receiver_expr, receiver, current, extra_values=(value,)
            )
        return env

    def _mapped_summary_dynamic_index_value(
        self: _SequenceAssignmentHost,
        marker: object,
        param_values: dict[str, AbstractValue],
    ) -> AbstractValue | None:
        if isinstance(marker, Name):
            value = param_values.get(marker.name)
            if value is None or value.const_value is UNKNOWN_CONST:
                return None
            try:
                _ = hash(value.const_value)
            except TypeError:
                return None
            return value
        if isinstance(marker, Literal):
            try:
                _ = hash(marker.value)
            except TypeError:
                return None
            return AbstractValue.of_type(
                literal_type(marker.value),
                const_value=marker.value,
                origin="summary dynamic index",
            )
        return None

    def _mapped_summary_lvalue_owner_expr(
        self: _SequenceAssignmentHost, owner: object, param_exprs: dict[str, Expr]
    ) -> Expr | None:
        mapped_summary_lvalue_owner_expr = (
            # Cross-responsibility host contract.
            self._mapped_summary_lvalue_owner_expr  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(owner, str):
            return param_exprs.get(owner)
        if not isinstance(owner, tuple) or not owner:
            return None
        owner_items = cast(tuple[object, ...], owner)
        kind = owner_items[0] if isinstance(owner_items[0], str) else None
        if (
            kind == "field"
            and len(owner_items) == 3
            and isinstance(owner_items[2], str)
        ):
            receiver = mapped_summary_lvalue_owner_expr(owner_items[1], param_exprs)
            return (
                FieldAccess(receiver, owner_items[2]) if receiver is not None else None
            )
        if kind == "index" and len(owner_items) == 3:
            receiver = mapped_summary_lvalue_owner_expr(owner_items[1], param_exprs)
            return (
                IndexAccess(receiver, Literal(owner_items[2]))
                if receiver is not None
                else None
            )
        return None

    def _assign_lvalue_expr_value(
        self: _SequenceAssignmentHost, target: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        assign_field_value = (
            # Cross-responsibility host contract.
            self._assign_field_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_index_value = (
            # Cross-responsibility host contract.
            self._assign_index_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_ref_value = (
            # Cross-responsibility host contract.
            self._assign_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(target, Name):
            existing = env.lookup(target.name)
            if existing is not None and existing.declared_type is not None:
                check_assignable(existing.declared_type, value)
            return env.assign(
                target.name,
                value,
                declared_type=existing.declared_type if existing else None,
                storage_type=existing.storage_type
                if existing
                else value.type_set.to_storage_type(),
                initialized=True,
            )
        if isinstance(target, FieldAccess):
            return assign_field_value(target.receiver, target.field_name, value, env)
        if isinstance(target, IndexAccess):
            return assign_index_value(
                target.receiver,
                target.index,
                value,
                env,
                allow_tuple_index_assignment=True,
            )
        if isinstance(target, Deref):
            return assign_ref_value(target.ref, value, env)
        return env
