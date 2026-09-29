"""分派 list runtime MIR 指令并维护值边界 metadata。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.list_container_contracts import (
    ListContainerMetadata,
    list_element_storage_abi,
    projected_list_container_metadata,
    required_destination,
    required_element_type,
    required_lhs,
)
from cyc.codegen.list_container_host import ListContainerHost
from cyc.hir.nodes import HirListType
from cyc.mir.ir import MirInstr, MirOperand, Opcode

__all__: list[str] = ["ListContainerInstructionDispatchMixin"]


class ListContainerInstructionDispatchMixin:
    """分派 list 指令，并传播 list 元素的递归 callable ABI。"""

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
        }
        handler = handlers.get(instr.opcode)
        return handler(self, instr, meta) if handler is not None else False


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
            host._const_i64(host._abi_sizeof(llvm_elem_type)),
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


def _emit_list_concat(
    host: ListContainerHost,
    instr: MirInstr,
    meta: ListContainerMetadata,
) -> bool:
    """Emit the LIST_CONCAT instruction family."""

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
    result = host._call(
        create,
        [
            host._const_i64(host._abi_sizeof(llvm_elem_type)),
        ],
        name=dest.name.strip("%"),
    )
    get_fn = host._get_global("cy_list_get_ref")
    len_fn = host._get_global("cy_list_len")
    left = host._get_operand(required_lhs(instr))
    right = host._get_operand(MirOperand(kind="var", value=meta.get("right")))
    left_len = host._call(len_fn, [left], name="list_concat_left_len")
    host._emit_list_clone_loop(
        result,
        left,
        left_len,
        get_fn,
        elem_type,
        llvm_elem_type,
        "list_concat_left",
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
    right_len = host._call(len_fn, [right], name="list_concat_right_len")
    host._emit_list_clone_loop(
        result,
        right,
        right_len,
        get_fn,
        elem_type,
        llvm_elem_type,
        "list_concat_right",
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
    args = [list_ptr, start, stop, step]
    args.append(
        host._slice_flag_i64(meta.get("has_start"), "list_slice_set_arg_has_start")
    )
    args.append(
        host._slice_flag_i64(meta.get("has_stop"), "list_slice_set_arg_has_stop")
    )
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
    return True
