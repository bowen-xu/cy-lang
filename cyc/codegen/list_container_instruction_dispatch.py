"""Dispatch list runtime MIR instructions and maintain value-boundary metadata."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_contracts import (
    container_free_keyword_arguments,
    optional_container_cleanup_metadata,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.list_container_contracts import (
    ListContainerMetadata,
    list_container_instruction_metadata,
    list_element_storage_abi,
    projected_list_container_metadata,
    required_destination,
    required_element_type,
    required_lhs,
)
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.target_layout import target_storage_size
from cyc.hir.nodes import HirListType, HirType
from cyc.mir.eh import MirListSliceInvokeTerminator
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ListContainerInstructionDispatchMixin"]


class ListContainerInstructionDispatchMixin:
    """Dispatch list instructions and propagate the recursive callable ABI for list elements."""

    def _emit_list_container_instr(
        self: ListContainerHost,
        instr: MirInstr,
        meta: ListContainerMetadata,
    ) -> bool:
        if instr.opcode not in self._LIST_CONTAINER_OPS:
            return False

        meta = projected_list_container_metadata(meta)
        handlers = {
            Opcode.LIST_NEW: _emit_list_new,
            Opcode.LIST_COPY: _emit_list_copy,
            Opcode.LIST_APPEND: _emit_list_append,
            Opcode.LIST_GET_ADDR: _emit_list_get_addr,
            Opcode.LIST_LEN: _emit_list_len,
            Opcode.LIST_CONCAT: _emit_list_concat,
            Opcode.LIST_SLICE: _emit_list_slice,
            Opcode.LIST_SET_SLICE: _emit_list_set_slice,
            Opcode.LIST_ELEM_BEGIN_DESTROY: _emit_list_elem_begin_destroy,
            Opcode.LIST_ELEM_SET_INITIALIZED: _emit_list_elem_set_initialized,
        }
        handler = handlers.get(instr.opcode)
        return handler(self, instr, meta) if handler is not None else False

    def _emit_list_slice_invoke(
        self: ListContainerHost, terminator: MirListSliceInvokeTerminator
    ) -> None:
        """Emit slice replacement and its control flow with exception propagation for old-element destruction."""
        instr = terminator.instruction
        meta = list_container_instruction_metadata(instr)
        name = f"__cy_slice_{self._current_function().name}_{terminator.normal_label}"
        ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(
            name,
            self._void,
            [ptr, self._int64, self._int64, self._int64, self._int1, self._int1, ptr],
        )
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper
        saved = self._builder
        try:
            self._set_codegen_builder(
                self._ir_builder_at(self._append_basic_block(wrapper, "entry"))
            )
            parameters = self._function_args(wrapper)
            variables = [MirVar(name=f"%{name}_arg_{i}") for i in range(7)]
            for variable, arg in zip(variables, parameters, strict=True):
                _ = self._bind_mir_var(variable, arg)
            helper_meta = ListContainerMetadata(**meta)
            helper_meta.update(
                start=variables[1],
                stop=variables[2],
                step=variables[3],
                has_start=variables[4],
                has_stop=variables[5],
                replacement=variables[6],
                transactional=True,
            )
            inner = MirInstr(
                opcode=Opcode.LIST_SET_SLICE,
                lhs=MirOperand(kind="var", value=variables[0]),
            )
            _ = _emit_list_set_slice(self, inner, helper_meta)
            _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved)
        target = self._get_operand(required_lhs(instr))
        args = [self._coerce_value_to_type(target, ptr)]
        for key in ("start", "stop", "step"):
            value = cast(MirVar | None, meta.get(key))
            if value is None:
                raise TypeError(f"slice replacement requires {key}")
            args.append(
                self._coerce_index_to_i64(
                    self._get_operand(MirOperand(kind="var", value=value))
                )
            )
        args.extend(
            [
                self._slice_flag_i1(meta.get("has_start"), "slice_has_start"),
                self._slice_flag_i1(meta.get("has_stop"), "slice_has_stop"),
            ]
        )
        replacement = meta.get("replacement")
        if replacement is None:
            raise TypeError("slice replacement requires replacement")
        args.append(
            self._coerce_value_to_type(
                self._get_operand(MirOperand(kind="var", value=replacement)), ptr
            )
        )
        _ = self._invoke(
            wrapper,
            args,
            self._block_cache[terminator.normal_label],
            self._block_cache[terminator.unwind_label],
        )


def _emit_list_new(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_NEW instruction family."""

    dest = required_destination(instr)
    elem_type = required_element_type(meta)
    elem_callable_clean = meta.get("elem_callable_abi") == "clean"
    elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
    elem_tuple_elem_list_elem_callable_abis = meta.get(
        "elem_tuple_elem_list_elem_callable_abis"
    )
    elem_tuple_elem_tuple_elem_callable_abis = meta.get(
        "elem_tuple_elem_tuple_elem_callable_abis"
    )
    elem_tuple_elem_dict_value_callable_abis = meta.get(
        "elem_tuple_elem_dict_value_callable_abis"
    )
    elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
    elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    elem_dict_value_list_elem_callable_abi = meta.get(
        "elem_dict_value_list_elem_callable_abi"
    )
    elem_dict_value_tuple_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_callable_abis"
    )
    elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_list_elem_callable_abis"
    )
    elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
    )
    elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_dict_value_callable_abis"
    )
    elem_storage_abi = list_element_storage_abi(meta.get("callable_storage_abi"))
    llvm_elem_type = host._llvm_list_elem_type_from_meta(meta)
    create = host._get_global("cy_list_create")
    list_ptr = host._call(
        create,
        [
            target_storage_size(host, llvm_elem_type),
        ],
        name=dest.name.strip("%"),
    )
    _ = host._bind_mir_var(dest, list_ptr)
    host._bind_list_metadata_from_meta(dest, meta)
    for value_var in meta.get("values", []):
        value = host._get_operand(MirOperand(kind="var", value=value_var))
        value = host._retain_value_for_container_boundary(
            value,
            elem_type,
            value_var,
            callable_storage_abi=elem_storage_abi,
            clean_callable=elem_callable_clean,
            list_elem_callable_abi=elem_list_elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=(
                elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            dict_value_tuple_elem_tuple_elem_callable_abis=(
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            dict_value_tuple_elem_dict_value_callable_abis=(
                elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
        host._emit_list_append(list_ptr, value, llvm_elem_type)
    return True


def _emit_list_copy(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_COPY instruction family."""

    lhs = required_lhs(instr)
    dest = required_destination(instr)
    source = host._get_operand(lhs)
    list_type = meta.get("type") or cast(object, dest.type)
    if not isinstance(list_type, HirListType):
        _ = host._bind_mir_var(dest, source)
        return True
    copied = host._emit_list_copy_value(
        source,
        list_type,
        "list_copy",
        callable_storage_abi=list_element_storage_abi(meta.get("callable_storage_abi")),
        elem_callable_abi=meta.get("elem_callable_abi"),
        elem_list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
        elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
        elem_tuple_elem_list_elem_callable_abis=meta.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        elem_tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_tuple_elem_dict_value_callable_abis=meta.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        elem_dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
        elem_dict_value_list_elem_callable_abi=meta.get(
            "elem_dict_value_list_elem_callable_abi"
        ),
        elem_dict_value_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_list_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ),
    )
    _ = host._bind_mir_var(dest, copied)
    dest.mark_cleanup_resource_owned("list")
    host._bind_list_metadata_from_meta(dest, meta)
    return True


def _emit_list_append(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_APPEND instruction family."""

    list_ptr = host._get_operand(required_lhs(instr))
    value_var = meta.get("value")
    value = host._get_operand(MirOperand(kind="var", value=value_var))
    elem_type = required_element_type(meta)
    elem_callable_clean = meta.get("elem_callable_abi") == "clean"
    elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
    elem_tuple_elem_list_elem_callable_abis = meta.get(
        "elem_tuple_elem_list_elem_callable_abis"
    )
    elem_tuple_elem_tuple_elem_callable_abis = meta.get(
        "elem_tuple_elem_tuple_elem_callable_abis"
    )
    elem_tuple_elem_dict_value_callable_abis = meta.get(
        "elem_tuple_elem_dict_value_callable_abis"
    )
    elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
    elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    elem_dict_value_list_elem_callable_abi = meta.get(
        "elem_dict_value_list_elem_callable_abi"
    )
    elem_dict_value_tuple_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_callable_abis"
    )
    elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_list_elem_callable_abis"
    )
    elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
    )
    elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_dict_value_callable_abis"
    )
    elem_storage_abi = list_element_storage_abi(meta.get("callable_storage_abi"))
    llvm_elem_type = host._llvm_list_elem_type_from_meta(meta)
    value = host._retain_value_for_container_boundary(
        value,
        elem_type,
        value_var,
        callable_storage_abi=elem_storage_abi,
        clean_callable=elem_callable_clean,
        list_elem_callable_abi=elem_list_elem_callable_abi,
        tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
        tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
        tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
        tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
        dict_value_callable_abi=elem_dict_value_callable_abi,
        dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
        dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
        dict_value_tuple_elem_list_elem_callable_abis=(
            elem_dict_value_tuple_elem_list_elem_callable_abis
        ),
        dict_value_tuple_elem_tuple_elem_callable_abis=(
            elem_dict_value_tuple_elem_tuple_elem_callable_abis
        ),
        dict_value_tuple_elem_dict_value_callable_abis=(
            elem_dict_value_tuple_elem_dict_value_callable_abis
        ),
    )
    host._emit_list_append(list_ptr, value, llvm_elem_type)
    return True


def _emit_list_get_addr(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_GET_ADDR instruction family."""

    dest = required_destination(instr)
    list_ptr = host._get_operand(required_lhs(instr))
    idx = host._coerce_index_to_i64(
        host._get_operand(MirOperand(kind="var", value=meta.get("index")))
    )
    fn = host._get_global("cy_list_get_ref")
    raw = host._call(fn, [list_ptr, idx], name="list_elem_raw")
    elem_ptr_type = host._ptr_to(host._llvm_list_elem_type_from_meta(meta))
    host._bind_list_element_metadata_from_meta(dest, meta)
    _ = host._bind_mir_var(
        dest,
        host._bitcast(raw, elem_ptr_type, name=dest.name.strip("%")),
    )
    return True


def _emit_list_elem_begin_destroy(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Mark a list element slot as destroying and return whether it was previously fully initialized."""

    dest = required_destination(instr)
    list_ptr = host._get_operand(required_lhs(instr))
    idx = host._coerce_index_to_i64(
        host._get_operand(MirOperand(kind="var", value=meta.get("index")))
    )
    fn = host._get_global("cy_list_elem_begin_destroy")
    raw = host._call(fn, [list_ptr, idx], name="list_elem_begin_destroy")
    flag = host._icmp_unsigned(
        "!=", raw, host._const_i64(0), name=dest.name.strip("%")
    )
    _ = host._bind_mir_var(dest, flag)
    return True


def _emit_list_elem_set_initialized(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Update the fully-initialized flag of a list element slot."""

    list_ptr = host._get_operand(required_lhs(instr))
    idx = host._coerce_index_to_i64(
        host._get_operand(MirOperand(kind="var", value=meta.get("index")))
    )
    initialized = 1 if meta.get("initialized", True) else 0
    fn = host._get_global("cy_list_elem_set_initialized")
    _ = host._call(fn, [list_ptr, idx, host._const_i64(initialized)])
    return True


def _emit_list_len(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_LEN instruction family."""

    _ = meta
    dest = required_destination(instr)
    list_ptr = host._get_operand(required_lhs(instr))
    fn = host._get_global("cy_list_len")
    _ = host._bind_mir_var(dest, host._call(fn, [list_ptr], name=dest.name.strip("%")))
    return True


def _emit_list_concat_side(
    host: ListContainerHost,
    result: ContainerIRValueLike,
    source: ContainerIRValueLike,
    label: str,
    get_fn: ContainerIRFunctionLike,
    len_fn: ContainerIRFunctionLike,
    meta: ListContainerMetadata,
) -> None:
    """Clone one source list into a concat result with its storage metadata."""

    elem_type = required_element_type(meta)
    elem_callable_clean = meta.get("elem_callable_abi") == "clean"
    elem_storage_abi = list_element_storage_abi(meta.get("callable_storage_abi"))
    llvm_elem_type = host._llvm_list_elem_type_from_meta(meta)
    source_len = host._call(len_fn, [source], name=f"{label}_len")
    host._emit_list_clone_loop(
        result,
        source,
        source_len,
        get_fn,
        elem_type,
        llvm_elem_type,
        label,
        callable_storage_abi=elem_storage_abi,
        clean_callable=elem_callable_clean,
        list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
        tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
        tuple_elem_list_elem_callable_abis=meta.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        tuple_elem_dict_value_callable_abis=meta.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
        dict_value_list_elem_callable_abi=meta.get(
            "elem_dict_value_list_elem_callable_abi"
        ),
        dict_value_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_callable_abis"
        ),
        dict_value_tuple_elem_list_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ),
        dict_value_tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ),
        dict_value_tuple_elem_dict_value_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ),
    )


def _emit_list_concat(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_CONCAT instruction family."""

    dest = required_destination(instr)
    llvm_elem_type = host._llvm_list_elem_type_from_meta(meta)
    create = host._get_global("cy_list_create")
    result = host._call(
        create,
        [
            target_storage_size(host, llvm_elem_type),
        ],
        name=dest.name.strip("%"),
    )
    get_fn = host._get_global("cy_list_get_ref")
    len_fn = host._get_global("cy_list_len")
    left = host._get_operand(required_lhs(instr))
    right = host._get_operand(MirOperand(kind="var", value=meta.get("right")))
    _emit_list_concat_side(host, result, left, "list_concat_left", get_fn, len_fn, meta)
    _emit_list_concat_side(host, result, right, "list_concat_right", get_fn, len_fn, meta)
    _ = host._bind_mir_var(dest, result)
    host._bind_list_metadata_from_meta(dest, meta)
    return True


def _emit_list_slice(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_SLICE instruction family."""

    dest = required_destination(instr)
    elem_type = required_element_type(meta)
    list_ptr = host._get_operand(required_lhs(instr))
    args = [list_ptr]
    for key in ("start", "stop", "step"):
        args.append(
            host._coerce_index_to_i64(
                host._get_operand(MirOperand(kind="var", value=meta.get(key)))
            )
        )
    args.append(host._slice_flag_i64(meta.get("has_start"), "list_slice_has_start"))
    args.append(host._slice_flag_i64(meta.get("has_stop"), "list_slice_has_stop"))
    fn = host._get_global("cy_list_slice")
    result = host._call(fn, args, name=dest.name.strip("%"))
    host._retain_list_elements_in_place(
        result,
        elem_type,
        "list_slice_retain",
        callable_storage_abi=list_element_storage_abi(meta.get("callable_storage_abi")),
        elem_callable_abi=meta.get("elem_callable_abi"),
        elem_list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
        elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
        elem_tuple_elem_list_elem_callable_abis=meta.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        elem_tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_tuple_elem_dict_value_callable_abis=meta.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        elem_dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
        elem_dict_value_list_elem_callable_abi=meta.get(
            "elem_dict_value_list_elem_callable_abi"
        ),
        elem_dict_value_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_list_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ),
    )
    _ = host._bind_mir_var(dest, result)
    host._bind_list_metadata_from_meta(dest, meta)
    return True


def _emit_list_set_slice(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_SET_SLICE instruction family."""

    elem_type = required_element_type(meta)
    list_ptr = host._get_operand(required_lhs(instr))
    start = host._coerce_index_to_i64(
        host._get_operand(MirOperand(kind="var", value=meta.get("start")))
    )
    stop = host._coerce_index_to_i64(
        host._get_operand(MirOperand(kind="var", value=meta.get("stop")))
    )
    step = host._coerce_index_to_i64(
        host._get_operand(MirOperand(kind="var", value=meta.get("step")))
    )
    # RHS may alias target elements; retain its values before destroying replaced elements.
    replacement, replacement_clone = _prepare_list_set_slice_replacement(
        host, elem_type, meta
    )
    retired = None
    if meta.get("transactional"):
        # Snapshot transfers ownership of replaced elements; reverse to reuse container reverse destruction and preserve slice cleanup order.
        snapshot_args = [
            list_ptr,
            start,
            stop,
            step,
            host._slice_flag_i64(meta.get("has_start"), "snapshot_has_start"),
            host._slice_flag_i64(meta.get("has_stop"), "snapshot_has_stop"),
        ]
        snapshot = host._call(
            host._get_global("cy_list_slice"), snapshot_args, name="retired_snapshot"
        )
        retired = host._call(
            host._get_global("cy_list_slice"),
            [
                snapshot,
                host._const_i64(0),
                host._const_i64(0),
                host._const_i64(-1),
                host._const_i64(0),
                host._const_i64(0),
            ],
            name="retired_reverse",
        )
        _ = host._call(host._get_global("cy_list_free"), [snapshot])
    else:
        _emit_list_set_slice_replaced_dtors(
            host, list_ptr, start, stop, step, elem_type, meta
        )
    args = [
        list_ptr,
        start,
        stop,
        step,
        host._slice_flag_i64(
            meta.get("has_start"), "list_slice_set_arg_has_start"
        ),
        host._slice_flag_i64(meta.get("has_stop"), "list_slice_set_arg_has_stop"),
    ]
    i8_ptr = host._ptr_to(host._int8)
    if replacement.type != i8_ptr:
        replacement = host._bitcast(replacement, i8_ptr, name="list_slice_repl")
    args.append(replacement)
    fn = host._get_global("cy_list_set_slice")
    _ = host._call(fn, args)
    if replacement_clone is not None:
        free_fn = host._get_global("cy_list_free")
        raw_clone = replacement_clone
        if raw_clone.type != i8_ptr:
            raw_clone = host._bitcast(
                raw_clone, i8_ptr, name="list_slice_repl_retain_raw"
            )
        _ = host._call(free_fn, [raw_clone])
    if retired is not None:
        # New values are installed; exceptions or destructors always observe a valid target container.
        cleanup_host = cast(ContainerCleanupHost, cast(object, host))
        cleanup_host._emit_container_free_value(
            retired,
            "list",
            HirListType(inner=elem_type),
            **container_free_keyword_arguments(
                optional_container_cleanup_metadata(meta)
            ),
        )
    return True


def _emit_list_set_slice_replaced_dtors(
    host: ListContainerHost,
    list_ptr: ContainerIRValueLike,
    start: ContainerIRValueLike,
    stop: ContainerIRValueLike,
    step: ContainerIRValueLike,
    elem_type: HirType,
    meta: ListContainerMetadata,
) -> None:
    """Destroy values removed by one list slice assignment."""

    host._emit_list_slice_replaced_dtors(
        list_ptr,
        start,
        stop,
        step,
        host._slice_flag_i1(meta.get("has_start"), "list_slice_set_has_start"),
        host._slice_flag_i1(meta.get("has_stop"), "list_slice_set_has_stop"),
        elem_type,
        callable_storage_abi=list_element_storage_abi(meta.get("callable_storage_abi")),
        elem_callable_abi=meta.get("elem_callable_abi"),
        elem_list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
        elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
        elem_tuple_elem_list_elem_callable_abis=meta.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        elem_tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_tuple_elem_dict_value_callable_abis=meta.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        elem_dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
        elem_dict_value_list_elem_callable_abi=meta.get(
            "elem_dict_value_list_elem_callable_abi"
        ),
        elem_dict_value_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_list_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=meta.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ),
    )


def _prepare_list_set_slice_replacement(
    host: ListContainerHost,
    elem_type: HirType,
    meta: ListContainerMetadata,
) -> tuple[ContainerIRValueLike, ContainerIRValueLike | None]:
    """Retain replacement elements when slice assignment requires value ownership."""

    replacement = host._get_operand(
        MirOperand(kind="var", value=meta.get("replacement"))
    )
    replacement_clone = None
    if host._list_element_needs_value_retain(elem_type):
        replacement_clone = host._clone_list_with_retained_values(
            replacement,
            elem_type,
            "list_slice_repl_retain",
            callable_storage_abi=list_element_storage_abi(
                meta.get("callable_storage_abi")
            ),
            elem_callable_abi=meta.get("elem_callable_abi"),
            elem_list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
            elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
            elem_tuple_elem_list_elem_callable_abis=meta.get(
                "elem_tuple_elem_list_elem_callable_abis"
            ),
            elem_tuple_elem_tuple_elem_callable_abis=meta.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
            elem_tuple_elem_dict_value_callable_abis=meta.get(
                "elem_tuple_elem_dict_value_callable_abis"
            ),
            elem_dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
            elem_dict_value_list_elem_callable_abi=meta.get(
                "elem_dict_value_list_elem_callable_abi"
            ),
            elem_dict_value_tuple_elem_callable_abis=meta.get(
                "elem_dict_value_tuple_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=meta.get(
                "elem_dict_value_tuple_elem_list_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=meta.get(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=meta.get(
                "elem_dict_value_tuple_elem_dict_value_callable_abis"
            ),
        )
        replacement = replacement_clone
    return replacement, replacement_clone
