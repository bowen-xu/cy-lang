"""Evaluate explicit call arguments, spread snapshots, dynamic ``**dict`` bindings, and omitted defaults in source order."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol, cast

from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirLiteral,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.type_identity import std_class_template_name
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    activate_class_snapshot_guard,
    initialize_class_snapshot_slot,
    snapshot_by_value_class_arg,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "OrderedCallLoweringHost",
    "ensure_remaining_call_unpack_temps",
    "lower_ordered_call_arguments",
    "scheduled_unpack_temp_ids",
]


class OrderedCallLoweringHost(Protocol):
    """Describe the narrow MIR host contract required for source-order call argument lowering."""

    _current_func: MirFunction
    _current_block: MirBasicBlock
    _var_map: dict[str, MirVar]

    def _set_current_block(self, block: MirBasicBlock) -> None: ...
    def _alloc_for_name(self, name: str) -> MirVar | None: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _lower_var_decl(self, decl: HirVarDecl) -> None: ...
    def _lower_raise(self, stmt: HirRaise) -> None: ...
    def _lower_lvalue_addr(self, expr: HirExpression) -> MirVar: ...
    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None,
        allow_clean_callable: bool,
    ) -> tuple[MirVar, HirType | None]: ...


def scheduled_unpack_temp_ids(expr: HirCall) -> set[int]:
    """Return the set of spread temporary declaration object IDs already scheduled at ``expr.source_entries`` source positions."""

    return {
        id(entry.unpack_temp)
        for entry in expr.source_entries
        if isinstance(entry.unpack_temp, HirVarDecl)
    }


def ensure_remaining_call_unpack_temps(
    host: OrderedCallLoweringHost,
    expr: HirCall,
) -> None:
    """Backfill unlowered spread temporary slots for special calls (such as builtins/vref) that bypass the ordered argument pipeline."""

    for entry in expr.source_entries:
        temp = entry.unpack_temp
        if isinstance(temp, HirVarDecl) and temp.name not in host._var_map:
            host._lower_var_decl(temp)


def _bool_type() -> HirPrimitiveType:
    return HirPrimitiveType(kind=PrimitiveKind.BOOL)


def _i64_type() -> HirPrimitiveType:
    return HirPrimitiveType(kind=PrimitiveKind.INT64)


def _str_type(host: OrderedCallLoweringHost | None = None) -> HirType:
    if host is not None:
        full_host = cast(FunctionLoweringHost, cast(object, host))
        if "str" in full_host._classes:
            return HirUnresolvedType(name="str")
    return HirPrimitiveType(kind=PrimitiveKind.STR)


def _std_dict_class(
    host: OrderedCallLoweringHost,
    dict_type: HirType,
) -> HirClass | None:
    if not isinstance(dict_type, HirUnresolvedType):
        return None
    full_host = cast(FunctionLoweringHost, cast(object, host))
    cls = full_host._classes.get(dict_type.name)
    if (
        cls is not None
        and cls.is_generic_class_instance
        and std_class_template_name(cls) == "dict"
        and len(cls.generic_type_args) == 2
    ):
        return cls
    return None


def _dict_mutable_getitem_method(dict_cls: HirClass) -> HirFunction | None:
    for member in dict_cls.members:
        if (
            isinstance(member, HirFunction)
            and (member.source_name or member.name) == "__getitem__"
            and not decorators_mark_const_method(member.decorator_calls)
        ):
            return member
    fallback = dict_cls.method_definitions.get("__getitem__")
    return fallback if isinstance(fallback, HirFunction) else None


def _insert_entry_alloca(host: OrderedCallLoweringHost, var: MirVar) -> None:
    entry = host._current_func.entry_block or host._current_block
    idx = 0
    while idx < len(entry.instructions):
        inst = entry.instructions[idx]
        if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
            break
        idx += 1
    entry.instructions.insert(idx, MirInstr(opcode=Opcode.ALLOCA, dest=var))


def _branch_if_open(host: OrderedCallLoweringHost, target_label: str) -> None:
    if host._current_block.terminator is None:
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=target_label),
        )


def _emit_raise_type_error(host: OrderedCallLoweringHost, message: str) -> None:
    msg_lit = HirLiteral(value=message, kind="str")
    msg_lit.resolved_type = _str_type(host)
    callee = HirNameRef(name="TypeError")
    call = HirCall(callee=callee, args=[msg_lit])
    call.resolved_type = HirUnresolvedType(name="TypeError")
    host._lower_raise(HirRaise(expr=call))


def _callable_params_slice(
    resolved_func: HirFunction | None,
    param_offset: int,
) -> list[HirParam]:
    if resolved_func is None:
        return []
    params = resolved_func.params[param_offset:]
    captured_count = len(resolved_func.captured_vars)
    callable_count = max(0, len(params) - captured_count)
    return list(params[:callable_count])


def _lower_single_arg(
    host: OrderedCallLoweringHost,
    arg_expr: HirExpression,
    *,
    param_index: int,
    params: Sequence[HirParam],
    callee_param_types: Sequence[HirType] | None,
    non_captured_param_limit: int,
    lvalue_argument_ids: set[int],
    allow_clean_callable_arg: bool,
    clean_callable_param_indices: set[int] | None,
    post_process: Callable[[MirVar, HirType | None], MirVar] | None,
    snapshot_class_arg: bool = True,
) -> MirVar:
    if id(arg_expr) in lvalue_argument_ids:
        return host._lower_lvalue_addr(arg_expr)
    param_node = params[param_index] if 0 <= param_index < len(params) else None
    if 0 <= param_index < len(params):
        expected_type = (
            params[param_index].type_annotation or params[param_index].resolved_type
        )
    elif callee_param_types is not None and 0 <= param_index < len(callee_param_types):
        expected_type = callee_param_types[param_index]
    else:
        expected_type = arg_expr.resolved_type
    allow_clean = (
        param_index in clean_callable_param_indices
        if clean_callable_param_indices is not None
        else allow_clean_callable_arg
    )
    arg_var, _ = host._lower_expr_with_callable_abi_context(
        arg_expr,
        expected_type=expected_type,
        allow_clean_callable=allow_clean,
    )
    full_host = cast(FunctionLoweringHost, cast(object, host))
    canonical_expected = full_host._canonical_type(expected_type)
    canonical_actual = full_host._canonical_type(cast("HirType | None", arg_var.type))
    if (
        isinstance(canonical_expected, HirCrefType)
        and not isinstance(canonical_actual, (HirRefType, HirCrefType))
        and not arg_var.type_hint
    ):
        cref_slot = host._current_func.new_var("call_cref_arg")
        cref_slot.type = canonical_expected.inner
        inner_canonical = full_host._canonical_type(canonical_expected.inner)
        if (
            isinstance(inner_canonical, HirUnresolvedType)
            and inner_canonical.name in full_host._class_fields
        ):
            cref_slot.type_hint = inner_canonical.name
        if arg_var.callable_abi == "clean":
            cref_slot.callable_abi = "clean"
            cref_slot.ref_inner_callable_abi = "clean"
        full_host._copy_callable_storage_abi_preserving_existing(cref_slot, arg_var)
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
        if (
            isinstance(inner_canonical, HirUnresolvedType)
            and full_host._class_has_cleanup_effect(inner_canonical.name)
        ):
            full_host._register_initialized_class_cleanup(
                cref_slot.name, inner_canonical.name
            )
        arg_var = cref_slot
    if snapshot_class_arg:
        is_captured_param = (
            param_node is not None and param_index >= non_captured_param_limit
        )
        arg_var = snapshot_by_value_class_arg(
            cast(CallClassSnapshotHost, cast(object, host)),
            arg_var,
            expected_type,
            param=param_node,
            is_captured_param=is_captured_param,
            is_lvalue_arg=False,
        )
    if post_process is not None:
        arg_var = post_process(arg_var, expected_type)
    return arg_var


def _emit_runtime_kw_param_lookup(
    host: OrderedCallLoweringHost,
    param: HirParam,
    param_index: int,
    params: Sequence[HirParam],
    callee_param_types: Sequence[HirType] | None,
    non_captured_param_limit: int,
    dict_states: list[tuple[str, MirVar, HirType, MirVar]],
    compatible_map: dict[str, set[str]],
    *,
    allow_clean_callable_arg: bool,
    clean_callable_param_indices: set[int] | None,
    post_process: Callable[[MirVar, HirType | None], MirVar] | None,
) -> MirVar:
    """Look up compatible ``**dict`` snapshots in order at runtime, falling back to evaluating the default value or raising ``TypeError`` when absent."""

    snapshot_host = cast(CallClassSnapshotHost, cast(object, host))
    param_type = (
        host._canonical_type(param.type_annotation or param.resolved_type)
        or _i64_type()
    )
    class_param_name = (
        param_type.name
        if isinstance(param_type, HirUnresolvedType)
        and param_type.name in snapshot_host._class_fields
        else None
    )
    param_slot = host._current_func.new_var(f"kw_param_{param.name}")
    param_slot.type = param_type
    if class_param_name is not None:
        param_slot.type_hint = class_param_name
    _insert_entry_alloca(host, param_slot)
    found_slot = host._current_func.new_var(f"kw_found_{param.name}")
    found_slot.type = _bool_type()
    _insert_entry_alloca(host, found_slot)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=False, type=_bool_type()),
            rhs=MirOperand(kind="var", value=found_slot),
        )
    )
    for temp_name, dict_var, dict_type, matched_slot in dict_states:
        if param.name not in compatible_map.get(temp_name, set()):
            continue
        std_dict_cls = _std_dict_class(host, dict_type)
        if std_dict_cls is not None:
            dict_key_type = std_dict_cls.generic_type_args[0]
            dict_val_type = std_dict_cls.generic_type_args[1]
        elif isinstance(dict_type, HirDictType):
            dict_key_type = dict_type.key
            dict_val_type = dict_type.value
        else:
            continue
        key_var = host._current_func.new_var(f"kw_key_{param.name}")
        key_var.type = dict_key_type
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                dest=key_var,
                lhs=MirOperand(kind="const", value="_str_literal"),
                rhs=MirOperand(kind="const", value=[param.name.encode("utf-8")]),
            )
        )
        has_key = host._current_func.new_var(f"kw_has_{param.name}")
        has_key.type = _bool_type()
        if std_dict_cls is not None:
            full_host = cast(FunctionLoweringHost, cast(object, host))
            contains_fn = std_dict_cls.method_definitions.get("contains")
            if not isinstance(contains_fn, HirFunction):
                raise TypeError(f"{std_dict_cls.name} is missing contains method")
            contains_sym = full_host._function_abi_symbol_name(
                contains_fn,
                fallback_owner_name=contains_fn.symbol_identity.owner_name
                or std_dict_cls.name,
            )
            _ = full_host._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=contains_sym),
                args=[dict_var, key_var],
                dest=has_key,
                return_type=_bool_type(),
                may_unwind_for_cleanup=full_host._call_may_unwind_for_function_cleanup(
                    contains_fn
                ),
            )
        else:
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.DICT_CONTAINS,
                    dest=has_key,
                    lhs=MirOperand(kind="var", value=dict_var),
                    rhs=MirOperand(
                        kind="const",
                        value={"key_type": dict_key_type, "key": key_var},
                    ),
                )
            )
        hit_block = host._current_func.new_block(f"kw_hit_{param.name}")
        next_dict_block = host._current_func.new_block(f"kw_next_{param.name}")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_key),
            rhs=MirOperand(kind="const", value=(hit_block.label, next_dict_block.label)),
        )

        host._set_current_block(hit_block)
        already_found = host._current_func.new_var(f"kw_dup_{param.name}")
        already_found.type = _bool_type()
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=already_found,
                lhs=MirOperand(kind="var", value=found_slot),
            )
        )
        dup_err_block = host._current_func.new_block(f"kw_dup_err_{param.name}")
        extract_block = host._current_func.new_block(f"kw_extract_{param.name}")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=already_found),
            rhs=MirOperand(
                kind="const", value=(dup_err_block.label, extract_block.label)
            ),
        )
        host._set_current_block(dup_err_block)
        _emit_raise_type_error(
            host, f"got multiple values for keyword argument '{param.name}'"
        )

        host._set_current_block(extract_block)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=True, type=_bool_type()),
                rhs=MirOperand(kind="var", value=found_slot),
            )
        )
        prev_matched = host._current_func.new_var(f"kw_matched_prev_{param.name}")
        prev_matched.type = _i64_type()
        next_matched = host._current_func.new_var(f"kw_matched_next_{param.name}")
        next_matched.type = _i64_type()
        val_addr = host._current_func.new_var(f"kw_val_addr_{param.name}")
        val_addr.type = dict_val_type
        if class_param_name is not None:
            val_addr.type_hint = class_param_name
        host._current_block.instructions.extend(
            (
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=prev_matched,
                    lhs=MirOperand(kind="var", value=matched_slot),
                ),
                MirInstr(
                    opcode=Opcode.ADD,
                    dest=next_matched,
                    lhs=MirOperand(kind="var", value=prev_matched),
                    rhs=MirOperand(kind="const", value=1, type=_i64_type()),
                ),
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=next_matched),
                    rhs=MirOperand(kind="var", value=matched_slot),
                ),
            )
        )
        if std_dict_cls is not None:
            full_host = cast(FunctionLoweringHost, cast(object, host))
            getitem_fn = _dict_mutable_getitem_method(std_dict_cls)
            if getitem_fn is None:
                raise TypeError(f"{std_dict_cls.name} is missing __getitem__ method")
            getitem_sym = full_host._function_abi_symbol_name(
                getitem_fn,
                fallback_owner_name=getitem_fn.symbol_identity.owner_name
                or std_dict_cls.name,
            )
            val_ref_type = HirRefType(inner=dict_val_type)
            _ = full_host._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=getitem_sym),
                args=[dict_var, key_var],
                dest=val_addr,
                return_type=val_ref_type,
                may_unwind_for_cleanup=full_host._call_may_unwind_for_function_cleanup(
                    getitem_fn
                ),
            )
        else:
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.DICT_GET_ADDR,
                    dest=val_addr,
                    lhs=MirOperand(kind="var", value=dict_var),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "key_type": dict_key_type,
                            "value_type": dict_val_type,
                            "key": key_var,
                        },
                    ),
                )
            )
        if class_param_name is not None and isinstance(param_type, HirUnresolvedType):
            initialize_class_snapshot_slot(
                snapshot_host,
                param_slot,
                val_addr,
                param_type,
                class_param_name,
                param=param,
            )
        else:
            val_loaded = host._current_func.new_var(f"kw_val_{param.name}")
            val_loaded.type = dict_val_type
            host._current_block.instructions.extend(
                (
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=val_loaded,
                        lhs=MirOperand(kind="var", value=val_addr),
                    ),
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=val_loaded),
                        rhs=MirOperand(kind="var", value=param_slot),
                    ),
                )
            )
        _branch_if_open(host, next_dict_block.label)
        host._set_current_block(next_dict_block)

    was_found = host._current_func.new_var(f"kw_was_found_{param.name}")
    was_found.type = _bool_type()
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=was_found,
            lhs=MirOperand(kind="var", value=found_slot),
        )
    )
    missing_block = host._current_func.new_block(f"kw_missing_{param.name}")
    resolved_block = host._current_func.new_block(f"kw_resolved_{param.name}")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=was_found),
        rhs=MirOperand(kind="const", value=(resolved_block.label, missing_block.label)),
    )
    host._set_current_block(missing_block)
    if param.default is not None:
        default_val = _lower_single_arg(
            host,
            param.default,
            param_index=param_index,
            params=params,
            callee_param_types=callee_param_types,
            non_captured_param_limit=non_captured_param_limit,
            lvalue_argument_ids=set(),
            allow_clean_callable_arg=allow_clean_callable_arg,
            clean_callable_param_indices=clean_callable_param_indices,
            post_process=None if class_param_name is not None else post_process,
            snapshot_class_arg=False,
        )
        if host._current_block.terminator is None:
            if class_param_name is not None and isinstance(
                param_type, HirUnresolvedType
            ):
                initialize_class_snapshot_slot(
                    snapshot_host,
                    param_slot,
                    default_val,
                    param_type,
                    class_param_name,
                    param=param,
                )
            else:
                host._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=default_val),
                        rhs=MirOperand(kind="var", value=param_slot),
                    )
                )
        _branch_if_open(host, resolved_block.label)
    else:
        _emit_raise_type_error(
            host, f"missing required argument '{param.name}'"
        )

    host._set_current_block(resolved_block)
    if class_param_name is not None and isinstance(param_type, HirUnresolvedType):
        activate_class_snapshot_guard(
            snapshot_host, param_slot, param_type, class_param_name
        )
        return (
            post_process(param_slot, param_type)
            if post_process is not None
            else param_slot
        )
    result = host._current_func.new_var(f"kw_arg_{param.name}")
    result.type = param_type
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=result,
            lhs=MirOperand(kind="var", value=param_slot),
        )
    )
    return result


def _emit_runtime_kw_unknown_key_checks(
    host: OrderedCallLoweringHost,
    dict_states: list[tuple[str, MirVar, HirType, MirVar]],
) -> None:
    """Validate that each runtime ``**dict`` snapshot contains no unmatched or duplicate keyword keys."""

    for temp_name, dict_var, dict_type, matched_slot in dict_states:
        dict_len = host._current_func.new_var(f"kw_len_{temp_name}")
        dict_len.type = _i64_type()
        matched_val = host._current_func.new_var(f"kw_matched_{temp_name}")
        matched_val.type = _i64_type()
        mismatch = host._current_func.new_var(f"kw_mismatch_{temp_name}")
        mismatch.type = _bool_type()
        std_dict_cls = _std_dict_class(host, dict_type)
        if std_dict_cls is not None:
            full_host = cast(FunctionLoweringHost, cast(object, host))
            len_fn = std_dict_cls.method_definitions.get("__len__")
            if not isinstance(len_fn, HirFunction):
                raise TypeError(f"{std_dict_cls.name} is missing __len__ method")
            len_sym = full_host._function_abi_symbol_name(
                len_fn,
                fallback_owner_name=len_fn.symbol_identity.owner_name
                or std_dict_cls.name,
            )
            _ = full_host._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=len_sym),
                args=[dict_var],
                dest=dict_len,
                return_type=_i64_type(),
                may_unwind_for_cleanup=full_host._call_may_unwind_for_function_cleanup(
                    len_fn
                ),
            )
        else:
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.DICT_LEN,
                    dest=dict_len,
                    lhs=MirOperand(kind="var", value=dict_var),
                )
            )
        host._current_block.instructions.extend(
            (
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=matched_val,
                    lhs=MirOperand(kind="var", value=matched_slot),
                ),
                MirInstr(
                    opcode=Opcode.CMP_NE,
                    dest=mismatch,
                    lhs=MirOperand(kind="var", value=matched_val),
                    rhs=MirOperand(kind="var", value=dict_len),
                ),
            )
        )
        err_block = host._current_func.new_block(f"kw_unexpected_err_{temp_name}")
        ok_block = host._current_func.new_block(f"kw_unexpected_ok_{temp_name}")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=mismatch),
            rhs=MirOperand(kind="const", value=(err_block.label, ok_block.label)),
        )
        host._set_current_block(err_block)
        _emit_raise_type_error(host, "got unexpected or duplicate keyword argument")
        host._set_current_block(ok_block)


def lower_ordered_call_arguments(
    host: OrderedCallLoweringHost,
    call_expr: HirCall | HirNewExpr,
    completed_args: list[HirExpression],
    *,
    resolved_func: HirFunction | None,
    callee_param_types: Sequence[HirType] | None = None,
    param_offset: int = 0,
    lvalue_argument_ids: set[int] | None = None,
    allow_clean_callable_arg: bool = True,
    clean_callable_param_indices: set[int] | None = None,
    post_process: Callable[[MirVar, HirType | None], MirVar] | None = None,
) -> list[MirVar]:
    """Evaluate explicit arguments and spread sources in source order, then assemble parameters in parameter order and evaluate omitted defaults."""

    lvalue_ids = lvalue_argument_ids if lvalue_argument_ids is not None else set()
    params = list(resolved_func.params) if resolved_func is not None else []
    non_captured_param_limit = (
        max(0, len(params) - len(resolved_func.captured_vars))
        if resolved_func is not None
        else len(params)
    )
    callable_params = _callable_params_slice(resolved_func, param_offset)
    param_index_by_name = {
        param.name: param_offset + idx for idx, param in enumerate(callable_params)
    }

    # Fall back to finalized list order when there are no source_entries (e.g. synthetic HIR calls) and no runtime **dict unpacking.
    if not call_expr.source_entries and not call_expr.runtime_kw_unpack_dicts:
        return [
            _lower_single_arg(
                host,
                arg_expr,
                param_index=param_offset + idx,
                params=params,
                callee_param_types=callee_param_types,
                non_captured_param_limit=non_captured_param_limit,
                lvalue_argument_ids=lvalue_ids,
                allow_clean_callable_arg=allow_clean_callable_arg,
                clean_callable_param_indices=clean_callable_param_indices,
                post_process=post_process,
            )
            for idx, arg_expr in enumerate(completed_args)
        ]

    # 1. Strictly evaluate all explicit arguments, spread temp slots, and overridden duplicate-literal side effects in source order.
    pos_vars: dict[int, MirVar] = {}
    kw_vars: dict[str, MirVar] = {}
    pos_cursor = 0
    for entry in call_expr.source_entries:
        if entry.kind in {"star", "kwstar"}:
            temp = entry.unpack_temp
            if isinstance(temp, HirVarDecl) and temp.name not in host._var_map:
                host._lower_var_decl(temp)
            continue
        if entry.kind == "effect_only":
            _ = host._lower_expr_with_callable_abi_context(
                entry.expr,
                expected_type=entry.expr.resolved_type,
                allow_clean_callable=allow_clean_callable_arg,
            )
            continue
        if entry.kind == "pos":
            if pos_cursor < len(call_expr.args):
                actual_expr = call_expr.args[pos_cursor]
                arg_var = _lower_single_arg(
                    host,
                    actual_expr,
                    param_index=param_offset + pos_cursor,
                    params=params,
                    callee_param_types=callee_param_types,
                    non_captured_param_limit=non_captured_param_limit,
                    lvalue_argument_ids=lvalue_ids,
                    allow_clean_callable_arg=allow_clean_callable_arg,
                    clean_callable_param_indices=clean_callable_param_indices,
                    post_process=post_process,
                )
                pos_vars[pos_cursor] = arg_var
            pos_cursor += 1
            continue
        if entry.kind == "kw" and entry.keyword is not None:
            kw_name = entry.keyword
            target_param_index = param_index_by_name.get(kw_name, -1)
            rel_idx = target_param_index - param_offset if target_param_index >= 0 else -1
            if kw_name in call_expr.kwargs:
                actual_expr = call_expr.kwargs[kw_name]
            elif 0 <= rel_idx < len(call_expr.args):
                actual_expr = call_expr.args[rel_idx]
            else:
                actual_expr = entry.expr
            kw_vars[kw_name] = _lower_single_arg(
                host,
                actual_expr,
                param_index=target_param_index,
                params=params,
                callee_param_types=callee_param_types,
                non_captured_param_limit=non_captured_param_limit,
                lvalue_argument_ids=lvalue_ids,
                allow_clean_callable_arg=allow_clean_callable_arg,
                clean_callable_param_indices=clean_callable_param_indices,
                post_process=post_process,
            )

    # 2. Prepare runtime **dict snapshot state, if any.
    dict_states: list[tuple[str, MirVar, HirType, MirVar]] = []
    for temp_node, dict_type in call_expr.runtime_kw_unpack_dicts:
        temp_decl = cast(HirVarDecl, temp_node)
        if temp_decl.name not in host._var_map:
            host._lower_var_decl(temp_decl)
        dict_alloc = host._alloc_for_name(temp_decl.name)
        if dict_alloc is None:
            continue
        if _std_dict_class(host, dict_type) is not None:
            dict_val = dict_alloc
        else:
            dict_val = host._current_func.new_var(f"kw_dict_{temp_decl.name}")
            dict_val.type = dict_type
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=dict_val,
                    lhs=MirOperand(kind="var", value=dict_alloc),
                )
            )
        matched_slot = host._current_func.new_var(f"kw_matched_cnt_{temp_decl.name}")
        matched_slot.type = _i64_type()
        _insert_entry_alloca(host, matched_slot)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=0, type=_i64_type()),
                rhs=MirOperand(kind="var", value=matched_slot),
            )
        )
        dict_states.append((temp_decl.name, dict_val, dict_type, matched_slot))

    # 3. Assemble parameters in parameter order: reuse evaluated explicit args first, then check runtime **dict,
    #    and evaluate omitted defaults in parameter order strictly after all explicit args and spread sources.
    if resolved_func is None:
        return [
            pos_vars[idx]
            if idx in pos_vars
            else _lower_single_arg(
                host,
                arg_expr,
                param_index=param_offset + idx,
                params=params,
                callee_param_types=callee_param_types,
                non_captured_param_limit=non_captured_param_limit,
                lvalue_argument_ids=lvalue_ids,
                allow_clean_callable_arg=allow_clean_callable_arg,
                clean_callable_param_indices=clean_callable_param_indices,
                post_process=post_process,
            )
            for idx, arg_expr in enumerate(completed_args)
        ]

    lowered: list[MirVar] = []
    pos_count = len(call_expr.args)
    has_source_entries = bool(call_expr.source_entries)
    for idx, param in enumerate(callable_params):
        abs_index = param_offset + idx
        if idx in pos_vars:
            lowered.append(pos_vars[idx])
        elif param.name in kw_vars:
            lowered.append(kw_vars[param.name])
        elif dict_states:
            lowered.append(
                _emit_runtime_kw_param_lookup(
                    host,
                    param,
                    abs_index,
                    params,
                    callee_param_types,
                    non_captured_param_limit,
                    dict_states,
                    call_expr.runtime_kw_unpack_compatible_params,
                    allow_clean_callable_arg=allow_clean_callable_arg,
                    clean_callable_param_indices=clean_callable_param_indices,
                    post_process=post_process,
                )
            )
        elif not has_source_entries and idx < pos_count:
            lowered.append(
                _lower_single_arg(
                    host,
                    call_expr.args[idx],
                    param_index=abs_index,
                    params=params,
                    callee_param_types=callee_param_types,
                    non_captured_param_limit=non_captured_param_limit,
                    lvalue_argument_ids=lvalue_ids,
                    allow_clean_callable_arg=allow_clean_callable_arg,
                    clean_callable_param_indices=clean_callable_param_indices,
                    post_process=post_process,
                )
            )
        elif param.name in call_expr.kwargs:
            lowered.append(
                _lower_single_arg(
                    host,
                    call_expr.kwargs[param.name],
                    param_index=abs_index,
                    params=params,
                    callee_param_types=callee_param_types,
                    non_captured_param_limit=non_captured_param_limit,
                    lvalue_argument_ids=lvalue_ids,
                    allow_clean_callable_arg=allow_clean_callable_arg,
                    clean_callable_param_indices=clean_callable_param_indices,
                    post_process=post_process,
                )
            )
        elif idx < pos_count:
            # HIR may normalize omitted defaults or rewritten arguments into call_expr.args;
            # here they are evaluated only after explicit arguments and unpacking.
            lowered.append(
                _lower_single_arg(
                    host,
                    call_expr.args[idx],
                    param_index=abs_index,
                    params=params,
                    callee_param_types=callee_param_types,
                    non_captured_param_limit=non_captured_param_limit,
                    lvalue_argument_ids=lvalue_ids,
                    allow_clean_callable_arg=allow_clean_callable_arg,
                    clean_callable_param_indices=clean_callable_param_indices,
                    post_process=post_process,
                )
            )
        elif param.default is not None:
            lowered.append(
                _lower_single_arg(
                    host,
                    param.default,
                    param_index=abs_index,
                    params=params,
                    callee_param_types=callee_param_types,
                    non_captured_param_limit=non_captured_param_limit,
                    lvalue_argument_ids=lvalue_ids,
                    allow_clean_callable_arg=allow_clean_callable_arg,
                    clean_callable_param_indices=clean_callable_param_indices,
                    post_process=post_process,
                )
            )
        else:
            break

    if dict_states:
        _emit_runtime_kw_unknown_key_checks(host, dict_states)

    # 4. Fill trailing arguments beyond regular parameters (e.g. appended captures for nested functions).
    if len(lowered) < len(completed_args):
        for tail_idx in range(len(lowered), len(completed_args)):
            lowered.append(
                _lower_single_arg(
                    host,
                    completed_args[tail_idx],
                    param_index=param_offset + tail_idx,
                    params=params,
                    callee_param_types=callee_param_types,
                    non_captured_param_limit=non_captured_param_limit,
                    lvalue_argument_ids=lvalue_ids,
                    allow_clean_callable_arg=allow_clean_callable_arg,
                    clean_callable_param_indices=clean_callable_param_indices,
                    post_process=post_process,
                )
            )
    return lowered
