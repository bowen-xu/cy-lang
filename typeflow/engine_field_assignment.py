"""TypeFlow field assignment responsibilities."""

from __future__ import annotations

__all__ = ["FieldAssignment"]

from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Protocol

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
    """字段与索引写入分析所需的最小宿主协作契约。"""

    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _infer_expr_for_statement: Callable[
        [Expr, TypeEnv], tuple[AbstractValue, TypeEnv]
    ]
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
    _static_list_prefix_slice_assignment: Callable[..., tuple[AbstractValue, ...] | None]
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


class FieldAssignment:
    """处理字段左值、owner target 和字段 storage 校验。"""

    def _update_static_slice_index_fact(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        """应用 slice assignment 的静态容器事实更新。"""
        if isinstance(index.const_value, SliceExpr):
            updated = self._static_list_slice_assignment(
                receiver, index.const_value, value
            )
            if updated is not None:
                return self._replace_static_container_facts(
                    receiver_expr, receiver, updated, env
                )
            prefix = self._static_list_prefix_entries(receiver)
            if prefix is not None:
                updated_prefix = self._static_list_prefix_slice_assignment(
                    prefix, index.const_value, value
                )
                if updated_prefix is not None:
                    return self._replace_static_container_facts(
                        receiver_expr,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, updated_prefix),
                        env,
                    )
                if self._list_prefix_tail_slice_assignment_preserves_prefix(
                    prefix, index.const_value
                ):
                    return self._replace_static_container_facts(
                        receiver_expr,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, prefix),
                        env,
                        extra_values=(value,),
                    )
                safe_prefix = self._list_prefix_slice_assignment_safe_prefix_entries(
                    prefix, index.const_value
                )
                if safe_prefix is not None:
                    return self._replace_static_container_facts(
                        receiver_expr,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, safe_prefix),
                        env,
                        extra_values=(value,),
                    )
        return self._clear_static_container_facts(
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
        """应用 tuple index assignment 的静态事实更新。"""
        if not self._value_has_type_kind(receiver, TypeKind.TUPLE):
            return None
        tuple_entries = self._static_tuple_entries(receiver)
        if tuple_entries is not None and isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(tuple_entries)
            if position < 0 or position >= len(tuple_entries):
                raise TypeFlowError(f"tuple index {index.const_value} is out of range")
            updated = list(tuple_entries)
            updated[position] = value
            return self._replace_static_container_facts(
                receiver_expr, receiver, self._tuple_const_from_values(updated), env
            )
        tuple_const = self._tuple_runtime_const(receiver)
        if not isinstance(tuple_const, tuple) or not isinstance(index.const_value, int):
            return None
        position = index.const_value
        if position < 0:
            position += len(tuple_const)
        if position < 0 or position >= len(tuple_const):
            raise TypeFlowError(f"tuple index {index.const_value} is out of range")
        if value.const_value is not UNKNOWN_CONST:
            updated_const = list(tuple_const)
            updated_const[position] = value.const_value
            return self._replace_static_container_facts(
                receiver_expr, receiver, tuple(updated_const), env
            )
        updated_entries = [
            AbstractValue.of_type(literal_type(item), const_value=item, origin="tuple index")
            for item in tuple_const
        ]
        updated_entries[position] = value
        return self._replace_static_container_facts(
            receiver_expr,
            receiver,
            self._tuple_const_from_values(updated_entries),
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
        storage_type = self._field_assignment_storage_type(receiver_value, field_name, value)
        self._check_assignable(storage_type, value)
        root_name = self._field_assignment_root_name(receiver)
        if root_name is not None:
            self._record_param_mutation(root_name)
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
        env = self._record_param_index_field_write_fact(receiver, field_name, stored, env)
        if isinstance(receiver, Name):
            return env.with_field(receiver.name, field_name, stored)
        return env.with_value_field(receiver_value, field_name, stored)

    def _field_assignment_storage_type(
        self: _FieldAssignmentHost,
        receiver_value: AbstractValue,
        field_name: str,
        value: AbstractValue,
    ) -> str:
        try:
            return self._field_storage_type(receiver_value, field_name)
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
        if isinstance(expr, Name):
            return expr.name
        if isinstance(expr, FieldAccess):
            receiver = self._lvalue_owner_target_for_expr(expr.receiver, env)
            return ("field", receiver, expr.field_name) if receiver is not None else None
        if isinstance(expr, IndexAccess):
            receiver = self._lvalue_owner_target_for_expr(expr.receiver, env)
            if receiver is None:
                return None
            index = self.infer_expr(expr.index, env)
            return self._index_lvalue_target(receiver, index, expr.index)
        return None

    def _assign_index(
        self: _FieldAssignmentHost, stmt: IndexAssign, env: TypeEnv
    ) -> TypeEnv:
        receiver_value, env = self._infer_expr_for_statement(stmt.receiver, env)
        index_value, env = self._infer_expr_for_statement(stmt.index, env)
        expected = self._index_assignment_expected_value_annotation(
            self._index_assignment_check_receiver(stmt.receiver, receiver_value, env),
            index_value,
        )
        value, env = (
            self._infer_expr_for_statement_with_expected(stmt.value, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(stmt.value, env)
        )
        return self._assign_index_value_with_values(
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
        receiver_value = self.infer_expr(receiver_expr, env)
        index_value = self.infer_expr(index_expr, env)
        return self._assign_index_value_with_values(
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
        if receiver.type_set.is_top or self._is_slice_value(index):
            return None
        expected: list[TypeKey] = []
        for typ in receiver.type_set.members:
            if typ.kind in {TypeKind.LIST, TypeKind.ARRAY} and typ.args:
                self._check_int_index(index, f"{typ} index assignment")
                storage = self._single_container_element_storage(receiver, typ.kind)
                expected.extend(
                    self._annotation_members(storage) if storage is not None else (typ.args[0],)
                )
                continue
            if typ.kind == TypeKind.DICT and len(typ.args) == 2:
                key_type_key, value_type_key = self._dict_receiver_key_value_types(receiver, typ)
                if not self._type_set_assignable_to(index.type_set, str(key_type_key)):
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
        if isinstance(index_value.const_value, SliceExpr) and self._static_slice_step_is_zero(
            index_value.const_value
        ):
            raise TypeFlowError("slice step cannot be 0")
        self._check_index_assignable(
            self._index_assignment_check_receiver(receiver_expr, receiver_value, env),
            index_value,
            value,
            allow_tuple_index_assignment=allow_tuple_index_assignment,
        )
        if isinstance(receiver_expr, Name):
            self._record_param_mutation(receiver_expr.name)
        else:
            root_name = self._field_assignment_root_name(receiver_expr)
            if root_name is not None:
                self._record_param_mutation(root_name)
        current = env if value_expr is not None else env.invalidate_value_fields(receiver_value)
        if value_expr is not None:
            current = self._apply_sequence_setitem_effects(
                receiver_expr,
                receiver_value,
                index_expr,
                index_value,
                value_expr,
                value,
                current,
            )
            if self._is_slice_value(index_value) and self._receiver_has_kind(
                receiver_value, TypeKind.LIST
            ):
                current = self._apply_iterable_consumption_effects(value_expr, value, current)
        current = self._record_param_index_write_fact(
            receiver_expr, index_expr, index_value, value, current
        )
        return self._update_static_index_fact(
            receiver_expr, receiver_value, index_value, value, current
        )

    def _index_assignment_check_receiver(
        self: _FieldAssignmentHost,
        receiver_expr: Expr,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        if not isinstance(receiver_expr, Name):
            return receiver_value
        binding = env.lookup(receiver_expr.name)
        if binding is None or binding.storage_type in {None, "unknown"}:
            return receiver_value
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(binding.storage_type)),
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
        if self._is_slice_value(index):
            return self._update_static_slice_index_fact(
                receiver_expr, receiver, index, value, env
            )
        tuple_env = self._update_static_tuple_index_fact(
            receiver_expr, receiver, index, value, env
        )
        if tuple_env is not None:
            return tuple_env
        list_entries = self._static_list_entries(receiver)
        if list_entries is not None and isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(list_entries)
            if position < 0 or position >= len(list_entries):
                raise TypeFlowError(f"list index {index.const_value} is out of range")
            updated = list(list_entries)
            updated[position] = value
            return self._replace_static_container_facts(
                receiver_expr, receiver, tuple(updated), env
            )
        list_prefix = self._static_list_prefix_entries(receiver)
        if (
            list_prefix is not None
            and isinstance(index.const_value, int)
            and index.const_value >= 0
        ):
            position = index.const_value
            if position < len(list_prefix):
                updated = list(list_prefix)
                updated[position] = value
                return self._replace_static_container_facts(
                    receiver_expr,
                    receiver,
                    self._list_prefix_const_preserving_tail(receiver, updated),
                    env,
                )
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix),
                env,
                extra_values=(value,),
            )
        if list_prefix is not None and isinstance(index.const_value, int) and index.const_value < 0:
            keep = max(0, len(list_prefix) + index.const_value)
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                env,
                extra_values=(value,),
            )
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None and is_static_dict_key(index.const_value):
            updated_dict = [(key, item) for key, item in dict_entries if key != index.const_value]
            updated_dict.append((index.const_value, value))
            return self._replace_static_container_facts(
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
            return self._replace_static_container_facts(receiver_expr, receiver, updated_dict, env)
        if dict_entries is not None and self._static_dict_dynamic_key_cannot_match(
            dict_entries, index
        ):
            updated_dict = normalize_static_dict_entries(
                (*dict_entries, (dynamic_dict_key_marker(index), value))
            )
            return self._replace_static_container_facts(receiver_expr, receiver, updated_dict, env)
        return self._clear_static_container_facts(
            receiver_expr, receiver, env, extra_values=(value,)
        )
