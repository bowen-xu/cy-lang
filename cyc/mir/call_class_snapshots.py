"""Evaluation-point snapshotting, cleanup guards, and move elision for by-value ``class`` args."""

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
from cyc.hir.type_identity import std_class_template_name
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
    """Describe the narrow MIR host contract for by-value ``class`` snapshotting and moves."""

    _current_func: MirFunction
    _current_block: MirBasicBlock
    _classes: dict[str, HirClass]
    _class_fields: dict[str, dict[str, int]]
    _var_map: dict[str, MirVar]
    _cleanup_vars: list[CleanupEntry]
    _dynamic_cleanup_stack: MirVar | None
    _dynamic_slot_vars: dict[str, MirVar]
    _dynamic_temp_region_depth: int
    _class_field_guard_state: dict[str, tuple[MirVar, MirVar, str]]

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
    """Insert snapshot slots into the entry ``ALLOCA`` prologue to avoid loop stack growth."""

    entry = host._current_func.entry_block or host._current_block
    idx = 0
    while idx < len(entry.instructions):
        inst = entry.instructions[idx]
        if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
            break
        idx += 1
    entry.instructions.insert(idx, MirInstr(opcode=Opcode.ALLOCA, dest=var))


def _is_entry_alloca_slot(host: CallClassSnapshotHost, slot: MirVar) -> bool:
    """Report whether ``slot`` is a stack ``ALLOCA`` in the current function entry block."""

    entry = host._current_func.entry_block or host._current_block
    for inst in entry.instructions:
        if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
            break
        if inst.dest is slot:
            return True
    return False


def _can_elide_rvalue_class_arg_copy(
    host: CallClassSnapshotHost,
    cls_name: str,
    param: HirParam | None,
) -> bool:
    """Report whether a pure-rvalue ``cls_name`` argument can move without a copy hook.

    Classes without a resolved ``__assign__`` method rely solely on structural field retention and
    never execute user copy hooks. Standard-library value classes (such as ``list``, ``dict``,
    ``set``, views, and iterators) define pure value-semantic storage cloning hooks without extra
    default arguments, so moving a fresh rvalue temporary preserves observable program behavior.
    User-defined custom ``__assign__`` hooks remain unelided so explicit hook side effects and
    exceptions continue to run at argument evaluation points.
    """

    assign_fn = (
        resolved_class_assign_function(param)
        if param is not None
        else _resolve_indirect_class_assign(host, cls_name)
    )
    if assign_fn is None:
        return True
    if len(assign_fn.params) != 2:
        return False
    if param is not None and param.class_assign_arguments:
        return False
    cls = host._classes.get(cls_name)
    if cls is None:
        return False
    return (
        std_class_template_name(cls) is not None
        or cls.provenance.origin_module_name == "std"
        or assign_fn.provenance.origin_module_name == "std"
    )


def _is_unaliased_temp_var_for_class(
    host: CallClassSnapshotHost,
    arg_var: MirVar,
    cls_name: str,
) -> bool:
    """Report whether ``arg_var`` is an unaliased anonymous temporary of ``cls_name``."""

    if not arg_var.name.startswith("%"):
        return False
    if (
        arg_var.borrowed_container_slot
        or arg_var.call_class_snapshot_guard is not None
        or arg_var.cleanup_ownership_was_moved("class")
    ):
        return False
    actual_type = host._canonical_type(mir_hir_type(arg_var))
    if not isinstance(actual_type, HirUnresolvedType) or actual_type.name != cls_name:
        return False
    if any(bound is arg_var for bound in host._var_map.values()):
        return False
    return all(param_var is not arg_var for param_var in host._current_func.params)


def _try_adopt_rvalue_class_temp_slot(
    host: CallClassSnapshotHost,
    arg_var: MirVar,
    cls_name: str,
) -> bool:
    """Adopt a freshly constructed pure-rvalue stack slot directly into a call snapshot guard.

    When ``arg_var`` is already an anonymous function-entry ``ALLOCA`` slot owned in the current
    cleanup stack, converting its existing cleanup registration into a ``CallClassSnapshotGuard``
    transfers ownership directly to the callee while keeping exception rollback active if a later
    call argument unwinds before the call runs.
    """

    if arg_var.type_hint != cls_name:
        return False
    if (
        host._dynamic_temp_region_depth > 0
        or arg_var.name in host._class_field_guard_state
    ):
        return False
    if not _is_unaliased_temp_var_for_class(host, arg_var, cls_name):
        return False
    if not _is_entry_alloca_slot(host, arg_var):
        return False

    has_cleanup = host._class_has_cleanup_effect(cls_name)
    for entry in reversed(host._cleanup_vars):
        if entry.kind != "class" or entry.variable_name != arg_var.name:
            continue
        if not has_cleanup:
            matches_pod_class = entry.metadata == cls_name or (
                isinstance(entry.metadata, ClassCleanupMetadata)
                and entry.metadata.class_name == cls_name
            )
            return matches_pod_class
        if (
            not isinstance(entry.metadata, ClassCleanupMetadata)
            or entry.metadata.class_name != cls_name
        ):
            return False
        if host._dynamic_cleanup_stack is None:
            flag_var = entry.metadata.initialized_flag
            if flag_var is None:
                return False
            arg_var.call_class_snapshot_guard = CallClassSnapshotGuard(
                snap_alloc=arg_var,
                flag_var=flag_var,
            )
            return True
        if arg_var.name not in host._dynamic_slot_vars:
            return False
        arg_var.call_class_snapshot_guard = CallClassSnapshotGuard(
            snap_alloc=arg_var,
            flag_var=None,
        )
        return True
    return False


def _is_owned_rvalue_class_ssa_result(
    host: CallClassSnapshotHost,
    arg_var: MirVar,
    cls_name: str,
) -> bool:
    """Report whether ``arg_var`` is a freshly returned owned SSA struct value of ``cls_name``."""

    if arg_var.type_hint is not None or arg_var.is_address_value:
        return False
    if not arg_var.owns_cleanup_resource("class"):
        return False
    return _is_unaliased_temp_var_for_class(host, arg_var, cls_name)


def _resolve_indirect_class_assign(
    host: CallClassSnapshotHost,
    cls_name: str,
) -> HirFunction | None:
    """Look up the single-source ``__assign__`` hook by MRO for indirect calls."""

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
    """Ensure the ``__assign__`` source has a stable address and clean up temporary rvalues."""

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
    """Write an independent ``class`` copy into ``snap_slot`` at the argument evaluation point.

    Args:
        host: MIR lowering host.
        snap_slot: Snapshot ``alloca`` slot allocated at the caller entry.
        arg_var: Evaluated original argument variable.
        cls_type: Normalized ``class`` type of the target parameter.
        cls_name: Target ``class`` name.
        param: Target parameter declaration, or ``None`` for indirect calls.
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
    """Attach a cleanup guard after snapshot construction to roll back if a later argument raises.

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
    """Snapshot or move a non-captured by-value ``class`` argument and attach a cleanup guard.

    Args:
        host: MIR lowering host.
        arg_var: Newly evaluated argument MIR variable.
        expected_type: Declared or resolved type of the target parameter.
        param: Target parameter HIR node (may be ``None`` for indirect calls).
        is_captured_param: Whether this is a trailing by-value captured parameter.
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

    if _can_elide_rvalue_class_arg_copy(host, cls_name, param):
        if _try_adopt_rvalue_class_temp_slot(host, arg_var, cls_name):
            return arg_var
        if _is_owned_rvalue_class_ssa_result(host, arg_var, cls_name):
            snap_slot = host._current_func.new_var(f"{cls_name}_arg_snap")
            snap_slot.type = canonical
            snap_slot.type_hint = cls_name
            if arg_var.callable_storage_abi is not None:
                snap_slot.callable_storage_abi = arg_var.callable_storage_abi
            _insert_entry_alloca(host, snap_slot)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=arg_var),
                    rhs=MirOperand(kind="var", value=snap_slot),
                )
            )
            activate_class_snapshot_guard(host, snap_slot, canonical, cls_name)
            return snap_slot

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
