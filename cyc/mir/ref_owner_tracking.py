"""Intra-procedural tracking of known-owner ``ref[T]`` and in-place local field/element replacement state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirRefExpr,
    HirRefType,
    HirSlice,
    HirSubscript,
    HirType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.assignment_value_staging import (
    OwnedAssignmentStagingHost,
    copy_pointee_callable_storage_abi,
    replace_throwing_owned_value,
    staged_owned_assignment,
    throwing_owned_replacement_kind,
)
from cyc.mir.cleanup_contract import (
    REF_OWNER_BOOL_FLAG,
    REF_OWNER_DYNAMIC_SLOT,
    REF_OWNER_LIST_ELEM,
    REF_OWNER_UNKNOWN,
    CleanupKind,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "RefOwnerSnapshot",
    "array_elem_origin",
    "emit_flag_guarded_destroy",
    "emit_flag_set_initialized",
    "emit_list_elem_begin_destroy",
    "emit_list_elem_guarded_destroy",
    "emit_list_elem_set_initialized",
    "emit_ref_owner_guarded_destroy",
    "emit_ref_owner_mark_initialized",
    "list_elem_origin",
    "record_ref_expr_owner",
    "snapshot_ref_target_owner",
    "store_to_flag_guarded_addr",
    "store_to_ref_owner_addr",
    "sync_ref_var_owner",
]


class RefOwnerTrackingHost(Protocol):
    """Narrow MIR host contract required by ref owner tracking and in-place replacement helpers."""

    _current_func: MirFunction
    _current_block: MirBasicBlock
    _class_fields: dict[str, dict[str, int]]

    @property
    def _has_ref_deref_assignment(self) -> bool: ...
    @property
    def _dynamic_cleanup_stack(self) -> MirVar | None: ...
    @property
    def _dynamic_slot_vars(self) -> dict[str, MirVar]: ...
    @property
    def _array_elem_guard_state(self) -> dict[str, tuple[MirVar, MirVar]]: ...
    @property
    def _class_field_guard_state(self) -> dict[str, tuple[MirVar, MirVar, str]]: ...
    @property
    def _ref_owner_state(self) -> dict[str, tuple[MirVar, MirVar, MirVar]]: ...
    @property
    def _ref_expr_owners(self) -> dict[str, tuple[int, MirVar, MirVar]]: ...

    def _set_current_block(self, block: MirBasicBlock) -> None: ...
    def _alloc_for_name(self, name: str) -> MirVar | None: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _type_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _guard_class_cleanup_for_name(self, variable_name: str) -> MirVar | None: ...
    def _emit_destructor_for_address(self, addr: MirVar, typ: HirType) -> None: ...
    def _emit_dynamic_cleanup_destroy_slot(
        self, slot_var: MirVar, *, active_unwind: bool = False
    ) -> None: ...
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


@dataclass(frozen=True, slots=True)
class RefOwnerSnapshot:
    """Snapshot of known ``ref`` owner captured at the target evaluation point."""

    kind_val: MirVar | None
    ptr_val: MirVar
    idx_val: MirVar
    static_kind: int | None = None


def _bool_type() -> HirPrimitiveType:
    return HirPrimitiveType(kind=PrimitiveKind.BOOL)


def _i64_type() -> HirPrimitiveType:
    return HirPrimitiveType(kind=PrimitiveKind.INT64)


def _uref_type() -> HirUrefType:
    return HirUrefType()


def _emit_i64_const(host: RefOwnerTrackingHost, value: int, prefix: str) -> MirVar:
    var = host._current_func.new_var(prefix)
    var.type = _i64_type()
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.ADD,
            dest=var,
            lhs=MirOperand(kind="const", value=value, type=_i64_type()),
            rhs=MirOperand(kind="const", value=0, type=_i64_type()),
        )
    )
    return var


def _emit_bitcast(
    host: RefOwnerTrackingHost,
    source: MirVar,
    target_type: HirType,
    prefix: str,
) -> MirVar:
    dest = host._current_func.new_var(prefix)
    dest.type = target_type
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.BITCAST,
            dest=dest,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value=target_type),
        )
    )
    return dest


def _insert_entry_alloca_and_init(
    host: RefOwnerTrackingHost,
    var: MirVar,
    init_operand: MirOperand,
) -> None:
    entry = host._current_func.entry_block or host._current_block
    idx = 0
    while idx < len(entry.instructions):
        inst = entry.instructions[idx]
        if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
            break
        idx += 1
    entry.instructions.insert(idx, MirInstr(opcode=Opcode.ALLOCA, dest=var))
    entry.instructions.insert(
        idx + 1,
        MirInstr(
            opcode=Opcode.STORE,
            lhs=init_operand,
            rhs=MirOperand(kind="var", value=var),
        ),
    )


def _ensure_ref_owner_allocs(
    host: RefOwnerTrackingHost,
    ref_alloc: MirVar,
) -> tuple[MirVar, MirVar, MirVar]:
    existing = host._ref_owner_state.get(ref_alloc.name)
    if existing is not None:
        return existing
    base = ref_alloc.name.lstrip("%")
    kind_alloc = host._current_func.new_var(f"{base}_owner_kind")
    kind_alloc.type = _i64_type()
    ptr_alloc = host._current_func.new_var(f"{base}_owner_ptr")
    ptr_alloc.type = _uref_type()
    idx_alloc = host._current_func.new_var(f"{base}_owner_idx")
    idx_alloc.type = _i64_type()
    _insert_entry_alloca_and_init(
        host, kind_alloc, MirOperand(kind="const", value=REF_OWNER_UNKNOWN, type=_i64_type())
    )
    _insert_entry_alloca_and_init(
        host, ptr_alloc, MirOperand(kind="const", value=None, type=_uref_type())
    )
    _insert_entry_alloca_and_init(
        host, idx_alloc, MirOperand(kind="const", value=0, type=_i64_type())
    )
    triple = (kind_alloc, ptr_alloc, idx_alloc)
    host._ref_owner_state[ref_alloc.name] = triple
    return triple


def list_elem_origin(
    block: MirBasicBlock,
    addr: MirVar,
) -> tuple[MirVar, MirVar] | None:
    """Extract the owning list and index variable from the most recently emitted ``LIST_GET_ADDR`` instruction."""

    for instr in reversed(block.instructions):
        if not isinstance(instr, MirInstr):
            continue
        if instr.dest is not addr or instr.opcode != Opcode.LIST_GET_ADDR:
            continue
        if instr.lhs is None or not isinstance(instr.lhs.value, MirVar):
            return None
        if instr.rhs is None or not isinstance(instr.rhs.value, dict):
            return None
        index_var = cast(dict[str, object], instr.rhs.value).get("index")
        if not isinstance(index_var, MirVar):
            return None
        return instr.lhs.value, index_var
    return None


def array_elem_origin(
    block: MirBasicBlock,
    addr: MirVar,
) -> tuple[MirVar, MirOperand] | None:
    """Extract the owning fixed array and index operand from the most recently emitted ``GEP`` instruction."""

    for instr in reversed(block.instructions):
        if not isinstance(instr, MirInstr):
            continue
        if instr.dest is not addr or instr.opcode != Opcode.GEP:
            continue
        if instr.lhs is None or not isinstance(instr.lhs.value, MirVar):
            return None
        if instr.rhs is None:
            return None
        return instr.lhs.value, instr.rhs
    return None


def emit_list_elem_begin_destroy(
    host: RefOwnerTrackingHost,
    list_var: MirVar,
    index_var: MirVar,
) -> MirVar:
    """Atomically mark a list element slot as leaving the complete state, returning whether it was previously initialized."""

    was_init = host._current_func.new_var("list_elem_was_init")
    was_init.type = _bool_type()
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LIST_ELEM_BEGIN_DESTROY,
            dest=was_init,
            lhs=MirOperand(kind="var", value=list_var),
            rhs=MirOperand(kind="const", value={"index": index_var}),
        )
    )
    return was_init


def emit_list_elem_set_initialized(
    host: RefOwnerTrackingHost,
    list_var: MirVar,
    index_var: MirVar,
    initialized: bool,
) -> None:
    """Update the initialization state of a list element slot if the current block is not terminated."""

    if host._current_block.terminator is not None:
        return
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LIST_ELEM_SET_INITIALIZED,
            lhs=MirOperand(kind="var", value=list_var),
            rhs=MirOperand(
                kind="const",
                value={"index": index_var, "initialized": initialized},
            ),
        )
    )


def emit_list_elem_guarded_destroy(
    host: RefOwnerTrackingHost,
    list_var: MirVar,
    index_var: MirVar,
    elem_addr: MirVar,
    elem_type: HirType,
) -> None:
    """Invalidate the list element slot and invoke the previous destructor only when it is in the complete state."""

    was_init = emit_list_elem_begin_destroy(host, list_var, index_var)
    destroy_block = host._current_func.new_block("list_elem_destroy_old")
    next_block = host._current_func.new_block("list_elem_after_destroy")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=was_init),
        rhs=MirOperand(
            kind="const",
            value=(destroy_block.label, next_block.label),
        ),
    )
    host._set_current_block(destroy_block)
    host._emit_destructor_for_address(elem_addr, elem_type)
    if host._current_block.terminator is None:
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
    host._set_current_block(next_block)


def emit_flag_guarded_destroy(
    host: RefOwnerTrackingHost,
    flag_ptr: MirVar,
    elem_addr: MirVar,
    elem_type: HirType,
) -> None:
    """Clear the flag and invoke the previous destructor only when the bool flag is ``True``."""

    bool_type = _bool_type()
    was_init = host._current_func.new_var("guarded_slot_was_init")
    was_init.type = bool_type
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=was_init,
            lhs=MirOperand(kind="var", value=flag_ptr),
        )
    )
    destroy_block = host._current_func.new_block("guarded_slot_destroy_old")
    next_block = host._current_func.new_block("guarded_slot_after_destroy")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=was_init),
        rhs=MirOperand(
            kind="const",
            value=(destroy_block.label, next_block.label),
        ),
    )
    host._set_current_block(destroy_block)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=False, type=bool_type),
            rhs=MirOperand(kind="var", value=flag_ptr),
        )
    )
    host._emit_destructor_for_address(elem_addr, elem_type)
    if host._current_block.terminator is None:
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
    host._set_current_block(next_block)


def emit_flag_set_initialized(
    host: RefOwnerTrackingHost,
    flag_ptr: MirVar,
    initialized: bool,
) -> None:
    """Update the bool initialization flag if the current block is not terminated."""

    if host._current_block.terminator is not None:
        return
    bool_type = _bool_type()
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=initialized, type=bool_type),
            rhs=MirOperand(kind="var", value=flag_ptr),
        )
    )


def store_to_flag_guarded_addr(
    host: RefOwnerTrackingHost,
    flag_ptr: MirVar,
    addr: MirVar,
    val: MirVar,
    target_type: HirType,
) -> None:
    """Overwrite a value guarded by a bool initialization flag (reused for array elements and local fields)."""

    bool_type = _bool_type()
    staging_host = cast(OwnedAssignmentStagingHost, cast(object, host))
    retired: MirVar | None = None
    was_init: MirVar | None = None
    with staged_owned_assignment(staging_host, val, target_type) as staged:
        was_init = host._current_func.new_var("flag_store_was_init")
        was_init.type = bool_type
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=was_init,
                lhs=MirOperand(kind="var", value=flag_ptr),
            )
        )
        destroy_block = host._current_func.new_block("flag_store_destroy_old")
        uninit_block = host._current_func.new_block("flag_store_uninit")
        after_store_block = host._current_func.new_block("flag_store_done")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=was_init),
            rhs=MirOperand(
                kind="const",
                value=(destroy_block.label, uninit_block.label),
            ),
        )
        host._set_current_block(destroy_block)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=bool_type),
                rhs=MirOperand(kind="var", value=flag_ptr),
            )
        )
        retired = replace_throwing_owned_value(staging_host, addr, staged, target_type)
        if retired is not None:
            emit_flag_set_initialized(host, flag_ptr, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(uninit_block)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=staged),
                    rhs=MirOperand(kind="var", value=addr),
                )
            )
            emit_flag_set_initialized(host, flag_ptr, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(after_store_block)
        else:
            host._emit_destructor_for_address(addr, target_type)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=uninit_block.label),
                )
            host._set_current_block(uninit_block)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=staged),
                    rhs=MirOperand(kind="var", value=addr),
                )
            )
            emit_flag_set_initialized(host, flag_ptr, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(after_store_block)

    if retired is not None and was_init is not None:
        destroy_retired = host._current_func.new_block("flag_store_destroy_retired")
        final_block = host._current_func.new_block("flag_store_final")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=was_init),
            rhs=MirOperand(
                kind="const",
                value=(destroy_retired.label, final_block.label),
            ),
        )
        host._set_current_block(destroy_retired)
        host._emit_destructor_for_address(retired, target_type)
        if host._current_block.terminator is None:
            host._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=final_block.label),
            )
        host._set_current_block(final_block)


def record_ref_expr_owner(
    host: RefOwnerTrackingHost,
    expr: HirRefExpr,
    raw_addr: MirVar,
    result_var: MirVar,
) -> None:
    """Register intra-function known owner metadata when lowering ``ref(target)`` (without changing the ``ref`` ABI)."""

    if not host._has_ref_deref_assignment:
        return
    ref_type = host._canonical_type(expr.resolved_type)
    if not isinstance(ref_type, HirRefType):
        return
    if not host._type_needs_cleanup(ref_type.inner):
        return
    target = expr.target
    if isinstance(target, HirNameRef):
        alloc = host._alloc_for_name(target.name)
        if alloc is None or alloc.name in host._class_field_guard_state:
            return
        if (
            host._dynamic_cleanup_stack is not None
            and alloc.name in host._dynamic_slot_vars
        ):
            slot_var = host._dynamic_slot_vars[alloc.name]
            slot_uref = _emit_bitcast(host, slot_var, _uref_type(), "ref_slot_ptr")
            zero = _emit_i64_const(host, 0, "ref_owner_zero")
            host._ref_expr_owners[result_var.name] = (
                REF_OWNER_DYNAMIC_SLOT,
                slot_uref,
                zero,
            )
            return
        flag = host._guard_class_cleanup_for_name(target.name)
        if flag is not None:
            flag_uref = _emit_bitcast(host, flag, _uref_type(), "ref_flag_ptr")
            zero = _emit_i64_const(host, 0, "ref_owner_zero")
            host._ref_expr_owners[result_var.name] = (
                REF_OWNER_BOOL_FLAG,
                flag_uref,
                zero,
            )
        return
    if isinstance(target, HirAttr) and isinstance(target.obj, HirNameRef):
        owner_alloc = host._alloc_for_name(target.obj.name)
        if owner_alloc is None:
            return
        guard = host._class_field_guard_state.get(owner_alloc.name)
        if guard is None:
            return
        flags_alloc, _, owner_class_name = guard
        field_idx = host._class_fields.get(owner_class_name, {}).get(target.name)
        if field_idx is None:
            return
        flag_ptr = host._current_func.new_var("ref_field_flag_ptr")
        flag_ptr.type = _bool_type()
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=flag_ptr,
                lhs=MirOperand(kind="var", value=flags_alloc),
                rhs=MirOperand(kind="const", value=field_idx),
            )
        )
        flag_uref = _emit_bitcast(host, flag_ptr, _uref_type(), "ref_field_flag_raw")
        zero = _emit_i64_const(host, 0, "ref_owner_zero")
        host._ref_expr_owners[result_var.name] = (
            REF_OWNER_BOOL_FLAG,
            flag_uref,
            zero,
        )
        return
    if isinstance(target, HirSubscript) and not isinstance(target.index, HirSlice):
        list_origin = list_elem_origin(host._current_block, raw_addr)
        if list_origin is not None:
            list_var, index_var = list_origin
            list_uref = _emit_bitcast(host, list_var, _uref_type(), "ref_list_raw")
            host._ref_expr_owners[result_var.name] = (
                REF_OWNER_LIST_ELEM,
                list_uref,
                index_var,
            )
            return
        arr_origin = array_elem_origin(host._current_block, raw_addr)
        if arr_origin is not None:
            arr_alloc, index_op = arr_origin
            guard_pair = host._array_elem_guard_state.get(arr_alloc.name)
            if guard_pair is not None:
                flag_ptr = host._current_func.new_var("ref_arr_flag_ptr")
                flag_ptr.type = _bool_type()
                host._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.GEP,
                        dest=flag_ptr,
                        lhs=MirOperand(kind="var", value=guard_pair[0]),
                        rhs=index_op,
                    )
                )
                flag_uref = _emit_bitcast(
                    host, flag_ptr, _uref_type(), "ref_arr_flag_raw"
                )
                zero = _emit_i64_const(host, 0, "ref_owner_zero")
                host._ref_expr_owners[result_var.name] = (
                    REF_OWNER_BOOL_FLAG,
                    flag_uref,
                    zero,
                )


def sync_ref_var_owner(
    host: RefOwnerTrackingHost,
    target_alloc: MirVar,
    rhs_expr: HirExpression | None,
    rhs_val: MirVar,
) -> None:
    """Synchronize the companion owner metadata slot upon local ``ref[T]`` declaration or rebinding."""

    if not host._has_ref_deref_assignment:
        return
    alloc_type = host._canonical_type(
        target_alloc.type if isinstance(target_alloc.type, HirType) else None
    )
    if not isinstance(alloc_type, HirRefType):
        return
    if not host._type_needs_cleanup(alloc_type.inner):
        return
    kind_alloc, ptr_alloc, idx_alloc = _ensure_ref_owner_allocs(host, target_alloc)
    direct = host._ref_expr_owners.get(rhs_val.name)
    if direct is not None:
        kind, ptr_var, idx_var = direct
        host._current_block.instructions.extend(
            (
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="const", value=kind, type=_i64_type()),
                    rhs=MirOperand(kind="var", value=kind_alloc),
                ),
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=ptr_var),
                    rhs=MirOperand(kind="var", value=ptr_alloc),
                ),
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=idx_var),
                    rhs=MirOperand(kind="var", value=idx_alloc),
                ),
            )
        )
        return
    if isinstance(rhs_expr, HirNameRef):
        src_alloc = host._alloc_for_name(rhs_expr.name)
        if src_alloc is not None and src_alloc.name in host._ref_owner_state:
            src_kind_alloc, src_ptr_alloc, src_idx_alloc = host._ref_owner_state[
                src_alloc.name
            ]
            k_val = host._current_func.new_var("copy_ref_owner_kind")
            k_val.type = _i64_type()
            p_val = host._current_func.new_var("copy_ref_owner_ptr")
            p_val.type = _uref_type()
            i_val = host._current_func.new_var("copy_ref_owner_idx")
            i_val.type = _i64_type()
            host._current_block.instructions.extend(
                (
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=k_val,
                        lhs=MirOperand(kind="var", value=src_kind_alloc),
                    ),
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=p_val,
                        lhs=MirOperand(kind="var", value=src_ptr_alloc),
                    ),
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=i_val,
                        lhs=MirOperand(kind="var", value=src_idx_alloc),
                    ),
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=k_val),
                        rhs=MirOperand(kind="var", value=kind_alloc),
                    ),
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=p_val),
                        rhs=MirOperand(kind="var", value=ptr_alloc),
                    ),
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=i_val),
                        rhs=MirOperand(kind="var", value=idx_alloc),
                    ),
                )
            )
            return
    host._current_block.instructions.extend(
        (
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(
                    kind="const", value=REF_OWNER_UNKNOWN, type=_i64_type()
                ),
                rhs=MirOperand(kind="var", value=kind_alloc),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=None, type=_uref_type()),
                rhs=MirOperand(kind="var", value=ptr_alloc),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=0, type=_i64_type()),
                rhs=MirOperand(kind="var", value=idx_alloc),
            ),
        )
    )


def snapshot_ref_target_owner(
    host: RefOwnerTrackingHost,
    target: HirCall,
    target_addr: MirVar,
) -> RefOwnerSnapshot | None:
    """Snapshot the known owner state of a ``ref`` dereference target at its evaluation point."""

    direct = host._ref_expr_owners.get(target_addr.name)
    if direct is not None:
        kind, ptr_var, idx_var = direct
        return RefOwnerSnapshot(
            kind_val=None,
            ptr_val=ptr_var,
            idx_val=idx_var,
            static_kind=kind,
        )
    callee = target.callee
    if isinstance(callee, HirNameRef):
        ref_alloc = host._alloc_for_name(callee.name)
        if ref_alloc is not None and ref_alloc.name in host._ref_owner_state:
            kind_alloc, ptr_alloc, idx_alloc = host._ref_owner_state[ref_alloc.name]
            k_val = host._current_func.new_var("snap_ref_owner_kind")
            k_val.type = _i64_type()
            p_val = host._current_func.new_var("snap_ref_owner_ptr")
            p_val.type = _uref_type()
            i_val = host._current_func.new_var("snap_ref_owner_idx")
            i_val.type = _i64_type()
            host._current_block.instructions.extend(
                (
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=k_val,
                        lhs=MirOperand(kind="var", value=kind_alloc),
                    ),
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=p_val,
                        lhs=MirOperand(kind="var", value=ptr_alloc),
                    ),
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=i_val,
                        lhs=MirOperand(kind="var", value=idx_alloc),
                    ),
                )
            )
            return RefOwnerSnapshot(
                kind_val=k_val,
                ptr_val=p_val,
                idx_val=i_val,
                static_kind=None,
            )
    return None


def _emit_kind_eq_branch(
    host: RefOwnerTrackingHost,
    kind_val: MirVar,
    expected: int,
    then_label: str,
    else_label: str,
) -> None:
    cmp_var = host._current_func.new_var(f"ref_owner_is_{expected}")
    cmp_var.type = _bool_type()
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=cmp_var,
            lhs=MirOperand(kind="var", value=kind_val),
            rhs=MirOperand(kind="const", value=expected, type=_i64_type()),
        )
    )
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=cmp_var),
        rhs=MirOperand(kind="const", value=(then_label, else_label)),
    )


def _branch_if_open(host: RefOwnerTrackingHost, target_label: str) -> None:
    if host._current_block.terminator is None:
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=target_label),
        )


def emit_ref_owner_guarded_destroy(
    host: RefOwnerTrackingHost,
    snapshot: RefOwnerSnapshot,
    target_addr: MirVar,
    target_type: HirType,
) -> None:
    """Synchronize the owner initialization state according to ``RefOwnerSnapshot`` before destroying the previous value."""

    if snapshot.static_kind is not None:
        if snapshot.static_kind == REF_OWNER_BOOL_FLAG:
            flag_ptr = _emit_bitcast(
                host, snapshot.ptr_val, HirRefType(inner=_bool_type()), "ref_bool_flag"
            )
            emit_flag_guarded_destroy(host, flag_ptr, target_addr, target_type)
        elif snapshot.static_kind == REF_OWNER_DYNAMIC_SLOT:
            slot_ptr = _emit_bitcast(
                host, snapshot.ptr_val, HirRefType(inner=_i64_type()), "ref_slot_id_ptr"
            )
            host._emit_dynamic_cleanup_destroy_slot(slot_ptr, active_unwind=False)
        elif snapshot.static_kind == REF_OWNER_LIST_ELEM:
            emit_list_elem_guarded_destroy(
                host, snapshot.ptr_val, snapshot.idx_val, target_addr, target_type
            )
        else:
            host._emit_destructor_for_address(target_addr, target_type)
        return

    assert snapshot.kind_val is not None
    done_block = host._current_func.new_block("ref_destroy_done")
    flag_block = host._current_func.new_block("ref_destroy_flag")
    check_dyn_block = host._current_func.new_block("ref_destroy_check_dyn")
    _emit_kind_eq_branch(
        host,
        snapshot.kind_val,
        REF_OWNER_BOOL_FLAG,
        flag_block.label,
        check_dyn_block.label,
    )

    host._set_current_block(flag_block)
    flag_ptr = _emit_bitcast(
        host, snapshot.ptr_val, HirRefType(inner=_bool_type()), "ref_bool_flag"
    )
    emit_flag_guarded_destroy(host, flag_ptr, target_addr, target_type)
    _branch_if_open(host, done_block.label)

    host._set_current_block(check_dyn_block)
    check_list_block = host._current_func.new_block("ref_destroy_check_list")
    if host._dynamic_cleanup_stack is not None:
        dyn_block = host._current_func.new_block("ref_destroy_dyn")
        _emit_kind_eq_branch(
            host,
            snapshot.kind_val,
            REF_OWNER_DYNAMIC_SLOT,
            dyn_block.label,
            check_list_block.label,
        )
        host._set_current_block(dyn_block)
        slot_ptr = _emit_bitcast(
            host, snapshot.ptr_val, HirRefType(inner=_i64_type()), "ref_slot_id_ptr"
        )
        host._emit_dynamic_cleanup_destroy_slot(slot_ptr, active_unwind=False)
        _branch_if_open(host, done_block.label)
    else:
        _branch_if_open(host, check_list_block.label)

    host._set_current_block(check_list_block)
    list_block = host._current_func.new_block("ref_destroy_list")
    unknown_block = host._current_func.new_block("ref_destroy_unknown")
    _emit_kind_eq_branch(
        host,
        snapshot.kind_val,
        REF_OWNER_LIST_ELEM,
        list_block.label,
        unknown_block.label,
    )

    host._set_current_block(list_block)
    emit_list_elem_guarded_destroy(
        host, snapshot.ptr_val, snapshot.idx_val, target_addr, target_type
    )
    _branch_if_open(host, done_block.label)

    host._set_current_block(unknown_block)
    host._emit_destructor_for_address(target_addr, target_type)
    _branch_if_open(host, done_block.label)

    host._set_current_block(done_block)


def emit_ref_owner_mark_initialized(
    host: RefOwnerTrackingHost,
    snapshot: RefOwnerSnapshot,
    target_addr: MirVar,
    target_type: HirType,
    *,
    class_name: str | None = None,
    cleanup_kind: CleanupKind = "class",
) -> None:
    """Restore the initialized state of a known owner after successful in-place construction or write."""

    if host._current_block.terminator is not None:
        return

    def _emit_dyn_reactivate() -> None:
        slot_ptr = _emit_bitcast(
            host, snapshot.ptr_val, HirRefType(inner=_i64_type()), "ref_slot_id_ptr"
        )
        slot_id = host._emit_dynamic_cleanup_push(
            ptr_var=target_addr,
            kind=cleanup_kind,
            hir_type=target_type,
            class_name=class_name,
            owns_heap=False,
        )
        if slot_id is not None:
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=slot_id),
                    rhs=MirOperand(kind="var", value=slot_ptr),
                )
            )

    if snapshot.static_kind is not None:
        if snapshot.static_kind == REF_OWNER_BOOL_FLAG:
            flag_ptr = _emit_bitcast(
                host, snapshot.ptr_val, HirRefType(inner=_bool_type()), "ref_bool_flag"
            )
            emit_flag_set_initialized(host, flag_ptr, True)
        elif snapshot.static_kind == REF_OWNER_DYNAMIC_SLOT:
            _emit_dyn_reactivate()
        elif snapshot.static_kind == REF_OWNER_LIST_ELEM:
            emit_list_elem_set_initialized(host, snapshot.ptr_val, snapshot.idx_val, True)
        return

    assert snapshot.kind_val is not None
    done_block = host._current_func.new_block("ref_mark_init_done")
    flag_block = host._current_func.new_block("ref_mark_init_flag")
    check_dyn_block = host._current_func.new_block("ref_mark_init_check_dyn")
    _emit_kind_eq_branch(
        host,
        snapshot.kind_val,
        REF_OWNER_BOOL_FLAG,
        flag_block.label,
        check_dyn_block.label,
    )

    host._set_current_block(flag_block)
    flag_ptr = _emit_bitcast(
        host, snapshot.ptr_val, HirRefType(inner=_bool_type()), "ref_bool_flag"
    )
    emit_flag_set_initialized(host, flag_ptr, True)
    _branch_if_open(host, done_block.label)

    host._set_current_block(check_dyn_block)
    check_list_block = host._current_func.new_block("ref_mark_init_check_list")
    if host._dynamic_cleanup_stack is not None:
        dyn_block = host._current_func.new_block("ref_mark_init_dyn")
        _emit_kind_eq_branch(
            host,
            snapshot.kind_val,
            REF_OWNER_DYNAMIC_SLOT,
            dyn_block.label,
            check_list_block.label,
        )
        host._set_current_block(dyn_block)
        _emit_dyn_reactivate()
        _branch_if_open(host, done_block.label)
    else:
        _branch_if_open(host, check_list_block.label)

    host._set_current_block(check_list_block)
    list_block = host._current_func.new_block("ref_mark_init_list")
    _emit_kind_eq_branch(
        host,
        snapshot.kind_val,
        REF_OWNER_LIST_ELEM,
        list_block.label,
        done_block.label,
    )

    host._set_current_block(list_block)
    emit_list_elem_set_initialized(host, snapshot.ptr_val, snapshot.idx_val, True)
    _branch_if_open(host, done_block.label)

    host._set_current_block(done_block)


def store_to_ref_owner_addr(
    host: RefOwnerTrackingHost,
    snapshot: RefOwnerSnapshot,
    target_addr: MirVar,
    val: MirVar,
    target_type: HirType,
    *,
    class_name: str | None = None,
    cleanup_kind: CleanupKind = "class",
) -> None:
    """Overwrite ``r() = val`` guarded by intra-function known owner state."""

    staging_host = cast(OwnedAssignmentStagingHost, cast(object, host))
    replacement_kind = throwing_owned_replacement_kind(staging_host, target_type)
    if replacement_kind is None:
        with staged_owned_assignment(staging_host, val, target_type) as staged:
            emit_ref_owner_guarded_destroy(host, snapshot, target_addr, target_type)
            if host._current_block.terminator is None:
                host._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=staged),
                        rhs=MirOperand(kind="var", value=target_addr),
                    )
                )
                emit_ref_owner_mark_initialized(
                    host,
                    snapshot,
                    target_addr,
                    target_type,
                    class_name=class_name,
                    cleanup_kind=cleanup_kind,
                )
        return

    resolved_type = host._canonical_type(target_type) or target_type
    function = host._current_func
    entry = function.entry_block or host._current_block
    retired = function.new_var("ref_retired_owner")
    retired.type = resolved_type
    copy_pointee_callable_storage_abi(staging_host, retired, target_addr, resolved_type)
    if (
        retired.callable_storage_abi is None
        and retired.callable_abi is None
        and retired.tuple_elem_callable_abis is None
    ):
        copy_pointee_callable_storage_abi(staging_host, retired, val, resolved_type)
    entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=retired))
    retire_needed = function.new_var("ref_retire_needed")
    retire_needed.type = _bool_type()
    entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=retire_needed))

    with staged_owned_assignment(staging_host, val, target_type) as staged:
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=_bool_type()),
                rhs=MirOperand(kind="var", value=retire_needed),
            )
        )

        def _emit_retire_old_and_store() -> None:
            old = function.new_var("ref_retired_owner_value")
            old.type = resolved_type
            staging_host._copy_callable_storage_abi(old, retired)  # pyright: ignore[reportPrivateUsage]  # keep retired value ABI consistent with retired slot
            if replacement_kind == "tuple":
                old.mark_tuple_environment_owned()
            else:
                old.mark_cleanup_resource_owned(replacement_kind)
            host._current_block.instructions.extend(
                [
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=old,
                        lhs=MirOperand(kind="var", value=target_addr),
                    ),
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=old),
                        rhs=MirOperand(kind="var", value=retired),
                    ),
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=staged),
                        rhs=MirOperand(kind="var", value=target_addr),
                    ),
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="const", value=True, type=_bool_type()),
                        rhs=MirOperand(kind="var", value=retire_needed),
                    ),
                ]
            )

        def _emit_store_uninit() -> None:
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=staged),
                    rhs=MirOperand(kind="var", value=target_addr),
                )
            )

        def _emit_bool_flag_replace() -> None:
            flag_ptr = _emit_bitcast(
                host, snapshot.ptr_val, HirRefType(inner=_bool_type()), "ref_bool_flag"
            )
            was_init = function.new_var("ref_flag_was_init")
            was_init.type = _bool_type()
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=was_init,
                    lhs=MirOperand(kind="var", value=flag_ptr),
                )
            )
            active_block = function.new_block("ref_flag_replace_active")
            uninit_block = function.new_block("ref_flag_replace_uninit")
            done_block = function.new_block("ref_flag_replace_done")
            host._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=was_init),
                rhs=MirOperand(
                    kind="const", value=(active_block.label, uninit_block.label)
                ),
            )
            host._set_current_block(active_block)
            _emit_retire_old_and_store()
            emit_flag_set_initialized(host, flag_ptr, True)
            _branch_if_open(host, done_block.label)
            host._set_current_block(uninit_block)
            _emit_store_uninit()
            emit_flag_set_initialized(host, flag_ptr, True)
            _branch_if_open(host, done_block.label)
            host._set_current_block(done_block)

        def _emit_dyn_slot_replace() -> None:
            slot_ptr = _emit_bitcast(
                host, snapshot.ptr_val, HirRefType(inner=_i64_type()), "ref_slot_id_ptr"
            )
            slot_id_val = function.new_var("ref_dyn_slot_id")
            slot_id_val.type = _i64_type()
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=slot_id_val,
                    lhs=MirOperand(kind="var", value=slot_ptr),
                )
            )
            was_active = function.new_var("ref_dyn_was_active")
            was_active.type = _bool_type()
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_GE,
                    dest=was_active,
                    lhs=MirOperand(kind="var", value=slot_id_val),
                    rhs=MirOperand(kind="const", value=0, type=_i64_type()),
                )
            )
            active_block = function.new_block("ref_dyn_replace_active")
            uninit_block = function.new_block("ref_dyn_replace_uninit")
            done_block = function.new_block("ref_dyn_replace_done")
            host._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=was_active),
                rhs=MirOperand(
                    kind="const", value=(active_block.label, uninit_block.label)
                ),
            )
            host._set_current_block(active_block)
            # Dynamic slot is still active; committing the new value in place reuses it without pushing again.
            _emit_retire_old_and_store()
            _branch_if_open(host, done_block.label)
            host._set_current_block(uninit_block)
            _emit_store_uninit()
            new_slot_id = host._emit_dynamic_cleanup_push(
                ptr_var=target_addr,
                kind=cleanup_kind,
                hir_type=target_type,
                class_name=class_name,
                owns_heap=False,
            )
            if new_slot_id is not None:
                host._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=new_slot_id),
                        rhs=MirOperand(kind="var", value=slot_ptr),
                    )
                )
            _branch_if_open(host, done_block.label)
            host._set_current_block(done_block)

        def _emit_list_elem_replace() -> None:
            was_init = emit_list_elem_begin_destroy(
                host, snapshot.ptr_val, snapshot.idx_val
            )
            active_block = function.new_block("ref_list_replace_active")
            uninit_block = function.new_block("ref_list_replace_uninit")
            done_block = function.new_block("ref_list_replace_done")
            host._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=was_init),
                rhs=MirOperand(
                    kind="const", value=(active_block.label, uninit_block.label)
                ),
            )
            host._set_current_block(active_block)
            _emit_retire_old_and_store()
            emit_list_elem_set_initialized(
                host, snapshot.ptr_val, snapshot.idx_val, True
            )
            _branch_if_open(host, done_block.label)
            host._set_current_block(uninit_block)
            _emit_store_uninit()
            emit_list_elem_set_initialized(
                host, snapshot.ptr_val, snapshot.idx_val, True
            )
            _branch_if_open(host, done_block.label)
            host._set_current_block(done_block)

        if snapshot.static_kind is not None:
            if snapshot.static_kind == REF_OWNER_BOOL_FLAG:
                _emit_bool_flag_replace()
            elif snapshot.static_kind == REF_OWNER_DYNAMIC_SLOT:
                _emit_dyn_slot_replace()
            elif snapshot.static_kind == REF_OWNER_LIST_ELEM:
                _emit_list_elem_replace()
            else:
                _emit_retire_old_and_store()
        else:
            assert snapshot.kind_val is not None
            dispatch_done = function.new_block("ref_replace_dispatch_done")
            flag_block = function.new_block("ref_replace_flag")
            check_dyn_block = function.new_block("ref_replace_check_dyn")
            _emit_kind_eq_branch(
                host,
                snapshot.kind_val,
                REF_OWNER_BOOL_FLAG,
                flag_block.label,
                check_dyn_block.label,
            )
            host._set_current_block(flag_block)
            _emit_bool_flag_replace()
            _branch_if_open(host, dispatch_done.label)

            host._set_current_block(check_dyn_block)
            check_list_block = function.new_block("ref_replace_check_list")
            if host._dynamic_cleanup_stack is not None:
                dyn_block = function.new_block("ref_replace_dyn")
                _emit_kind_eq_branch(
                    host,
                    snapshot.kind_val,
                    REF_OWNER_DYNAMIC_SLOT,
                    dyn_block.label,
                    check_list_block.label,
                )
                host._set_current_block(dyn_block)
                _emit_dyn_slot_replace()
                _branch_if_open(host, dispatch_done.label)
            else:
                _branch_if_open(host, check_list_block.label)

            host._set_current_block(check_list_block)
            list_block = function.new_block("ref_replace_list")
            unknown_block = function.new_block("ref_replace_unknown")
            _emit_kind_eq_branch(
                host,
                snapshot.kind_val,
                REF_OWNER_LIST_ELEM,
                list_block.label,
                unknown_block.label,
            )
            host._set_current_block(list_block)
            _emit_list_elem_replace()
            _branch_if_open(host, dispatch_done.label)

            host._set_current_block(unknown_block)
            _emit_retire_old_and_store()
            _branch_if_open(host, dispatch_done.label)
            host._set_current_block(dispatch_done)

    need_destroy = function.new_var("ref_retire_should_destroy")
    need_destroy.type = _bool_type()
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=need_destroy,
            lhs=MirOperand(kind="var", value=retire_needed),
        )
    )
    destroy_retired = function.new_block("ref_store_destroy_retired")
    final_block = function.new_block("ref_store_final")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=need_destroy),
        rhs=MirOperand(kind="const", value=(destroy_retired.label, final_block.label)),
    )
    host._set_current_block(destroy_retired)
    host._emit_destructor_for_address(retired, target_type)
    _branch_if_open(host, final_block.label)
    host._set_current_block(final_block)
