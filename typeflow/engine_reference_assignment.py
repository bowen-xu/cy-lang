"""TypeFlow reference assignment responsibilities."""

from __future__ import annotations

__all__ = ["ReferenceAssignment"]

from collections.abc import Callable
from typing import Protocol, cast

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_model import EffectContext, TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.lvalue_analysis import lvalue_owner_expression_from_target
from typeflow.model import (
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
    RefAssign,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _ReferenceAssignmentHost(Protocol):
    """Minimal host collaboration contract required for reference-assignment analysis."""

    max_variant_members: int
    _effect_stack: list[EffectContext]
    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _infer_expr_for_statement: Callable[[Expr, TypeEnv], tuple[AbstractValue, TypeEnv]]
    _single_container_element_storage: Callable[..., str | None]
    _iterable_value_assignable_to_storage: Callable[..., bool]
    _iter_element_type_set: Callable[[AbstractValue], TypeSet]
    _iter_element_storage_type: Callable[..., str]
    _value_assignable_to_storage: Callable[[AbstractValue, str], bool]
    _dict_receiver_key_value_types: Callable[..., tuple[TypeKey, TypeKey]]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]
    _check_hashable_value: Callable[[AbstractValue, str], None]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_method: Callable[[ClassDef, str], FunctionDef | None]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _solve_prepared_method_summary: Callable[..., AbstractValue]
    _solve_method_summary: Callable[..., AbstractValue]
    _is_writable_typed_ref_value: Callable[[AbstractValue], bool]
    _record_param_mutation: Callable[[str], None]
    _check_assignable: Callable[[str, AbstractValue], None]
    _possible_value_field: Callable[..., AbstractValue | None]
    _assign_field_value_with_receiver: Callable[..., TypeEnv]
    _assign_value_field: Callable[..., TypeEnv]
    _clear_static_container_facts: Callable[..., TypeEnv]
    _assign_index_value: Callable[..., TypeEnv]
    _clear_value_index_lvalue_target: Callable[..., TypeEnv]
    _assign_value_index_lvalue_target: Callable[..., TypeEnv]
    _field_assignment_root_name: Callable[[Expr], str | None]
    _field_access_with_value: Callable[..., AbstractValue]
    _field_storage_type: Callable[..., str]
    _lookup_value_field: Callable[..., AbstractValue | None]
    _index_access_with_values: Callable[..., AbstractValue]
    _is_slice_value: Callable[[AbstractValue], bool]
    _check_sequence_index_assignable: Callable[..., bool]
    _check_int_index: Callable[[AbstractValue, str], None]
    _tuple_index_assignment_is_valid: Callable[..., bool]
    _writable_ref_value_type_set: Callable[[AbstractValue], TypeSet | None]
    _assign_known_ref_value: Callable[..., TypeEnv]
    _is_current_effect_param: Callable[[str], bool]
    _assign_ref_lvalue_target: Callable[..., TypeEnv]
    _lvalue_owner_value_from_target: Callable[..., AbstractValue | None]

    def _check_index_assignable_for_type(
        self,
        receiver: AbstractValue,
        typ: TypeKey,
        index: AbstractValue,
        value: AbstractValue,
        *,
        allow_tuple_index_assignment: bool,
    ) -> bool: ...


class ReferenceAssignment:
    """Handle ref/cref lvalues, reference writes, and index assignability."""

    def _check_index_assignable_for_type(
        self: _ReferenceAssignmentHost,
        receiver: AbstractValue,
        typ: TypeKey,
        index: AbstractValue,
        value: AbstractValue,
        *,
        allow_tuple_index_assignment: bool,
    ) -> bool:
        """Check a candidate receiver type and return whether determination is complete."""

        is_slice_value = (
            # Cross-responsibility host contract.
            self._is_slice_value  # pyright: ignore[reportPrivateUsage]
        )
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        iterable_value_assignable_to_storage = (
            # Cross-responsibility host contract.
            self._iterable_value_assignable_to_storage  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        check_sequence_index_assignable = (
            # Cross-responsibility host contract.
            self._check_sequence_index_assignable  # pyright: ignore[reportPrivateUsage]
        )
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        value_assignable_to_storage = (
            # Cross-responsibility host contract.
            self._value_assignable_to_storage  # pyright: ignore[reportPrivateUsage]
        )
        dict_receiver_key_value_types = (
            # Cross-responsibility host contract.
            self._dict_receiver_key_value_types  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        check_hashable_value = (
            # Cross-responsibility host contract.
            self._check_hashable_value  # pyright: ignore[reportPrivateUsage]
        )
        tuple_index_assignment_is_valid = (
            # Cross-responsibility host contract.
            self._tuple_index_assignment_is_valid  # pyright: ignore[reportPrivateUsage]
        )

        if is_slice_value(index):
            if typ.kind == TypeKind.LIST and typ.args:
                element_type = single_container_element_storage(
                    receiver, TypeKind.LIST
                ) or str(typ.args[0])
                if not iterable_value_assignable_to_storage(value, element_type):
                    element_set = iter_element_type_set(value)
                    element_storage = iter_element_storage_type(value, element_set)
                    raise TypeFlowError(
                        "list slice assignment cannot accept element type "
                        + f"{element_storage} for list element type {element_type}"
                    )
                return True
            if check_sequence_index_assignable(receiver, typ, index, value):
                return True
            raise TypeFlowError(f"slice assignment is not valid for {typ}")

        if (
            typ.kind
            in {
                TypeKind.LIST,
                TypeKind.ARRAY,
                TypeKind.REF,
                TypeKind.VREF,
                TypeKind.UREF,
            }
            and typ.args
        ):
            if typ.kind in {
                TypeKind.REF,
                TypeKind.VREF,
                TypeKind.UREF,
            } and check_sequence_index_assignable(receiver, typ, index, value):
                return True
            check_int_index(index, f"{typ} index assignment")
            element_type = single_container_element_storage(receiver, typ.kind) or str(
                typ.args[0]
            )
            if not value_assignable_to_storage(value, element_type):
                raise TypeFlowError(
                    "cannot assign "
                    + f"{value.type_set.to_storage_type()} to indexed element "
                    + f"type {element_type}"
                )
            return True

        if typ.kind == TypeKind.CREF:
            raise TypeFlowError("cannot assign through cref index")

        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            key_type_key, value_type_key = dict_receiver_key_value_types(receiver, typ)
            key_type = str(key_type_key)
            value_type = str(value_type_key)
            if not type_set_assignable_to(index.type_set, key_type):
                raise TypeFlowError(
                    f"dict index assignment expects key type {key_type_key}, got "
                    + f"{index.type_set.to_storage_type()}"
                )
            check_hashable_value(index, "dict key")
            if not value_assignable_to_storage(value, value_type):
                raise TypeFlowError(
                    "cannot assign "
                    + f"{value.type_set.to_storage_type()} to dict value type "
                    + f"{value_type_key}"
                )
            return True

        if typ.kind == TypeKind.SET and typ.args:
            element_type = single_container_element_storage(
                receiver, TypeKind.SET
            ) or str(typ.args[0])
            if not value_assignable_to_storage(value, element_type):
                raise TypeFlowError(
                    "cannot assign "
                    + f"{value.type_set.to_storage_type()} to set element type "
                    + f"{element_type}"
                )
            return True

        if typ.kind == TypeKind.TUPLE:
            if allow_tuple_index_assignment and tuple_index_assignment_is_valid(
                typ, index, value
            ):
                return True
            raise TypeFlowError(
                "tuple index assignment is not supported for immutable tuple values"
            )

        return check_sequence_index_assignable(receiver, typ, index, value)

    def _check_index_assignable(
        self: _ReferenceAssignmentHost,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        *,
        allow_tuple_index_assignment: bool = False,
    ) -> None:
        if receiver.type_set.is_top:
            return
        check_index_for_type = (
            # Narrow-responsibility collaborators
            self._check_index_assignable_for_type  # pyright: ignore[reportPrivateUsage]
        )
        invalid: list[TypeKey] = []
        for typ in receiver.type_set.members:
            if not check_index_for_type(
                receiver,
                typ,
                index,
                value,
                allow_tuple_index_assignment=allow_tuple_index_assignment,
            ):
                invalid.append(typ)
        if invalid:
            raise TypeFlowError(
                "index assignment is not valid for possible type(s): "
                + f"{', '.join(str(item) for item in sorted(invalid))}"
            )

    def _tuple_index_assignment_is_valid(
        self: _ReferenceAssignmentHost,
        typ: TypeKey,
        index: AbstractValue,
        value: AbstractValue,
    ) -> bool:
        value_assignable_to_storage = (
            # Cross-responsibility host contract.
            self._value_assignable_to_storage  # pyright: ignore[reportPrivateUsage]
        )
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        if not typ.args:
            return False
        if isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(typ.args)
            if position < 0 or position >= len(typ.args):
                return False
            return value_assignable_to_storage(value, str(typ.args[position]))
        check_int_index(index, f"{typ} index assignment")
        if all(arg == typ.args[0] for arg in typ.args):
            return value_assignable_to_storage(value, str(typ.args[0]))
        return False

    def _check_sequence_index_assignable(
        self: _ReferenceAssignmentHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        index: AbstractValue,
        value: AbstractValue,
    ) -> bool:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        check_sequence_index_assignable = (
            # Cross-responsibility host contract.
            self._check_sequence_index_assignable  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method = (
            # Cross-responsibility host contract.
            self._lookup_method  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-responsibility host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        solve_prepared_method_summary = (
            # Cross-responsibility host contract.
            self._solve_prepared_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-responsibility host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        writable_ref_value_type_set = (
            # Cross-responsibility host contract.
            self._writable_ref_value_type_set  # pyright: ignore[reportPrivateUsage]
        )
        value_assignable_to_storage = (
            # Cross-responsibility host contract.
            self._value_assignable_to_storage  # pyright: ignore[reportPrivateUsage]
        )
        if is_ref_like_type(receiver_type):
            inner = read_ref_like_value(
                receiver.with_type_set(
                    TypeSet.of(receiver_type),
                    origin="sequence __setitem__ ref receiver",
                )
            )
            return any(
                check_sequence_index_assignable(inner, inner_type, index, value)
                for inner_type in inner.type_set.members
            )
        narrowed_receiver = receiver.with_type_set(
            TypeSet.of(receiver_type), origin="sequence __setitem__ receiver"
        )
        for class_def in dispatch_classes_for_type(receiver_type):
            setitem = lookup_method(class_def, "__setitem__")
            if setitem is not None:
                narrowed = narrow_args_for_params(
                    setitem,
                    [narrowed_receiver, index, value],
                    allow_owned_to_ref=True,
                )
                if narrowed is not None:
                    _ = solve_prepared_method_summary(class_def, setitem, narrowed)
                    return True
            getitem = lookup_method(class_def, "__getitem__")
            if getitem is None:
                continue
            narrowed = narrow_args_for_params(getitem, [narrowed_receiver, index])
            if narrowed is None:
                continue
            item_ref = solve_method_summary(
                class_def, getitem, narrowed[0], narrowed[1:]
            )
            item_set = writable_ref_value_type_set(item_ref)
            if item_set is None:
                raise TypeFlowError(
                    "sequence protocol item assignment requires __getitem__ returning ref[T]"
                )
            if not value_assignable_to_storage(value, item_set.to_storage_type()):
                raise TypeFlowError(
                    "cannot assign "
                    + f"{value.type_set.to_storage_type()} to sequence item type "
                    + f"{item_set.to_storage_type()}"
                )
            return True
        return False

    def _writable_ref_value_type_set(
        self: _ReferenceAssignmentHost, value: AbstractValue
    ) -> TypeSet | None:
        if value.type_set.is_top:
            return TypeSet.top()
        result = TypeSet.bottom()
        for member in value.type_set.members:
            if (
                member.kind not in {TypeKind.REF, TypeKind.VREF, TypeKind.UREF}
                or not member.args
            ):
                return None
            result = result.join(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                max_members=self.max_variant_members,
            )
        return result

    def _is_slice_value(self: _ReferenceAssignmentHost, value: AbstractValue) -> bool:
        return (
            not value.type_set.is_top and parse_type("slice") in value.type_set.members
        )

    def _check_int_index(
        self: _ReferenceAssignmentHost, index: AbstractValue, context: str
    ) -> None:
        if index.type_set.is_top:
            return
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if not type_set_assignable_to(index.type_set, "int64"):
            raise TypeFlowError(
                f"{context} expects int64 index, got {index.type_set.to_storage_type()}"
            )

    def _assign_ref(
        self: _ReferenceAssignmentHost, stmt: RefAssign, env: TypeEnv
    ) -> TypeEnv:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_known_ref_value = (
            # Cross-responsibility host contract.
            self._assign_known_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        ref_value, env = infer_expr_for_statement(stmt.ref, env)
        value, env = infer_expr_for_statement(stmt.value, env)
        return assign_known_ref_value(ref_value, stmt.ref, value, env)

    def _assign_ref_value(
        self: _ReferenceAssignmentHost, ref: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_known_ref_value = (
            # Cross-responsibility host contract.
            self._assign_known_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        ref_value, env = infer_expr_for_statement(ref, env)
        return assign_known_ref_value(ref_value, ref, value, env)

    def _assign_known_ref_value(
        self: _ReferenceAssignmentHost,
        ref_value: AbstractValue,
        ref: Expr | None,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        is_writable_typed_ref_value = (
            # Cross-responsibility host contract.
            self._is_writable_typed_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        writable_ref_value_type_set = (
            # Cross-responsibility host contract.
            self._writable_ref_value_type_set  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        record_param_mutation = (
            # Cross-responsibility host contract.
            self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        )
        is_current_effect_param = (
            # Cross-responsibility host contract.
            self._is_current_effect_param  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        if any(member.kind == TypeKind.CREF for member in ref_value.type_set.members):
            raise TypeFlowError("cannot assign through cref")
        if not is_writable_typed_ref_value(ref_value):
            raise TypeFlowError(
                f"cannot assign through {ref_value.type_set.to_storage_type()}"
            )
        item_set = writable_ref_value_type_set(ref_value)
        stored_value = value
        if item_set is not None and not type_set_assignable_to(
            value.type_set, item_set.to_storage_type()
        ):
            read_value = read_ref_like_value(value, env)
            if not type_set_assignable_to(
                read_value.type_set, item_set.to_storage_type()
            ):
                raise TypeFlowError(
                    "cannot assign "
                    + f"{value.type_set.to_storage_type()} through "
                    + f"{ref_value.type_set.to_storage_type()}"
                )
            stored_value = read_value
        if not ref_value.ref_targets and not ref_value.lvalue_targets:
            if isinstance(ref, Name):
                binding = env.lookup(ref.name)
                if binding is not None and binding.scope == "param":
                    return env
            if ref_value.param_ref_targets:
                for target in sorted(ref_value.param_ref_targets):
                    record_param_mutation(target)
                return env
            if isinstance(ref, Name) and is_current_effect_param(ref.name):
                record_param_mutation(ref.name)
                return env
            raise TypeFlowError("reference target is not statically known")
        current = env
        for target in sorted(ref_value.ref_targets):
            record_param_mutation(target)
            existing = current.lookup(target)
            if existing is not None and existing.declared_type is not None:
                check_assignable(existing.declared_type, stored_value)
            current = current.assign(
                target,
                stored_value,
                declared_type=existing.declared_type if existing else None,
                storage_type=existing.storage_type
                if existing
                else stored_value.type_set.to_storage_type(),
                initialized=True,
            )
        for target in sorted(ref_value.lvalue_targets, key=repr):
            assign_ref_lvalue_target = (
                # Cross-responsibility host contract.
                self._assign_ref_lvalue_target  # pyright: ignore[reportPrivateUsage]
            )
            current = assign_ref_lvalue_target(target, stored_value, current)
        return current

    def _is_current_effect_param(self: _ReferenceAssignmentHost, name: str) -> bool:
        effect_stack = (
            # Cross-responsibility host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        return bool(effect_stack and name in effect_stack[-1].param_indices)

    def _assign_ref_lvalue_target(
        self: _ReferenceAssignmentHost,
        target: tuple[object, ...],
        value: AbstractValue,
        env: TypeEnv,
        *,
        preserve_existing_possible: bool = False,
    ) -> TypeEnv:
        possible_value_field = (
            # Cross-responsibility host contract.
            self._possible_value_field  # pyright: ignore[reportPrivateUsage]
        )
        assign_field_value_with_receiver = (
            # Cross-responsibility host contract.
            self._assign_field_value_with_receiver  # pyright: ignore[reportPrivateUsage]
        )
        lvalue_owner_value_from_target = (
            # Cross-responsibility host contract.
            self._lvalue_owner_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_field = (
            # Cross-responsibility host contract.
            self._assign_value_field  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        assign_index_value = (
            # Cross-responsibility host contract.
            self._assign_index_value  # pyright: ignore[reportPrivateUsage]
        )
        clear_value_index_lvalue_target = (
            # Cross-responsibility host contract.
            self._clear_value_index_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_index_lvalue_target = (
            # Cross-responsibility host contract.
            self._assign_value_index_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        field_assignment_root_name = (
            # Cross-responsibility host contract.
            self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage]
        )
        record_param_mutation = (
            # Cross-responsibility host contract.
            self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        )
        if not target:
            raise TypeFlowError("reference target is not statically known")
        kind = target[0]
        if kind == "field" and len(target) == 3 and isinstance(target[2], str):
            owner_expr = lvalue_owner_expression_from_target(target[1])
            if owner_expr is not None:
                owner_value = self.infer_expr(owner_expr, env)
                previous = possible_value_field(owner_value, target[2], env)
                current = assign_field_value_with_receiver(
                    owner_expr, owner_value, target[2], value, env
                )
                if preserve_existing_possible and previous is not None:
                    current = current.with_maybe_value_field(
                        owner_value, target[2], previous
                    )
                return current
            owner_value = lvalue_owner_value_from_target(target[1], env)
            if owner_value is not None:
                previous = possible_value_field(owner_value, target[2], env)
                current = assign_value_field(owner_value, target[2], value, env)
                if preserve_existing_possible and previous is not None:
                    current = current.with_maybe_value_field(
                        owner_value, target[2], previous
                    )
                return current
            raise TypeFlowError("reference target is not statically known")
        if kind == "index" and len(target) == 3:
            owner_expr = lvalue_owner_expression_from_target(target[1])
            index_value = AbstractValue.of_type(
                literal_type(target[2]),
                const_value=target[2],
                origin="summary lvalue index",
            )
            if owner_expr is not None:
                if preserve_existing_possible:
                    receiver = self.infer_expr(owner_expr, env)
                    current = env.invalidate_value_fields(
                        receiver, preserve_possible=True
                    )
                    return clear_static_container_facts(
                        owner_expr, receiver, current, extra_values=(value,)
                    )
                return assign_index_value(
                    owner_expr,
                    Literal(target[2]),
                    value,
                    env,
                    allow_tuple_index_assignment=True,
                )
            if preserve_existing_possible:
                return clear_value_index_lvalue_target(target[1], value, env)
            return assign_value_index_lvalue_target(target[1], index_value, value, env)
        if kind == "index_dynamic" and len(target) in {2, 3}:
            owner_expr = lvalue_owner_expression_from_target(target[1])
            if owner_expr is None:
                return clear_value_index_lvalue_target(target[1], value, env)
            root_name = field_assignment_root_name(owner_expr)
            if root_name is not None:
                record_param_mutation(root_name)
            receiver = self.infer_expr(owner_expr, env)
            current = env.invalidate_value_fields(receiver)
            return clear_static_container_facts(owner_expr, receiver, current)
        raise TypeFlowError("reference target is not statically known")

    def _read_ref_lvalue_target(
        self: _ReferenceAssignmentHost, target: tuple[object, ...], env: TypeEnv
    ) -> AbstractValue | None:
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        lvalue_owner_value_from_target = (
            # Cross-responsibility host contract.
            self._lvalue_owner_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        field_storage_type = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_value_field = (
            # Cross-responsibility host contract.
            self._lookup_value_field  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        if not target:
            return None
        kind = target[0]
        if kind == "field" and len(target) == 3 and isinstance(target[2], str):
            owner_expr = lvalue_owner_expression_from_target(target[1])
            if owner_expr is not None:
                receiver = self.infer_expr(owner_expr, env)
                return field_access_with_value(
                    FieldAccess(owner_expr, target[2]), receiver, env
                )
            owner_value = lvalue_owner_value_from_target(target[1], env)
            if owner_value is None:
                return None
            storage_type = field_storage_type(owner_value, target[2])
            return lookup_value_field(owner_value, target[2], env, storage_type)
        if kind == "index" and len(target) == 3:
            owner_expr = lvalue_owner_expression_from_target(target[1])
            index_value = AbstractValue.of_type(
                literal_type(target[2]),
                const_value=target[2],
                origin="summary lvalue index",
            )
            if owner_expr is not None:
                receiver = self.infer_expr(owner_expr, env)
                return index_access_with_values(
                    IndexAccess(owner_expr, Literal(target[2])), receiver, index_value
                )
            owner_value = lvalue_owner_value_from_target(target[1], env)
            if owner_value is None:
                return None
            return index_access_with_values(
                IndexAccess(Literal(None), Literal(target[2])), owner_value, index_value
            )
        return None

    def _lvalue_owner_value_from_target(
        self: _ReferenceAssignmentHost, owner: object, env: TypeEnv
    ) -> AbstractValue | None:
        lvalue_owner_value_from_target = (
            # Cross-responsibility host contract.
            self._lvalue_owner_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        field_storage_type = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_value_field = (
            # Cross-responsibility host contract.
            self._lookup_value_field  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(owner, tuple) or not owner:
            return None
        owner_items = cast(tuple[object, ...], owner)
        kind = owner_items[0]
        if (
            kind == "object"
            and len(owner_items) == 3
            and isinstance(owner_items[1], tuple)
        ):
            storage_type = owner_items[2] if isinstance(owner_items[2], str) else None
            object_items = cast(tuple[object, ...], owner_items[1])
            object_ids = frozenset(str(item) for item in object_items)
            recovered = AbstractValue.bottom()
            for binding in env.bindings.values():
                if binding.value.object_ids & object_ids:
                    recovered = recovered.join(
                        binding.value, max_members=self.max_variant_members
                    )
            if not recovered.type_set.is_bottom:
                return recovered
            type_set = (
                TypeSet.from_iterable(type_members_from_storage_type(storage_type))
                if storage_type is not None
                else TypeSet.top()
            )
            return AbstractValue.from_type_set(
                type_set,
                storage_type=storage_type,
                object_ids=object_ids,
                origin="summary lvalue object",
            )
        if (
            kind == "field"
            and len(owner_items) == 3
            and isinstance(owner_items[2], str)
        ):
            base = lvalue_owner_value_from_target(owner_items[1], env)
            if base is None:
                return None
            storage_type = field_storage_type(base, owner_items[2])
            return lookup_value_field(base, owner_items[2], env, storage_type)
        if kind == "index" and len(owner_items) == 3:
            base = lvalue_owner_value_from_target(owner_items[1], env)
            if base is None:
                return None
            index = AbstractValue.of_type(
                literal_type(owner_items[2]),
                const_value=owner_items[2],
                origin="summary lvalue owner index",
            )
            return index_access_with_values(
                IndexAccess(Literal(None), Literal(owner_items[2])), base, index
            )
        return None
