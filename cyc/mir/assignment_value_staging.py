"""Stage an owned assignment RHS before overwriting old storage."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Literal, Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import (
    CleanupOwnershipKind,
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

__all__: list[str] = [
    "DynamicSlotOwnedReplacementHost",
    "OwnedAssignmentStagingHost",
    "copy_pointee_callable_storage_abi",
    "emit_conditional_retired_destructor",
    "replace_dynamic_slot_throwing_owned_value",
    "replace_throwing_owned_value",
    "staged_owned_assignment",
    "throwing_owned_replacement_kind",
]


def copy_pointee_callable_storage_abi(
    host: OwnedAssignmentStagingHost,
    dest: MirVar,
    source: MirVar,
    value_type: HirType | None,
) -> None:
    """Copy callable storage ABI from ``source`` to a value slot, unwrapping ref/ptr layers."""

    if isinstance(value_type, (HirRefType, HirCrefType)):
        host._copy_callable_storage_abi(dest, source)  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
        return
    src_abi = source.callable_storage_abi
    ref_inner_abi = source.ref_inner_callable_storage_abi
    has_ref_layer = (
        (isinstance(src_abi, CallableStorageAbi) and src_abi.kind == "ref")
        or source.ref_inner_callable_abi is not None
        or isinstance(ref_inner_abi, CallableStorageAbi)
    )
    if has_ref_layer:
        inner_abi: CallableStorageAbi | None = (
            src_abi.child("ref")
            if isinstance(src_abi, CallableStorageAbi) and src_abi.kind == "ref"
            else (
                ref_inner_abi
                if isinstance(ref_inner_abi, CallableStorageAbi)
                else None
            )
        )
        if inner_abi is not None:
            dest.callable_storage_abi = inner_abi
            for field_name, field_value in project_callable_storage_fields_for_abi(
                inner_abi
            ).items():
                setattr(dest, field_name, field_value)
            if inner_abi.kind == "callable" and isinstance(value_type, HirFuncType):
                dest.callable_abi = "clean"
        if source.ref_inner_callable_abi is not None and isinstance(
            value_type, HirFuncType
        ):
            dest.callable_abi = source.ref_inner_callable_abi
        return
    host._copy_callable_storage_abi(dest, source)  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract


class OwnedAssignmentStagingHost(Protocol):
    """Declare MIR and cleanup collaboration capabilities required for RHS staging."""

    @property
    def _current_func(self) -> MirFunction: ...

    @property
    def _current_block(self) -> MirBasicBlock: ...

    @property
    def _cleanup_vars(self) -> list[CleanupEntry]: ...

    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _type_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _owned_cleanup_may_unwind(
        self, typ: HirType, visiting: set[str] | None = None
    ) -> bool: ...
    def _owned_cleanup_has_user_destructor(
        self, typ: HirType, visiting: set[str] | None = None
    ) -> bool: ...
    def _tuple_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _variant_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _copy_callable_storage_abi(self, target: MirVar, source: MirVar) -> None: ...
    def _class_name_from_type(self, typ: HirType | None) -> str | None: ...
    def _class_fields_have_cleanup_effect(
        self, class_name: str, visiting: set[str] | None = None
    ) -> bool: ...
    def _class_needs_owned_value_copy(
        self, class_name: str, visiting: set[str] | None = None
    ) -> bool: ...
    def _register_initialized_class_cleanup(
        self,
        variable_name: str,
        class_name: str,
        *,
        initialized: bool = True,
    ) -> None: ...
    def _register_owned_container(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _register_owned_array(self, name: str, value_type: HirType | None) -> None: ...
    def _register_owned_tuple(self, name: str, value_type: HirType | None) -> None: ...
    def _register_owned_variant(
        self, name: str, value_type: HirType | None, *, initialized: bool = True
    ) -> None: ...
    def _register_owned_callable(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _register_owned_iterator(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _emit_dynamic_cleanup_deactivate_for_alloc(self, alloc: MirVar) -> None: ...


class DynamicSlotOwnedReplacementHost(OwnedAssignmentStagingHost, Protocol):
    """Declare MIR host capabilities required for transactional replacement of dynamic cleanup slots."""

    @property
    def _dynamic_cleanup_stack(self) -> MirVar | None: ...

    @property
    def _dynamic_slot_vars(self) -> dict[str, MirVar]: ...

    def _set_current_block(self, block: MirBasicBlock) -> None: ...
    def _sync_assignment_callable_storage_metadata(
        self, alloc: MirVar, val: MirVar
    ) -> None: ...
    def _mark_cleanup_owner_reinitialized(
        self,
        variable_name: str,
        *,
        push_dynamic_slot: bool = True,
    ) -> None: ...
    def _emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None: ...


_HEAP_ITERATOR_NAMES: frozenset[str] = frozenset({
    "list.iterator",
    "dict.iterator",
    "set.iterator",
    "dict.values.iterator",
    "dict.items.iterator",
})


def _is_heap_iterator_type(typ: HirType | None) -> bool:
    """Determine whether a type is a heap-allocated iterator requiring shared refcount management."""

    return isinstance(typ, HirUnresolvedType) and typ.name in _HEAP_ITERATOR_NAMES


def throwing_owned_replacement_kind(
    host: OwnedAssignmentStagingHost,
    target_type: HirType | None,
) -> CleanupOwnershipKind | Literal["tuple"] | None:
    """Determine whether a target type requires transactional replacement and return its cleanup resource kind."""

    target_type = host._canonical_type(target_type)  # pyright: ignore[reportPrivateUsage]  # Assignment collaborates via narrow host contract
    if target_type is None:
        return None
    kind: CleanupOwnershipKind | Literal["tuple"]
    if isinstance(target_type, HirListType):
        kind = "list"
    elif isinstance(target_type, HirDictType):
        kind = "dict"
    elif isinstance(target_type, HirSetType):
        kind = "set"
    elif isinstance(target_type, HirTupleType) and host._tuple_needs_cleanup(target_type):  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host
        kind = "tuple"
    elif isinstance(target_type, HirArrayType) and host._type_needs_cleanup(target_type):  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host
        kind = "array"
    elif (
        is_variant_family_type(target_type)
        and host._variant_needs_cleanup(target_type)  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host
    ):
        kind = "variant"
    elif _is_heap_iterator_type(target_type):
        kind = "iterator"
    else:
        class_name = host._class_name_from_type(target_type)  # pyright: ignore[reportPrivateUsage]  # narrow assignment host
        if class_name is None or not host._class_needs_owned_value_copy(class_name):  # pyright: ignore[reportPrivateUsage]  # narrow assignment host
            return None
        kind = "class"
    if not host._owned_cleanup_has_user_destructor(target_type):  # pyright: ignore[reportPrivateUsage]  # assignment collaborates via narrow host contract
        return None
    return kind


def replace_throwing_owned_value(
    host: OwnedAssignmentStagingHost,
    address: MirVar,
    value: MirVar,
    target_type: HirType | None,
) -> MirVar | None:
    """Install the new value first and move the old owned value to a separate slot for destruction.

    Args:
        host: Lowering host providing the current MIR and ownership analysis.
        address: Owned storage address to be overwritten.
        value: Assignment RHS value with ownership already acquired.
        target_type: Resolved type of the target value.

    Returns:
        Old-value slot requiring cleanup, or ``None`` if transactional replacement is not needed.
    """
    kind = throwing_owned_replacement_kind(host, target_type)
    if kind is None:
        return None
    resolved_type = host._canonical_type(target_type)  # pyright: ignore[reportPrivateUsage]  # assignment collaborates via narrow host contract
    function = host._current_func  # pyright: ignore[reportPrivateUsage]  # assignment collaborates via narrow host contract
    block = host._current_block  # pyright: ignore[reportPrivateUsage]  # assignment collaborates via narrow host contract
    retired = function.new_var("retired_owner")
    retired.type = resolved_type
    copy_pointee_callable_storage_abi(host, retired, address, resolved_type)
    if (
        retired.callable_storage_abi is None
        and retired.callable_abi is None
        and retired.tuple_elem_callable_abis is None
    ):
        copy_pointee_callable_storage_abi(host, retired, value, resolved_type)
    entry = function.entry_block or block
    entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=retired))
    old = function.new_var("retired_owner_value")
    old.type = resolved_type
    host._copy_callable_storage_abi(old, retired)  # pyright: ignore[reportPrivateUsage]  # keep retired value ABI consistent with retired slot
    if kind == "tuple":
        old.mark_tuple_environment_owned()
    else:
        old.mark_cleanup_resource_owned(kind)
    block.instructions.extend(
        [
            MirInstr(
                opcode=Opcode.LOAD, dest=old, lhs=MirOperand(kind="var", value=address)
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=old),
                rhs=MirOperand(kind="var", value=retired),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=address),
            ),
        ]
    )
    return retired


def replace_dynamic_slot_throwing_owned_value(
    host: DynamicSlotOwnedReplacementHost,
    variable_name: str,
    address: MirVar,
    value: MirVar,
    target_type: HirType | None,
) -> tuple[MirVar, MirVar] | None:
    """Perform transactional replacement on a dynamic cleanup slot: commit active slots in place and retire the old value, or write directly and register uninitialized slots."""

    if host._dynamic_cleanup_stack is None:  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
        return None
    slot_var = host._dynamic_slot_vars.get(address.name)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    if slot_var is None:
        return None
    if throwing_owned_replacement_kind(host, target_type) is None:
        return None

    function = host._current_func  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    block = host._current_block  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    i64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)

    slot_id_val = function.new_var("dyn_replace_slot_id")
    slot_id_val.type = i64_type
    block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=slot_id_val,
            lhs=MirOperand(kind="var", value=slot_var),
        )
    )
    was_active = function.new_var("dyn_replace_was_active")
    was_active.type = bool_type
    block.instructions.append(
        MirInstr(
            opcode=Opcode.CMP_GE,
            dest=was_active,
            lhs=MirOperand(kind="var", value=slot_id_val),
            rhs=MirOperand(kind="const", value=0, type=i64_type),
        )
    )

    active_block = function.new_block("dyn_replace_active")
    uninit_block = function.new_block("dyn_replace_uninit")
    done_block = function.new_block("dyn_replace_done")
    block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=was_active),
        rhs=MirOperand(kind="const", value=(active_block.label, uninit_block.label)),
    )

    host._set_current_block(active_block)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    retired = replace_throwing_owned_value(host, address, value, target_type)
    if retired is None:
        raise RuntimeError("expected throwing owned replacement slot")
    host._sync_assignment_callable_storage_metadata(address, value)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    # Slot remains active; after committing the new value in place, only refresh the guard flag without pushing onto the dynamic cleanup stack again.
    host._mark_cleanup_owner_reinitialized(  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
        variable_name, push_dynamic_slot=False
    )
    if host._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
        host._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=done_block.label),
        )

    host._set_current_block(uninit_block)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    host._sync_assignment_callable_storage_metadata(address, value)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=address),
        )
    )
    host._mark_cleanup_owner_reinitialized(  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
        variable_name, push_dynamic_slot=True
    )
    uninit_end = host._current_block  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    if uninit_end.terminator is None:
        uninit_end.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=done_block.label),
        )

    host._set_current_block(done_block)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    return retired, was_active


def emit_conditional_retired_destructor(
    host: DynamicSlotOwnedReplacementHost,
    retired: MirVar,
    condition: MirVar,
    target_type: HirType | None,
) -> None:
    """Destroy and retire the old-value slot only if the target was initialized before replacement."""

    function = host._current_func  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    destroy_block = function.new_block("dyn_replace_destroy_retired")
    final_block = function.new_block("dyn_replace_final")
    host._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=condition),
        rhs=MirOperand(kind="const", value=(destroy_block.label, final_block.label)),
    )
    host._set_current_block(destroy_block)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    host._emit_destructor_for_address(retired, target_type)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    destroy_end = host._current_block  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host
    if destroy_end.terminator is None:
        destroy_end.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=final_block.label),
        )
    host._set_current_block(final_block)  # pyright: ignore[reportPrivateUsage]  # narrow dynamic-slot replacement host


@contextmanager
def staged_owned_assignment(
    host: OwnedAssignmentStagingHost,
    value: MirVar,
    target_type: HirType | None,
) -> Generator[MirVar, None, None]:
    """Acquire ownership of the RHS value before allowing the caller to clean up and overwrite the target.

    Args:
        host: Lowering host holding the current MIR block and lexical cleanup stack.
        value: Evaluated RHS of the assignment.
        target_type: Resolved type of the target storage; an empty value indicates no staging is needed.

    Yields:
        RHS value safe to write to the target. The staged entry participates in
        exception cleanup during overwrite, and the target takes ownership after
        a normal write.
    """

    value_type = host._canonical_type(target_type)  # pyright: ignore[reportPrivateUsage]  # narrow assignment host contract
    class_name = host._class_name_from_type(value_type)  # pyright: ignore[reportPrivateUsage]  # narrow assignment host contract
    is_owned_class = (
        class_name is not None
        and host._class_needs_owned_value_copy(class_name)  # pyright: ignore[reportPrivateUsage]  # narrow assignment host contract
    )
    is_heap_iterator = _is_heap_iterator_type(value_type)
    supported = (
        is_owned_class
        or is_heap_iterator
        or isinstance(
            value_type,
            (HirListType, HirDictType, HirSetType, HirTupleType, HirArrayType, HirFuncType),
        )
        or (value_type is not None and is_variant_family_type(value_type))
    )
    if not supported:
        yield value
        return
    if (
        isinstance(value_type, HirTupleType)
        and not host._tuple_needs_cleanup(  # pyright: ignore[reportPrivateUsage]  # narrow assignment host contract
            value_type
        )
    ):
        yield value
        return
    if (
        isinstance(value_type, HirArrayType)
        and not host._type_needs_cleanup(  # pyright: ignore[reportPrivateUsage]  # narrow assignment host contract
            value_type
        )
    ):
        yield value
        return
    if (
        value_type is not None
        and is_variant_family_type(value_type)
        and not host._variant_needs_cleanup(  # pyright: ignore[reportPrivateUsage]  # narrow assignment host contract
            value_type
        )
    ):
        yield value
        return
    if value_type is None:
        raise TypeError("owned assignment staging requires a resolved type")

    function = host._current_func  # pyright: ignore[reportPrivateUsage]  # narrow assignment host contract
    slot = function.new_var("assignment_staging")
    slot.type = value_type
    copy_pointee_callable_storage_abi(host, slot, value, value_type)
    entry = function.entry_block or (
        host._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
    )
    entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=slot))
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=slot),
        )
    )

    cleanup_vars = host._cleanup_vars  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
    cleanup_start = len(cleanup_vars)
    if is_owned_class and class_name is not None:
        host._register_initialized_class_cleanup(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            slot.name, class_name
        )
    elif is_heap_iterator:
        host._register_owned_iterator(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            slot.name, value_type
        )
    else:
        host._register_owned_container(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            slot.name, value_type
        )
        host._register_owned_array(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            slot.name, value_type
        )
        host._register_owned_tuple(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            slot.name, value_type
        )
        host._register_owned_variant(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            slot.name, value_type
        )
        host._register_owned_callable(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            slot.name, value_type
        )
    if len(cleanup_vars) != cleanup_start + 1:
        raise RuntimeError("owned assignment staging must register exactly one cleanup")

    staged = function.new_var("assignment_value")
    staged.type = value_type
    host._copy_callable_storage_abi(staged, slot)  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
    if is_owned_class:
        staged.mark_cleanup_resource_owned("class")
    elif is_heap_iterator:
        staged.mark_cleanup_resource_owned("iterator")
    elif isinstance(value_type, HirFuncType):
        staged.mark_callable_environment_owned()
    elif isinstance(value_type, HirTupleType):
        staged.mark_tuple_environment_owned()
    elif isinstance(value_type, HirListType):
        staged.mark_cleanup_resource_owned("list")
    elif isinstance(value_type, HirDictType):
        staged.mark_cleanup_resource_owned("dict")
    elif isinstance(value_type, HirSetType):
        staged.mark_cleanup_resource_owned("set")
    elif isinstance(value_type, HirArrayType):
        staged.mark_cleanup_resource_owned("array")
    else:
        staged.mark_cleanup_resource_owned("variant")
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
        MirInstr(
            opcode=Opcode.LOAD,
            dest=staged,
            lhs=MirOperand(kind="var", value=slot),
        )
    )
    try:
        yield staged
    finally:
        if (
            len(cleanup_vars) != cleanup_start + 1
            or cleanup_vars[-1].variable_name != slot.name
        ):
            raise RuntimeError(
                "owned assignment staging cleanup stack changed unexpectedly"
            )
        if host._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
            host._emit_dynamic_cleanup_deactivate_for_alloc(slot)  # pyright: ignore[reportPrivateUsage]  # Narrow assignment host contract
        _ = cleanup_vars.pop()
