"""TypeFlow sequence assignment and lvalue responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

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
    """sequence assignment 与 mapped summary 写回所需的最小宿主契约。"""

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

    def _apply_sequence_setitem_effects(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _assign_mapped_summary_lvalue_target(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _mapped_summary_dynamic_index_value(
        self, marker: object, param_values: dict[str, AbstractValue]
    ) -> AbstractValue | None: ...

    def _assign_lvalue_expr_value(
        self, target: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv: ...


class SequenceAssignment:
    """处理 sequence get/set item、mapped summary 和 lvalue 写入。"""

    def _sequence_setitem_may_raise_stop_iteration(
        self: _SequenceAssignmentHost,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        if receiver.type_set.is_top:
            return True
        current = env or TypeEnv()
        saw_applicable = False
        for receiver_type in receiver.type_set.members:
            if self._is_builtin_indexable_type(receiver_type):
                saw_applicable = True
                continue
            if self._is_ref_like_type(receiver_type):
                inner = self._read_ref_like_value(
                    receiver.with_type_set(
                        TypeSet.of(receiver_type),
                        origin="sequence __setitem__ ref receiver",
                    )
                )
                inner_result = self._sequence_setitem_may_raise_stop_iteration(
                    inner, index, value, env
                )
                saw_applicable = (
                    saw_applicable or inner_result or self._value_may_support_index_access(inner)
                )
                if inner_result:
                    return True
                continue
            receiver_value = receiver.with_type_set(
                TypeSet.of(receiver_type), origin="sequence __setitem__ receiver"
            )
            for class_def in self._dispatch_classes_for_type(receiver_type):
                for method in self._lookup_methods(class_def, "__setitem__"):
                    prepared = self._prepare_method_call(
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
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
                for method in self._lookup_methods(class_def, "__getitem__"):
                    prepared = self._prepare_method_call(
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
                    if self._function_may_raise_stop_iteration(specialized):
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
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                current = self._apply_unknown_external_call_effects(
                    (index_expr, value_expr), [index, value], current
                )
            return current
        current = env
        for receiver_type in receiver.type_set.members:
            if self._is_builtin_indexable_type(receiver_type):
                continue
            if self._is_ref_like_type(receiver_type):
                inner = self._read_ref_like_value(
                    receiver.with_type_set(
                        TypeSet.of(receiver_type),
                        origin="sequence __setitem__ ref receiver",
                    )
                )
                current = self._apply_sequence_setitem_effects(
                    receiver_expr, inner, index_expr, index, value_expr, value, current
                )
                continue
            receiver_value = receiver.with_type_set(
                TypeSet.of(receiver_type), origin="sequence __setitem__ receiver"
            )
            for class_def in self._dispatch_classes_for_type(receiver_type):
                matched_setitem = False
                for method in self._lookup_methods(class_def, "__setitem__"):
                    prepared = self._prepare_method_call(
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
                    current = self._apply_prepared_protocol_method_effects(
                        class_def,
                        specialized,
                        [narrowed_receiver, *narrowed_tail],
                        (receiver_expr, index_expr, value_expr),
                        current,
                        materialization_site=(
                            f"setitem:{id(receiver_expr)}:{id(index_expr)}:"
                            f"{id(value_expr)}"
                        ),
                    )
                if matched_setitem:
                    continue
                for method in self._lookup_methods(class_def, "__getitem__"):
                    prepared = self._prepare_method_call(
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
                    current = self._apply_prepared_protocol_method_effects(
                        class_def,
                        specialized,
                        call_args,
                        call_exprs,
                        current,
                        materialization_site=(
                            f"getitem:setitem:{id(receiver_expr)}:{id(index_expr)}"
                        ),
                    )
                    current = self._assign_sequence_getitem_ref_return(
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
        key = FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=self._arg_storage_signature(call_args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )
        summary = self._summaries.get(key)
        if summary is None:
            self._solve_prepared_method_summary(class_def, method, call_args)
            summary = self._summaries.get(key)
        if summary is None:
            return env
        ref_value = self._materialize_summary_return(
            summary.return_value,
            key,
            call_args,
            materialization_site=materialization_site,
        )
        if self._writable_ref_value_type_set(ref_value) is None:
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
            current = self._assign_lvalue_expr_value(target_expr, value, current)
            handled = True
        for target in sorted(summary.return_value.lvalue_targets, key=repr):
            next_env = self._assign_mapped_summary_lvalue_target(
                target, param_exprs, param_values, value, current
            )
            if next_env is current:
                continue
            current = next_env
            handled = True
        if handled:
            return current
        return self._assign_known_ref_value(ref_value, None, value, current)

    def _assign_mapped_summary_lvalue_target(
        self: _SequenceAssignmentHost,
        target: tuple[object, ...],
        param_exprs: dict[str, Expr],
        param_values: dict[str, AbstractValue],
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not target:
            return env
        kind = target[0]
        if kind == "field" and len(target) == 3 and isinstance(target[2], str):
            receiver_expr = self._mapped_summary_lvalue_owner_expr(target[1], param_exprs)
            return (
                self._assign_field_value(receiver_expr, target[2], value, env)
                if receiver_expr is not None
                else env
            )
        if kind == "index" and len(target) == 3:
            receiver_expr = self._mapped_summary_lvalue_owner_expr(target[1], param_exprs)
            if receiver_expr is None:
                return env
            return self._assign_index_value(
                receiver_expr,
                Literal(target[2]),
                value,
                env,
                allow_tuple_index_assignment=True,
            )
        if kind == "index_dynamic" and len(target) in {2, 3}:
            receiver_expr = self._mapped_summary_lvalue_owner_expr(target[1], param_exprs)
            if receiver_expr is None:
                return env
            if len(target) == 3:
                index_value = self._mapped_summary_dynamic_index_value(target[2], param_values)
                if index_value is not None:
                    return self._assign_index_value(
                        receiver_expr,
                        Literal(index_value.const_value),
                        value,
                        env,
                        allow_tuple_index_assignment=True,
                    )
            receiver = self.infer_expr(receiver_expr, env)
            current = env.invalidate_value_fields(receiver)
            return self._clear_static_container_facts(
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
                hash(value.const_value)
            except TypeError:
                return None
            return value
        if isinstance(marker, Literal):
            try:
                hash(marker.value)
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
        if isinstance(owner, str):
            return param_exprs.get(owner)
        if not isinstance(owner, tuple) or not owner:
            return None
        kind = owner[0]
        if kind == "field" and len(owner) == 3 and isinstance(owner[2], str):
            receiver = self._mapped_summary_lvalue_owner_expr(owner[1], param_exprs)
            return FieldAccess(receiver, owner[2]) if receiver is not None else None
        if kind == "index" and len(owner) == 3:
            receiver = self._mapped_summary_lvalue_owner_expr(owner[1], param_exprs)
            return IndexAccess(receiver, Literal(owner[2])) if receiver is not None else None
        return None

    def _assign_lvalue_expr_value(
        self: _SequenceAssignmentHost, target: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        if isinstance(target, Name):
            existing = env.lookup(target.name)
            if existing is not None and existing.declared_type is not None:
                self._check_assignable(existing.declared_type, value)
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
            return self._assign_field_value(target.receiver, target.field_name, value, env)
        if isinstance(target, IndexAccess):
            return self._assign_index_value(
                target.receiver,
                target.index,
                value,
                env,
                allow_tuple_index_assignment=True,
            )
        if isinstance(target, Deref):
            return self._assign_ref_value(target.ref, value, env)
        return env
