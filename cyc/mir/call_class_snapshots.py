"""按值 ``class`` 调用实参的求值点快照、异常清理守卫与所有权移交。"""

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
    """描述按值 ``class`` 实参快照与所有权移交所需的窄 MIR host 契约。"""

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
    """将临时快照槽插入函数入口 ``ALLOCA`` 区，避免循环内调用导致栈增长。"""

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
    """为无 ``HirParam`` 的间接调用按 MRO 查找单源参数 ``__assign__`` hook。"""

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
    """确保传给 ``__assign__`` 的源实参拥有稳定存储地址，并妥善清理临时右值。"""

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
    """在实参求值点向目标快照槽写入独立 ``class`` 副本。

    Args:
        host: MIR lowering 宿主。
        snap_slot: 调用方入口分配的快照 ``alloca`` 槽。
        arg_var: 已求值的原始实参变量。
        cls_type: 目标形参规范化后的 ``class`` 类型。
        cls_name: 目标 ``class`` 名称。
        param: 目标形参声明；间接调用无形参节点时为 ``None``。
    """

    if param is not None and resolved_class_assign_function(param) is not None:
        source_ptr = _prepare_assign_source_ptr(host, arg_var, cls_type, cls_name)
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
    """在快照构造成功后挂接动态或静态 cleanup 守卫，保障后续实参抛异常时回滚。

    Args:
        host: MIR lowering 宿主。
        snap_slot: 已完成初始化的快照 ``alloca`` 槽。
        cls_type: 快照的 ``class`` 类型。
        cls_name: 快照的 ``class`` 名称。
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
    """若目标形参为非捕获按值 ``class``，在求值点立即快照并挂接 cleanup 守卫。

    Args:
        host: MIR lowering 宿主。
        arg_var: 刚求值完成的实参 MIR 变量。
        expected_type: 目标形参声明或解析类型。
        param: 目标形参 HIR 节点（间接调用时可为 ``None``）。
        is_captured_param: 是否属于嵌套函数尾部按值捕获参数。
        is_lvalue_arg: 是否按地址传递（如 ``by_ref`` 捕获）。

    Returns:
        按值 ``class`` 参数返回新快照槽，其余参数原样返回 ``arg_var``。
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
    """在发射目标调用前幂等撤销实参快照的调用方 cleanup，将所有权移交被调方。

    Args:
        host: MIR lowering 宿主。
        args: 即将传入目标调用的实参变量序列。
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
        else:
            host._emit_dynamic_cleanup_deactivate_for_alloc(guard.snap_alloc)
