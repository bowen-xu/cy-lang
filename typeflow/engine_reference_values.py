"""TypeFlow reference and lvalue value responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["ReferenceValues"]

from dataclasses import replace

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.lvalue_analysis import lvalue_expression_root_name
from typeflow.model import (
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    Name,
    RefOf,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _ReferenceValuesHost(Protocol):
    """Declare the minimal host contract required for ref/vref/lvalue analysis."""

    max_variant_members: int
    infer_expr: Callable[..., AbstractValue]
    _resolve_annotation: Callable[..., str | None]
    _check_assignable: Callable[..., None]
    _validate_vref_annotation: Callable[..., None]
    _lvalue_owner_target_for_expr: Callable[..., str | tuple[object, ...] | None]
    _field_storage_type: Callable[..., str]
    _is_slice_value: Callable[..., bool]
    _index_access_with_values: Callable[..., AbstractValue]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _field_access_with_value: Callable[..., AbstractValue]
    _apply_sequence_getitem_effects: Callable[..., TypeEnv]
    _reject_deallocated_region_value: Callable[..., AbstractValue]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _interface_constraint: Callable[..., tuple[str, dict[str, str]]]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _lookup_interface_by_name: Callable[..., InterfaceDef | None]
    _lookup_soft_interface_class_by_name: Callable[..., ClassDef | None]
    _type_assignable_to: Callable[..., bool]
    _class_satisfies_interface: Callable[..., bool]
    _infer_sequence_getitem_raw: Callable[..., AbstractValue | None]
    _writable_ref_value_type_set: Callable[..., TypeSet | None]
    _has_derefable_ref_type: Callable[..., bool]
    _read_ref_lvalue_target: Callable[..., AbstractValue | None]
    _deref_storage_value: Callable[..., AbstractValue]

    _infer_ref_of: Callable[..., AbstractValue]
    _infer_rvalue_ref_of: Callable[..., AbstractValue]
    _infer_rvalue_ref_of_with_value: Callable[..., AbstractValue]
    _infer_field_ref_of: Callable[..., AbstractValue]
    _infer_field_ref_of_with_value: Callable[..., AbstractValue]
    _infer_field_ref_of_with_lvalue: Callable[..., AbstractValue]
    _infer_index_ref_of: Callable[..., AbstractValue]
    _infer_index_ref_of_with_index: Callable[..., AbstractValue]
    _infer_index_ref_of_with_values: Callable[..., AbstractValue]
    _infer_index_ref_of_with_lvalue: Callable[..., AbstractValue]
    _infer_lvalue_expr_for_statement: Callable[
        ...,
        tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None],
    ]
    _ref_value_for_lvalue: Callable[..., AbstractValue]
    _vref_interface_target_allows_runtime_value: Callable[..., bool]
    _vref_runtime_value_type: Callable[..., TypeKey | None]
    _vref_runtime_type_assignable_to_target: Callable[..., bool]
    _index_lvalue_target: Callable[..., tuple[object, ...]]
    _index_reference_target_is_addressable: Callable[..., bool]
    _infer_deref: Callable[..., AbstractValue]
    _deref_value: Callable[..., AbstractValue]


class ReferenceValues:
    """Infer ref/cref/vref, deref, and addressable lvalue values."""

    def _infer_ref_of(
        self: _ReferenceValuesHost, expr: RefOf, env: TypeEnv
    ) -> AbstractValue:
        infer_field_ref_of = (
            # Cross-responsibility host contract.
            self._infer_field_ref_of  # pyright: ignore[reportPrivateUsage]
        )
        infer_index_ref_of = (
            # Cross-responsibility host contract.
            self._infer_index_ref_of  # pyright: ignore[reportPrivateUsage]
        )
        infer_rvalue_ref_of = (
            # Cross-responsibility host contract.
            self._infer_rvalue_ref_of  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        vref_interface_target_allows_runtime_value = (
            # Cross-responsibility host contract.
            self._vref_interface_target_allows_runtime_value  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        validate_vref_annotation = (
            # Cross-responsibility host contract.
            self._validate_vref_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr.target, FieldAccess):
            return infer_field_ref_of(expr, env)
        if isinstance(expr.target, IndexAccess):
            return infer_index_ref_of(expr, env)
        if not isinstance(expr.target, Name):
            if expr.kind in {"ref", "cref", "vref"}:
                return infer_rvalue_ref_of(expr, env)
            raise TypeFlowError(
                "reference target must be a name, field, or index lvalue"
            )
        binding = env.lookup(expr.target.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{expr.target.name}' is not definitely initialized"
            )
        if binding.deleted:
            raise TypeFlowError(
                f"ref variable {expr.target.name} has already been deleted"
            )
        kind = expr.kind
        if kind not in {"ref", "cref", "vref", "uref"}:
            raise TypeFlowError(f"unknown reference kind '{kind}'")
        target_type = (
            resolve_annotation(expr.target_type)
            if expr.target_type is not None
            else None
        )
        if target_type is not None and not (
            kind == "vref"
            and vref_interface_target_allows_runtime_value(target_type, binding.value)
        ):
            check_assignable(target_type, binding.value)
        storage_target = (
            target_type
            or binding.storage_type
            or binding.value.type_set.to_storage_type()
        )
        storage = "uref" if kind == "uref" else f"{kind}[{storage_target}]"
        if kind == "vref":
            validate_vref_annotation(storage)
        ref_value = AbstractValue.of_type(
            storage,
            ref_targets=(expr.target.name,),
            borrow_targets=(expr.target.name,),
            local_ref_targets=(expr.target.name,) if binding.scope == "local" else (),
            origin=f"{kind} {expr.target.name}",
        )
        if kind == "cref" and binding.value.const_value is not UNKNOWN_CONST:
            ref_value = replace(ref_value, const_value=binding.value.const_value)
        return ref_value

    def _infer_rvalue_ref_of(
        self: _ReferenceValuesHost, expr: RefOf, env: TypeEnv
    ) -> AbstractValue:
        value = self.infer_expr(expr.target, env)
        infer_rvalue_ref_of_with_value = (
            # Cross-responsibility host contract.
            self._infer_rvalue_ref_of_with_value  # pyright: ignore[reportPrivateUsage]
        )
        return infer_rvalue_ref_of_with_value(expr, value)

    def _infer_rvalue_ref_of_with_value(
        self: _ReferenceValuesHost, expr: RefOf, value: AbstractValue
    ) -> AbstractValue:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        vref_interface_target_allows_runtime_value = (
            # Cross-responsibility host contract.
            self._vref_interface_target_allows_runtime_value  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        validate_vref_annotation = (
            # Cross-responsibility host contract.
            self._validate_vref_annotation  # pyright: ignore[reportPrivateUsage]
        )
        target_type = (
            resolve_annotation(expr.target_type)
            if expr.target_type is not None
            else value.type_set.to_storage_type()
        )
        if not (
            expr.kind == "vref"
            and vref_interface_target_allows_runtime_value(target_type, value)
        ):
            check_assignable(target_type, value)
        storage = f"{expr.kind}[{target_type}]"
        if expr.kind == "vref":
            validate_vref_annotation(storage)
        ref_value = AbstractValue.of_type(
            storage,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            local_ref_targets=value.local_ref_targets,
            param_ref_targets=value.param_ref_targets,
            origin=f"{expr.kind} temporary",
        )
        if expr.kind == "cref" and value.const_value is not UNKNOWN_CONST:
            ref_value = replace(ref_value, const_value=value.const_value)
        return ref_value

    def _infer_field_ref_of(
        self: _ReferenceValuesHost, expr: RefOf, env: TypeEnv
    ) -> AbstractValue:
        infer_field_ref_of_with_value = (
            # Cross-responsibility host contract.
            self._infer_field_ref_of_with_value  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, FieldAccess):
            raise TypeFlowError("field reference target requires a named receiver")
        receiver_value = self.infer_expr(expr.target.receiver, env)
        return infer_field_ref_of_with_value(expr, receiver_value, env)

    def _infer_field_ref_of_with_value(
        self: _ReferenceValuesHost,
        expr: RefOf,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        lvalue_owner_target_for_expr = (
            # Cross-responsibility host contract.
            self._lvalue_owner_target_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_field_ref_of_with_lvalue = (
            # Cross-responsibility host contract.
            self._infer_field_ref_of_with_lvalue  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, FieldAccess):
            raise TypeFlowError("field reference target requires a named receiver")
        receiver_name = lvalue_expression_root_name(expr.target.receiver)
        lvalue_owner = lvalue_owner_target_for_expr(expr.target.receiver, env)
        return infer_field_ref_of_with_lvalue(
            expr, receiver_value, receiver_name, lvalue_owner, env
        )

    def _infer_field_ref_of_with_lvalue(
        self: _ReferenceValuesHost,
        expr: RefOf,
        receiver_value: AbstractValue,
        receiver_name: str | None,
        lvalue_owner: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        field_storage_type = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        ref_value_for_lvalue = (
            # Cross-responsibility host contract.
            self._ref_value_for_lvalue  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, FieldAccess):
            raise TypeFlowError("field reference target requires a named receiver")
        if receiver_name is None or lvalue_owner is None:
            raise TypeFlowError("field reference target requires a named receiver")
        binding = env.lookup(receiver_name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{receiver_name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(
                f"ref variable {receiver_name} has already been deleted"
            )
        field_type = field_storage_type(receiver_value, expr.target.field_name)
        return ref_value_for_lvalue(
            kind=expr.kind,
            target_type=expr.target_type,
            actual_value=AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(field_type)),
                storage_type=field_type,
                origin=f"field {expr.target.field_name}",
            ),
            owner_name=receiver_name,
            owner_scope=binding.scope,
            lvalue_target=("field", lvalue_owner, expr.target.field_name),
            origin=f"{expr.kind} {receiver_name}.{expr.target.field_name}",
        )

    def _infer_index_ref_of(
        self: _ReferenceValuesHost, expr: RefOf, env: TypeEnv
    ) -> AbstractValue:
        infer_index_ref_of_with_index = (
            # Cross-responsibility host contract.
            self._infer_index_ref_of_with_index  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        index = self.infer_expr(expr.target.index, env)
        return infer_index_ref_of_with_index(expr, index, env)

    def _infer_index_ref_of_with_index(
        self: _ReferenceValuesHost, expr: RefOf, index: AbstractValue, env: TypeEnv
    ) -> AbstractValue:
        infer_index_ref_of_with_values = (
            # Cross-responsibility host contract.
            self._infer_index_ref_of_with_values  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        receiver_expr = expr.target.receiver
        receiver = self.infer_expr(receiver_expr, env)
        return infer_index_ref_of_with_values(expr, receiver, index, env)

    def _infer_index_ref_of_with_values(
        self: _ReferenceValuesHost,
        expr: RefOf,
        receiver: AbstractValue,
        index: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        lvalue_owner_target_for_expr = (
            # Cross-responsibility host contract.
            self._lvalue_owner_target_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_index_ref_of_with_lvalue = (
            # Cross-responsibility host contract.
            self._infer_index_ref_of_with_lvalue  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        receiver_expr = expr.target.receiver
        receiver_name = lvalue_expression_root_name(receiver_expr)
        lvalue_owner = lvalue_owner_target_for_expr(receiver_expr, env)
        return infer_index_ref_of_with_lvalue(
            expr, receiver, index, receiver_name, lvalue_owner, env
        )

    def _infer_index_ref_of_with_lvalue(
        self: _ReferenceValuesHost,
        expr: RefOf,
        receiver: AbstractValue,
        index: AbstractValue,
        receiver_name: str | None,
        lvalue_owner: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        is_slice_value = (
            # Cross-responsibility host contract.
            self._is_slice_value  # pyright: ignore[reportPrivateUsage]
        )
        index_reference_target_is_addressable = (
            # Cross-responsibility host contract.
            self._index_reference_target_is_addressable  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        ref_value_for_lvalue = (
            # Cross-responsibility host contract.
            self._ref_value_for_lvalue  # pyright: ignore[reportPrivateUsage]
        )
        index_lvalue_target = (
            # Cross-responsibility host contract.
            self._index_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        if receiver_name is None or lvalue_owner is None:
            raise TypeFlowError("indexed reference target requires a named receiver")
        binding = env.lookup(receiver_name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{receiver_name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(
                f"ref variable {receiver_name} has already been deleted"
            )
        if is_slice_value(index):
            raise TypeFlowError("slice reference targets are not supported")
        if not index_reference_target_is_addressable(receiver, index):
            raise TypeFlowError("indexed reference target is not addressable")
        item_value = index_access_with_values(expr.target, receiver, index)
        return ref_value_for_lvalue(
            kind=expr.kind,
            target_type=expr.target_type,
            actual_value=item_value,
            owner_name=receiver_name,
            owner_scope=binding.scope,
            lvalue_target=index_lvalue_target(lvalue_owner, index, expr.target.index),
            origin=f"{expr.kind} {receiver_name}[]",
        )

    def _infer_lvalue_expr_for_statement(
        self: _ReferenceValuesHost,
        expr: Expr,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None]:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_lvalue_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_lvalue_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_sequence_getitem_effects = (
            # Cross-responsibility host contract.
            self._apply_sequence_getitem_effects  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        index_lvalue_target = (
            # Cross-responsibility host contract.
            self._index_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, Name):
            value, current = infer_expr_for_statement(expr, env)
            return value, current, expr.name, expr.name
        if isinstance(expr, FieldAccess):
            receiver, current, root_name, owner = infer_lvalue_expr_for_statement(
                expr.receiver, env
            )
            value = field_access_with_value(expr, receiver, current)
            return (
                value,
                current,
                root_name,
                ("field", owner, expr.field_name) if owner is not None else None,
            )
        if isinstance(expr, IndexAccess):
            receiver, current, root_name, owner = infer_lvalue_expr_for_statement(
                expr.receiver, env
            )
            index, current = infer_expr_for_statement(expr.index, current)
            value = index_access_with_values(expr, receiver, index)
            current = apply_sequence_getitem_effects(
                expr.receiver, receiver, expr.index, index, current
            )
            value = reject_deallocated_region_value(value, current, "index access")
            return (
                value,
                current,
                root_name,
                index_lvalue_target(owner, index, expr.index)
                if owner is not None
                else None,
            )
        value, current = infer_expr_for_statement(expr, env)
        return value, current, None, None

    def _ref_value_for_lvalue(
        self: _ReferenceValuesHost,
        *,
        kind: str,
        target_type: str | None,
        actual_value: AbstractValue,
        owner_name: str,
        owner_scope: str,
        lvalue_target: tuple[object, ...],
        origin: str,
    ) -> AbstractValue:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        vref_interface_target_allows_runtime_value = (
            # Cross-responsibility host contract.
            self._vref_interface_target_allows_runtime_value  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        validate_vref_annotation = (
            # Cross-responsibility host contract.
            self._validate_vref_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if kind not in {"ref", "cref", "vref", "uref"}:
            raise TypeFlowError(f"unknown reference kind '{kind}'")
        resolved_target = (
            resolve_annotation(target_type) if target_type is not None else None
        )
        if resolved_target is not None and not (
            kind == "vref"
            and vref_interface_target_allows_runtime_value(
                resolved_target, actual_value
            )
        ):
            check_assignable(resolved_target, actual_value)
        storage = (
            "uref"
            if kind == "uref"
            else f"{kind}[{resolved_target or actual_value.type_set.to_storage_type()}]"
        )
        if kind == "vref":
            validate_vref_annotation(storage)
        local_targets = (owner_name,) if owner_scope == "local" else ()
        return AbstractValue.of_type(
            storage,
            borrow_targets=(owner_name,),
            lvalue_targets=(lvalue_target,),
            local_ref_targets=local_targets,
            origin=origin,
        )

    def _vref_interface_target_allows_runtime_value(
        self: _ReferenceValuesHost, target_type: str, value: AbstractValue
    ) -> bool:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft_interface_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        vref_runtime_value_type = (
            # Cross-responsibility host contract.
            self._vref_runtime_value_type  # pyright: ignore[reportPrivateUsage]
        )
        vref_runtime_type_assignable_to_target = (
            # Cross-responsibility host contract.
            self._vref_runtime_type_assignable_to_target  # pyright: ignore[reportPrivateUsage]
        )
        target_members = annotation_members(target_type)
        if len(target_members) != 1:
            return False
        target_name, _ = interface_constraint(str(target_members[0]))
        target_class = lookup_class_by_name(target_name)
        target_interface = lookup_interface_by_name(target_name)
        target_soft_interface = lookup_soft_interface_class_by_name(target_name)
        if (
            target_class is None
            and target_interface is None
            and target_soft_interface is None
        ):
            return False
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        runtime_types = tuple(
            vref_runtime_value_type(member) for member in value.type_set.members
        )
        if any(runtime_type is None for runtime_type in runtime_types):
            return False
        return all(
            vref_runtime_type_assignable_to_target(runtime_type, target_members[0])
            for runtime_type in runtime_types
            if runtime_type is not None
        )

    def _vref_runtime_value_type(
        self: _ReferenceValuesHost, member: TypeKey
    ) -> TypeKey | None:
        if (
            member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
            and member.args
        ):
            return member.args[0]
        return member

    def _vref_runtime_type_assignable_to_target(
        self: _ReferenceValuesHost, runtime_type: TypeKey, target_type: TypeKey
    ) -> bool:
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_satisfies_interface = (
            # Cross-responsibility host contract.
            self._class_satisfies_interface  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft_interface_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        if runtime_type.kind != TypeKind.CLASS or target_type.kind != TypeKind.CLASS:
            return False
        if type_assignable_to(runtime_type, target_type):
            return True
        target_name = str(target_type)
        class_def = lookup_class_by_name(str(runtime_type))
        if class_def is None:
            return False
        interface_name, _ = interface_constraint(target_name)
        if lookup_interface_by_name(interface_name) is not None:
            return class_satisfies_interface(
                class_def, target_name, class_name=str(runtime_type)
            )
        return lookup_soft_interface_class_by_name(target_name) is not None

    def _index_lvalue_target(
        self: _ReferenceValuesHost,
        owner: str | tuple[object, ...],
        index: AbstractValue,
        index_expr: Expr | None = None,
    ) -> tuple[object, ...]:
        if index.const_value is not UNKNOWN_CONST:
            try:
                _ = hash(index.const_value)
            except TypeError:
                if index_expr is not None:
                    return ("index_dynamic", owner, index_expr)
            else:
                return ("index", owner, index.const_value)
        if index_expr is not None:
            return ("index_dynamic", owner, index_expr)
        return ("index_dynamic", owner)

    def _index_reference_target_is_addressable(
        self: _ReferenceValuesHost, receiver: AbstractValue, index: AbstractValue
    ) -> bool:
        infer_sequence_getitem_raw = (
            # Cross-responsibility host contract.
            self._infer_sequence_getitem_raw  # pyright: ignore[reportPrivateUsage]
        )
        writable_ref_value_type_set = (
            # Cross-responsibility host contract.
            self._writable_ref_value_type_set  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            return True
        if receiver.type_set.is_bottom:
            return False
        for member in receiver.type_set.members:
            if member.kind == TypeKind.REF and member.args:
                continue
            if member.kind in {TypeKind.LIST, TypeKind.DICT, TypeKind.ARRAY}:
                continue
            sequence_item = infer_sequence_getitem_raw(receiver, member, index)
            if (
                sequence_item is not None
                and writable_ref_value_type_set(sequence_item) is not None
            ):
                continue
            if member.kind == TypeKind.TUPLE:
                if isinstance(index.const_value, int):
                    continue
                if member.args and all(arg == member.args[0] for arg in member.args):
                    continue
            return False
        return True

    def _infer_deref(
        self: _ReferenceValuesHost, expr: Deref, env: TypeEnv
    ) -> AbstractValue:
        ref_value = self.infer_expr(expr.ref, env)
        deref_value = (
            # Cross-responsibility host contract.
            self._deref_value  # pyright: ignore[reportPrivateUsage]
        )
        return deref_value(ref_value, env)

    def _deref_value(
        self: _ReferenceValuesHost, ref_value: AbstractValue, env: TypeEnv
    ) -> AbstractValue:
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        has_derefable_ref_type = (
            # Cross-concern host contract.
            self._has_derefable_ref_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_lvalue_target = (
            # Cross-concern host contract.
            self._read_ref_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        deref_storage_value = (
            # Cross-concern host contract.
            self._deref_storage_value  # pyright: ignore[reportPrivateUsage]
        )
        _ = reject_deallocated_region_value(ref_value, env, "deref")
        if ref_value.ref_targets and has_derefable_ref_type(ref_value):
            value = AbstractValue.bottom()
            for target in sorted(ref_value.ref_targets):
                binding = env.lookup(target)
                if binding is None or not binding.initialized:
                    raise TypeFlowError(
                        f"reference target '{target}' is not definitely initialized"
                    )
                if binding.deleted:
                    raise TypeFlowError(
                        f"ref variable {target} has already been deleted"
                    )
                if binding.moved:
                    raise TypeFlowError(f"binding '{target}' has been moved")
                checked = reject_deallocated_region_value(
                    binding.value, env, f"reference target '{target}'"
                )
                value = value.join(checked, max_members=self.max_variant_members)
            return reject_deallocated_region_value(value, env, "deref")
        if ref_value.lvalue_targets and has_derefable_ref_type(ref_value):
            value = AbstractValue.bottom()
            for target in sorted(ref_value.lvalue_targets, key=repr):
                checked = read_ref_lvalue_target(target, env)
                if checked is not None:
                    value = value.join(checked, max_members=self.max_variant_members)
            if not value.type_set.is_bottom:
                return reject_deallocated_region_value(value, env, "deref")
        if ref_value.type_set.is_top:
            return AbstractValue.unknown(origin="deref")
        value = deref_storage_value(ref_value)
        return reject_deallocated_region_value(value, env, "deref")
