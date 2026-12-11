"""TypeFlow lvalue deletion, escape, and iteration responsibilities."""

from __future__ import annotations

__all__ = ["LvalueCleanup"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    DELETED_CONST,
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_helpers import (
    target_label,
)
from typeflow.engine_model import TypeFlowError
from typeflow.lvalue_analysis import lvalue_expression_root_name
from typeflow.model import (
    Del,
    Escape,
    Expr,
    ExprStmt,
    FieldAccess,
    ForIterBinding,
    IndexAccess,
    Name,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _LvalueCleanupHost(Protocol):
    """Host collaboration contract required for lvalue cleanup, delete, escape, and for binding."""

    max_variant_members: int
    _field_assignment_storage_type: Callable[..., str]
    _check_assignable: Callable[..., None]
    _lvalue_owner_value_from_target: Callable[..., AbstractValue | None]
    _check_index_assignable: Callable[..., None]
    _updated_container_local_ref_targets: Callable[..., frozenset[str]]
    _updated_container_contained_object_ids: Callable[..., frozenset[str]]
    _update_static_index_fact: Callable[..., TypeEnv]
    _lookup_value_field_path: Callable[..., AbstractValue | None]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _mark_param_child_delete_fact: Callable[..., TypeEnv]
    _record_param_child_delete: Callable[..., None]
    _mark_region_deleted: Callable[..., TypeEnv]
    infer_expr: Callable[..., AbstractValue]
    _record_param_escape: Callable[..., None]
    _escape_value: Callable[..., TypeEnv]
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _assign_value_to_target: Callable[..., TypeEnv]
    _advance_static_iterator_expr_by_one: Callable[..., TypeEnv]
    _iter_element_type_set: Callable[..., TypeSet]
    _iter_element_storage_type: Callable[..., str]
    _tuple_assignment_values: Callable[..., tuple[AbstractValue, ...]]
    _type_may_carry_local_ref_target: Callable[..., bool]

    _assign_value_field: Callable[..., TypeEnv]
    _assign_value_index_lvalue_target: Callable[..., TypeEnv]
    _clear_value_index_lvalue_target: Callable[..., TypeEnv]
    _indexed_receiver_value_after_assignment: Callable[..., AbstractValue]
    _assign_lvalue_owner_value: Callable[..., TypeEnv]
    _assign_value_field_path: Callable[..., TypeEnv]
    _delete: Callable[..., TypeEnv]
    _mark_lvalue_slot_deleted: Callable[..., TypeEnv]
    _deleted_slot_value: Callable[..., AbstractValue]
    _check_deletable_ref: Callable[..., None]
    _escape: Callable[..., TypeEnv]
    _escape_with_value: Callable[..., tuple[AbstractValue, TypeEnv]]
    _expr_stmt: Callable[..., TypeEnv]
    _bind_for_iter: Callable[..., TypeEnv]
    _iter_element_value: Callable[..., AbstractValue]
    _iter_element_local_ref_targets: Callable[..., frozenset[str]]
    _iter_element_contained_object_ids: Callable[..., frozenset[str]]
    _iter_tuple_target_values: Callable[..., tuple[AbstractValue, ...] | None]
    _tuple_target_element_sets: Callable[..., tuple[TypeSet, ...]]
    _tuple_target_element_values: Callable[..., tuple[AbstractValue, ...]]
    _distribute_tuple_local_ref_targets: Callable[..., tuple[AbstractValue, ...]]
    _distribute_tuple_contained_object_ids: Callable[..., tuple[AbstractValue, ...]]


class LvalueCleanup:
    """Handle deletion, escape, for binding, and lvalue lifetime facts."""

    def _assign_value_field(
        self: _LvalueCleanupHost,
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
        storage_type = field_assignment_storage_type(receiver_value, field_name, value)
        check_assignable(storage_type, value)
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
        return env.with_value_field(receiver_value, field_name, stored)

    def _assign_value_index_lvalue_target(
        self: _LvalueCleanupHost,
        owner: object,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        lvalue_owner_value_from_target = (
            # Cross-responsibility host contract.
            self._lvalue_owner_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        check_index_assignable = (
            # Cross-responsibility host contract.
            self._check_index_assignable  # pyright: ignore[reportPrivateUsage]
        )
        indexed_receiver_value_after_assignment = (
            # Cross-responsibility host contract.
            self._indexed_receiver_value_after_assignment  # pyright: ignore[reportPrivateUsage]
        )
        assign_lvalue_owner_value = (
            # Cross-responsibility host contract.
            self._assign_lvalue_owner_value  # pyright: ignore[reportPrivateUsage]
        )
        receiver = lvalue_owner_value_from_target(owner, env)
        if receiver is None:
            raise TypeFlowError("reference target is not statically known")
        check_index_assignable(
            receiver, index, value, allow_tuple_index_assignment=True
        )
        updated_receiver = indexed_receiver_value_after_assignment(
            receiver, index, value, env
        )
        return assign_lvalue_owner_value(owner, updated_receiver, env)

    def _clear_value_index_lvalue_target(
        self: _LvalueCleanupHost, owner: object, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        lvalue_owner_value_from_target = (
            # Cross-responsibility host contract.
            self._lvalue_owner_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        updated_container_local_ref_targets = (
            # Cross-responsibility host contract.
            self._updated_container_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        updated_container_contained_object_ids = (
            # Cross-responsibility host contract.
            self._updated_container_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        assign_lvalue_owner_value = (
            # Cross-responsibility host contract.
            self._assign_lvalue_owner_value  # pyright: ignore[reportPrivateUsage]
        )
        receiver = lvalue_owner_value_from_target(owner, env)
        if receiver is None:
            raise TypeFlowError("reference target is not statically known")
        updated_receiver = replace(
            receiver,
            const_value=UNKNOWN_CONST,
            local_ref_targets=updated_container_local_ref_targets(
                receiver, UNKNOWN_CONST, env, (value,)
            ),
            contained_object_ids=updated_container_contained_object_ids(
                receiver, UNKNOWN_CONST, env, (value,)
            ),
        )
        return assign_lvalue_owner_value(owner, updated_receiver, env)

    def _indexed_receiver_value_after_assignment(
        self: _LvalueCleanupHost,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        temp_name = "__typeflow_summary_lvalue_receiver"
        update_static_index_fact = (
            # Cross-responsibility host contract.
            self._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        temp_env = env.assign(
            temp_name,
            receiver,
            declared_type=receiver.storage_type,
            storage_type=receiver.storage_type,
        )
        updated_env = update_static_index_fact(
            Name(temp_name), receiver, index, value, temp_env
        )
        updated = updated_env.lookup(temp_name)
        return updated.value if updated is not None else receiver

    def _assign_lvalue_owner_value(
        self: _LvalueCleanupHost, owner: object, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        lvalue_owner_value_from_target = (
            # Cross-responsibility host contract.
            self._lvalue_owner_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_field = (
            # Cross-responsibility host contract.
            self._assign_value_field  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_index_lvalue_target = (
            # Cross-responsibility host contract.
            self._assign_value_index_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(owner, tuple) and owner:
            owner_parts = cast(tuple[object, ...], owner)
            kind = owner_parts[0]
            if (
                kind == "object"
                and len(owner_parts) == 3
                and isinstance(owner_parts[1], tuple)
            ):
                object_ids = frozenset(
                    str(item) for item in cast(tuple[object, ...], owner_parts[1])
                )
                current = env
                for _name, binding in sorted(current.bindings.items()):
                    if not binding.value.object_ids & object_ids:
                        continue
                    current = current.with_binding(
                        replace(binding, value=value, version=binding.version + 1)
                    )
                return current
            if (
                kind == "field"
                and len(owner_parts) == 3
                and isinstance(owner_parts[2], str)
            ):
                owner_value = lvalue_owner_value_from_target(owner_parts[1], env)
                if owner_value is None:
                    raise TypeFlowError("reference target is not statically known")
                return assign_value_field(owner_value, owner_parts[2], value, env)
            if kind == "index" and len(owner_parts) == 3:
                index = AbstractValue.of_type(
                    literal_type(owner_parts[2]),
                    const_value=owner_parts[2],
                    origin="summary lvalue owner index",
                )
                return assign_value_index_lvalue_target(
                    owner_parts[1], index, value, env
                )
        raise TypeFlowError("reference target is not statically known")

    def _assign_value_field_path(
        self: _LvalueCleanupHost,
        receiver: AbstractValue,
        field_path: tuple[str, ...],
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        assign_value_field = (
            # Cross-responsibility host contract.
            self._assign_value_field  # pyright: ignore[reportPrivateUsage]
        )
        lookup_value_field_path = (
            # Cross-responsibility host contract.
            self._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
        )
        if not field_path:
            return env
        if len(field_path) == 1:
            return assign_value_field(receiver, field_path[0], value, env)
        owner = lookup_value_field_path(receiver, field_path[:-1], env)
        if owner is None:
            return env
        return assign_value_field(owner, field_path[-1], value, env)

    def _delete(self: _LvalueCleanupHost, stmt: Del, env: TypeEnv) -> TypeEnv:
        check_deletable_ref = (
            # Cross-concern host contract.
            self._check_deletable_ref  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-concern host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        mark_param_child_delete_fact = (
            # Cross-concern host contract.
            self._mark_param_child_delete_fact  # pyright: ignore[reportPrivateUsage]
        )
        record_param_child_delete = (
            # Cross-concern host contract.
            self._record_param_child_delete  # pyright: ignore[reportPrivateUsage]
        )
        mark_lvalue_slot_deleted = (
            # Cross-concern host contract.
            self._mark_lvalue_slot_deleted  # pyright: ignore[reportPrivateUsage]
        )
        mark_region_deleted = (
            # Cross-concern host contract.
            self._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(stmt.target, Name):
            binding = env.lookup(stmt.target.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(
                    f"name '{stmt.target.name}' is not definitely initialized"
                )
            if binding.deleted:
                raise TypeFlowError(
                    f"ref variable {stmt.target.name} has already been deleted"
                )
            check_deletable_ref(binding.value)
            return env.mark_deleted(stmt.target.name)
        if isinstance(stmt.target, (FieldAccess, IndexAccess)):
            value, current = infer_expr_for_statement(stmt.target, env)
            check_deletable_ref(value, allow_owned_class_or_array=True)
            current = mark_param_child_delete_fact(stmt.target, current)
            record_param_child_delete(stmt.target)
            current = mark_lvalue_slot_deleted(stmt.target, value, current)
            return mark_region_deleted(value, current)
        value, current = infer_expr_for_statement(stmt.target, env)
        check_deletable_ref(value)
        return current

    def _mark_lvalue_slot_deleted(
        self: _LvalueCleanupHost, target: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        deleted_slot_value = (
            # Cross-concern host contract.
            self._deleted_slot_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_field = (
            # Cross-concern host contract.
            self._assign_value_field  # pyright: ignore[reportPrivateUsage]
        )
        update_static_index_fact = (
            # Cross-concern host contract.
            self._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        deleted = deleted_slot_value(value)
        if isinstance(target, FieldAccess):
            receiver_value = self.infer_expr(target.receiver, env)
            return assign_value_field(receiver_value, target.field_name, deleted, env)
        if isinstance(target, IndexAccess):
            receiver_value = self.infer_expr(target.receiver, env)
            index_value = self.infer_expr(target.index, env)
            return update_static_index_fact(
                target.receiver, receiver_value, index_value, deleted, env
            )
        return env

    def _deleted_slot_value(
        self: _LvalueCleanupHost, value: AbstractValue
    ) -> AbstractValue:
        return replace(
            value,
            const_value=DELETED_CONST,
            object_ids=frozenset(),
            contained_object_ids=frozenset(),
            ref_targets=frozenset(),
            borrow_targets=frozenset(),
            local_ref_targets=frozenset(),
        )

    def _check_deletable_ref(
        self: _LvalueCleanupHost,
        value: AbstractValue,
        *,
        allow_owned_class_or_array: bool = False,
    ) -> None:
        if value.type_set.is_top:
            return
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if allow_owned_class_or_array and member.kind in {
                TypeKind.CLASS,
                TypeKind.ARRAY,
            }:
                continue
            if member.kind != TypeKind.REF or not member.args:
                invalid.append(member)
                continue
            target = member.args[0]
            if target.kind not in {TypeKind.CLASS, TypeKind.ARRAY}:
                invalid.append(member)
        if invalid:
            raise TypeFlowError(
                "del target must be ref[class] or ref[array], got possible type(s): "
                + ", ".join(str(item) for item in sorted(invalid))
            )

    def _escape(self: _LvalueCleanupHost, stmt: Escape, env: TypeEnv) -> TypeEnv:
        escape_with_value = (
            # Cross-concern host contract.
            self._escape_with_value  # pyright: ignore[reportPrivateUsage]
        )
        _, current = escape_with_value(stmt, env)
        return current

    def _escape_with_value(
        self: _LvalueCleanupHost, stmt: Escape, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        infer_expr_for_statement = (
            # Cross-concern host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        record_param_escape = (
            # Cross-concern host contract.
            self._record_param_escape  # pyright: ignore[reportPrivateUsage]
        )
        escape_value = (
            # Cross-concern host contract.
            self._escape_value  # pyright: ignore[reportPrivateUsage]
        )
        value, current = infer_expr_for_statement(stmt.value, env)
        if isinstance(stmt.value, Name):
            record_param_escape(stmt.value.name)
            current = current.mark_value_escaped(stmt.value.name)
        else:
            root_name = lvalue_expression_root_name(stmt.value)
            if root_name is not None:
                record_param_escape(root_name)
        return value, escape_value(value, current)

    def _expr_stmt(self: _LvalueCleanupHost, stmt: ExprStmt, env: TypeEnv) -> TypeEnv:
        infer_expr_for_statement = (
            # Cross-concern host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        _, next_env = infer_expr_for_statement(stmt.expr, env)
        return next_env

    def _bind_for_iter(
        self: _LvalueCleanupHost, stmt: ForIterBinding, env: TypeEnv
    ) -> TypeEnv:
        infer_expr_for_statement = (
            # Cross-concern host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_entries = (
            # Cross-concern host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_to_target = (
            # Cross-concern host contract.
            self._assign_value_to_target  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value = (
            # Cross-concern host contract.
            self._iter_element_value  # pyright: ignore[reportPrivateUsage]
        )
        advance_static_iterator_expr_by_one = (
            # Cross-concern host contract.
            self._advance_static_iterator_expr_by_one  # pyright: ignore[reportPrivateUsage]
        )
        iter_tuple_target_values = (
            # Cross-concern host contract.
            self._iter_tuple_target_values  # pyright: ignore[reportPrivateUsage]
        )
        tuple_target_element_values = (
            # Cross-concern host contract.
            self._tuple_target_element_values  # pyright: ignore[reportPrivateUsage]
        )
        iterable, env = infer_expr_for_statement(stmt.iterable, env)
        entries = static_iterable_entries(iterable)
        if entries == ():
            return TypeEnv.unreachable()
        if not isinstance(stmt.target, tuple):
            current = assign_value_to_target(
                stmt.target,
                iter_element_value(iterable, origin=f"for {target_label(stmt.target)}"),
                env,
            )
            return advance_static_iterator_expr_by_one(stmt.iterable, iterable, current)
        targets = stmt.target
        target_values = iter_tuple_target_values(iterable, len(targets))
        if target_values is not None:
            current = env
            for target, target_value in zip(targets, target_values, strict=True):
                current = assign_value_to_target(target, target_value, current)
            return advance_static_iterator_expr_by_one(stmt.iterable, iterable, current)
        element_value = iter_element_value(iterable, origin="for tuple target")
        element_values = tuple_target_element_values(element_value, len(targets))
        current = env
        for target, target_value in zip(targets, element_values, strict=True):
            current = assign_value_to_target(
                target,
                target_value.with_type_set(
                    target_value.type_set, origin=f"for {target}"
                ),
                current,
            )
        return advance_static_iterator_expr_by_one(stmt.iterable, iterable, current)

    def _iter_element_value(
        self: _LvalueCleanupHost, iterable: AbstractValue, *, origin: str
    ) -> AbstractValue:
        static_iterable_entries = (
            # Cross-concern host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-concern host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-concern host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_contained_object_ids = (
            # Cross-concern host contract.
            self._iter_element_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_local_ref_targets = (
            # Cross-concern host contract.
            self._iter_element_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        if entries:
            result = AbstractValue.bottom()
            for entry in entries:
                result = result.join(entry, max_members=self.max_variant_members)
            return result
        element_set = iter_element_type_set(iterable)
        element_storage = iter_element_storage_type(iterable, element_set)
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_storage)),
            storage_type=element_storage,
            object_ids=iter_element_contained_object_ids(iterable),
            local_ref_targets=iter_element_local_ref_targets(iterable),
            origin=origin,
        )

    def _iter_element_local_ref_targets(
        self: _LvalueCleanupHost, iterable: AbstractValue
    ) -> frozenset[str]:
        if not iterable.local_ref_targets:
            return frozenset()
        for typ in iterable.type_set.members:
            if typ.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
            }:
                return iterable.local_ref_targets
        return frozenset()

    def _iter_element_contained_object_ids(
        self: _LvalueCleanupHost, iterable: AbstractValue
    ) -> frozenset[str]:
        if not iterable.contained_object_ids:
            return frozenset()
        for typ in iterable.type_set.members:
            if typ.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
            }:
                return iterable.contained_object_ids
        return frozenset()

    def _iter_tuple_target_values(
        self: _LvalueCleanupHost, iterable: AbstractValue, arity: int
    ) -> tuple[AbstractValue, ...] | None:
        static_iterable_entries = (
            # Cross-concern host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_assignment_values = (
            # Cross-concern host contract.
            self._tuple_assignment_values  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        if not entries:
            return None
        values = [AbstractValue.bottom() for _ in range(arity)]
        for entry in entries:
            try:
                entry_values = tuple_assignment_values(entry, arity)
            except TypeFlowError:
                return None
            for index, entry_value in enumerate(entry_values):
                values[index] = values[index].join(
                    entry_value, max_members=self.max_variant_members
                )
        return tuple(values)

    def _tuple_target_element_sets(
        self: _LvalueCleanupHost,
        element_set: TypeSet,
        arity: int,
        *,
        context: str = "for",
    ) -> tuple[TypeSet, ...]:
        if element_set.is_top:
            return tuple(TypeSet.top() for _ in range(arity))
        if element_set.is_bottom:
            return tuple(TypeSet.bottom() for _ in range(arity))
        result = [TypeSet.bottom() for _ in range(arity)]
        invalid: list[TypeKey] = []
        for typ in element_set.members:
            if typ.kind != TypeKind.TUPLE or len(typ.args) != arity:
                invalid.append(typ)
                continue
            for index, element_type in enumerate(typ.args):
                result[index] = result[index].join(
                    TypeSet.of(element_type), max_members=self.max_variant_members
                )
        if invalid:
            invalid_types = ", ".join(str(item) for item in sorted(invalid))
            raise TypeFlowError(
                f"tuple-target {context} expects tuple[{arity}] element(s), "
                +
                f"got possible type(s): {invalid_types}"
            )
        return tuple(result)

    def _tuple_target_element_values(
        self: _LvalueCleanupHost,
        element_value: AbstractValue,
        arity: int,
        *,
        context: str = "for",
    ) -> tuple[AbstractValue, ...]:
        tuple_target_element_sets = (
            # Cross-concern host contract.
            self._tuple_target_element_sets  # pyright: ignore[reportPrivateUsage]
        )
        distribute_tuple_local_ref_targets = (
            # Cross-concern host contract.
            self._distribute_tuple_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        distribute_tuple_contained_object_ids = (
            # Cross-concern host contract.
            self._distribute_tuple_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        element_sets = tuple_target_element_sets(
            element_value.type_set, arity, context=context
        )
        values = [
            AbstractValue.from_type_set(element_set, origin=context)
            for element_set in element_sets
        ]
        values = list(distribute_tuple_local_ref_targets(element_value, values))
        return distribute_tuple_contained_object_ids(element_value, values)

    def _distribute_tuple_local_ref_targets(
        self: _LvalueCleanupHost,
        element_value: AbstractValue,
        values: list[AbstractValue],
    ) -> tuple[AbstractValue, ...]:
        type_may_carry_local_ref_target = (
            # Cross-concern host contract.
            self._type_may_carry_local_ref_target  # pyright: ignore[reportPrivateUsage]
        )
        if not element_value.local_ref_targets:
            return tuple(values)
        for typ in element_value.type_set.members:
            if typ.kind != TypeKind.TUPLE or len(typ.args) != len(values):
                continue
            for index, element_type in enumerate(typ.args):
                if not type_may_carry_local_ref_target(element_type):
                    continue
                values[index] = replace(
                    values[index],
                    local_ref_targets=values[index].local_ref_targets
                    | element_value.local_ref_targets,
                )
        return tuple(values)

    def _distribute_tuple_contained_object_ids(
        self: _LvalueCleanupHost,
        element_value: AbstractValue,
        values: list[AbstractValue],
    ) -> tuple[AbstractValue, ...]:
        type_may_carry_local_ref_target = (
            # Cross-concern host contract.
            self._type_may_carry_local_ref_target  # pyright: ignore[reportPrivateUsage]
        )
        if not element_value.contained_object_ids and not element_value.object_ids:
            return tuple(values)
        contained = element_value.object_ids | element_value.contained_object_ids
        for typ in element_value.type_set.members:
            if typ.kind != TypeKind.TUPLE or len(typ.args) != len(values):
                continue
            for index, element_type in enumerate(typ.args):
                if not type_may_carry_local_ref_target(element_type):
                    continue
                values[index] = replace(
                    values[index],
                    object_ids=values[index].object_ids | contained,
                )
        return tuple(values)
