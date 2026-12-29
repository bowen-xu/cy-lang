"""MIR lowering helpers for stdlib generic container literals (``list``, ``dict``, ``set``)."""

from __future__ import annotations

from typing import cast

from cyc.hir.nodes import (
    HirClass,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirListLiteral,
    HirParam,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirSetLiteral,
    HirType,
    HirUnresolvedType,
    HirVariantConsExpr,
    PrimitiveKind,
)
from cyc.hir.type_identity import reference_indirection_depth, std_class_template_name
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    snapshot_by_value_class_arg,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "lower_std_container_literal_expr",
    "lower_std_container_literal_into_slot",
    "stage_rvalue_class_receiver",
    "std_container_class_for_literal",
]


def _i64_type() -> HirPrimitiveType:
    return HirPrimitiveType(kind=PrimitiveKind.INT64)


def _insert_entry_alloca(host: FunctionLoweringHost, var: MirVar) -> None:
    entry = host._current_func.entry_block or host._current_block
    idx = 0
    while idx < len(entry.instructions):
        inst = entry.instructions[idx]
        if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
            break
        idx += 1
    entry.instructions.insert(idx, MirInstr(opcode=Opcode.ALLOCA, dest=var))


def std_container_class_for_literal(
    classes: dict[str, HirClass],
    resolved_type: HirType | None,
    expr: HirListLiteral | HirDictLiteral | HirSetLiteral,
) -> HirClass | None:
    """Return the instantiated stdlib container ``HirClass`` for ``expr``, or ``None``."""

    if not isinstance(resolved_type, HirUnresolvedType):
        return None
    cls = classes.get(resolved_type.name)
    if cls is None or not cls.is_generic_class_instance:
        return None
    expected_template = (
        "list"
        if isinstance(expr, HirListLiteral)
        else "dict"
        if isinstance(expr, HirDictLiteral)
        else "set"
    )
    if std_class_template_name(cls) != expected_template:
        return None
    return cls


def _resolve_default_init_method(cls: HirClass) -> HirFunction | None:
    """Return the 0-argument ``__init__(self)`` overload on ``cls`` when present."""

    if cls.scope is not None:
        overload_set = cls.scope.overloads.get("__init__")
        if overload_set is not None:
            for candidate in overload_set.funcs:
                if len(candidate.params) == 1:
                    return candidate
    init_fn = cls.method_definitions.get("__init__")
    return init_fn if isinstance(init_fn, HirFunction) and len(init_fn.params) == 1 else None


def _emit_std_method_call(
    host: FunctionLoweringHost,
    cls: HirClass,
    method: HirFunction,
    self_var: MirVar,
    args: list[MirVar],
    *,
    dest: MirVar | None = None,
    return_type: HirType | None = None,
) -> None:
    call_args = list(args)
    if host._current_function_uses_zero_cost_call_cleanup():
        params = list(method.params)
        param_offset = 1 if params and params[0].name == "self" else 0
        call_args = host._materialize_owned_call_args(
            call_args,
            call_args,
            params,
            param_offset=param_offset,
            clean_callable_params=host._call_site_uses_clean_value_param_abi(method),
        )
    owner = method.symbol_identity.owner_name or cls.name
    callee_name = host._function_abi_symbol_name(method, fallback_owner_name=owner)
    _ = host._emit_call_or_invoke(
        callee=MirOperand(kind="const", value=callee_name),
        args=[self_var, *call_args],
        dest=dest,
        return_type=return_type,
        may_unwind_for_cleanup=host._call_may_unwind_for_function_cleanup(method),
    )


def _populate_std_list_literal(
    host: FunctionLoweringHost,
    expr: HirListLiteral,
    slot: MirVar,
    cls: HirClass,
) -> None:
    if not expr.elements:
        return
    reserve_fn = cls.method_definitions.get("__reserve__")
    if isinstance(reserve_fn, HirFunction):
        cap_var = host._current_func.new_var("list_lit_cap")
        cap_var.type = _i64_type()
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=cap_var,
                lhs=MirOperand(kind="const", value=len(expr.elements), type=_i64_type()),
                rhs=MirOperand(kind="const", value=0, type=_i64_type()),
            )
        )
        _emit_std_method_call(host, cls, reserve_fn, slot, [cap_var])
        if host._current_block.terminator is not None:
            return
    append_fn = cls.method_definitions.get("append")
    if not isinstance(append_fn, HirFunction):
        raise TypeError(f"stdlib list class {cls.name} is missing append method")
    alloc_slot_fn = cls.method_definitions.get("__alloc_append_slot__")
    commit_slot_fn = cls.method_definitions.get("__commit_append_slot__")
    can_direct_emplace = isinstance(alloc_slot_fn, HirFunction) and isinstance(
        commit_slot_fn, HirFunction
    )
    elem_type = cls.generic_type_args[0]
    canonical_elem = host._canonical_type(elem_type)
    plain_class_direct_emplace = False
    if isinstance(canonical_elem, HirUnresolvedType):
        elem_cls = host._classes.get(canonical_elem.name)
        if elem_cls is not None and "__assign__" not in elem_cls.method_definitions:
            fields = elem_cls.field_types or elem_cls.direct_field_types
            plain_class_direct_emplace = all(
                isinstance(host._canonical_type(ft), HirPrimitiveType) for ft in fields.values()
            )
    allow_clean = host._function_supports_zero_cost_fast_path(append_fn)
    param_node = append_fn.params[1] if len(append_fn.params) >= 2 else None
    snapshot_host = cast(CallClassSnapshotHost, cast(object, host))
    for element in expr.elements:
        if can_direct_emplace and (
            isinstance(element, HirVariantConsExpr) or plain_class_direct_emplace
        ):
            assert isinstance(alloc_slot_fn, HirFunction)
            assert isinstance(commit_slot_fn, HirFunction)
            elem_var, _ = host._lower_expr_with_callable_abi_context(
                element,
                expected_type=elem_type,
                allow_clean_callable=allow_clean,
            )
            if host._current_block.terminator is not None:
                return
            slot_ptr = host._current_func.new_var("list_lit_slot")
            slot_ptr_type = HirPtrType(inner=elem_type)
            slot_ptr.type = slot_ptr_type
            _emit_std_method_call(
                host,
                cls,
                alloc_slot_fn,
                slot,
                [],
                dest=slot_ptr,
                return_type=slot_ptr_type,
            )
            if host._current_block.terminator is not None:
                return
            if (
                plain_class_direct_emplace
                and elem_var.type_hint is not None
                and all(alloc is not elem_var for alloc in host._var_map.values())
            ):
                host._discard_class_cleanup_for_var(elem_var)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=elem_var),
                    rhs=MirOperand(kind="var", value=slot_ptr),
                )
            )
            _emit_std_method_call(host, cls, commit_slot_fn, slot, [])
            if host._current_block.terminator is not None:
                return
            continue
        elem_var, _ = host._lower_expr_with_callable_abi_context(
            element,
            expected_type=elem_type,
            allow_clean_callable=allow_clean,
        )
        if host._current_block.terminator is not None:
            return
        elem_var = snapshot_by_value_class_arg(
            snapshot_host,
            elem_var,
            elem_type,
            param=param_node,
            is_captured_param=False,
            is_lvalue_arg=False,
        )
        if host._current_block.terminator is not None:
            return
        _emit_std_method_call(host, cls, append_fn, slot, [elem_var])
        if host._current_block.terminator is not None:
            return


def stage_rvalue_class_receiver(
    host: FunctionLoweringHost,
    receiver_expr: HirExpression,
    obj_var: MirVar,
    receiver_cls_name: str,
) -> tuple[MirVar, bool]:
    """Materialize an expiring rvalue class receiver into a cleanup-tracked slot.

    Returns ``(staged_var, is_expiring_rvalue)`` so chained calls on temporary class
    values release their receiver on scope exit and stdlib containers can move-transfer
    their storage into views or iterators without an extra deep copy.
    """

    canonical_recv = host._canonical_type(receiver_expr.resolved_type)
    if isinstance(canonical_recv, (HirRefType, HirCrefType, HirPtrType)):
        return obj_var, False
    if host._is_lowerable_lvalue_expr(receiver_expr):
        return obj_var, False
    if any(bound is obj_var for bound in host._var_map.values()):
        return obj_var, False
    if not obj_var.type_hint and obj_var.owns_cleanup_resource("class"):
        slot = host._current_func.new_var("rval_recv")
        slot.type = canonical_recv or obj_var.type
        slot.type_hint = receiver_cls_name
        host._copy_callable_storage_abi_preserving_existing(slot, obj_var)
        _insert_entry_alloca(host, slot)
        if (
            host._loop_stack
            and host._dynamic_cleanup_stack is not None
            and host._class_has_cleanup_effect(receiver_cls_name)
        ):
            slot_var = host._dynamic_slot_var_for_alloc(slot)
            host._emit_dynamic_cleanup_destroy_slot(slot_var, active_unwind=False)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        if host._class_has_cleanup_effect(receiver_cls_name):
            host._register_initialized_class_cleanup(slot.name, receiver_cls_name)
        return slot, True
    if obj_var.type_hint == receiver_cls_name:
        return obj_var, True
    return obj_var, False


def _coerce_std_literal_method_arg(
    host: FunctionLoweringHost,
    arg_var: MirVar,
    expected_value_type: HirType,
    param_node: HirParam | None,
) -> MirVar:
    """Adapt a lowered literal element/key/value to match a stdlib method parameter ABI."""

    param_type = (
        host._canonical_type(param_node.type_annotation or param_node.resolved_type)
        if param_node is not None
        else None
    )
    if isinstance(param_type, HirCrefType):
        actual_type = host._canonical_type(cast("HirType | None", arg_var.type))
        inner_canonical = host._canonical_type(param_type.inner)
        already_class_slot = (
            isinstance(inner_canonical, HirUnresolvedType)
            and bool(arg_var.type_hint)
        )
        if not already_class_slot and (
            reference_indirection_depth(actual_type)
            <= reference_indirection_depth(inner_canonical)
        ):
            cref_slot = host._current_func.new_var("lit_cref_arg")
            cref_slot.type = param_type.inner
            if (
                isinstance(inner_canonical, HirUnresolvedType)
                and inner_canonical.name in host._class_fields
            ):
                cref_slot.type_hint = inner_canonical.name
            if arg_var.callable_abi == "clean":
                cref_slot.callable_abi = "clean"
                cref_slot.ref_inner_callable_abi = "clean"
            host._copy_callable_storage_abi_preserving_existing(cref_slot, arg_var)
            if arg_var.callable_storage_abi is not None:
                cref_slot.ref_inner_callable_storage_abi = arg_var.callable_storage_abi
            _insert_entry_alloca(host, cref_slot)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=arg_var),
                    rhs=MirOperand(kind="var", value=cref_slot),
                )
            )
            if isinstance(inner_canonical, HirUnresolvedType) and host._class_has_cleanup_effect(
                inner_canonical.name
            ):
                host._register_initialized_class_cleanup(cref_slot.name, inner_canonical.name)
            return cref_slot
        return arg_var
    return snapshot_by_value_class_arg(
        cast(CallClassSnapshotHost, cast(object, host)),
        arg_var,
        expected_value_type,
        param=param_node,
        is_captured_param=False,
        is_lvalue_arg=False,
    )


def _populate_std_dict_literal(
    host: FunctionLoweringHost,
    expr: HirDictLiteral,
    slot: MirVar,
    cls: HirClass,
) -> None:
    if not expr.entries:
        return
    setitem_fn = cls.method_definitions.get("__setitem__")
    if not isinstance(setitem_fn, HirFunction):
        raise TypeError(f"stdlib dict class {cls.name} is missing __setitem__ method")
    key_type = cls.generic_type_args[0]
    val_type = cls.generic_type_args[1]
    allow_clean_val = host._function_supports_zero_cost_fast_path(setitem_fn)
    key_param = setitem_fn.params[1] if len(setitem_fn.params) >= 2 else None
    val_param = setitem_fn.params[2] if len(setitem_fn.params) >= 3 else None
    for key_expr, val_expr in expr.entries:
        key_var, _ = host._lower_expr_with_callable_abi_context(
            key_expr,
            expected_type=key_type,
            allow_clean_callable=False,
        )
        if host._current_block.terminator is not None:
            return
        key_var = _coerce_std_literal_method_arg(host, key_var, key_type, key_param)
        if host._current_block.terminator is not None:
            return
        val_var, _ = host._lower_expr_with_callable_abi_context(
            val_expr,
            expected_type=val_type,
            allow_clean_callable=allow_clean_val,
        )
        if host._current_block.terminator is not None:
            return
        val_var = _coerce_std_literal_method_arg(host, val_var, val_type, val_param)
        if host._current_block.terminator is not None:
            return
        _emit_std_method_call(host, cls, setitem_fn, slot, [key_var, val_var])
        if host._current_block.terminator is not None:
            return


def _populate_std_set_literal(
    host: FunctionLoweringHost,
    expr: HirSetLiteral,
    slot: MirVar,
    cls: HirClass,
) -> None:
    if not expr.elements:
        return
    add_fn = cls.method_definitions.get("add")
    if not isinstance(add_fn, HirFunction):
        raise TypeError(f"stdlib set class {cls.name} is missing add method")
    elem_type = cls.generic_type_args[0]
    allow_clean = host._function_supports_zero_cost_fast_path(add_fn)
    param_node = add_fn.params[1] if len(add_fn.params) >= 2 else None
    for element in expr.elements:
        elem_var, _ = host._lower_expr_with_callable_abi_context(
            element,
            expected_type=elem_type,
            allow_clean_callable=allow_clean,
        )
        if host._current_block.terminator is not None:
            return
        elem_var = _coerce_std_literal_method_arg(host, elem_var, elem_type, param_node)
        if host._current_block.terminator is not None:
            return
        _emit_std_method_call(host, cls, add_fn, slot, [elem_var])
        if host._current_block.terminator is not None:
            return


def lower_std_container_literal_into_slot(
    host: FunctionLoweringHost,
    expr: HirListLiteral | HirDictLiteral | HirSetLiteral,
    target_slot: MirVar,
    cls: HirClass,
    *,
    register_cleanup: bool,
    target_cleanup_name: str | None = None,
) -> None:
    """Initialize and populate a stdlib container literal directly into ``target_slot``."""

    init_fn = _resolve_default_init_method(cls)
    host._emit_constructor_call(
        class_name=cls.name,
        self_var=target_slot,
        ctor=init_fn,
        args=[],
    )
    if host._current_block.terminator is not None:
        return
    if register_cleanup:
        host._register_initialized_class_cleanup(
            target_cleanup_name or target_slot.name,
            cls.name,
        )
    if isinstance(expr, HirListLiteral):
        _populate_std_list_literal(host, expr, target_slot, cls)
    elif isinstance(expr, HirDictLiteral):
        _populate_std_dict_literal(host, expr, target_slot, cls)
    else:
        _populate_std_set_literal(host, expr, target_slot, cls)


def lower_std_container_literal_expr(
    host: FunctionLoweringHost,
    expr: HirListLiteral | HirDictLiteral | HirSetLiteral,
    cls: HirClass,
) -> tuple[MirVar, HirType | None]:
    """Lower a stdlib container literal expression into a cleanup-tracked temporary slot."""

    kind_prefix = (
        "list_lit"
        if isinstance(expr, HirListLiteral)
        else "dict_lit"
        if isinstance(expr, HirDictLiteral)
        else "set_lit"
    )
    if (
        host._dynamic_cleanup_stack is not None
        and host._dynamic_temp_region_depth > 0
        and host._class_has_cleanup_effect(cls.name)
        and expr.resolved_type is not None
    ):
        slot = host._current_func.new_var(f"{kind_prefix}_heap")
        slot.type = expr.resolved_type
        slot.type_hint = cls.name
        if host._current_function_uses_zero_cost_exception_abi():
            host._mark_clean_callable_storage_abi(slot, expr.resolved_type)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.HEAP_ALLOC_TEMP,
                dest=slot,
                rhs=MirOperand(kind="const", value=expr.resolved_type),
            )
        )
        init_fn = _resolve_default_init_method(cls)
        host._emit_constructor_call(
            class_name=cls.name,
            self_var=slot,
            ctor=init_fn,
            args=[],
        )
        if host._current_block.terminator is not None:
            return slot, expr.resolved_type
        _ = host._emit_dynamic_cleanup_push(
            ptr_var=slot,
            kind="class",
            hir_type=expr.resolved_type,
            class_name=cls.name,
            owns_heap=True,
            slot_var=None,
        )
        if isinstance(expr, HirListLiteral):
            _populate_std_list_literal(host, expr, slot, cls)
        elif isinstance(expr, HirDictLiteral):
            _populate_std_dict_literal(host, expr, slot, cls)
        else:
            _populate_std_set_literal(host, expr, slot, cls)
        return slot, expr.resolved_type

    slot = host._current_func.new_var(kind_prefix)
    slot.type = expr.resolved_type
    slot.type_hint = cls.name
    if (
        expr.resolved_type is not None
        and host._current_function_uses_zero_cost_exception_abi()
    ):
        host._mark_clean_callable_storage_abi(slot, expr.resolved_type)
    _insert_entry_alloca(host, slot)
    if (
        host._loop_stack
        and host._dynamic_cleanup_stack is not None
        and host._class_has_cleanup_effect(cls.name)
    ):
        slot_var = host._dynamic_slot_var_for_alloc(slot)
        host._emit_dynamic_cleanup_destroy_slot(slot_var, active_unwind=False)
    lower_std_container_literal_into_slot(
        host,
        expr,
        slot,
        cls,
        register_cleanup=True,
        target_cleanup_name=slot.name,
    )
    return slot, expr.resolved_type
