"""Evaluation-point snapshotting, exception cleanup guards, and ownership transfer for by-value ``class`` call arguments."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.class_layout import class_linearization
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirParam,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.cleanup_contract import ClassCleanupMetadata, CleanupEntry, CleanupKind
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.ir import (
    CallClassSnapshotGuard,
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

__all__: list[str] = [
    "CallClassSnapshotHost",
    "activate_class_snapshot_guard",
    "initialize_class_snapshot_slot",
    "release_call_class_arg_snapshots",
    "snapshot_by_value_class_arg",
]


class CallClassSnapshotHost(Protocol):
    """Describe the narrow MIR host contract required for by-value ``class`` argument snapshotting and ownership transfer."""

    _current_func: MirFunction
    _current_block: MirBasicBlock
    _classes: dict[str, HirClass]
    _class_fields: dict[str, dict[str, int]]
    _cleanup_vars: list[CleanupEntry]
    _dynamic_cleanup_stack: MirVar | None

    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _class_has_cleanup_effect(self, class_name: str | None) -> bool: ...
    def _lower_expr(self, expr: HirExpression) -> tuple[MirVar, HirType | None]: ...
    def _emit_class_assign_from_vars(
        self, owner: HirParam, target: MirVar, sources: list[MirVar]
    ) -> bool: ...
    def _emit_class_assign_call(
        self, assign_func: HirFunction, args: list[MirVar]
    ) -> bool: ...
    def _adjust_reference_base_addr(
        self,
        address: MirVar,
        actual_type: HirType | None,
        expected_type: HirType | None,
    ) -> MirVar: ...
    def _register_initialized_class_cleanup(
        self,
        variable_name: str,
        class_name: str,
        *,
        initialized: bool = True,
    ) -> None: ...
    def _new_cleanup_owner_flag(
        self, variable_name: str, *, initialized: bool = True
    ) -> MirVar: ...
    def _store_class_cleanup_initialized_flag(
        self, flag: MirVar, value: bool
    ) -> None: ...
    def _cleanup_landing_pads_are_emitted_at_the_call(self) -> bool: ...
    def _dynamic_slot_var_for_alloc(self, alloc: MirVar) -> MirVar: ...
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


def _insert_entry_alloca(host: CallClassSnapshotHost, var: MirVar) -> None:
    """Insert temporary snapshot slots into the function entry ``ALLOCA`` region to avoid stack growth from calls inside loops."""

    entry = host._current_func.entry_block or host._current_block
    idx = 0
    while idx < len(entry.instructions):
        inst = entry.instructions[idx]
        if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
            break
        idx += 1
    entry.instructions.insert(idx, MirInstr(opcode=Opcode.ALLOCA, dest=var))


def _resolve_indirect_class_assign(
    host: CallClassSnapshotHost,
    cls_name: str,
) -> HirFunction | None:
    """Look up the single-source ``__assign__`` hook by MRO for indirect calls without a ``HirParam``."""

    cls = host._classes.get(cls_name)
    if cls is None:
        return None
    for candidate_cls in reversed(class_linearization(cls, host._classes)):
        assign_fn = candidate_cls.method_definitions.get("__assign__")
        if not isinstance(assign_fn, HirFunction):
            continue
        if len(assign_fn.params) < 2:
            continue
        if all(param.default is not None for param in assign_fn.params[2:]):
            return assign_fn
    return None


def _prepare_assign_source_ptr(
    host: CallClassSnapshotHost,
    arg_var: MirVar,
    cls_type: HirUnresolvedType,
    cls_name: str,
) -> MirVar:
    """Ensure the source argument passed to ``__assign__`` has a stable storage address and properly clean up temporary rvalues."""

    if arg_var.type_hint is not None:
        return arg_var
    src_slot = host._current_func.new_var(f"{cls_name}_assign_src")
    src_slot.type = cls_type
    src_slot.type_hint = cls_name
    _insert_entry_alloca(host, src_slot)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=arg_var),
            rhs=MirOperand(kind="var", value=src_slot),
        )
    )
    if (
        host._current_block.terminator is None
        and host._class_has_cleanup_effect(cls_name)
    ):
        host._register_initialized_class_cleanup(src_slot.name, cls_name)
    return src_slot


def initialize_class_snapshot_slot(
    host: CallClassSnapshotHost,
    snap_slot: MirVar,
    arg_var: MirVar,
    cls_type: HirUnresolvedType,
    cls_name: str,
    *,
    param: HirParam | None,
) -> None:
    """Write an independent ``class`` copy into the target snapshot slot at the argument evaluation point.

    Args:
        host: MIR lowering host.
        snap_slot: Snapshot ``alloca`` slot allocated at the caller entry.
        arg_var: Evaluated original argument variable.
        cls_type: Normalized ``class`` type of the target parameter.
        cls_name: Target ``class`` name.
        param: Target parameter declaration, or ``None`` for indirect calls without a parameter node.
    """

    if param is not None and resolved_class_assign_function(param) is not None:
        source_ptr = _prepare_assign_source_ptr(host, arg_var, cls_type, cls_name)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.PTR_ZERO_SLOT,
                lhs=MirOperand(kind="var", value=snap_slot),
                rhs=MirOperand(kind="const", value=cls_type),
            )
        )
        if host._emit_class_assign_from_vars(param, snap_slot, [source_ptr]):
            return
    elif param is None:
        assign_fn = _resolve_indirect_class_assign(host, cls_name)
        if assign_fn is not None:
            source_ptr = _prepare_assign_source_ptr(host, arg_var, cls_type, cls_name)
            source_param = assign_fn.params[1]
            adjusted_source = host._adjust_reference_base_addr(
                source_ptr,
                mir_hir_type(source_ptr),
                source_param.type_annotation or source_param.resolved_type,
            )
            assign_args: list[MirVar] = [snap_slot, adjusted_source]
            for extra_param in assign_fn.params[2:]:
                if extra_param.default is not None:
                    assign_args.append(host._lower_expr(extra_param.default)[0])
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.PTR_ZERO_SLOT,
                    lhs=MirOperand(kind="var", value=snap_slot),
                    rhs=MirOperand(kind="const", value=cls_type),
                )
            )
            _ = host._emit_class_assign_call(assign_fn, assign_args)
            return

    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=arg_var),
            rhs=MirOperand(kind="var", value=snap_slot),
        )
    )


def activate_class_snapshot_guard(
    host: CallClassSnapshotHost,
    snap_slot: MirVar,
    cls_type: HirUnresolvedType,
    cls_name: str,
) -> None:
    """Attach a dynamic or static cleanup guard after snapshot construction succeeds to roll back if a subsequent argument raises.

    Args:
        host: MIR lowering host.
        snap_slot: Initialized snapshot ``alloca`` slot.
        cls_type: Snapshot ``class`` type.
        cls_name: Snapshot ``class`` name.
    """

    if host._current_block.terminator is not None:
        return
    if not host._class_has_cleanup_effect(cls_name):
        return
    if host._dynamic_cleanup_stack is not None:
        slot_var = host._dynamic_slot_var_for_alloc(snap_slot)
        _ = host._emit_dynamic_cleanup_push(
            ptr_var=snap_slot,
            kind="class",
            hir_type=cls_type,
            class_name=cls_name,
            owns_heap=False,
            slot_var=slot_var,
        )
        snap_slot.call_class_snapshot_guard = CallClassSnapshotGuard(
            snap_alloc=snap_slot,
            flag_var=None,
        )
        return
    flag_var = host._new_cleanup_owner_flag(snap_slot.name, initialized=True)
    host._cleanup_vars.append(
        CleanupEntry(
            "class",
            snap_slot.name,
            ClassCleanupMetadata(cls_name, flag_var),
        )
    )
    snap_slot.call_class_snapshot_guard = CallClassSnapshotGuard(
        snap_alloc=snap_slot,
        flag_var=flag_var,
    )


def snapshot_by_value_class_arg(
    host: CallClassSnapshotHost,
    arg_var: MirVar,
    expected_type: HirType | None,
    *,
    param: HirParam | None = None,
    is_captured_param: bool = False,
    is_lvalue_arg: bool = False,
) -> MirVar:
    """Snapshot immediately at the evaluation point and attach a cleanup guard if the target parameter is a non-captured by-value ``class``.

    Args:
        host: MIR lowering host.
        arg_var: Newly evaluated argument MIR variable.
        expected_type: Declared or resolved type of the target parameter.
        param: Target parameter HIR node (may be ``None`` for indirect calls).
        is_captured_param: Whether this is a trailing by-value captured parameter of a nested function.
        is_lvalue_arg: Whether passed by address (such as ``by_ref`` capture).

    Returns:
        The new snapshot slot for by-value ``class`` parameters, or ``arg_var`` unchanged otherwise.
    """

    if is_captured_param or is_lvalue_arg:
        return arg_var
    if host._current_block.terminator is not None:
        return arg_var
    canonical = host._canonical_type(expected_type)
    if not isinstance(canonical, HirUnresolvedType):
        return arg_var
    cls_name = canonical.name
    if cls_name not in host._class_fields:
        return arg_var

    snap_slot = host._current_func.new_var(f"{cls_name}_arg_snap")
    snap_slot.type = canonical
    snap_slot.type_hint = cls_name
    _insert_entry_alloca(host, snap_slot)
    initialize_class_snapshot_slot(
        host,
        snap_slot,
        arg_var,
        canonical,
        cls_name,
        param=param,
    )
    activate_class_snapshot_guard(host, snap_slot, canonical, cls_name)
    return snap_slot


def release_call_class_arg_snapshots(
    host: CallClassSnapshotHost,
    args: Sequence[MirVar],
) -> None:
    """Disarm caller cleanup on argument snapshots before the call takes ownership.

    The release is idempotent. Landing pads emitted before this point still test the guard
    flag at runtime, so the flag is cleared. Where the call gets a landing pad of its own,
    the snapshot is also marked as moved: the callee owns it now, so cleanup emitted for a
    later call would only add a guarded destroy that can never run. In a ``finally`` region
    the calls share the pad of the region, which is emitted when the protected block ends
    and also serves the calls made before the release, so there the guard has to stay.

    Args:
        host: MIR lowering host.
        args: Sequence of argument variables about to be passed to the target call.
    """

    if host._current_block.terminator is not None:
        return
    for arg in args:
        guard = arg.call_class_snapshot_guard
        if guard is None or guard.released:
            continue
        guard.released = True
        if guard.flag_var is not None:
            host._store_class_cleanup_initialized_flag(guard.flag_var, False)
            if host._cleanup_landing_pads_are_emitted_at_the_call():
                guard.snap_alloc.mark_cleanup_ownership_moved("class")
        else:
            host._emit_dynamic_cleanup_deactivate_for_alloc(guard.snap_alloc)
