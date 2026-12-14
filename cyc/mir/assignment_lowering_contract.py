"""Shared type contracts and MIR payload models for assignment lowering fragments."""

from __future__ import annotations

from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    NotRequired,
    Protocol,
    TypedDict,
    cast,
    overload,
)

from cyc.hir.class_assignment import ClassAssignmentOwner
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirCall,
    HirClass,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirSetType,
    HirSubscript,
    HirTupleType,
    HirType,
    HirVarDecl,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_models import (
    ArrayCleanupPayload,
    CleanupKind,
    ContainerFreePayload,
    TupleCleanupPayload,
    VariantCleanupPayload,
)
from cyc.mir.constructor_cleanup_state import (
    ConstructorCleanupContext as _ConstructorCleanupContext,
)
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = [
    "ArrayCleanupMetadata",
    "AssignmentLoweringHost",
    "CallableFreeMetadata",
    "DictSetPayload",
    "TupleDestroyMetadata",
    "callable_storage_abi",
    "resolved_sequence_setitem",
]


class TupleDestroyMetadata(TypedDict):
    """Describe recursive destruction metadata before overwriting a tuple."""

    tuple_type: HirTupleType
    callable_storage_abi: CallableStorageAbi | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    )
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    active_unwind: NotRequired[bool]


class ArrayCleanupMetadata(TypedDict):
    """Describe element cleanup scope before overwriting an array."""

    array_type: HirArrayType
    callable_storage_abi: CallableStorageAbi | None
    constructed_count: int
    owns_storage: bool
    active_unwind: NotRequired[bool]


class CallableFreeMetadata(TypedDict):
    """Describe the static HIR type when releasing a callable value."""

    type: HirType
    active_unwind: NotRequired[bool]


@dataclass(frozen=True, slots=True)
class DictSetPayload:
    """Encapsulate fixed fields and callable metadata extensions for dict assignment."""

    key_type: HirType
    value_type: HirType
    key: MirVar
    value: MirVar
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: CallableStorageMetadata

    def as_metadata(self) -> dict[str, object]:
        """Return the stable metadata dictionary consumed by MIR DICT_SET."""

        return {
            "key_type": self.key_type,
            "value_type": self.value_type,
            "key": self.key,
            "value": self.value,
            **self.callable_metadata,
            "callable_storage_abi": self.callable_storage_abi,
        }


def callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """Narrow the MIR compatibility field to recursive callable storage ABI.

    Args:
        variable: MIR variable carrying storage ABI metadata.

    Returns:
        Runtime-narrowed ABI metadata, or ``None`` if absent.

    Raises:
        TypeError: If the compatibility field is not the expected metadata type.
    """

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def resolved_sequence_setitem(target: HirSubscript) -> HirFunction | None:
    """Narrow the HIR subscript compatibility field to a resolved setitem function.

    Args:
        target: Semantically analyzed subscript assignment target.

    Returns:
        The ``__setitem__`` function resolved at HIR, or ``None`` if not applicable.
    """

    resolved = cast(object, target.resolved_setitem)
    return resolved if isinstance(resolved, HirFunction) else None


if TYPE_CHECKING:

    class AssignmentLoweringHost(Protocol):
        """Declare strongly typed capabilities consumed by assignment fragments from the host lowerer."""

        @property
        def _current_func(self) -> MirFunction: ...
        @_current_func.setter
        def _current_func(self, value: MirFunction) -> None: ...
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        def _var_map(self) -> dict[str, MirVar]: ...
        @_var_map.setter
        def _var_map(self, value: dict[str, MirVar]) -> None: ...
        @property
        def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]: ...
        @_match_narrowing_stack.setter
        def _match_narrowing_stack(
            self, value: list[dict[str, MirVar | None]]
        ) -> None: ...
        @property
        def _constructor_initialized_fields_stack(self) -> list[set[str]]: ...
        @_constructor_initialized_fields_stack.setter
        def _constructor_initialized_fields_stack(
            self, value: list[set[str]]
        ) -> None: ...
        @property
        def _constructor_cleanup_context_stack(
            self,
        ) -> list[_ConstructorCleanupContext]: ...
        @_constructor_cleanup_context_stack.setter
        def _constructor_cleanup_context_stack(
            self, value: list[_ConstructorCleanupContext]
        ) -> None: ...
        @property
        def _emitting_zero_cost_cleanup_landing(self) -> bool: ...
        @property
        def _propagating_exception_cleanup(self) -> bool: ...
        def _uses_zero_cost_exceptions(
            self, function: HirFunction | None = None
        ) -> bool: ...

        @overload
        def _canonical_type(self, typ: None) -> None: ...

        @overload
        def _canonical_type(self, typ: HirType) -> HirType: ...

        def _canonical_type(self, typ: HirType | None) -> HirType | None: ...

        def _lower_expr(
            self,
            expression: HirExpression,
        ) -> tuple[MirVar, HirType | None]: ...

        def _lower_expr_with_callable_abi_context(
            self,
            expr: HirExpression,
            *,
            expected_type: HirType | None = None,
            allow_clean_callable: bool = True,
        ) -> tuple[MirVar, HirType | None]:
            _ = expected_type, allow_clean_callable
            raise NotImplementedError

        def _expr_storage_type_hint(self, expr: HirExpression) -> HirType | None: ...

        def _type_can_use_clean_callable_storage_context(
            self,
            typ: HirType | None,
        ) -> bool: ...

        def _emit_class_assign(
            self,
            owner: ClassAssignmentOwner,
            target: MirVar,
        ) -> bool: ...

        def _set_current_block(self, block: MirBasicBlock) -> None: ...

        def _mark_constructor_self_field_initializer(
            self, stmt: HirAssign
        ) -> bool: ...

        def _lower_assignment_value(
            self, stmt: HirAssign
        ) -> tuple[MirVar, HirType | None]: ...

        def _assignment_storage_type(
            self,
            target: HirExpression,
            target_alloc: MirVar | None,
        ) -> HirType | None: ...

        def _store_constructor_member_target(
            self,
            stmt: HirAssign,
            val: MirVar,
            *,
            is_constructor_field_initializer: bool,
        ) -> None: ...

        def _store_name_target(self, stmt: HirAssign, val: MirVar) -> None: ...

        def _ensure_destructure_target_storage(
            self,
            target: HirExpression,
            elem_type: HirType,
        ) -> None: ...

        def _store_destructured_value(
            self,
            target: HirExpression,
            val: MirVar,
        ) -> None: ...

        def _reject_clean_callable_to_legacy_slot_if_needed(
            self,
            alloc: MirVar,
            value: MirVar,
            source_expr: HirExpression | None = None,
            *,
            force_legacy_slot: bool = False,
        ) -> MirVar:
            _ = force_legacy_slot
            raise NotImplementedError

        def _has_registered_cleanup_owner(self, variable_name: str) -> bool: ...

        def _emit_registered_cleanup_before_store(
            self,
            variable_name: str,
        ) -> MirVar | None: ...

        def _mark_cleanup_owner_reinitialized(
            self,
            variable_name: str,
            *,
            push_dynamic_slot: bool = True,
        ) -> None: ...

        def _store_class_cleanup_initialized_flag(
            self,
            flag: MirVar | None,
            value: bool,
        ) -> None: ...

        def _emit_class_fields_cleanup_for_addr(
            self,
            obj_ref: MirVar,
            class_name: str | None,
            initialized_fields: list[str] | None = None,
        ) -> None: ...

        def _project_dict_value_callable_metadata(
            self,
            dict_var: MirVar | None,
            dict_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> CallableStorageMetadata: ...

        def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool: ...

        def _lower_subscript_addr(self, expr: HirSubscript) -> MirVar | None: ...

        def _lower_slice_assign(self, target: HirSubscript, value: MirVar) -> bool: ...

        def _assignment_target_addr(
            self,
            _target: HirExpression,
        ) -> MirVar | None: ...

        def _store_to_existing_target(
            self,
            _target: HirExpression,
            _value: MirVar,
            *,
            cleanup_existing: bool = True,
        ) -> None:
            _ = cleanup_existing

        def _store_to_subscript_target(
            self,
            _target: HirSubscript,
            _value: MirVar,
            *,
            cleanup_existing: bool,
        ) -> None: ...

        def _emit_dict_set(
            self,
            _target: HirSubscript,
            _value: MirVar,
            _dict_type: HirDictType,
        ) -> None: ...

        def _store_to_addr(
            self,
            _address: MirVar,
            _value: MirVar,
            _target_type: HirType,
            *,
            cleanup_existing: bool = True,
        ) -> None:
            _ = cleanup_existing

        def _assign_target_alloc(self, _target: HirNameRef) -> MirVar | None: ...

        def _required_target_type(self, _target: HirExpression) -> HirType: ...

        def _sync_assignment_callable_storage_metadata(
            self,
            _target: MirVar,
            _value: MirVar,
        ) -> None: ...

        def _is_slice_assignment_target(self, _target: HirSubscript) -> bool: ...

        def _emit_sequence_protocol_setitem(
            self,
            _target: HirSubscript,
            _value: MirVar,
        ) -> None: ...

        def _invalidate_match_narrowing_for_name_assignment(
            self,
            _target: HirNameRef,
            _address: MirVar,
        ) -> None: ...

        def _invalidate_match_narrowing_for_assignment_target(
            self,
            _target: HirExpression,
            _address: MirVar,
        ) -> None: ...

        def _lower_tuple_destructure(
            self,
            stmt: HirAssign,
            val: MirVar,
            val_type: HirType | None,
        ) -> None: ...

        def _lower_ref_ptr_arith(
            self,
            stmt: HirAssign,
            alloc: MirVar,
            val: MirVar,
        ) -> None: ...

        def _emit_constructor_assignment_to_target(
            self,
            _statement: HirAssign,
            *,
            is_constructor_field_initializer: bool,
            target_type_hint: HirType | None = None,
        ) -> bool:
            _ = is_constructor_field_initializer, target_type_hint
            raise NotImplementedError

        def _emit_constructor_self_field_overwrite_cleanup_if_needed(
            self,
            _statement: HirAssign,
        ) -> None: ...

        def _mark_constructor_self_field_runtime_initialized(
            self,
            _statement: HirAssign,
        ) -> None: ...

        def _is_constructor_self_field_assign(
            self,
            _statement: HirAssign,
        ) -> bool: ...

        def _emit_destructor_for_address(
            self,
            addr: MirVar,
            typ: HirType | None,
        ) -> None: ...

        def _type_needs_cleanup(self, value_type: HirType | None) -> bool: ...

        def _class_name_from_type(self, typ: HirType | None) -> str | None: ...

        def _class_field_type_for_attr(self, attr: HirAttr) -> HirType | None: ...

        def _constructor_class_for_call(self, call: HirCall) -> HirClass | None: ...

        def _resolved_constructor_for_call(
            self,
            call: HirCall,
        ) -> HirFunction | None: ...

        def _lower_constructor_arg_exprs(
            self,
            ctor: HirFunction | None,
            call: HirCall,
        ) -> list[MirVar]: ...

        def _guard_class_cleanup_for_name(self, variable_name: str) -> MirVar | None: ...
        def _emit_guarded_class_destructor(
            self, variable_name: str, class_name: str | None, initialized_flag: MirVar
        ) -> None: ...

        def _emit_constructor_call(
            self,
            *,
            class_name: str | None,
            self_var: MirVar,
            ctor: HirFunction | None,
            args: list[MirVar],
            unwind_label: str | None = None,
        ) -> None:
            _ = class_name, self_var, ctor, args, unwind_label

        def _lower_lvalue_addr(
            self,
            expression: HirExpression,
            *,
            use_narrowing: bool = True,
        ) -> MirVar:
            _ = use_narrowing
            raise NotImplementedError

        def _copy_callable_storage_abi(
            self,
            target: MirVar,
            source: MirVar | None,
        ) -> None: ...

        def _module_global_for_decl(self, declaration: HirVarDecl) -> MirVar | None: ...

        def _emit_sequence_protocol_method_call(
            self,
            obj_var: MirVar,
            method: HirFunction,
            args: list[MirVar],
            result: MirVar,
        ) -> None: ...

        def _variant_needs_cleanup(self, value_type: HirType | None) -> bool: ...

        def _tuple_needs_cleanup(self, value_type: HirType | None) -> bool: ...

        def _emit_variant_destructor_for_addr(
            self,
            address: MirVar,
            variant_type: HirType | None,
        ) -> None: ...

        def _callable_storage_abi_for_clean_signature(
            self,
            typ: HirType | None,
        ) -> CallableStorageAbi | None: ...

        def _array_static_size_value(self, array_type: HirArrayType) -> int: ...

        def _container_free_callable_metadata(
            self,
            container_var: MirVar,
            kind: str,
        ) -> CallableStorageMetadata: ...

        def _emit_class_destructor_for_addr(
            self,
            address: MirVar,
            class_name: str | None,
        ) -> None: ...

        def _emit_assignment_tuple_destructor(
            self, addr: MirVar, tuple_type: HirTupleType
        ) -> None: ...
        def _emit_assignment_array_destructor(
            self, addr: MirVar, array_type: HirArrayType
        ) -> None: ...
        def _owned_cleanup_may_unwind(self, typ: HirType) -> bool: ...
        def _owned_cleanup_has_user_destructor(
            self, typ: HirType, visiting: set[str] | None = None
        ) -> bool: ...
        @property
        def _dynamic_cleanup_stack(self) -> MirVar | None: ...
        def _class_has_cleanup_effect(
            self, class_name: str, visiting: set[str] | None = None
        ) -> bool: ...
        def _dynamic_slot_var_for_alloc(self, alloc: MirVar) -> MirVar: ...
        def _emit_dynamic_cleanup_destroy_slot(
            self, slot_var: MirVar, *, active_unwind: bool = False
        ) -> None: ...
        @property
        def _array_elem_guard_state(self) -> dict[str, tuple[MirVar, MirVar]]: ...
        @property
        def _field_assigned_names(self) -> frozenset[str]: ...
        @property
        def _has_ref_deref_assignment(self) -> bool: ...
        @property
        def _class_field_guard_state(
            self,
        ) -> dict[str, tuple[MirVar, MirVar, str]]: ...
        @property
        def _ref_owner_state(
            self,
        ) -> dict[str, tuple[MirVar, MirVar, MirVar]]: ...
        @property
        def _ref_expr_owners(
            self,
        ) -> dict[str, tuple[int, MirVar, MirVar]]: ...
        @property
        def _dynamic_slot_vars(self) -> dict[str, MirVar]: ...
        _class_fields: dict[str, dict[str, int]]
        def _alloc_for_name(self, name: str) -> MirVar | None: ...
        def _emit_dynamic_cleanup_push(
            self,
            *,
            ptr_var: MirVar,
            kind: CleanupKind,
            hir_type: HirType | None,
            class_name: str | None = None,
            owns_heap: bool = False,
            guarded_elements: bool = False,
            guarded_fields: bool = False,
            slot_var: MirVar | None = None,
        ) -> MirVar | None: ...
        def _emit_dynamic_cleanup_deactivate_for_alloc(self, alloc: MirVar) -> None: ...
        def _emit_aggregate_destructor_for_addr(
            self,
            allocation: MirVar,
            payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload,
        ) -> None: ...
        def _emit_container_destructor_for_addr(
            self, allocation: MirVar, payload: ContainerFreePayload
        ) -> None: ...
        def _emit_assignment_container_destructor(
            self,
            addr: MirVar,
            storage_type: HirType,
            container_type: HirListType | HirDictType | HirSetType,
            kind: str,
        ) -> None: ...
        def _emit_assignment_callable_destructor(
            self, addr: MirVar, storage_type: HirType, callable_type: HirFuncType
        ) -> None: ...
        def _direct_constructor_call(
            self, expr: HirExpression | None
        ) -> HirCall | None: ...

else:

    class AssignmentLoweringHost:
        """Provide a runtime empty base class that does not affect the lowerer MRO."""
