"""LLVM lowering helpers for container element cleanup."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirDictType, HirListType


class ContainerCleanupCodegenMixin:
    """Emit destructor loops for runtime-backed containers."""

    def _emit_container_free(self, operand, meta: dict) -> None:
        kind = meta.get("kind")
        container_type = meta.get("type")
        ptr = self._get_operand(operand)
        if kind == "list":
            self._emit_list_element_dtors(ptr, container_type)
            fn_name = "cy_list_free"
        elif kind == "dict":
            self._emit_dict_value_dtors(ptr, container_type)
            fn_name = "cy_dict_free"
        elif kind == "set":
            fn_name = "cy_set_free"
        else:
            raise TypeError(f"Unknown container cleanup kind: {kind}")
        fn = self._llvm_module.get_global(fn_name)
        self._builder.call(fn, [self._coerce_value_to_type(ptr, ll.PointerType(self._int8))])

    def _emit_list_slice_replaced_dtors(
        self,
        list_ptr: ll.Value,
        start: ll.Value,
        stop: ll.Value,
        step: ll.Value,
        has_start: bool,
        has_stop: bool,
        elem_hir_type,
    ) -> None:
        dtor = self._class_dtor_for_type(elem_hir_type)
        if dtor is None:
            return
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
            self._llvm_type(elem_hir_type),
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
            self._llvm_type(elem_hir_type),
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
            self._llvm_type(elem_hir_type),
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
        has_start: bool,
        has_stop: bool,
        name: str,
    ) -> tuple[ll.Value, ll.Value]:
        zero = ll.Constant(self._int64, 0)
        one = ll.Constant(self._int64, 1)
        neg_one = ll.Constant(self._int64, -1)
        step_positive = self._builder.icmp_signed(">", step, zero, name=f"{name}_step_positive")
        default_start = self._builder.select(step_positive, zero, self._builder.sub(length, one), name=f"{name}_default_start")
        default_stop = self._builder.select(step_positive, length, neg_one, name=f"{name}_default_stop")
        norm_start = start if has_start else default_start
        norm_stop = stop if has_stop else default_stop
        start_negative = self._builder.icmp_signed("<", norm_start, zero, name=f"{name}_start_negative")
        norm_start = self._builder.select(start_negative, self._builder.add(norm_start, length), norm_start, name=f"{name}_start_adj")
        stop_negative = self._builder.icmp_signed("<", norm_stop, zero, name=f"{name}_stop_negative")
        norm_stop = self._builder.select(
            self._builder.and_(ll.Constant(self._int1, 1 if has_stop else 0), stop_negative),
            self._builder.add(norm_stop, length),
            norm_stop,
            name=f"{name}_stop_adj",
        )
        norm_start = self._clamp_slice_bound(norm_start, zero, length, neg_one, step_positive, name + "_start")
        norm_stop = self._clamp_slice_bound(norm_stop, zero, length, neg_one, step_positive, name + "_stop")
        return norm_start, norm_stop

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
        self._builder.call(dtor, [elem_ptr])
        next_idx = self._builder.add(idx, step, name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)

    def _emit_list_element_dtors(self, list_ptr: ll.Value, list_type) -> None:
        if not isinstance(list_type, HirListType):
            return
        dtor = self._class_dtor_for_type(list_type.inner)
        if dtor is None:
            return
        len_fn = self._llvm_module.get_global("cy_list_len")
        get_fn = self._llvm_module.get_global("cy_list_get_ref")
        length = self._builder.call(len_fn, [list_ptr], name="list_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._builder.call(get_fn, [list_ptr, index], name="list_cleanup_elem"),
            dtor,
            self._llvm_type(list_type.inner),
            "list_cleanup",
        )

    def _emit_dict_value_dtors(self, dict_ptr: ll.Value, dict_type) -> None:
        if not isinstance(dict_type, HirDictType):
            return
        dtor = self._class_dtor_for_type(dict_type.value)
        if dtor is None:
            return
        len_fn = self._llvm_module.get_global("cy_dict_len")
        value_fn = self._llvm_module.get_global("cy_dict_value_ref")
        length = self._builder.call(len_fn, [dict_ptr], name="dict_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._builder.call(value_fn, [dict_ptr, index], name="dict_cleanup_value"),
            dtor,
            self._llvm_type(dict_type.value),
            "dict_cleanup",
        )

    def _emit_indexed_cleanup_loop(self, length, get_raw_ptr, dtor, elem_type, name: str) -> None:
        current_func = self._builder.function
        cond_block = current_func.append_basic_block(f"{name}_cond")
        body_block = current_func.append_basic_block(f"{name}_body")
        done_block = current_func.append_basic_block(f"{name}_done")
        idx_slot = self._builder.alloca(self._int64, name=f"{name}_idx")
        self._builder.store(length, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        idx = self._builder.load(idx_slot, name=f"{name}_idx_value")
        has_next = self._builder.icmp_unsigned(">", idx, ll.Constant(self._int64, 0), name=f"{name}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        next_idx = self._builder.sub(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        raw = get_raw_ptr(next_idx)
        elem_ptr = self._builder.bitcast(raw, ll.PointerType(elem_type), name=f"{name}_elem")
        self._builder.call(dtor, [elem_ptr])
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)

    def _class_dtor_for_type(self, hir_type):
        class_name = self._type_name(hir_type)
        if class_name is None:
            return None
        return self._func_cache.get(f"{class_name}____del__")

    def _emit_dict_value_dtor_if_present(self, dict_ptr: ll.Value, key_ptr: ll.Value, value_hir_type, name: str) -> None:
        dtor = self._class_dtor_for_type(value_hir_type)
        if dtor is None:
            return
        contains = self._llvm_module.get_global("cy_dict_contains")
        has_value_i64 = self._builder.call(contains, [dict_ptr, key_ptr], name=f"{name}_has_value")
        has_value = self._builder.icmp_unsigned("!=", has_value_i64, ll.Constant(self._int64, 0), name=f"{name}_has_value_i1")
        current_func = self._builder.function
        dtor_block = current_func.append_basic_block(f"{name}_dtor")
        done_block = current_func.append_basic_block(f"{name}_done")
        self._builder.cbranch(has_value, dtor_block, done_block)

        self._builder.position_at_end(dtor_block)
        get_ref = self._llvm_module.get_global("cy_dict_get_ref")
        raw = self._builder.call(get_ref, [dict_ptr, key_ptr], name=f"{name}_value_raw")
        value_ptr = self._builder.bitcast(raw, ll.PointerType(self._llvm_type(value_hir_type)), name=f"{name}_value")
        self._builder.call(dtor, [value_ptr])
        self._builder.branch(done_block)

        self._builder.position_at_end(done_block)
