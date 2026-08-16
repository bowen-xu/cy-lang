"""生成 call 指令分派与基础 string builtin 的 LLVM IR。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import (
    CallArgument,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    call_instruction_arguments,
    call_target_name,
    mir_var_hir_type,
    required_destination,
    required_lhs,
    required_rhs,
    required_slice_bounds,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import ContainerIRFunctionLike

__all__: list[str] = ["CallCodegenDispatchAndStringBuiltinsMixin"]


class CallCodegenDispatchAndStringBuiltinsMixin:
    """封装 dispatch_and_strings 相关的 LLVM 调用生成。"""

    def _emit_call_instr(self: CallCodegenHost, instr: MirInstr) -> bool:
        """分派 MIR CALL 与 callable lifecycle 指令。"""

        if instr.opcode == Opcode.CALLABLE_COPY:
            self._emit_callable_copy(instr)
            return True
        if instr.opcode == Opcode.CALLABLE_FREE:
            self._emit_callable_free(instr)
            return True
        if instr.opcode != Opcode.CALL:
            return False

        func_name = call_target_name(instr)
        args_raw = call_instruction_arguments(instr)

        if func_name == "_print":
            self._emit_print_call(args_raw)
            return True

        if func_name == "_str_literal":
            self._emit_str_literal_call(instr, args_raw)
            return True

        if func_name == "_function_ptr":
            self._emit_function_ptr_value(instr, args_raw)
            return True

        if func_name == "_closure_value":
            self._emit_closure_value(instr, args_raw)
            return True

        if required_lhs(instr).kind == "var":
            self._emit_indirect_function_call(instr, args_raw)
            return True

        grounded = self._grounding.function(func_name)
        if grounded:
            self._emit_grounded_call(instr, grounded, args_raw)
            return True

        support_fn = self._find_global(func_name)
        if self._is_function_value(support_fn):
            self._emit_llvm_function_call(instr, support_fn, args_raw)
            return True

        callee = self._func_cache.get(func_name)
        if callee is not None:
            self._emit_llvm_function_call(
                instr,
                cast(ContainerIRFunctionLike, callee),
                args_raw,
            )
            return True

        raise NameError(f"Unknown function during LLVM codegen: {func_name}")

    def _emit_print_call(self: CallCodegenHost, args_raw: list[CallArgument]) -> None:
        """生成单个 string 参数的 print support 调用。"""

        if len(args_raw) != 1 or not isinstance(args_raw[0], MirVar):
            raise TypeError("_print expects exactly one str value")
        str_val = self._get_operand(MirOperand(kind="var", value=args_raw[0]))
        fn = self._get_global("_print")
        if fn:
            _ = self._call(fn, [str_val])

    def _emit_str_literal_call(
        self: CallCodegenHost,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None:
        """为 UTF-8 literal 建立 internal global 与 string value。"""

        data = args_raw[0] if args_raw and isinstance(args_raw[0], bytes) else b""
        arr_type = self._array_type(self._int8, len(data))
        idx = len(self._global_strs)
        gs = self._global_variable(f"str_{idx}", arr_type)
        self._global_strs.append(gs)
        self._set_initializer(gs, self._const(arr_type, bytearray(data)))
        self._set_global_constant(gs, True)
        self._set_linkage(gs, "internal")
        zero = self._const_i32(0)
        ptr = self._gep(gs, [zero, zero])
        value = self._null(self._str_llvm_type)
        value = self._insert_value(value, ptr, 0, name="str_ptr")
        value = self._insert_value(value, self._const_i64(len(data)), 1, name="str_val")
        _ = self._bind_mir_var(required_destination(instr), value)

    def _emit_str_len(self: CallCodegenHost, instr: MirInstr) -> None:
        """生成按 byte 计数的 string length。"""

        destination = required_destination(instr)
        value = self._get_operand(required_lhs(instr))
        length = self._extract_value(value, 1, name=destination.name.strip("%"))
        _ = self._bind_mir_var(destination, length)

    def _emit_str_byte_at(self: CallCodegenHost, instr: MirInstr) -> None:
        """生成带范围检查的 string byte 读取。"""

        destination = required_destination(instr)
        assert instr.dest is not None
        name = destination.name.strip("%")
        value = self._get_operand(required_lhs(instr))
        index = self._get_operand(required_rhs(instr))
        ptr = self._extract_value(value, 0, name=f"{name}_ptr")
        length = self._extract_value(value, 1, name=f"{name}_len")
        self._trap_if_str_range_invalid(
            index,
            index,
            length,
            allow_equal_stop=False,
            name=name,
        )
        byte_ptr = self._gep(ptr, [index], name=f"{name}_addr")
        byte = self._load(byte_ptr, name=name)
        _ = self._bind_mir_var(destination, byte)
        self._mark_unsigned(byte, mir_var_hir_type(destination))

    def _emit_str_byte_slice(self: CallCodegenHost, instr: MirInstr) -> None:
        """生成共享原 byte storage 的 string slice。"""

        destination = required_destination(instr)
        name = destination.name.strip("%")
        value = self._get_operand(required_lhs(instr))
        bounds = required_slice_bounds(instr)
        start = self._get_operand(MirOperand(kind="var", value=bounds.start))
        stop = self._get_operand(MirOperand(kind="var", value=bounds.stop))
        ptr = self._extract_value(value, 0, name=f"{name}_ptr")
        length = self._extract_value(value, 1, name=f"{name}_len")
        self._trap_if_str_range_invalid(
            start,
            stop,
            length,
            allow_equal_stop=True,
            name=name,
        )
        slice_ptr = self._gep(ptr, [start], name=f"{name}_slice_ptr")
        slice_len = self._sub(stop, start, name=f"{name}_slice_len")
        result = self._null(self._str_llvm_type)
        result = self._insert_value(result, slice_ptr, 0, name=f"{name}_value_ptr")
        result = self._insert_value(result, slice_len, 1, name=name)
        _ = self._bind_mir_var(destination, result)

    def _emit_str_codepoint_at(self: CallCodegenHost, instr: MirInstr) -> None:
        """生成带范围检查的 UTF-8 codepoint 解码。"""

        destination = required_destination(instr)
        name = destination.name.strip("%")
        value = self._get_operand(required_lhs(instr))
        index = self._get_operand(required_rhs(instr))
        ptr = self._extract_value(value, 0, name=f"{name}_ptr")
        length = self._extract_value(value, 1, name=f"{name}_len")
        self._trap_if_str_range_invalid(
            index,
            index,
            length,
            allow_equal_stop=False,
            name=name,
        )
        codepoint, _width = self._decode_utf8_codepoint(ptr, index, length, name)
        _ = self._bind_mir_var(destination, codepoint)

    def _emit_str_codepoint_len(self: CallCodegenHost, instr: MirInstr) -> None:
        """生成 UTF-8 codepoint 数量扫描。"""

        destination = required_destination(instr)
        assert instr.dest is not None
        name = destination.name.strip("%")
        value = self._get_operand(required_lhs(instr))
        ptr = self._extract_value(value, 0, name=f"{name}_ptr")
        length = self._extract_value(value, 1, name=f"{name}_len")
        index_slot = self._alloca(
            self._int64, name=f"{instr.dest.name.strip('%')}_idx_slot"
        )
        count_slot = self._alloca(
            self._int64, name=f"{instr.dest.name.strip('%')}_count_slot"
        )
        self._store(self._const_i64(0), index_slot)
        self._store(self._const_i64(0), count_slot)

        current_func = self._current_function()
        cond_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_cp_len_cond"
        )
        body_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_cp_len_body"
        )
        done_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_cp_len_done"
        )
        self._branch(cond_block)

        self._position_at_end(cond_block)
        index = self._load(index_slot, name=f"{instr.dest.name.strip('%')}_idx")
        has_next = self._icmp_signed(
            "<", index, length, name=f"{instr.dest.name.strip('%')}_has_next"
        )
        self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        _codepoint, width = self._decode_utf8_codepoint(
            ptr, index, length, f"{instr.dest.name.strip('%')}_cp"
        )
        next_index = self._add(
            index, width, name=f"{instr.dest.name.strip('%')}_next_idx"
        )
        count = self._load(count_slot, name=f"{instr.dest.name.strip('%')}_count")
        next_count = self._add(
            count, self._const_i64(1), name=f"{instr.dest.name.strip('%')}_next_count"
        )
        self._store(next_index, index_slot)
        self._store(next_count, count_slot)
        self._branch(cond_block)

        self._position_at_end(done_block)
        result = self._load(count_slot, name=name)
        _ = self._bind_mir_var(destination, result)

    def _emit_str_grapheme_len(self: CallCodegenHost, instr: MirInstr) -> None:
        """生成 Unicode extended grapheme cluster 数量扫描。"""

        destination = required_destination(instr)
        assert instr.dest is not None
        value = self._get_operand(required_lhs(instr))
        ptr = self._extract_value(value, 0, name=f"{instr.dest.name.strip('%')}_ptr")
        length = self._extract_value(value, 1, name=f"{instr.dest.name.strip('%')}_len")
        index_slot = self._alloca(
            self._int64, name=f"{instr.dest.name.strip('%')}_idx_slot"
        )
        count_slot = self._alloca(
            self._int64, name=f"{instr.dest.name.strip('%')}_count_slot"
        )
        prev_zwj_ep_slot = self._alloca(
            self._int1, name=f"{instr.dest.name.strip('%')}_prev_zwj_ep_slot"
        )
        cluster_ep_slot = self._alloca(
            self._int1, name=f"{instr.dest.name.strip('%')}_cluster_ep_slot"
        )
        ri_odd_slot = self._alloca(
            self._int1, name=f"{instr.dest.name.strip('%')}_ri_odd_slot"
        )
        prev_cr_slot = self._alloca(
            self._int1, name=f"{instr.dest.name.strip('%')}_prev_cr_slot"
        )
        prev_control_slot = self._alloca(
            self._int1, name=f"{instr.dest.name.strip('%')}_prev_control_slot"
        )
        hangul_slot = self._alloca(
            self._int64, name=f"{instr.dest.name.strip('%')}_hangul_slot"
        )
        prepend_slot = self._alloca(
            self._int1, name=f"{instr.dest.name.strip('%')}_prepend_slot"
        )
        incb_slot = self._alloca(
            self._int64, name=f"{instr.dest.name.strip('%')}_incb_slot"
        )
        self._store(self._const_i64(0), index_slot)
        self._store(self._const_i64(0), count_slot)
        self._store(self._const_i1(0), prev_zwj_ep_slot)
        self._store(self._const_i1(0), cluster_ep_slot)
        self._store(self._const_i1(0), ri_odd_slot)
        self._store(self._const_i1(0), prev_cr_slot)
        self._store(self._const_i1(0), prev_control_slot)
        self._store(self._const_i64(0), hangul_slot)
        self._store(self._const_i1(0), prepend_slot)
        self._store(self._const_i64(0), incb_slot)

        current_func = self._current_function()
        cond_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_gr_len_cond"
        )
        body_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_gr_len_body"
        )
        inc_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_gr_len_inc"
        )
        next_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_gr_len_next"
        )
        done_block = self._append_basic_block(
            current_func, f"{instr.dest.name.strip('%')}_gr_len_done"
        )
        self._branch(cond_block)

        self._position_at_end(cond_block)
        index = self._load(index_slot, name=f"{instr.dest.name.strip('%')}_idx")
        has_next = self._icmp_signed(
            "<", index, length, name=f"{instr.dest.name.strip('%')}_has_next"
        )
        self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        codepoint, width = self._decode_utf8_codepoint(
            ptr, index, length, f"{instr.dest.name.strip('%')}_gr"
        )
        count = self._load(count_slot, name=f"{instr.dest.name.strip('%')}_count")
        is_first = self._icmp_signed(
            "==",
            count,
            self._const_i64(0),
            name=f"{instr.dest.name.strip('%')}_is_first",
        )
        is_extend = self._is_grapheme_extend_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_extend"
        )
        is_zwj = self._is_grapheme_zwj_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_zwj"
        )
        is_ri = self._is_regional_indicator_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_ri"
        )
        is_cr = self._is_grapheme_cr_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_is_cr"
        )
        is_lf = self._is_grapheme_lf_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_is_lf"
        )
        is_control = self._is_grapheme_control_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_control"
        )
        is_boundary_control = self._or_(
            is_control,
            self._or_(is_cr, is_lf, name=f"{instr.dest.name.strip('%')}_cr_or_lf"),
            name=f"{instr.dest.name.strip('%')}_boundary_control",
        )
        hangul_category = self._hangul_grapheme_category(
            codepoint, f"{instr.dest.name.strip('%')}_hangul"
        )
        is_prepend = self._is_grapheme_prepend_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_prepend"
        )
        is_ep = self._is_extended_pictographic_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_ep"
        )
        is_incb_consonant = self._is_grapheme_incb_consonant_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_incb_consonant"
        )
        is_incb_extend = self._is_grapheme_incb_extend_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_incb_extend"
        )
        is_incb_linker = self._is_grapheme_incb_linker_codepoint(
            codepoint, f"{instr.dest.name.strip('%')}_incb_linker"
        )
        prev_zwj_ep = self._load(
            prev_zwj_ep_slot, name=f"{instr.dest.name.strip('%')}_prev_zwj_ep"
        )
        cluster_ep = self._load(
            cluster_ep_slot, name=f"{instr.dest.name.strip('%')}_cluster_ep"
        )
        ri_odd = self._load(ri_odd_slot, name=f"{instr.dest.name.strip('%')}_ri_odd")
        prev_cr = self._load(prev_cr_slot, name=f"{instr.dest.name.strip('%')}_prev_cr")
        prev_control = self._load(
            prev_control_slot, name=f"{instr.dest.name.strip('%')}_prev_control"
        )
        prev_hangul = self._load(
            hangul_slot, name=f"{instr.dest.name.strip('%')}_prev_hangul"
        )
        prev_prepend = self._load(
            prepend_slot, name=f"{instr.dest.name.strip('%')}_prev_prepend"
        )
        prev_incb = self._load(
            incb_slot, name=f"{instr.dest.name.strip('%')}_prev_incb"
        )
        is_ri_pair = self._and_(
            is_ri, ri_odd, name=f"{instr.dest.name.strip('%')}_ri_pair"
        )
        is_crlf_pair = self._and_(
            prev_cr, is_lf, name=f"{instr.dest.name.strip('%')}_crlf_pair"
        )
        is_hangul_pair = self._hangul_no_break(
            prev_hangul, hangul_category, f"{instr.dest.name.strip('%')}_hangul_pair"
        )
        is_zwj_ep_pair = self._and_(
            prev_zwj_ep, is_ep, name=f"{instr.dest.name.strip('%')}_zwj_ep_pair"
        )
        has_incb_state = self._icmp_unsigned(
            "!=",
            prev_incb,
            self._const_i64(0),
            name=f"{instr.dest.name.strip('%')}_has_incb_state",
        )
        is_incb_extend_pair = self._and_(
            has_incb_state,
            is_incb_extend,
            name=f"{instr.dest.name.strip('%')}_incb_extend_pair",
        )
        is_incb_linker_state = self._icmp_unsigned(
            "==",
            prev_incb,
            self._const_i64(2),
            name=f"{instr.dest.name.strip('%')}_incb_linker_state",
        )
        is_incb_pair = self._and_(
            is_incb_linker_state,
            is_incb_consonant,
            name=f"{instr.dest.name.strip('%')}_incb_pair",
        )
        is_attached = self._or_(
            is_extend, is_zwj, name=f"{instr.dest.name.strip('%')}_attached_mark"
        )
        is_attached = self._or_(
            is_attached,
            is_zwj_ep_pair,
            name=f"{instr.dest.name.strip('%')}_attached_zwj_ep",
        )
        is_attached = self._or_(
            is_attached, is_ri_pair, name=f"{instr.dest.name.strip('%')}_attached_ri"
        )
        is_attached = self._or_(
            is_attached,
            is_crlf_pair,
            name=f"{instr.dest.name.strip('%')}_attached_crlf",
        )
        is_attached = self._or_(
            is_attached,
            is_hangul_pair,
            name=f"{instr.dest.name.strip('%')}_attached_hangul",
        )
        is_attached = self._or_(
            is_attached,
            prev_prepend,
            name=f"{instr.dest.name.strip('%')}_attached_prepend",
        )
        is_attached = self._or_(
            is_attached,
            is_incb_extend_pair,
            name=f"{instr.dest.name.strip('%')}_attached_incb_extend",
        )
        is_attached = self._or_(
            is_attached,
            is_incb_pair,
            name=f"{instr.dest.name.strip('%')}_attached_incb",
        )
        break_after_control = self._and_(
            prev_control,
            self._not_(
                is_crlf_pair, name=f"{instr.dest.name.strip('%')}_not_crlf_pair"
            ),
            name=f"{instr.dest.name.strip('%')}_break_after_control",
        )
        break_before_control = self._and_(
            is_boundary_control,
            self._not_(
                is_crlf_pair, name=f"{instr.dest.name.strip('%')}_control_not_crlf"
            ),
            name=f"{instr.dest.name.strip('%')}_break_before_control",
        )
        forced_boundary = self._or_(
            break_after_control,
            break_before_control,
            name=f"{instr.dest.name.strip('%')}_forced_boundary",
        )
        starts_cluster = self._or_(
            self._not_(is_attached, name=f"{instr.dest.name.strip('%')}_not_attached"),
            forced_boundary,
            name=f"{instr.dest.name.strip('%')}_starts_cluster",
        )
        should_inc = self._or_(
            is_first, starts_cluster, name=f"{instr.dest.name.strip('%')}_should_inc"
        )
        self._cbranch(should_inc, inc_block, next_block)

        self._position_at_end(inc_block)
        inc_count = self._add(
            count, self._const_i64(1), name=f"{instr.dest.name.strip('%')}_inc_count"
        )
        self._store(inc_count, count_slot)
        self._branch(next_block)

        self._position_at_end(next_block)
        next_index = self._add(
            index, width, name=f"{instr.dest.name.strip('%')}_next_idx"
        )
        self._store(next_index, index_slot)
        inherited_cluster_ep = self._or_(
            cluster_ep, is_ep, name=f"{instr.dest.name.strip('%')}_cluster_ep_inherit"
        )
        next_cluster_ep = self._select(
            starts_cluster,
            is_ep,
            inherited_cluster_ep,
            name=f"{instr.dest.name.strip('%')}_next_cluster_ep",
        )
        self._store(next_cluster_ep, cluster_ep_slot)
        self._store(
            self._and_(
                is_zwj,
                next_cluster_ep,
                name=f"{instr.dest.name.strip('%')}_next_zwj_ep",
            ),
            prev_zwj_ep_slot,
        )
        next_ri_odd = self._and_(
            is_ri,
            self._not_(ri_odd, name=f"{instr.dest.name.strip('%')}_ri_even_before"),
            name=f"{instr.dest.name.strip('%')}_next_ri_odd",
        )
        self._store(next_ri_odd, ri_odd_slot)
        self._store(is_cr, prev_cr_slot)
        self._store(is_boundary_control, prev_control_slot)
        self._store(hangul_category, hangul_slot)
        self._store(is_prepend, prepend_slot)
        self._store(
            self._next_grapheme_incb_state(
                prev_incb,
                is_incb_consonant,
                is_incb_extend,
                is_incb_linker,
                starts_cluster,
                f"{instr.dest.name.strip('%')}_incb_next",
            ),
            incb_slot,
        )
        self._branch(cond_block)

        self._position_at_end(done_block)
        result = self._load(count_slot, name=instr.dest.name.strip("%"))
        _ = self._bind_mir_var(destination, result)
