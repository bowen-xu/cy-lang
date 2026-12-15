"""MIR lowering for layout, raw-pointer, and explicit slot-lifecycle intrinsics."""

from __future__ import annotations

import copy
from typing import cast

from cyc.eh_abi import EH_TERMINATE_SYMBOL
from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirFuncType,
    HirPrimitiveType,
    HirPtrType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.call_ordered_args import (
    OrderedCallLoweringHost,
    ensure_remaining_call_unpack_temps,
)
from cyc.mir.callable_storage_abi import (
    clean_callable_storage_abi_for_type,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.class_assign import (
    ClassAssignLoweringHost,
    emit_class_assign_call,
    materialize_class_assign_source_args,
)
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["emit_ptr_null_trap_if_needed", "lower_ptr_intrinsic_call"]


def _attach_storage_abi(
    host: FunctionLoweringHost,
    var: MirVar,
    hir_type: HirType | None,
) -> None:
    abi = clean_callable_storage_abi_for_type(
        hir_type,
        canonical_type=host._canonical_type,
        classes=getattr(host, "_classes", None),
    )
    var.callable_storage_abi = abi
    if abi is None or hir_type is None:
        return
    if abi.kind == "ref":
        var.ref_inner_callable_storage_abi = abi.child("ref")
    projected = project_callable_storage_fields_for_abi(abi)
    host._apply_projected_callable_storage_metadata(
        var,
        hir_type,
        {**projected, "callable_storage_abi": abi},
    )


def lower_ptr_intrinsic_call(
    host: FunctionLoweringHost,
    expr: HirCall,
) -> ExpressionLoweringResult | None:
    """Lower a call tagged with ``ptr_intrinsic_kind`` during semantic analysis."""

    kind = expr.ptr_intrinsic_kind
    if kind is None:
        return None
    ensure_remaining_call_unpack_temps(
        cast(OrderedCallLoweringHost, cast(object, host)),
        expr,
    )

    mf = host._current_func
    elem_type = host._canonical_type(expr.ptr_intrinsic_element_type)
    result_type = host._canonical_type(expr.resolved_type)

    if kind in {"sizeof", "alignof"}:
        opcode = Opcode.SIZEOF if kind == "sizeof" else Opcode.ALIGNOF
        dest = mf.new_var(kind)
        dest.type = result_type
        host._current_block.instructions.append(
            MirInstr(
                opcode=opcode,
                dest=dest,
                rhs=MirOperand(kind="const", value=elem_type),
            )
        )
        return dest, expr.resolved_type

    if kind == "type_desc":
        dest = mf.new_var("type_desc")
        dest.type = result_type
        abi = clean_callable_storage_abi_for_type(
            elem_type,
            canonical_type=host._canonical_type,
            classes=getattr(host, "_classes", None),
        )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.TYPE_DESC,
                dest=dest,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": elem_type,
                        "callable_storage_abi": abi,
                    },
                ),
            )
        )
        return dest, expr.resolved_type

    if kind in {
        "type_desc_copy_init",
        "type_desc_drop",
        "type_desc_hash",
        "type_desc_eq",
    }:
        return _lower_type_desc_dispatch(host, expr, kind, result_type)

    if kind in {"ptr_memcpy", "ptr_memmove"}:
        dst_var, _ = host._lower_expr(expr.args[0])
        src_var, _ = host._lower_expr(expr.args[1])
        len_var, _ = host._lower_expr(expr.args[2])
        opcode = Opcode.PTR_MEMCPY if kind == "ptr_memcpy" else Opcode.PTR_MEMMOVE
        host._current_block.instructions.append(
            MirInstr(
                opcode=opcode,
                lhs=MirOperand(kind="var", value=dst_var),
                rhs=MirOperand(kind="const", value=(src_var, len_var)),
            )
        )
        dest = mf.new_var(kind)
        dest.type = result_type
        return dest, expr.resolved_type

    if kind == "eh_is_active_unwind":
        dest = mf.new_var("eh_is_active_unwind")
        dest.type = result_type
        host._current_block.instructions.append(
            MirInstr(opcode=Opcode.EH_IS_ACTIVE_UNWIND, dest=dest)
        )
        return dest, expr.resolved_type

    if kind == "ptr_trap":
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                lhs=MirOperand(kind="const", value="cy_panic_null_ref"),
                rhs=MirOperand(kind="const", value=[]),
            )
        )
        dest = mf.new_var("ptr_trap")
        dest.type = result_type
        return dest, expr.resolved_type

    if kind == "eh_terminate":
        null_exc = host._zero_value(mf, HirUrefType())
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                lhs=MirOperand(kind="const", value=EH_TERMINATE_SYMBOL),
                rhs=MirOperand(kind="const", value=[null_exc]),
            )
        )
        dest = mf.new_var("eh_terminate")
        dest.type = result_type
        return dest, expr.resolved_type

    if kind == "null":
        dest = host._zero_value(mf, result_type)
        _attach_storage_abi(host, dest, result_type)
        return dest, expr.resolved_type

    if kind in {"alloc", "bytes_alloc"}:
        count_var, _ = host._lower_expr(expr.args[0])
        dest = mf.new_var("ptr_alloc")
        dest.type = result_type
        _attach_storage_abi(host, dest, result_type)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.RAW_ALLOC,
                dest=dest,
                lhs=MirOperand(kind="var", value=count_var),
                rhs=MirOperand(kind="const", value=elem_type),
            )
        )
        return dest, expr.resolved_type

    if kind in {"realloc", "bytes_realloc"}:
        if isinstance(expr.callee, HirAttr) and len(expr.args) == 1:
            ptr_var, _ = host._lower_expr(expr.callee.obj)
            count_var, _ = host._lower_expr(expr.args[0])
        else:
            ptr_var, _ = host._lower_expr(expr.args[0])
            count_var, _ = host._lower_expr(expr.args[1])
        return _lower_realloc_with_zero_guard(
            host,
            ptr_var=ptr_var,
            count_var=count_var,
            elem_type=elem_type,
            result_type=result_type,
            surface_type=expr.resolved_type,
        )

    if kind == "dealloc":
        ptr_var, _ = host._lower_expr(expr.args[0])
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.RAW_DEALLOC,
                lhs=MirOperand(kind="var", value=ptr_var),
                rhs=MirOperand(kind="const", value=expr.dealloc_reference_type),
            )
        )
        dest = mf.new_var("raw_dealloc")
        dest.type = result_type
        return dest, expr.resolved_type

    if kind in {"from_uref", "from_cref"}:
        raw_var, _ = host._lower_expr(expr.args[0])
        dest = mf.new_var(f"ptr_{kind}")
        dest.type = result_type
        _attach_storage_abi(host, dest, result_type)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.BITCAST,
                dest=dest,
                lhs=MirOperand(kind="var", value=raw_var),
                rhs=MirOperand(kind="const", value=result_type),
            )
        )
        return dest, expr.resolved_type

    if kind in {"as_uref", "as_ref", "as_cref"}:
        if not isinstance(expr.callee, HirAttr):
            raise TypeError(f"{kind} requires an attribute receiver")
        ptr_var, _ = host._lower_expr(expr.callee.obj)
        if kind in {"as_ref", "as_cref"}:
            emit_ptr_null_trap_if_needed(host, ptr_var)
        dest = mf.new_var(f"ptr_{kind}")
        dest.type = result_type
        _attach_storage_abi(host, dest, result_type)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.BITCAST,
                dest=dest,
                lhs=MirOperand(kind="var", value=ptr_var),
                rhs=MirOperand(kind="const", value=result_type),
            )
        )
        return dest, expr.resolved_type

    if kind == "is_null":
        if not isinstance(expr.callee, HirAttr):
            raise TypeError("is_null requires an attribute receiver")
        ptr_var, _ = host._lower_expr(expr.callee.obj)
        null_ptr = host._zero_value(
            mf,
            HirPtrType(inner=elem_type or HirPrimitiveType(kind=PrimitiveKind.INT8)),
        )
        _attach_storage_abi(host, null_ptr, cast(HirType | None, null_ptr.type))
        dest = mf.new_var("ptr_is_null")
        dest.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=dest,
                lhs=MirOperand(kind="var", value=ptr_var),
                rhs=MirOperand(kind="var", value=null_ptr),
            )
        )
        return dest, expr.resolved_type

    if kind == "destroy":
        ptr_var, _ = host._lower_expr(expr.args[0])
        abi = clean_callable_storage_abi_for_type(
            elem_type,
            canonical_type=host._canonical_type,
            classes=getattr(host, "_classes", None),
        )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.PTR_DESTROY,
                lhs=MirOperand(kind="var", value=ptr_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": elem_type,
                        "callable_storage_abi": abi,
                    },
                ),
            )
        )
        dest = mf.new_var("ptr_destroy")
        dest.type = result_type
        return dest, expr.resolved_type

    if kind == "init":
        return _lower_ptr_init(host, expr, elem_type)

    raise TypeError(f"Unsupported pointer intrinsic kind: {kind}")


_TYPE_DESC_HELPER_SYMBOLS: dict[str, tuple[str, str]] = {
    "type_desc_copy_init": ("copy_init", "__std_td_invoke_copy_init"),
    "type_desc_drop": ("drop", "__std_td_invoke_drop"),
    "type_desc_hash": ("hash", "__std_td_invoke_hash"),
    "type_desc_eq": ("eq", "__std_td_invoke_eq"),
}


def _lower_type_desc_dispatch(
    host: FunctionLoweringHost,
    expr: HirCall,
    kind: str,
    result_type: HirType | None,
) -> ExpressionLoweringResult:
    mf = host._current_func
    helper_key, helper_symbol = _TYPE_DESC_HELPER_SYMBOLS[kind]
    lowered_args: list[MirVar] = [host._lower_expr(arg)[0] for arg in expr.args]
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.TYPE_DESC_ENSURE_HELPER,
            rhs=MirOperand(kind="const", value=helper_key),
        )
    )
    returns_void = kind in {"type_desc_copy_init", "type_desc_drop"}
    dest = None if returns_void else mf.new_var(kind)
    if dest is not None:
        dest.type = result_type
    _ = host._emit_call_or_invoke(
        callee=MirOperand(kind="const", value=helper_symbol),
        args=lowered_args,
        dest=dest,
        return_type=result_type,
        may_unwind_for_cleanup=True,
    )
    if dest is None:
        dest = mf.new_var(kind)
        dest.type = result_type
    return dest, expr.resolved_type


def _lower_realloc_with_zero_guard(
    host: FunctionLoweringHost,
    *,
    ptr_var: MirVar,
    count_var: MirVar,
    elem_type: HirType | None,
    result_type: HirType | None,
    surface_type: HirType | None,
) -> ExpressionLoweringResult:
    mf = host._current_func
    int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)

    slot = mf.new_var("realloc_result_slot")
    slot.type = result_type
    _attach_storage_abi(host, slot, result_type)
    entry = mf.entry_block or host._current_block
    entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=slot))

    is_non_positive = mf.new_var("realloc_non_pos")
    is_non_positive.type = bool_type
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.CMP_LE,
            dest=is_non_positive,
            lhs=MirOperand(kind="var", value=count_var),
            rhs=MirOperand(kind="const", value=0, type=int64_type),
        )
    )
    free_block = mf.new_block("realloc_free")
    grow_block = mf.new_block("realloc_grow")
    done_block = mf.new_block("realloc_done")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=is_non_positive),
        rhs=MirOperand(kind="const", value=(free_block.label, grow_block.label)),
    )

    host._set_current_block(free_block)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.RAW_DEALLOC,
            lhs=MirOperand(kind="var", value=ptr_var),
            rhs=MirOperand(kind="const", value=result_type),
        )
    )
    null_val = host._zero_value(mf, result_type)
    _attach_storage_abi(host, null_val, result_type)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=null_val),
            rhs=MirOperand(kind="var", value=slot),
        )
    )
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR,
        lhs=MirOperand(kind="const", value=done_block.label),
    )

    host._set_current_block(grow_block)
    grown = mf.new_var("ptr_realloc")
    grown.type = result_type
    _attach_storage_abi(host, grown, result_type)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.RAW_REALLOC,
            dest=grown,
            lhs=MirOperand(kind="var", value=ptr_var),
            rhs=MirOperand(
                kind="const",
                value={
                    "count": count_var,
                    "elem_type": elem_type,
                },
            ),
        )
    )
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=grown),
            rhs=MirOperand(kind="var", value=slot),
        )
    )
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR,
        lhs=MirOperand(kind="const", value=done_block.label),
    )

    host._set_current_block(done_block)
    dest = mf.new_var("realloc_out")
    dest.type = result_type
    _attach_storage_abi(host, dest, result_type)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=dest,
            lhs=MirOperand(kind="var", value=slot),
        )
    )
    return dest, surface_type


def emit_ptr_null_trap_if_needed(host: FunctionLoweringHost, ptr_var: MirVar) -> None:
    """Emit a null-pointer trap branch before forming a checked ``ref`` or ``cref``."""

    mf = host._current_func
    ptr_type = host._canonical_type(cast(HirType | None, ptr_var.type))
    null_ptr = host._zero_value(mf, ptr_type)
    _attach_storage_abi(host, null_ptr, ptr_type)
    is_null = mf.new_var("ptr_borrow_is_null")
    is_null.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=is_null,
            lhs=MirOperand(kind="var", value=ptr_var),
            rhs=MirOperand(kind="var", value=null_ptr),
        )
    )
    trap_block = mf.new_block("ptr_borrow_null_trap")
    ok_block = mf.new_block("ptr_borrow_ok")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=is_null),
        rhs=MirOperand(kind="const", value=(trap_block.label, ok_block.label)),
    )
    trap_block.instructions.append(MirInstr(opcode=Opcode.TRAP))
    host._set_current_block(ok_block)


def _lower_ptr_init(
    host: FunctionLoweringHost,
    expr: HirCall,
    elem_type: HirType | None,
) -> ExpressionLoweringResult:
    if elem_type is None:
        raise TypeError("ptr_init[T] requires a resolved element type")
    mf = host._current_func
    dst_ptr, _ = host._lower_expr(expr.args[0])

    # Build a pointee-typed view of the destination slot without mutating dst_ptr.
    dst_addr = copy.copy(dst_ptr)
    dst_addr.type = elem_type
    dst_addr.type_hint = host._class_name_from_type(elem_type)
    _attach_storage_abi(host, dst_addr, elem_type)

    # 1. Direct constructor call into uninitialized slot: zero slot first, then invoke __init__.
    ctor_call = host._direct_constructor_call(expr.args[1])
    ctor_class = host._constructor_class_for_call(ctor_call) if ctor_call is not None else None
    if (
        ctor_call is not None
        and ctor_class is not None
        and isinstance(elem_type, HirUnresolvedType)
        and ctor_class.name == elem_type.name
    ):
        ctor = host._resolved_constructor_for_call(ctor_call)
        ctor_args = host._lower_constructor_arg_exprs(ctor, ctor_call)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.PTR_ZERO_SLOT,
                lhs=MirOperand(kind="var", value=dst_ptr),
                rhs=MirOperand(kind="const", value=elem_type),
            )
        )
        host._emit_constructor_call(
            class_name=ctor_class.name,
            self_var=dst_addr,
            ctor=ctor,
            args=ctor_args,
        )
        done = mf.new_var("ptr_init")
        done.type = expr.resolved_type
        return done, expr.resolved_type

    # 2. Class with custom __assign__: zero uninitialized slot first so __assign__ never frees
    #    garbage, then call/invoke __assign__(dst, src) under zero-cost EH.
    assign_func = resolved_class_assign_function(expr)
    if assign_func is not None:
        assign_host = cast(ClassAssignLoweringHost, cast(object, host))
        raw_args: list[MirVar] = [
            host._lower_expr(arg_expr)[0] for arg_expr in expr.class_assign_arguments
        ]
        with materialize_class_assign_source_args(
            assign_host, assign_func, raw_args
        ) as coerced_args:
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.PTR_ZERO_SLOT,
                    lhs=MirOperand(kind="var", value=dst_ptr),
                    rhs=MirOperand(kind="const", value=elem_type),
                )
            )
            _ = emit_class_assign_call(
                assign_host,
                assign_func,
                [dst_addr, *coerced_args],
            )
        done = mf.new_var("ptr_init")
        done.type = expr.resolved_type
        return done, expr.resolved_type

    # 3. General storage types (scalars, pointers, tuples, variants, arrays, callables,
    #    built-in containers, and classes without custom __assign__): value-boundary STORE
    #    traps if dst is null, retains/copies the source value, and writes without running
    #    any destructor on uninitialized *dst.
    elem_clean_abi = clean_callable_storage_abi_for_type(
        elem_type,
        canonical_type=host._canonical_type,
        classes=getattr(host, "_classes", None),
    )
    if isinstance(elem_type, HirFuncType) or elem_clean_abi is not None:
        val_var, _ = host._lower_expr_with_callable_abi_context(
            expr.args[1],
            expected_type=elem_type,
            allow_clean_callable=True,
        )
    else:
        val_var, _ = host._lower_expr(expr.args[1])
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=val_var),
            rhs=MirOperand(kind="var", value=dst_addr),
        )
    )
    done = mf.new_var("ptr_init")
    done.type = expr.resolved_type
    return done, expr.resolved_type
