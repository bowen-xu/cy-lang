"""TypeFlow field assignment responsibilities."""

from __future__ import annotations

__all__ = ["FieldAssignment"]

from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_helpers import (
    dynamic_dict_key_marker,
    is_static_dict_key,
    normalize_static_dict_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.lvalue_analysis import lvalue_expression_root_name
from typeflow.model import (
    Expr,
    FieldAccess,
    IndexAccess,
    IndexAssign,
    Name,
    SliceExpr,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
)


class _FieldAssignmentHost(Protocol):
    """Minimal host collaboration contract required for field and index write analysis."""

    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _infer_expr_for_statement: Callable[[Expr, TypeEnv], tuple[AbstractValue, TypeEnv]]
    _infer_expr_for_statement_with_expected: Callable[
        [Expr, TypeEnv, str | None], tuple[AbstractValue, TypeEnv]
    ]
    _field_storage_type: Callable[..., str]
    _check_assignable: Callable[[str, AbstractValue], None]
    _record_param_mutation: Callable[[str], None]
    _record_param_index_field_write_fact: Callable[..., TypeEnv]
    _index_lvalue_target: Callable[..., str | tuple[object, ...] | None]
    _is_slice_value: Callable[[AbstractValue], bool]
    _check_int_index: Callable[[AbstractValue, str], None]
    _single_container_element_storage: Callable[..., str | None]
    _annotation_members: Callable[[str | None], tuple[TypeKey, ...]]
    _dict_receiver_key_value_types: Callable[..., tuple[TypeKey, TypeKey]]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]
    _static_slice_step_is_zero: Callable[[SliceExpr], bool]
    _check_index_assignable: Callable[..., None]
    _apply_sequence_setitem_effects: Callable[..., TypeEnv]
    _receiver_has_kind: Callable[[AbstractValue, TypeKind], bool]
    _apply_iterable_consumption_effects: Callable[..., TypeEnv]
    _record_param_index_write_fact: Callable[..., TypeEnv]
    _replace_static_container_facts: Callable[..., TypeEnv]
    _clear_static_container_facts: Callable[..., TypeEnv]
    _static_list_slice_assignment: Callable[..., tuple[AbstractValue, ...] | None]
    _static_list_prefix_entries: Callable[
        [AbstractValue], tuple[AbstractValue, ...] | None
    ]
    _static_list_prefix_slice_assignment: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _list_prefix_const_preserving_tail: Callable[..., object | None]
    _list_prefix_tail_slice_assignment_preserves_prefix: Callable[..., bool]
    _list_prefix_slice_assignment_safe_prefix_entries: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _value_has_type_kind: Callable[[AbstractValue, TypeKind], bool]
    _static_tuple_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _tuple_const_from_values: Callable[[Iterable[AbstractValue]], object]
    _tuple_runtime_const: Callable[[AbstractValue], object]
    _static_list_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_dict_entries: Callable[..., tuple[tuple[object, AbstractValue], ...] | None]
    _static_dict_dynamic_key_cannot_match: Callable[..., bool]
    _field_assignment_storage_type: Callable[..., str]
    _field_assignment_root_name: Callable[[Expr], str | None]
    _lvalue_owner_target_for_expr: Callable[..., str | tuple[object, ...] | None]
    _index_assignment_expected_value_annotation: Callable[..., str | None]
    _index_assignment_check_receiver: Callable[..., AbstractValue]
    _assign_index_value_with_values: Callable[..., TypeEnv]
    _update_static_index_fact: Callable[..., TypeEnv]
    _update_static_slice_index_fact: Callable[..., TypeEnv]
    _update_static_tuple_index_fact: Callable[..., TypeEnv | None]


class FieldAssignment:
    """Handle field lvalues, owner targets, and field storage validation."""

    def _update_static_slice_index_fact(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        """Apply static container fact updates for slice assignment."""
        static_list_slice_assignment = (
            # Cross-responsibility host contract.
            self._static_list_slice_assignment  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_slice_assignment = (
            # Cross-responsibility host contract.
            self._static_list_prefix_slice_assignment  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const_preserving_tail = (
            # Cross-responsibility host contract.
            self._list_prefix_const_preserving_tail  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_tail_slice_assignment_preserves_prefix = (
            # Cross-responsibility host contract.
            self._list_prefix_tail_slice_assignment_preserves_prefix  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_slice_assignment_safe_prefix_entries = (
            # Cross-responsibility host contract.
            self._list_prefix_slice_assignment_safe_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(index.const_value, SliceExpr):
            updated = static_list_slice_assignment(receiver, index.const_value, value)
            if updated is not None:
                return replace_static_container_facts(
                    receiver_expr, receiver, updated, env
                )
            prefix = static_list_prefix_entries(receiver)
            if prefix is not None:
                updated_prefix = static_list_prefix_slice_assignment(
                    prefix, index.const_value, value
                )
                if updated_prefix is not None:
                    return replace_static_container_facts(
                        receiver_expr,
                        receiver,
                        list_prefix_const_preserving_tail(receiver, updated_prefix),
                        env,
                    )
                if list_prefix_tail_slice_assignment_preserves_prefix(
                    prefix, index.const_value
                ):
                    return replace_static_container_facts(
                        receiver_expr,
                        receiver,
                        list_prefix_const_preserving_tail(receiver, prefix),
                        env,
                        extra_values=(value,),
                    )
                safe_prefix = list_prefix_slice_assignment_safe_prefix_entries(
                    prefix, index.const_value
                )
                if safe_prefix is not None:
                    return replace_static_container_facts(
                        receiver_expr,
                        receiver,
                        list_prefix_const_preserving_tail(receiver, safe_prefix),
                        env,
                        extra_values=(value,),
                    )
        return clear_static_container_facts(
            receiver_expr, receiver, env, extra_values=(value,)
        )

    def _update_static_tuple_index_fact(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Apply static fact updates for tuple index assignment."""
        value_has_type_kind = (
            # Cross-responsibility host contract.
            self._value_has_type_kind  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        tuple_const_from_values = (
            # Cross-responsibility host contract.
            self._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        if not value_has_type_kind(receiver, TypeKind.TUPLE):
            return None
        tuple_entries = static_tuple_entries(receiver)
        if tuple_entries is not None and isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(tuple_entries)
            if position < 0 or position >= len(tuple_entries):
                raise TypeFlowError(f"tuple index {index.const_value} is out of range")
            updated = list(tuple_entries)
            updated[position] = value
            return replace_static_container_facts(
                receiver_expr, receiver, tuple_const_from_values(updated), env
            )
        tuple_const = tuple_runtime_const(receiver)
        if not isinstance(tuple_const, tuple) or not isinstance(index.const_value, int):
            return None
        tuple_const_items = cast(tuple[object, ...], tuple_const)
        position = index.const_value
        if position < 0:
            position += len(tuple_const_items)
        if position < 0 or position >= len(tuple_const_items):
            raise TypeFlowError(f"tuple index {index.const_value} is out of range")
        if value.const_value is not UNKNOWN_CONST:
            updated_const_items = list(tuple_const_items)
            updated_const_items[position] = value.const_value
            return replace_static_container_facts(
                receiver_expr, receiver, tuple(updated_const_items), env
            )
        updated_entries = [
            AbstractValue.of_type(
                literal_type(item), const_value=item, origin="tuple index"
            )
            for item in tuple_const_items
        ]
        updated_entries[position] = value
        return replace_static_container_facts(
            receiver_expr,
            receiver,
            tuple_const_from_values(updated_entries),
            env,
        )

    def _assign_field_value_with_receiver(
        self: _FieldAssignmentHost,
        receiver: Expr,
        receiver_value: AbstractValue,
        field_name: str,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        field_assignment_storage_type = (
            # Cross-responsibility host contract.
            self._field_assignment_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        field_assignment_root_name = (
            # Cross-responsibility host contract.
            self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage]
        )
        record_param_mutation = (
            # Cross-responsibility host contract.
            self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        )
        record_param_index_field_write_fact = (
            # Cross-responsibility host contract.
            self._record_param_index_field_write_fact  # pyright: ignore[reportPrivateUsage]
        )
        storage_type = field_assignment_storage_type(receiver_value, field_name, value)
        check_assignable(storage_type, value)
        root_name = field_assignment_root_name(receiver)
        if root_name is not None:
            record_param_mutation(root_name)
        stored = AbstractValue.from_type_set(
            value.type_set,
            storage_type=storage_type,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            param_ref_targets=value.param_ref_targets,
            callable_ids=value.callable_ids,
            origin=f"field {field_name}",
        )
        if value.const_value is not UNKNOWN_CONST:
            stored = replace(stored, const_value=value.const_value)
        env = record_param_index_field_write_fact(receiver, field_name, stored, env)
        if isinstance(receiver, Name):
            return env.with_field(receiver.name, field_name, stored)
        return env.with_value_field(receiver_value, field_name, stored)

    def _field_assignment_storage_type(
        self: _FieldAssignmentHost,
        receiver_value: AbstractValue,
        field_name: str,
        value: AbstractValue,
    ) -> str:
        field_storage_type = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        try:
            return field_storage_type(receiver_value, field_name)
        except TypeFlowError as exc:
            if "is not available for possible type(s)" not in str(exc):
                raise
            if value.storage_type is not None:
                return value.storage_type
            if not value.type_set.is_top and not value.type_set.is_bottom:
                return value.type_set.to_storage_type()
            raise

    def _field_assignment_root_name(
        self: _FieldAssignmentHost, receiver: Expr
    ) -> str | None:
        return lvalue_expression_root_name(receiver)

    def _field_path_expr(
        self: _FieldAssignmentHost, root: Expr, field_path: tuple[str, ...]
    ) -> Expr:
        current = root
        for field_name in field_path:
            current = FieldAccess(current, field_name)
        return current

    def _lvalue_owner_target_for_expr(
        self: _FieldAssignmentHost, expr: Expr, env: TypeEnv
    ) -> str | tuple[object, ...] | None:
        lvalue_owner_target_for_expr = (
            # Cross-responsibility host contract.
            self._lvalue_owner_target_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        index_lvalue_target = (
            # Cross-responsibility host contract.
            self._index_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, Name):
            return expr.name
        if isinstance(expr, FieldAccess):
            receiver = lvalue_owner_target_for_expr(expr.receiver, env)
            return (
                ("field", receiver, expr.field_name) if receiver is not None else None
            )
        if isinstance(expr, IndexAccess):
            receiver = lvalue_owner_target_for_expr(expr.receiver, env)
            if receiver is None:
                return None
            index = self.infer_expr(expr.index, env)
            return index_lvalue_target(receiver, index, expr.index)
        return None

    def _assign_index(
        self: _FieldAssignmentHost, stmt: IndexAssign, env: TypeEnv
    ) -> TypeEnv:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        index_assignment_expected_value_annotation = (
            # Cross-responsibility host contract.
            self._index_assignment_expected_value_annotation  # pyright: ignore[reportPrivateUsage]
        )
        index_assignment_check_receiver = (
            # Cross-responsibility host contract.
            self._index_assignment_check_receiver  # pyright: ignore[reportPrivateUsage]
        )
        assign_index_value_with_values = (
            # Cross-responsibility host contract.
            self._assign_index_value_with_values  # pyright: ignore[reportPrivateUsage]
        )
        receiver_value, env = infer_expr_for_statement(stmt.receiver, env)
        index_value, env = infer_expr_for_statement(stmt.index, env)
        expected = index_assignment_expected_value_annotation(
            index_assignment_check_receiver(stmt.receiver, receiver_value, env),
            index_value,
        )
        value, env = (
            infer_expr_for_statement_with_expected(stmt.value, env, expected)
            if expected is not None
            else infer_expr_for_statement(stmt.value, env)
        )
        return assign_index_value_with_values(
            stmt.receiver,
            receiver_value,
            stmt.index,
            index_value,
            stmt.value,
            value,
            env,
        )

    def _assign_index_value(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        index_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        allow_tuple_index_assignment: bool = False,
    ) -> TypeEnv:
        infer_expr = self.infer_expr
        assign_index_value_with_values = (
            # Cross-responsibility host contract.
            self._assign_index_value_with_values  # pyright: ignore[reportPrivateUsage]
        )
        receiver_value = infer_expr(receiver_expr, env)
        index_value = infer_expr(index_expr, env)
        return assign_index_value_with_values(
            receiver_expr,
            receiver_value,
            index_expr,
            index_value,
            None,
            value,
            env,
            allow_tuple_index_assignment=allow_tuple_index_assignment,
        )

    def _index_assignment_expected_value_annotation(
        self: _FieldAssignmentHost,
        receiver: AbstractValue,
        index: AbstractValue,
    ) -> str | None:
        is_slice_value = (
            # Cross-responsibility host contract.
            self._is_slice_value  # pyright: ignore[reportPrivateUsage]
        )
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        dict_receiver_key_value_types = (
            # Cross-responsibility host contract.
            self._dict_receiver_key_value_types  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top or is_slice_value(index):
            return None
        expected: list[TypeKey] = []
        for typ in receiver.type_set.members:
            if typ.kind in {TypeKind.LIST, TypeKind.ARRAY} and typ.args:
                check_int_index(index, f"{typ} index assignment")
                storage = single_container_element_storage(receiver, typ.kind)
                expected.extend(
                    annotation_members(storage)
                    if storage is not None
                    else (typ.args[0],)
                )
                continue
            if typ.kind == TypeKind.DICT and len(typ.args) == 2:
                key_type_key, value_type_key = dict_receiver_key_value_types(
                    receiver, typ
                )
                if not type_set_assignable_to(index.type_set, str(key_type_key)):
                    return None
                expected.append(value_type_key)
                continue
            return None
        if not expected:
            return None
        return TypeSet.from_iterable(expected).to_storage_type()

    def _assign_index_value_with_values(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        receiver_value: AbstractValue,
        index_expr: Expr,
        index_value: AbstractValue,
        value_expr: Expr | None,
        value: AbstractValue,
        env: TypeEnv,
        *,
        allow_tuple_index_assignment: bool = False,
    ) -> TypeEnv:
        static_slice_step_is_zero = (
            # Cross-responsibility host contract.
            self._static_slice_step_is_zero  # pyright: ignore[reportPrivateUsage]
        )
        check_index_assignable = (
            # Cross-responsibility host contract.
            self._check_index_assignable  # pyright: ignore[reportPrivateUsage]
        )
        index_assignment_check_receiver = (
            # Cross-responsibility host contract.
            self._index_assignment_check_receiver  # pyright: ignore[reportPrivateUsage]
        )
        record_param_mutation = (
            # Cross-responsibility host contract.
            self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        )
        field_assignment_root_name = (
            # Cross-responsibility host contract.
            self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage]
        )
        apply_sequence_setitem_effects = (
            # Cross-responsibility host contract.
            self._apply_sequence_setitem_effects  # pyright: ignore[reportPrivateUsage]
        )
        is_slice_value = (
            # Cross-responsibility host contract.
            self._is_slice_value  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_kind = (
            # Cross-responsibility host contract.
            self._receiver_has_kind  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        record_param_index_write_fact = (
            # Cross-responsibility host contract.
            self._record_param_index_write_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_index_fact = (
            # Cross-responsibility host contract.
            self._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(index_value.const_value, SliceExpr) and static_slice_step_is_zero(
            index_value.const_value
        ):
            raise TypeFlowError("slice step cannot be 0")
        check_index_assignable(
            index_assignment_check_receiver(receiver_expr, receiver_value, env),
            index_value,
            value,
            allow_tuple_index_assignment=allow_tuple_index_assignment,
        )
        if isinstance(receiver_expr, Name):
            record_param_mutation(receiver_expr.name)
        else:
            root_name = field_assignment_root_name(receiver_expr)
            if root_name is not None:
                record_param_mutation(root_name)
        current = (
            env
            if value_expr is not None
            else env.invalidate_value_fields(receiver_value)
        )
        if value_expr is not None:
            current = apply_sequence_setitem_effects(
                receiver_expr,
                receiver_value,
                index_expr,
                index_value,
                value_expr,
                value,
                current,
            )
            if is_slice_value(index_value) and receiver_has_kind(
                receiver_value, TypeKind.LIST
            ):
                current = apply_iterable_consumption_effects(value_expr, value, current)
        current = record_param_index_write_fact(
            receiver_expr, index_expr, index_value, value, current
        )
        return update_static_index_fact(
            receiver_expr, receiver_value, index_value, value, current
        )

    def _index_assignment_check_receiver(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(receiver_expr, Name):
            return receiver_value
        binding = env.lookup(receiver_expr.name)
        if binding is None or binding.storage_type in {None, "unknown"}:
            return receiver_value
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(annotation_members(binding.storage_type)),
            storage_type=binding.storage_type,
            object_ids=receiver_value.object_ids,
            contained_object_ids=receiver_value.contained_object_ids,
            ref_targets=receiver_value.ref_targets,
            borrow_targets=receiver_value.borrow_targets,
            lvalue_targets=receiver_value.lvalue_targets,
            local_ref_targets=receiver_value.local_ref_targets,
            callable_ids=receiver_value.callable_ids,
            origin=f"storage receiver {receiver_expr.name}",
        )

    def _update_static_index_fact(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        is_slice_value = (
            # Cross-responsibility host contract.
            self._is_slice_value  # pyright: ignore[reportPrivateUsage]
        )
        update_static_slice_index_fact = (
            # Cross-responsibility host contract.
            self._update_static_slice_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_tuple_index_fact = (
            # Cross-responsibility host contract.
            self._update_static_tuple_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const_preserving_tail = (
            # Cross-responsibility host contract.
            self._list_prefix_const_preserving_tail  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_dynamic_key_cannot_match = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_key_cannot_match  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        if is_slice_value(index):
            return update_static_slice_index_fact(
                receiver_expr, receiver, index, value, env
            )
        tuple_env = update_static_tuple_index_fact(
            receiver_expr, receiver, index, value, env
        )
        if tuple_env is not None:
            return tuple_env
        list_entries = static_list_entries(receiver)
        if list_entries is not None and isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(list_entries)
            if position < 0 or position >= len(list_entries):
                raise TypeFlowError(f"list index {index.const_value} is out of range")
            updated = list(list_entries)
            updated[position] = value
            return replace_static_container_facts(
                receiver_expr, receiver, tuple(updated), env
            )
        list_prefix = static_list_prefix_entries(receiver)
        if (
            list_prefix is not None
            and isinstance(index.const_value, int)
            and index.const_value >= 0
        ):
            position = index.const_value
            if position < len(list_prefix):
                updated = list(list_prefix)
                updated[position] = value
                return replace_static_container_facts(
                    receiver_expr,
                    receiver,
                    list_prefix_const_preserving_tail(receiver, updated),
                    env,
                )
            return replace_static_container_facts(
                receiver_expr,
                receiver,
                list_prefix_const_preserving_tail(receiver, list_prefix),
                env,
                extra_values=(value,),
            )
        if (
            list_prefix is not None
            and isinstance(index.const_value, int)
            and index.const_value < 0
        ):
            keep = max(0, len(list_prefix) + index.const_value)
            return replace_static_container_facts(
                receiver_expr,
                receiver,
                list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                env,
                extra_values=(value,),
            )
        dict_entries = static_dict_entries(receiver)
        if dict_entries is not None and is_static_dict_key(index.const_value):
            updated_dict = [
                (key, item) for key, item in dict_entries if key != index.const_value
            ]
            updated_dict.append((index.const_value, value))
            return replace_static_container_facts(
                receiver_expr, receiver, tuple(updated_dict), env
            )
        if (
            dict_entries is not None
            and index.const_value is UNKNOWN_CONST
            and not index.type_set.is_bottom
        ):
            updated_dict = normalize_static_dict_entries(
                (*dict_entries, (dynamic_dict_key_marker(index), value))
            )
            return replace_static_container_facts(
                receiver_expr, receiver, updated_dict, env
            )
        if dict_entries is not None and static_dict_dynamic_key_cannot_match(
            dict_entries, index
        ):
            updated_dict = normalize_static_dict_entries(
                (*dict_entries, (dynamic_dict_key_marker(index), value))
            )
            return replace_static_container_facts(
                receiver_expr, receiver, updated_dict, env
            )
        return clear_static_container_facts(
            receiver_expr, receiver, env, extra_values=(value,)
        )
