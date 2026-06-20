"""LLVM helpers for list slice element cleanup."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.callable_storage_meta import projected_list_element_fields
from cyc.mir.callable_storage_abi import CallableStorageAbi


class ContainerSliceCleanupCodegenMixin:
    """Emit destructor loops for list slice replacement."""

    def _emit_list_slice_replaced_dtors(
        self,
        list_ptr: ll.Value,
        start: ll.Value,
        stop: ll.Value,
        step: ll.Value,
        has_start,
        has_stop,
        elem_hir_type,
        *,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        projected = projected_list_element_fields(callable_storage_abi)
        elem_callable_abi = projected.get("elem_callable_abi") or elem_callable_abi
        elem_list_elem_callable_abi = projected.get("elem_list_elem_callable_abi") or elem_list_elem_callable_abi
        elem_tuple_elem_callable_abis = (
            projected.get("elem_tuple_elem_callable_abis") or elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_list_elem_callable_abis = (
            projected.get("elem_tuple_elem_list_elem_callable_abis") or elem_tuple_elem_list_elem_callable_abis
        )
        elem_tuple_elem_tuple_elem_callable_abis = (
            projected.get("elem_tuple_elem_tuple_elem_callable_abis") or elem_tuple_elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_dict_value_callable_abis = (
            projected.get("elem_tuple_elem_dict_value_callable_abis") or elem_tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            projected.get("elem_dict_value_callable_abi") or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.get("elem_dict_value_list_elem_callable_abi") or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_callable_abis") or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        dtor = self._cleanup_fn_for_type(
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            callable_abi=elem_list_elem_callable_abi if hasattr(elem_hir_type, "inner") else elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=elem_dict_value_tuple_elem_list_elem_callable_abis,
            dict_value_tuple_elem_tuple_elem_callable_abis=elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            dict_value_tuple_elem_dict_value_callable_abis=elem_dict_value_tuple_elem_dict_value_callable_abis,
        )
        if dtor is None:
            return
        elem_type = self._llvm_list_elem_type(
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_abi == "clean",
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
        )
        len_fn = self._llvm_module.get_global("cy_list_len")
        get_fn = self._llvm_module.get_global("cy_list_get_ref")
        length = self._builder.call(len_fn, [list_ptr], name="list_slice_dtor_len")
        norm_start, norm_stop = self._emit_normalized_slice_bounds(
            length, start, stop, step, has_start, has_stop, "list_slice_dtor"
        )
        zero = ll.Constant(self._int64, 0)
        one = ll.Constant(self._int64, 1)
        is_step_one = self._builder.icmp_signed("==", step, one, name="list_slice_dtor_step_is_one")
        current_func = self._builder.function
        contiguous_block = current_func.append_basic_block("list_slice_dtor_contiguous")
        stepped_block = current_func.append_basic_block("list_slice_dtor_stepped")
        done_block = current_func.append_basic_block("list_slice_dtor_done")
        self._builder.cbranch(is_step_one, contiguous_block, stepped_block)

        self._builder.position_at_end(contiguous_block)
        start_gt_stop = self._builder.icmp_signed(">", norm_start, norm_stop, name="list_slice_dtor_start_gt_stop")
        contiguous_start = self._builder.select(start_gt_stop, norm_stop, norm_start, name="list_slice_dtor_contig_start")
        contiguous_stop = self._builder.select(start_gt_stop, norm_start, norm_stop, name="list_slice_dtor_contig_stop")
        self._emit_slice_dtor_index_loop(
            list_ptr,
            contiguous_start,
            contiguous_stop,
            one,
            get_fn,
            dtor,
            elem_type,
            "list_slice_dtor_contig",
        )
        if not self._builder.block.is_terminated:
            self._builder.branch(done_block)

        self._builder.position_at_end(stepped_block)
        is_step_positive = self._builder.icmp_signed(">", step, zero, name="list_slice_dtor_step_positive")
        pos_block = current_func.append_basic_block("list_slice_dtor_pos")
        neg_block = current_func.append_basic_block("list_slice_dtor_neg")
        step_done_block = current_func.append_basic_block("list_slice_dtor_step_done")
        self._builder.cbranch(is_step_positive, pos_block, neg_block)

        self._builder.position_at_end(pos_block)
        self._emit_slice_dtor_index_loop(
            list_ptr,
            norm_start,
            norm_stop,
            step,
            get_fn,
            dtor,
            elem_type,
            "list_slice_dtor_pos",
            compare_op="<",
        )
        if not self._builder.block.is_terminated:
            self._builder.branch(step_done_block)

        self._builder.position_at_end(neg_block)
        self._emit_slice_dtor_index_loop(
            list_ptr,
            norm_start,
            norm_stop,
            step,
            get_fn,
            dtor,
            elem_type,
            "list_slice_dtor_neg",
            compare_op=">",
        )
        if not self._builder.block.is_terminated:
            self._builder.branch(step_done_block)

        self._builder.position_at_end(step_done_block)
        self._builder.branch(done_block)
        self._builder.position_at_end(done_block)

    def _emit_normalized_slice_bounds(
        self,
        length: ll.Value,
        start: ll.Value,
        stop: ll.Value,
        step: ll.Value,
        has_start,
        has_stop,
        name: str,
    ) -> tuple[ll.Value, ll.Value]:
        zero = ll.Constant(self._int64, 0)
        one = ll.Constant(self._int64, 1)
        neg_one = ll.Constant(self._int64, -1)
        step_positive = self._builder.icmp_signed(">", step, zero, name=f"{name}_step_positive")
        default_start = self._builder.select(step_positive, zero, self._builder.sub(length, one), name=f"{name}_default_start")
        default_stop = self._builder.select(step_positive, length, neg_one, name=f"{name}_default_stop")
        has_start_flag = self._slice_presence_flag(has_start, f"{name}_has_start")
        has_stop_flag = self._slice_presence_flag(has_stop, f"{name}_has_stop")
        norm_start = self._builder.select(has_start_flag, start, default_start, name=f"{name}_norm_start")
        norm_stop = self._builder.select(has_stop_flag, stop, default_stop, name=f"{name}_norm_stop")
        start_negative = self._builder.icmp_signed("<", norm_start, zero, name=f"{name}_start_negative")
        norm_start = self._builder.select(start_negative, self._builder.add(norm_start, length), norm_start, name=f"{name}_start_adj")
        stop_negative = self._builder.icmp_signed("<", norm_stop, zero, name=f"{name}_stop_negative")
        norm_stop = self._builder.select(
            self._builder.and_(has_stop_flag, stop_negative),
            self._builder.add(norm_stop, length),
            norm_stop,
            name=f"{name}_stop_adj",
        )
        norm_start = self._clamp_slice_bound(norm_start, zero, length, neg_one, step_positive, name + "_start")
        norm_stop = self._clamp_slice_bound(norm_stop, zero, length, neg_one, step_positive, name + "_stop")
        return norm_start, norm_stop

    def _slice_presence_flag(self, value, name: str) -> ll.Value:
        if isinstance(value, bool):
            return ll.Constant(self._int1, int(value))
        if value.type == self._int1:
            return value
        return self._builder.icmp_unsigned("!=", value, ll.Constant(value.type, 0), name=name)

    def _clamp_slice_bound(
        self,
        value: ll.Value,
        zero: ll.Value,
        length: ll.Value,
        neg_one: ll.Value,
        step_positive: ll.Value,
        name: str,
    ) -> ll.Value:
        pos_lower = zero
        pos_upper = length
        neg_lower = neg_one
        neg_upper = self._builder.sub(length, ll.Constant(self._int64, 1), name=f"{name}_neg_upper")
        lower = self._builder.select(step_positive, pos_lower, neg_lower, name=f"{name}_lower")
        upper = self._builder.select(step_positive, pos_upper, neg_upper, name=f"{name}_upper")
        below = self._builder.icmp_signed("<", value, lower, name=f"{name}_below")
        above = self._builder.icmp_signed(">", value, upper, name=f"{name}_above")
        value = self._builder.select(below, lower, value, name=f"{name}_clamped_low")
        return self._builder.select(above, upper, value, name=f"{name}_clamped")

    def _emit_slice_dtor_index_loop(
        self,
        list_ptr: ll.Value,
        start: ll.Value,
        stop: ll.Value,
        step: ll.Value,
        get_fn,
        dtor,
        elem_type,
        name: str,
        *,
        compare_op: str = "<",
    ) -> None:
        current_func = self._builder.function
        cond_block = current_func.append_basic_block(f"{name}_cond")
        body_block = current_func.append_basic_block(f"{name}_body")
        done_block = current_func.append_basic_block(f"{name}_done")
        idx_slot = self._builder.alloca(self._int64, name=f"{name}_idx")
        self._builder.store(start, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        idx = self._builder.load(idx_slot, name=f"{name}_idx_value")
        has_next = self._builder.icmp_signed(compare_op, idx, stop, name=f"{name}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        raw = self._builder.call(get_fn, [list_ptr, idx], name=f"{name}_elem_raw")
        elem_ptr = self._builder.bitcast(raw, ll.PointerType(elem_type), name=f"{name}_elem")
        dtor_arg_type = dtor.function_type.args[0]
        dtor_arg = raw if dtor_arg_type == ll.PointerType(self._int8) else elem_ptr
        if dtor_arg.type != dtor_arg_type:
            dtor_arg = self._coerce_value_to_type(dtor_arg, dtor_arg_type)
        self._builder.call(dtor, [dtor_arg])
        next_idx = self._builder.add(idx, step, name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)
