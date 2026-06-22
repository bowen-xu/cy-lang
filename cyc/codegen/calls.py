"""LLVM lowering helpers for function calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi
from cyc.codegen.callable_storage_meta import list_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import set_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.codegen.unicode_grapheme_data import (
    EXTENDED_PICTOGRAPHIC_RANGES,
    GRAPHEME_CONTROL_RANGES,
    GRAPHEME_CR_RANGES,
    GRAPHEME_EXTEND_RANGES,
    GRAPHEME_HANGUL_L_RANGES,
    GRAPHEME_HANGUL_T_RANGES,
    GRAPHEME_HANGUL_V_RANGES,
    GRAPHEME_INCB_CONSONANT_RANGES,
    GRAPHEME_INCB_EXTEND_RANGES,
    GRAPHEME_INCB_LINKER_RANGES,
    GRAPHEME_LF_RANGES,
    GRAPHEME_PREPEND_RANGES,
    GRAPHEME_REGIONAL_INDICATOR_RANGES,
    GRAPHEME_ZWJ_RANGES,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirUnionType,
    HirVariantType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.grounding.grounded import is_supported_inline_primitive
from cyc.mir.callable_storage_abi import CallableStorageAbi, clean_callable_storage_abi_for_type
from cyc.mir.ir import MirOperand, MirVar, Opcode
from cyc.vref_abi import abi_identity_hash


class CallCodegenMixin:
    """Emit direct Cy, support runtime, and grounded builtin calls."""

    def _emit_call_instr(self, instr) -> bool:
        if instr.opcode == Opcode.CALLABLE_COPY:
            self._emit_callable_copy(instr)
            return True
        if instr.opcode == Opcode.CALLABLE_FREE:
            self._emit_callable_free(instr)
            return True
        if instr.opcode != Opcode.CALL:
            return False

        func_name = self._call_target_name(instr)
        args_raw = instr.rhs.value if isinstance(instr.rhs.value, list) else []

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

        if instr.lhs.kind == "var":
            self._emit_indirect_function_call(instr, args_raw)
            return True

        grounded = self._grounding.function(func_name)
        if grounded:
            self._emit_grounded_call(instr, grounded, args_raw)
            return True

        support_fn = self._llvm_module.globals.get(func_name)
        if isinstance(support_fn, ll.Function):
            self._emit_llvm_function_call(instr, support_fn, args_raw)
            return True

        callee = self._func_cache.get(func_name)
        if callee is not None:
            self._emit_llvm_function_call(instr, callee, args_raw)
            return True

        raise NameError(f"Unknown function during LLVM codegen: {func_name}")

    def _call_target_name(self, instr) -> str:
        if instr.lhs.kind == "var":
            return "__indirect_function"
        if isinstance(instr.lhs.value, str):
            func_name = instr.lhs.value
        elif hasattr(instr.lhs.value, "name"):
            func_name = instr.lhs.value.name
        else:
            func_name = None
        if not func_name:
            raise NameError(f"Cannot resolve callee for CALL instruction: {instr}")
        return func_name

    def _emit_print_call(self, args_raw: list) -> None:
        if len(args_raw) != 1 or not isinstance(args_raw[0], MirVar):
            raise TypeError("_print expects exactly one str value")
        str_val = self._get_operand(MirOperand(kind="var", value=args_raw[0]))
        fn = self._llvm_module.get_global("_print")
        if fn:
            self._builder.call(fn, [str_val])

    def _emit_str_literal_call(self, instr, args_raw: list) -> None:
        data = args_raw[0] if args_raw and isinstance(args_raw[0], bytes) else b""
        arr_type = ll.ArrayType(self._int8, len(data))
        idx = len(self._global_strs)
        gs = ll.GlobalVariable(self._llvm_module, arr_type, name=f"str_{idx}")
        self._global_strs.append(gs)
        gs.initializer = ll.Constant(arr_type, bytearray(data))
        gs.global_constant = True
        gs.linkage = "internal"
        zero = ll.Constant(self._int32, 0)
        ptr = self._builder.gep(gs, [zero, zero])
        value = ll.Constant(self._str_llvm_type, None)
        value = self._builder.insert_value(value, ptr, 0, name="str_ptr")
        value = self._builder.insert_value(value, ll.Constant(self._int64, len(data)), 1, name="str_val")
        self._bind_mir_var(instr.dest, value)

    def _emit_str_len(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        length = self._builder.extract_value(value, 1, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, length)

    def _emit_str_byte_at(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        index = self._get_operand(instr.rhs)
        ptr = self._builder.extract_value(value, 0, name=f"{instr.dest.name.strip('%')}_ptr")
        length = self._builder.extract_value(value, 1, name=f"{instr.dest.name.strip('%')}_len")
        self._trap_if_str_range_invalid(index, index, length, allow_equal_stop=False, name=instr.dest.name.strip("%"))
        byte_ptr = self._builder.gep(ptr, [index], name=f"{instr.dest.name.strip('%')}_addr")
        byte = self._builder.load(byte_ptr, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, byte)
        self._mark_unsigned(byte, instr.dest.type)

    def _emit_str_byte_slice(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        start = self._get_operand(MirOperand(kind="var", value=meta["start"]))
        stop = self._get_operand(MirOperand(kind="var", value=meta["stop"]))
        ptr = self._builder.extract_value(value, 0, name=f"{instr.dest.name.strip('%')}_ptr")
        length = self._builder.extract_value(value, 1, name=f"{instr.dest.name.strip('%')}_len")
        self._trap_if_str_range_invalid(start, stop, length, allow_equal_stop=True, name=instr.dest.name.strip("%"))
        slice_ptr = self._builder.gep(ptr, [start], name=f"{instr.dest.name.strip('%')}_slice_ptr")
        slice_len = self._builder.sub(stop, start, name=f"{instr.dest.name.strip('%')}_slice_len")
        result = ll.Constant(self._str_llvm_type, None)
        result = self._builder.insert_value(result, slice_ptr, 0, name=f"{instr.dest.name.strip('%')}_value_ptr")
        result = self._builder.insert_value(result, slice_len, 1, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_str_codepoint_at(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        index = self._get_operand(instr.rhs)
        ptr = self._builder.extract_value(value, 0, name=f"{instr.dest.name.strip('%')}_ptr")
        length = self._builder.extract_value(value, 1, name=f"{instr.dest.name.strip('%')}_len")
        self._trap_if_str_range_invalid(index, index, length, allow_equal_stop=False, name=instr.dest.name.strip("%"))
        codepoint, _width = self._decode_utf8_codepoint(ptr, index, length, instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, codepoint)

    def _emit_str_codepoint_len(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        ptr = self._builder.extract_value(value, 0, name=f"{instr.dest.name.strip('%')}_ptr")
        length = self._builder.extract_value(value, 1, name=f"{instr.dest.name.strip('%')}_len")
        index_slot = self._builder.alloca(self._int64, name=f"{instr.dest.name.strip('%')}_idx_slot")
        count_slot = self._builder.alloca(self._int64, name=f"{instr.dest.name.strip('%')}_count_slot")
        self._builder.store(ll.Constant(self._int64, 0), index_slot)
        self._builder.store(ll.Constant(self._int64, 0), count_slot)

        current_func = self._builder.block.function
        cond_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_cp_len_cond")
        body_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_cp_len_body")
        done_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_cp_len_done")
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        index = self._builder.load(index_slot, name=f"{instr.dest.name.strip('%')}_idx")
        has_next = self._builder.icmp_signed("<", index, length, name=f"{instr.dest.name.strip('%')}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        _codepoint, width = self._decode_utf8_codepoint(ptr, index, length, f"{instr.dest.name.strip('%')}_cp")
        next_index = self._builder.add(index, width, name=f"{instr.dest.name.strip('%')}_next_idx")
        count = self._builder.load(count_slot, name=f"{instr.dest.name.strip('%')}_count")
        next_count = self._builder.add(count, ll.Constant(self._int64, 1), name=f"{instr.dest.name.strip('%')}_next_count")
        self._builder.store(next_index, index_slot)
        self._builder.store(next_count, count_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)
        result = self._builder.load(count_slot, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_str_grapheme_len(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        ptr = self._builder.extract_value(value, 0, name=f"{instr.dest.name.strip('%')}_ptr")
        length = self._builder.extract_value(value, 1, name=f"{instr.dest.name.strip('%')}_len")
        index_slot = self._builder.alloca(self._int64, name=f"{instr.dest.name.strip('%')}_idx_slot")
        count_slot = self._builder.alloca(self._int64, name=f"{instr.dest.name.strip('%')}_count_slot")
        prev_zwj_ep_slot = self._builder.alloca(self._int1, name=f"{instr.dest.name.strip('%')}_prev_zwj_ep_slot")
        cluster_ep_slot = self._builder.alloca(self._int1, name=f"{instr.dest.name.strip('%')}_cluster_ep_slot")
        ri_odd_slot = self._builder.alloca(self._int1, name=f"{instr.dest.name.strip('%')}_ri_odd_slot")
        prev_cr_slot = self._builder.alloca(self._int1, name=f"{instr.dest.name.strip('%')}_prev_cr_slot")
        prev_control_slot = self._builder.alloca(self._int1, name=f"{instr.dest.name.strip('%')}_prev_control_slot")
        hangul_slot = self._builder.alloca(self._int64, name=f"{instr.dest.name.strip('%')}_hangul_slot")
        prepend_slot = self._builder.alloca(self._int1, name=f"{instr.dest.name.strip('%')}_prepend_slot")
        incb_slot = self._builder.alloca(self._int64, name=f"{instr.dest.name.strip('%')}_incb_slot")
        self._builder.store(ll.Constant(self._int64, 0), index_slot)
        self._builder.store(ll.Constant(self._int64, 0), count_slot)
        self._builder.store(ll.Constant(self._int1, 0), prev_zwj_ep_slot)
        self._builder.store(ll.Constant(self._int1, 0), cluster_ep_slot)
        self._builder.store(ll.Constant(self._int1, 0), ri_odd_slot)
        self._builder.store(ll.Constant(self._int1, 0), prev_cr_slot)
        self._builder.store(ll.Constant(self._int1, 0), prev_control_slot)
        self._builder.store(ll.Constant(self._int64, 0), hangul_slot)
        self._builder.store(ll.Constant(self._int1, 0), prepend_slot)
        self._builder.store(ll.Constant(self._int64, 0), incb_slot)

        current_func = self._builder.block.function
        cond_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_gr_len_cond")
        body_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_gr_len_body")
        inc_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_gr_len_inc")
        next_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_gr_len_next")
        done_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_gr_len_done")
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        index = self._builder.load(index_slot, name=f"{instr.dest.name.strip('%')}_idx")
        has_next = self._builder.icmp_signed("<", index, length, name=f"{instr.dest.name.strip('%')}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        codepoint, width = self._decode_utf8_codepoint(ptr, index, length, f"{instr.dest.name.strip('%')}_gr")
        count = self._builder.load(count_slot, name=f"{instr.dest.name.strip('%')}_count")
        is_first = self._builder.icmp_signed("==", count, ll.Constant(self._int64, 0), name=f"{instr.dest.name.strip('%')}_is_first")
        is_extend = self._is_grapheme_extend_codepoint(codepoint, f"{instr.dest.name.strip('%')}_extend")
        is_zwj = self._is_grapheme_zwj_codepoint(codepoint, f"{instr.dest.name.strip('%')}_zwj")
        is_ri = self._is_regional_indicator_codepoint(codepoint, f"{instr.dest.name.strip('%')}_ri")
        is_cr = self._is_grapheme_cr_codepoint(codepoint, f"{instr.dest.name.strip('%')}_is_cr")
        is_lf = self._is_grapheme_lf_codepoint(codepoint, f"{instr.dest.name.strip('%')}_is_lf")
        is_control = self._is_grapheme_control_codepoint(codepoint, f"{instr.dest.name.strip('%')}_control")
        is_boundary_control = self._builder.or_(
            is_control,
            self._builder.or_(is_cr, is_lf, name=f"{instr.dest.name.strip('%')}_cr_or_lf"),
            name=f"{instr.dest.name.strip('%')}_boundary_control",
        )
        hangul_category = self._hangul_grapheme_category(codepoint, f"{instr.dest.name.strip('%')}_hangul")
        is_prepend = self._is_grapheme_prepend_codepoint(codepoint, f"{instr.dest.name.strip('%')}_prepend")
        is_ep = self._is_extended_pictographic_codepoint(codepoint, f"{instr.dest.name.strip('%')}_ep")
        is_incb_consonant = self._is_grapheme_incb_consonant_codepoint(codepoint, f"{instr.dest.name.strip('%')}_incb_consonant")
        is_incb_extend = self._is_grapheme_incb_extend_codepoint(codepoint, f"{instr.dest.name.strip('%')}_incb_extend")
        is_incb_linker = self._is_grapheme_incb_linker_codepoint(codepoint, f"{instr.dest.name.strip('%')}_incb_linker")
        prev_zwj_ep = self._builder.load(prev_zwj_ep_slot, name=f"{instr.dest.name.strip('%')}_prev_zwj_ep")
        cluster_ep = self._builder.load(cluster_ep_slot, name=f"{instr.dest.name.strip('%')}_cluster_ep")
        ri_odd = self._builder.load(ri_odd_slot, name=f"{instr.dest.name.strip('%')}_ri_odd")
        prev_cr = self._builder.load(prev_cr_slot, name=f"{instr.dest.name.strip('%')}_prev_cr")
        prev_control = self._builder.load(prev_control_slot, name=f"{instr.dest.name.strip('%')}_prev_control")
        prev_hangul = self._builder.load(hangul_slot, name=f"{instr.dest.name.strip('%')}_prev_hangul")
        prev_prepend = self._builder.load(prepend_slot, name=f"{instr.dest.name.strip('%')}_prev_prepend")
        prev_incb = self._builder.load(incb_slot, name=f"{instr.dest.name.strip('%')}_prev_incb")
        is_ri_pair = self._builder.and_(is_ri, ri_odd, name=f"{instr.dest.name.strip('%')}_ri_pair")
        is_crlf_pair = self._builder.and_(prev_cr, is_lf, name=f"{instr.dest.name.strip('%')}_crlf_pair")
        is_hangul_pair = self._hangul_no_break(prev_hangul, hangul_category, f"{instr.dest.name.strip('%')}_hangul_pair")
        is_zwj_ep_pair = self._builder.and_(prev_zwj_ep, is_ep, name=f"{instr.dest.name.strip('%')}_zwj_ep_pair")
        has_incb_state = self._builder.icmp_unsigned("!=", prev_incb, ll.Constant(self._int64, 0), name=f"{instr.dest.name.strip('%')}_has_incb_state")
        is_incb_extend_pair = self._builder.and_(has_incb_state, is_incb_extend, name=f"{instr.dest.name.strip('%')}_incb_extend_pair")
        is_incb_linker_state = self._builder.icmp_unsigned("==", prev_incb, ll.Constant(self._int64, 2), name=f"{instr.dest.name.strip('%')}_incb_linker_state")
        is_incb_pair = self._builder.and_(is_incb_linker_state, is_incb_consonant, name=f"{instr.dest.name.strip('%')}_incb_pair")
        is_attached = self._builder.or_(is_extend, is_zwj, name=f"{instr.dest.name.strip('%')}_attached_mark")
        is_attached = self._builder.or_(is_attached, is_zwj_ep_pair, name=f"{instr.dest.name.strip('%')}_attached_zwj_ep")
        is_attached = self._builder.or_(is_attached, is_ri_pair, name=f"{instr.dest.name.strip('%')}_attached_ri")
        is_attached = self._builder.or_(is_attached, is_crlf_pair, name=f"{instr.dest.name.strip('%')}_attached_crlf")
        is_attached = self._builder.or_(is_attached, is_hangul_pair, name=f"{instr.dest.name.strip('%')}_attached_hangul")
        is_attached = self._builder.or_(is_attached, prev_prepend, name=f"{instr.dest.name.strip('%')}_attached_prepend")
        is_attached = self._builder.or_(is_attached, is_incb_extend_pair, name=f"{instr.dest.name.strip('%')}_attached_incb_extend")
        is_attached = self._builder.or_(is_attached, is_incb_pair, name=f"{instr.dest.name.strip('%')}_attached_incb")
        break_after_control = self._builder.and_(prev_control, self._builder.not_(is_crlf_pair, name=f"{instr.dest.name.strip('%')}_not_crlf_pair"), name=f"{instr.dest.name.strip('%')}_break_after_control")
        break_before_control = self._builder.and_(is_boundary_control, self._builder.not_(is_crlf_pair, name=f"{instr.dest.name.strip('%')}_control_not_crlf"), name=f"{instr.dest.name.strip('%')}_break_before_control")
        forced_boundary = self._builder.or_(break_after_control, break_before_control, name=f"{instr.dest.name.strip('%')}_forced_boundary")
        starts_cluster = self._builder.or_(self._builder.not_(is_attached, name=f"{instr.dest.name.strip('%')}_not_attached"), forced_boundary, name=f"{instr.dest.name.strip('%')}_starts_cluster")
        should_inc = self._builder.or_(is_first, starts_cluster, name=f"{instr.dest.name.strip('%')}_should_inc")
        self._builder.cbranch(should_inc, inc_block, next_block)

        self._builder.position_at_end(inc_block)
        inc_count = self._builder.add(count, ll.Constant(self._int64, 1), name=f"{instr.dest.name.strip('%')}_inc_count")
        self._builder.store(inc_count, count_slot)
        self._builder.branch(next_block)

        self._builder.position_at_end(next_block)
        next_index = self._builder.add(index, width, name=f"{instr.dest.name.strip('%')}_next_idx")
        self._builder.store(next_index, index_slot)
        inherited_cluster_ep = self._builder.or_(cluster_ep, is_ep, name=f"{instr.dest.name.strip('%')}_cluster_ep_inherit")
        next_cluster_ep = self._builder.select(starts_cluster, is_ep, inherited_cluster_ep, name=f"{instr.dest.name.strip('%')}_next_cluster_ep")
        self._builder.store(next_cluster_ep, cluster_ep_slot)
        self._builder.store(self._builder.and_(is_zwj, next_cluster_ep, name=f"{instr.dest.name.strip('%')}_next_zwj_ep"), prev_zwj_ep_slot)
        next_ri_odd = self._builder.and_(
            is_ri,
            self._builder.not_(ri_odd, name=f"{instr.dest.name.strip('%')}_ri_even_before"),
            name=f"{instr.dest.name.strip('%')}_next_ri_odd",
        )
        self._builder.store(next_ri_odd, ri_odd_slot)
        self._builder.store(is_cr, prev_cr_slot)
        self._builder.store(is_boundary_control, prev_control_slot)
        self._builder.store(hangul_category, hangul_slot)
        self._builder.store(is_prepend, prepend_slot)
        self._builder.store(self._next_grapheme_incb_state(prev_incb, is_incb_consonant, is_incb_extend, is_incb_linker, starts_cluster, f"{instr.dest.name.strip('%')}_incb_next"), incb_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)
        result = self._builder.load(count_slot, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _decode_utf8_codepoint(self, ptr, index, length, name: str):
        first = self._load_str_byte_i64(ptr, index, f"{name}_b0")
        is_ascii = self._builder.icmp_unsigned("<", first, ll.Constant(self._int64, 0x80), name=f"{name}_is_ascii")
        is_two = self._byte_in_range(first, 0xC2, 0xDF, f"{name}_is_two")
        is_three = self._byte_in_range(first, 0xE0, 0xEF, f"{name}_is_three")
        is_four = self._byte_in_range(first, 0xF0, 0xF4, f"{name}_is_four")
        has_known_width = self._builder.or_(is_ascii, is_two, name=f"{name}_known_12")
        has_known_width = self._builder.or_(has_known_width, is_three, name=f"{name}_known_123")
        has_known_width = self._builder.or_(has_known_width, is_four, name=f"{name}_known")
        self._trap_if_condition(self._builder.not_(has_known_width, name=f"{name}_bad_lead"), name)

        one = ll.Constant(self._int64, 1)
        width = self._builder.select(is_ascii, one, ll.Constant(self._int64, 4), name=f"{name}_width_init")
        width = self._builder.select(is_two, ll.Constant(self._int64, 2), width, name=f"{name}_width_two")
        width = self._builder.select(is_three, ll.Constant(self._int64, 3), width, name=f"{name}_width")
        stop = self._builder.add(index, width, name=f"{name}_stop")
        truncated = self._builder.icmp_signed(">", stop, length, name=f"{name}_truncated")
        self._trap_if_condition(truncated, f"{name}_truncated")

        i1 = self._builder.add(index, one, name=f"{name}_i1_raw")
        i2 = self._builder.add(index, ll.Constant(self._int64, 2), name=f"{name}_i2_raw")
        i3 = self._builder.add(index, ll.Constant(self._int64, 3), name=f"{name}_i3_raw")
        needs_b1 = self._builder.not_(is_ascii, name=f"{name}_needs_b1")
        needs_b2 = self._builder.or_(is_three, is_four, name=f"{name}_needs_b2")
        b1_index = self._builder.select(needs_b1, i1, index, name=f"{name}_i1")
        b2_index = self._builder.select(needs_b2, i2, index, name=f"{name}_i2")
        b3_index = self._builder.select(is_four, i3, index, name=f"{name}_i3")
        b1 = self._load_str_byte_i64(ptr, b1_index, f"{name}_b1")
        b2 = self._load_str_byte_i64(ptr, b2_index, f"{name}_b2")
        b3 = self._load_str_byte_i64(ptr, b3_index, f"{name}_b3")

        cont1_ok = self._builder.or_(is_ascii, self._is_utf8_continuation(b1, f"{name}_cont1"), name=f"{name}_cont1_ok")
        cont2_ok = self._builder.or_(self._builder.not_(needs_b2, name=f"{name}_no_b2"), self._is_utf8_continuation(b2, f"{name}_cont2"), name=f"{name}_cont2_ok")
        cont3_ok = self._builder.or_(self._builder.not_(is_four, name=f"{name}_no_b3"), self._is_utf8_continuation(b3, f"{name}_cont3"), name=f"{name}_cont3_ok")
        continuation_ok = self._builder.and_(cont1_ok, cont2_ok, name=f"{name}_cont12_ok")
        continuation_ok = self._builder.and_(continuation_ok, cont3_ok, name=f"{name}_cont_ok")

        special_ok = self._utf8_special_range_ok(first, b1, is_ascii, is_two, is_three, is_four, name)
        valid = self._builder.and_(continuation_ok, special_ok, name=f"{name}_valid")
        self._trap_if_condition(self._builder.not_(valid, name=f"{name}_invalid_utf8"), f"{name}_invalid")

        cp_two = self._builder.or_(
            self._builder.shl(self._builder.and_(first, ll.Constant(self._int64, 0x1F), name=f"{name}_two_hi"), ll.Constant(self._int64, 6), name=f"{name}_two_shift"),
            self._builder.and_(b1, ll.Constant(self._int64, 0x3F), name=f"{name}_two_lo"),
            name=f"{name}_cp_two",
        )
        cp_three = self._builder.or_(
            self._builder.shl(self._builder.and_(first, ll.Constant(self._int64, 0x0F), name=f"{name}_three_hi"), ll.Constant(self._int64, 12), name=f"{name}_three_shift_hi"),
            self._builder.shl(self._builder.and_(b1, ll.Constant(self._int64, 0x3F), name=f"{name}_three_mid"), ll.Constant(self._int64, 6), name=f"{name}_three_shift_mid"),
            name=f"{name}_cp_three_hi",
        )
        cp_three = self._builder.or_(cp_three, self._builder.and_(b2, ll.Constant(self._int64, 0x3F), name=f"{name}_three_lo"), name=f"{name}_cp_three")
        cp_four = self._builder.or_(
            self._builder.shl(self._builder.and_(first, ll.Constant(self._int64, 0x07), name=f"{name}_four_hi"), ll.Constant(self._int64, 18), name=f"{name}_four_shift_hi"),
            self._builder.shl(self._builder.and_(b1, ll.Constant(self._int64, 0x3F), name=f"{name}_four_mid1"), ll.Constant(self._int64, 12), name=f"{name}_four_shift_mid1"),
            name=f"{name}_cp_four_hi",
        )
        cp_four = self._builder.or_(cp_four, self._builder.shl(self._builder.and_(b2, ll.Constant(self._int64, 0x3F), name=f"{name}_four_mid2"), ll.Constant(self._int64, 6), name=f"{name}_four_shift_mid2"), name=f"{name}_cp_four_mid")
        cp_four = self._builder.or_(cp_four, self._builder.and_(b3, ll.Constant(self._int64, 0x3F), name=f"{name}_four_lo"), name=f"{name}_cp_four")

        codepoint = self._builder.select(is_ascii, first, cp_four, name=f"{name}_cp_init")
        codepoint = self._builder.select(is_two, cp_two, codepoint, name=f"{name}_cp_2")
        codepoint = self._builder.select(is_three, cp_three, codepoint, name=f"{name}_cp")
        return codepoint, width

    def _load_str_byte_i64(self, ptr, index, name: str):
        byte_ptr = self._builder.gep(ptr, [index], name=f"{name}_ptr")
        byte = self._builder.load(byte_ptr, name=name)
        return self._builder.zext(byte, self._int64, name=f"{name}_i64")

    def _byte_in_range(self, value, low: int, high: int, name: str):
        ge_low = self._builder.icmp_unsigned(">=", value, ll.Constant(self._int64, low), name=f"{name}_ge")
        le_high = self._builder.icmp_unsigned("<=", value, ll.Constant(self._int64, high), name=f"{name}_le")
        return self._builder.and_(ge_low, le_high, name=name)

    def _is_utf8_continuation(self, value, name: str):
        return self._byte_in_range(value, 0x80, 0xBF, name)

    def _utf8_special_range_ok(self, first, second, is_ascii, is_two, is_three, is_four, name: str):
        first_e0 = self._builder.icmp_unsigned("==", first, ll.Constant(self._int64, 0xE0), name=f"{name}_is_e0")
        first_ed = self._builder.icmp_unsigned("==", first, ll.Constant(self._int64, 0xED), name=f"{name}_is_ed")
        first_f0 = self._builder.icmp_unsigned("==", first, ll.Constant(self._int64, 0xF0), name=f"{name}_is_f0")
        first_f4 = self._builder.icmp_unsigned("==", first, ll.Constant(self._int64, 0xF4), name=f"{name}_is_f4")

        e0_ok = self._byte_in_range(second, 0xA0, 0xBF, f"{name}_e0_second")
        ed_ok = self._byte_in_range(second, 0x80, 0x9F, f"{name}_ed_second")
        f0_ok = self._byte_in_range(second, 0x90, 0xBF, f"{name}_f0_second")
        f4_ok = self._byte_in_range(second, 0x80, 0x8F, f"{name}_f4_second")

        three_default = self._builder.not_(self._builder.or_(first_e0, first_ed, name=f"{name}_three_special"), name=f"{name}_three_default")
        three_ok = self._builder.or_(three_default, self._builder.or_(self._builder.and_(first_e0, e0_ok, name=f"{name}_e0_ok"), self._builder.and_(first_ed, ed_ok, name=f"{name}_ed_ok"), name=f"{name}_three_special_ok"), name=f"{name}_three_ok")

        four_default = self._builder.not_(self._builder.or_(first_f0, first_f4, name=f"{name}_four_special"), name=f"{name}_four_default")
        four_ok = self._builder.or_(four_default, self._builder.or_(self._builder.and_(first_f0, f0_ok, name=f"{name}_f0_ok"), self._builder.and_(first_f4, f4_ok, name=f"{name}_f4_ok"), name=f"{name}_four_special_ok"), name=f"{name}_four_ok")

        ascii_or_two = self._builder.or_(is_ascii, is_two, name=f"{name}_simple_width_ok")
        special_ok = self._builder.or_(ascii_or_two, self._builder.and_(is_three, three_ok, name=f"{name}_three_width_ok"), name=f"{name}_up_to_three_ok")
        return self._builder.or_(special_ok, self._builder.and_(is_four, four_ok, name=f"{name}_four_width_ok"), name=f"{name}_special_ok")

    def _is_grapheme_extend_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_EXTEND_RANGES, name)

    def _is_regional_indicator_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_REGIONAL_INDICATOR_RANGES, name)

    def _is_grapheme_control_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_CONTROL_RANGES, name)

    def _is_grapheme_cr_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_CR_RANGES, name)

    def _is_grapheme_lf_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_LF_RANGES, name)

    def _is_extended_pictographic_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, EXTENDED_PICTOGRAPHIC_RANGES, name)

    def _is_grapheme_prepend_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_PREPEND_RANGES, name)

    def _is_grapheme_zwj_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_ZWJ_RANGES, name)

    def _is_grapheme_incb_consonant_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_INCB_CONSONANT_RANGES, name)

    def _is_grapheme_incb_extend_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_INCB_EXTEND_RANGES, name)

    def _is_grapheme_incb_linker_codepoint(self, codepoint, name: str):
        return self._codepoint_in_any_range(codepoint, GRAPHEME_INCB_LINKER_RANGES, name)

    def _next_grapheme_incb_state(self, previous, is_consonant, is_extend, is_linker, starts_cluster, name: str):
        # 0 none, 1 current cluster has trailing InCB consonant, 2 has consonant + linker.
        prev_ready = self._builder.icmp_unsigned("==", previous, ll.Constant(self._int64, 1), name=f"{name}_prev_ready")
        prev_linker = self._builder.icmp_unsigned("==", previous, ll.Constant(self._int64, 2), name=f"{name}_prev_linker")
        keep = self._builder.and_(
            self._builder.or_(prev_ready, prev_linker, name=f"{name}_prev_has_incb"),
            is_extend,
            name=f"{name}_keep",
        )
        can_mark_linker = self._builder.or_(prev_ready, prev_linker, name=f"{name}_can_mark_linker")
        mark_linker = self._builder.and_(can_mark_linker, is_linker, name=f"{name}_mark_linker")
        next_state = ll.Constant(self._int64, 0)
        next_state = self._builder.select(keep, previous, next_state, name=f"{name}_keep_select")
        next_state = self._builder.select(is_consonant, ll.Constant(self._int64, 1), next_state, name=f"{name}_consonant")
        next_state = self._builder.select(mark_linker, ll.Constant(self._int64, 2), next_state, name=f"{name}_linker")
        return self._builder.select(starts_cluster, self._builder.select(is_consonant, ll.Constant(self._int64, 1), ll.Constant(self._int64, 0), name=f"{name}_new_cluster"), next_state, name=name)

    def _hangul_grapheme_category(self, codepoint, name: str):
        # 0 none, 1 L, 2 V, 3 T, 4 LV, 5 LVT.
        is_l = self._codepoint_in_any_range(codepoint, GRAPHEME_HANGUL_L_RANGES, f"{name}_is_l")
        is_v = self._codepoint_in_any_range(codepoint, GRAPHEME_HANGUL_V_RANGES, f"{name}_is_v")
        is_t = self._codepoint_in_any_range(codepoint, GRAPHEME_HANGUL_T_RANGES, f"{name}_is_t")
        is_syllable = self._codepoint_in_range(codepoint, 0xAC00, 0xD7A3, f"{name}_syllable")
        syllable_offset = self._builder.sub(codepoint, ll.Constant(self._int64, 0xAC00), name=f"{name}_syllable_offset")
        trailing_index = self._builder.urem(syllable_offset, ll.Constant(self._int64, 28), name=f"{name}_trailing_index")
        has_trailing = self._builder.icmp_unsigned("!=", trailing_index, ll.Constant(self._int64, 0), name=f"{name}_has_trailing")
        is_lv = self._builder.and_(is_syllable, self._builder.not_(has_trailing, name=f"{name}_no_trailing"), name=f"{name}_is_lv")
        is_lvt = self._builder.and_(is_syllable, has_trailing, name=f"{name}_is_lvt")
        category = ll.Constant(self._int64, 0)
        category = self._builder.select(is_l, ll.Constant(self._int64, 1), category, name=f"{name}_cat_l")
        category = self._builder.select(is_v, ll.Constant(self._int64, 2), category, name=f"{name}_cat_v")
        category = self._builder.select(is_t, ll.Constant(self._int64, 3), category, name=f"{name}_cat_t")
        category = self._builder.select(is_lv, ll.Constant(self._int64, 4), category, name=f"{name}_cat_lv")
        return self._builder.select(is_lvt, ll.Constant(self._int64, 5), category, name=f"{name}_cat")

    def _hangul_no_break(self, previous, current, name: str):
        prev_l = self._builder.icmp_unsigned("==", previous, ll.Constant(self._int64, 1), name=f"{name}_prev_l")
        prev_v = self._builder.icmp_unsigned("==", previous, ll.Constant(self._int64, 2), name=f"{name}_prev_v")
        prev_t = self._builder.icmp_unsigned("==", previous, ll.Constant(self._int64, 3), name=f"{name}_prev_t")
        prev_lv = self._builder.icmp_unsigned("==", previous, ll.Constant(self._int64, 4), name=f"{name}_prev_lv")
        prev_lvt = self._builder.icmp_unsigned("==", previous, ll.Constant(self._int64, 5), name=f"{name}_prev_lvt")
        curr_l = self._builder.icmp_unsigned("==", current, ll.Constant(self._int64, 1), name=f"{name}_curr_l")
        curr_v = self._builder.icmp_unsigned("==", current, ll.Constant(self._int64, 2), name=f"{name}_curr_v")
        curr_t = self._builder.icmp_unsigned("==", current, ll.Constant(self._int64, 3), name=f"{name}_curr_t")
        curr_lv = self._builder.icmp_unsigned("==", current, ll.Constant(self._int64, 4), name=f"{name}_curr_lv")
        curr_lvt = self._builder.icmp_unsigned("==", current, ll.Constant(self._int64, 5), name=f"{name}_curr_lvt")
        curr_l_v_lv_lvt = self._builder.or_(curr_l, curr_v, name=f"{name}_curr_l_v")
        curr_l_v_lv_lvt = self._builder.or_(curr_l_v_lv_lvt, curr_lv, name=f"{name}_curr_l_v_lv")
        curr_l_v_lv_lvt = self._builder.or_(curr_l_v_lv_lvt, curr_lvt, name=f"{name}_curr_l_v_lv_lvt")
        l_rule = self._builder.and_(prev_l, curr_l_v_lv_lvt, name=f"{name}_l_rule")
        prev_lv_or_v = self._builder.or_(prev_lv, prev_v, name=f"{name}_prev_lv_or_v")
        curr_v_or_t = self._builder.or_(curr_v, curr_t, name=f"{name}_curr_v_or_t")
        lv_v_rule = self._builder.and_(prev_lv_or_v, curr_v_or_t, name=f"{name}_lv_v_rule")
        prev_lvt_or_t = self._builder.or_(prev_lvt, prev_t, name=f"{name}_prev_lvt_or_t")
        lvt_t_rule = self._builder.and_(prev_lvt_or_t, curr_t, name=f"{name}_lvt_t_rule")
        return self._builder.or_(self._builder.or_(l_rule, lv_v_rule, name=f"{name}_first"), lvt_t_rule, name=name)

    def _codepoint_in_range(self, codepoint, low: int, high: int, name: str):
        ge_low = self._builder.icmp_unsigned(">=", codepoint, ll.Constant(self._int64, low), name=f"{name}_ge")
        le_high = self._builder.icmp_unsigned("<=", codepoint, ll.Constant(self._int64, high), name=f"{name}_le")
        return self._builder.and_(ge_low, le_high, name=name)

    def _codepoint_in_any_range(self, codepoint, ranges, name: str):
        result = None
        for idx, (low, high, suffix) in enumerate(ranges):
            check = self._codepoint_in_range(codepoint, low, high, f"{name}_{suffix}")
            result = check if result is None else self._builder.or_(result, check, name=f"{name}_{idx}")
        return result if result is not None else ll.Constant(self._int1, 0)

    def _trap_if_str_range_invalid(self, start, stop, length, *, allow_equal_stop: bool, name: str) -> None:
        is_start_negative = self._builder.icmp_signed("<", start, ll.Constant(self._int64, 0), name=f"{name}_start_neg")
        is_stop_negative = self._builder.icmp_signed("<", stop, ll.Constant(self._int64, 0), name=f"{name}_stop_neg")
        is_reversed = self._builder.icmp_signed(">", start, stop, name=f"{name}_reversed")
        predicate = ">" if allow_equal_stop else ">="
        is_stop_oob = self._builder.icmp_signed(predicate, stop, length, name=f"{name}_stop_oob")
        invalid = self._builder.or_(is_start_negative, is_stop_negative, name=f"{name}_neg_invalid")
        invalid = self._builder.or_(invalid, is_reversed, name=f"{name}_order_invalid")
        invalid = self._builder.or_(invalid, is_stop_oob, name=f"{name}_invalid")
        self._trap_if_condition(invalid, name)

    def _trap_if_condition(self, cond, name: str) -> None:
        current = self._builder.block
        trap_block = current.function.append_basic_block(f"{name}_trap")
        ok_block = current.function.append_basic_block(f"{name}_ok")
        self._builder.cbranch(cond, trap_block, ok_block)
        self._builder.position_at_end(trap_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()
        self._builder.position_at_end(ok_block)

    def _emit_grounded_call(self, instr, grounded, args_raw: list) -> None:
        ll_args = []
        for arg in args_raw:
            if isinstance(arg, MirOperand):
                ll_args.append(self._get_operand(arg))
            elif isinstance(arg, MirVar):
                ll_args.append(self._get_operand(MirOperand(kind="var", value=arg)))
        if is_supported_inline_primitive(grounded):
            fn = self._define_inline_builtin(grounded)
        else:
            fn = self._llvm_module.get_global(grounded.c_symbol or grounded.name)
        if fn:
            result = self._builder.call(fn, ll_args, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)
            self._mark_unsigned(result, instr.dest.type)

    def _emit_llvm_function_call(self, instr, fn: ll.Function, args_raw: list) -> None:
        args = []
        mir_func = getattr(self, "_mir_function_cache", {}).get(fn.name)
        for idx, arg in enumerate(args_raw):
            target_type = fn.function_type.args[idx] if idx < len(fn.function_type.args) else None
            target_hir_type = None
            if mir_func is not None and idx < len(mir_func.params):
                target_hir_type = mir_func.params[idx].type
            if isinstance(arg, MirVar):
                value = self._get_operand(MirOperand(kind="var", value=arg))
                if self._call_arg_mixes_legacy_callable_value_with_clean_param(arg, target_type):
                    raise TypeError(
                        "legacy callable value cannot be passed to a clean callable parameter; "
                        "migrate the callable storage to clean ABI or reject this boundary during lowering"
                    )
                if isinstance(getattr(arg, "type", None), HirFuncType):
                    if not self._callable_value_uses_clean_abi(arg):
                        self._reject_legacy_callable_value_generation("direct callable argument")
                    if bool(getattr(arg, "_callable_env_owned", False)):
                        arg._callable_env_moved = True
                    else:
                        value = self._emit_callable_copy_value(
                            value,
                            arg.type,
                            clean=True,
                        )
                elif isinstance(getattr(arg, "type", None), HirListType):
                    value = self._retain_list_for_value_boundary(value, arg.type, arg)
                elif isinstance(getattr(arg, "type", None), HirDictType):
                    value = self._retain_dict_for_value_boundary(value, arg.type, arg)
                elif isinstance(getattr(arg, "type", None), HirSetType):
                    value = self._retain_set_for_value_boundary(value, arg.type, arg)
                elif isinstance(getattr(arg, "type", None), HirArrayType):
                    value = self._retain_array_for_value_boundary(
                        value,
                        arg.type,
                        arg,
                        callable_storage_abi=getattr(arg, "callable_storage_abi", None),
                    )
                elif isinstance(getattr(arg, "type", None), HirTupleType):
                    value = self._retain_tuple_for_value_boundary(value, arg.type, arg)
                elif is_variant_family_type(getattr(arg, "type", None)):
                    value = self._retain_variant_for_value_boundary(value, arg.type, arg)
            else:
                value = self._get_operand(arg)
            if target_type is not None:
                value = self._coerce_value_to_type(
                    value,
                    target_type,
                    target_unsigned=self._is_unsigned_type(target_hir_type),
                )
            args.append(value)
        if isinstance(fn.function_type.return_type, ll.VoidType):
            self._builder.call(fn, args)
        else:
            result = self._builder.call(fn, args, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)
            if isinstance(getattr(instr.dest, "type", None), HirFuncType):
                instr.dest._callable_env_owned = True
            elif isinstance(getattr(instr.dest, "type", None), HirListType):
                instr.dest._list_owned = True
            elif isinstance(getattr(instr.dest, "type", None), HirDictType):
                instr.dest._dict_owned = True
            elif isinstance(getattr(instr.dest, "type", None), HirSetType):
                instr.dest._set_owned = True
            elif isinstance(getattr(instr.dest, "type", None), HirTupleType):
                instr.dest._tuple_env_owned = True

    def _call_arg_mixes_legacy_callable_value_with_clean_param(self, arg: MirVar, target_type: ll.Type | None) -> bool:
        hir_type = getattr(arg, "type", None)
        if target_type is None or not isinstance(hir_type, HirFuncType):
            return False
        if self._callable_value_uses_clean_abi(arg):
            return False
        clean_type = self._llvm_clean_callable_type(hir_type)
        return str(target_type) == str(clean_type)

    def _emit_function_ptr_value(self, instr, args_raw: list) -> None:
        if not args_raw:
            raise TypeError("_function_ptr expects a HirFunction target")
        fn_name = args_raw[0]
        hir_func = args_raw[1] if len(args_raw) > 1 else None
        target_type = instr.dest.type
        if not isinstance(target_type, HirFuncType):
            raise TypeError("_function_ptr destination must be callable type")
        if not self._callable_value_uses_clean_abi(instr.dest):
            self._reject_legacy_callable_value_generation("function pointer value")
        thunk = self._callable_clean_thunk(fn_name, hir_func, target_type)
        callable_type = self._llvm_clean_callable_type(target_type)
        value = ll.Constant(callable_type, None)
        value = self._builder.insert_value(value, thunk, 0, name=f"{instr.dest.name.strip('%')}_code")
        value = self._builder.insert_value(value, ll.Constant(ll.PointerType(self._int8), None), 1, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, value)

    def _emit_closure_value(self, instr, args_raw: list) -> None:
        if len(args_raw) < 2:
            raise TypeError("_closure_value expects a function target and HirFunction metadata")
        fn_name = args_raw[0]
        hir_func = args_raw[1]
        if not isinstance(hir_func, HirFunction):
            raise TypeError("_closure_value expects HirFunction metadata")
        target_type = instr.dest.type
        if not isinstance(target_type, HirFuncType):
            raise TypeError("_closure_value destination must be callable type")
        if not self._callable_value_uses_clean_abi(instr.dest):
            self._reject_legacy_callable_value_generation("closure value")
        capture_sources = args_raw[2:]
        self._record_closure_capture_abi_metadata(hir_func, capture_sources)
        captured_values = [
            self._get_operand(MirOperand(kind="var", value=arg)) if isinstance(arg, MirVar) else self._get_operand(arg)
            for arg in capture_sources
        ]
        env_ptr = self._allocate_closure_env(hir_func, captured_values)
        thunk = self._callable_clean_thunk(fn_name, hir_func, target_type)
        callable_type = self._llvm_clean_callable_type(target_type)
        value = ll.Constant(callable_type, None)
        value = self._builder.insert_value(value, thunk, 0, name=f"{instr.dest.name.strip('%')}_code")
        value = self._builder.insert_value(value, env_ptr, 1, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, value)
        instr.dest._callable_env_owned = bool(captured_values)

    def _legacy_callable_thunk(self, fn_name: str, hir_func, func_type: HirFuncType) -> ll.Value:
        raise TypeError(
            "legacy callable thunk generation is disabled; "
            "migrate the source/storage to clean callable ABI or reject this boundary before codegen"
        )

    def _reject_legacy_callable_value_generation(self, context: str) -> None:
        raise TypeError(
            f"legacy callable value generation is disabled for {context}; "
            "migrate the destination/storage to clean callable ABI before codegen"
        )

    def _callable_clean_thunk(self, fn_name: str, hir_func, func_type: HirFuncType) -> ll.Value:
        return self._callable_clean_thunk_for_target(fn_name, hir_func, func_type)

    def _callable_clean_thunk_for_target(self, fn_name: str, hir_func, func_type: HirFuncType) -> ll.Value:
        type_key = abi_identity_hash(repr(func_type))
        capture_types = self._closure_capture_types(hir_func)
        capture_suffix = self._closure_capture_lifecycle_suffix(hir_func, capture_types) if capture_types else ""
        thunk_name = f"__cy_callable_clean_thunk_{fn_name}_{type_key:016x}{capture_suffix}"
        existing = self._func_cache.get(thunk_name)
        if existing is not None:
            return existing
        real_fn = self._func_cache.get(fn_name) or self._llvm_module.globals.get(fn_name)
        dispatch = self._callable_union_dispatch(hir_func, func_type)
        if dispatch is None and not isinstance(real_fn, ll.Function):
            raise NameError(f"Unknown function for function value: {fn_name}")
        thunk_type = self._llvm_clean_function_type(func_type)
        thunk = ll.Function(self._llvm_module, thunk_type, thunk_name)
        thunk.linkage = "internal"
        self._func_cache[thunk_name] = thunk

        saved_builder = self._builder
        block = thunk.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        env = thunk.args[0]
        env.name = "env"
        if dispatch is not None:
            self._emit_callable_union_dispatch_thunk(thunk, dispatch, func_type, hir_func)
            self._builder = saved_builder
            return thunk

        real_args = []
        user_arg_count = len(func_type.params)
        for idx, arg in enumerate(thunk.args[1:1 + user_arg_count]):
            if idx < len(real_fn.function_type.args):
                real_args.append(self._coerce_value_to_type(arg, real_fn.function_type.args[idx]))
        if capture_types:
            env_typed = self._builder.bitcast(env, ll.PointerType(self._closure_env_type(capture_types)), name="env_typed")
            zero = ll.Constant(self._int32, 0)
            by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
            for idx, capture_type in enumerate(capture_types):
                slot = self._builder.gep(env_typed, [zero, ll.Constant(self._int32, idx + 2)], name=f"capture_{idx}_ptr")
                param_idx = len(real_args)
                captured_decl = hir_func.captured_vars[idx] if idx < len(getattr(hir_func, "captured_vars", [])) else None
                target_arg_type = real_fn.function_type.args[param_idx] if param_idx < len(real_fn.function_type.args) else None
                captured = self._closure_capture_call_arg(
                    slot,
                    captured_decl,
                    capture_type,
                    target_arg_type,
                    by_ref_ids,
                    f"capture_{idx}",
                )
                if param_idx < len(real_fn.function_type.args):
                    captured = self._coerce_value_to_type(captured, real_fn.function_type.args[param_idx])
                real_args.append(captured)
        for arg in thunk.args[1 + user_arg_count:]:
            param_idx = len(real_args)
            if param_idx < len(real_fn.function_type.args):
                arg = self._coerce_value_to_type(arg, real_fn.function_type.args[param_idx])
            real_args.append(arg)
        if len(real_fn.function_type.args) == len(real_args) + 1:
            raise TypeError(
                f"clean callable thunk {thunk_name} cannot target legacy explicit exception ABI function {fn_name}"
            )
        elif len(real_fn.function_type.args) != len(real_args):
            raise TypeError(f"Cannot build callable thunk for {fn_name}: incompatible function ABI")

        result = self._builder.call(real_fn, real_args)
        if isinstance(thunk_type.return_type, ll.VoidType):
            self._builder.ret_void()
        else:
            result = self._adapt_callable_thunk_return(result, hir_func, func_type)
            self._builder.ret(self._coerce_value_to_type(result, thunk_type.return_type))
        self._builder = saved_builder
        return thunk

    def _adapt_callable_thunk_return(
        self,
        value: ll.Value,
        hir_func,
        func_type: HirFuncType,
    ) -> ll.Value:
        target_return = getattr(func_type, "return_type", None)
        source_return = getattr(hir_func, "return_type", None)
        variant_type = self._normalize_callable_thunk_variant_return(target_return)
        if variant_type is None or source_return is None:
            return value
        selected_index = self._variant_return_member_index(variant_type, source_return)
        if selected_index is None:
            return value
        variant_storage_abi = clean_callable_storage_abi_for_type(variant_type)
        member_storage_abis = self._variant_member_callable_storage_abis(
            variant_type,
            callable_storage_abi=variant_storage_abi,
        )
        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            callable_storage_abi=variant_storage_abi,
            member_callable_storage_abis=member_storage_abis,
        )
        if value.type == llvm_variant_type:
            return value
        slot = self._builder.alloca(llvm_variant_type, name="callable_thunk_variant_slot")
        tag_ptr = self._builder.gep(
            slot,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 0)],
            name="callable_thunk_variant_tag",
        )
        self._builder.store(ll.Constant(self._int64, selected_index), tag_ptr)
        data_ptr = self._builder.gep(
            slot,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name="callable_thunk_variant_data",
        )
        member_storage_abi = (
            member_storage_abis[selected_index]
            if member_storage_abis is not None and selected_index < len(member_storage_abis)
            else None
        )
        llvm_member_type = self._llvm_variant_member_value_type(
            variant_type.members[selected_index],
            callable_storage_abi=member_storage_abi,
        )
        if not isinstance(llvm_member_type, ll.VoidType):
            member_ptr = self._builder.bitcast(
                data_ptr,
                ll.PointerType(llvm_member_type),
                name="callable_thunk_variant_value",
            )
            self._builder.store(self._coerce_value_to_type(value, llvm_member_type), member_ptr)
        return self._builder.load(slot, name="callable_thunk_variant")

    def _normalize_callable_thunk_variant_return(self, hir_type) -> HirVariantType | None:
        if not is_variant_family_type(hir_type):
            return None
        return normalize_variant_family_type(hir_type, lambda typ: typ)

    def _variant_return_member_index(self, variant_type: HirVariantType, source_type) -> int | None:
        source_key = self._callable_thunk_return_type_key(source_type)
        for index, member_type in enumerate(variant_type.members):
            if self._callable_thunk_return_type_key(member_type) == source_key:
                return index
        return None

    def _callable_thunk_return_type_key(self, hir_type) -> str:
        if is_variant_family_type(hir_type):
            hir_type = normalize_variant_family_type(hir_type, lambda typ: typ)
        return repr(hir_type)

    def _zero_llvm_constant(self, typ: ll.Type) -> ll.Constant:
        if isinstance(typ, (ll.LiteralStructType, ll.ArrayType)):
            return ll.Constant(typ, None)
        if hasattr(typ, "pointee"):
            return ll.Constant(typ, None)
        if isinstance(typ, (ll.FloatType, ll.DoubleType)):
            return ll.Constant(typ, 0.0)
        return ll.Constant(typ, 0)

    def _closure_capture_call_arg(
        self,
        slot: ll.Value,
        captured_decl,
        capture_type: ll.Type,
        target_arg_type,
        by_ref_ids: set[int],
        name: str,
    ) -> ll.Value:
        if (
            captured_decl is not None
            and id(captured_decl) not in by_ref_ids
            and isinstance(captured_decl.resolved_type, HirUnresolvedType)
            and captured_decl.resolved_type.name in self._class_types
            and hasattr(target_arg_type, "pointee")
            and str(target_arg_type.pointee) == str(capture_type)
        ):
            return slot if slot.type == target_arg_type else self._builder.bitcast(slot, target_arg_type, name=f"{name}_addr")
        return self._builder.load(slot, name=name)

    def _callable_union_dispatch(self, hir_func, func_type: HirFuncType):
        if not isinstance(hir_func, HirFunction):
            return None
        if not any(isinstance(param, HirUnionType) for param in func_type.params):
            return None
        return getattr(hir_func, "_callable_union_dispatches", {}).get(repr(func_type))

    def _emit_callable_union_dispatch_thunk(self, thunk: ll.Function, dispatch, func_type: HirFuncType, hir_func) -> None:
        positions = tuple(dispatch.get("positions", ()))
        cases = list(dispatch.get("cases", ()))
        tags_by_position = {
            position: self._builder.extract_value(
                thunk.args[1 + position],
                0,
                name=f"callable_union_tag_{position}",
            )
            for position in positions
        }
        end_block = thunk.append_basic_block("callable_union_done")
        ret_type = thunk.function_type.return_type
        result_incomings = []
        current_block = self._builder.block

        for case_index, case in enumerate(cases):
            case_tags = tuple(case.get("tags", ()))
            if len(case_tags) != len(positions):
                raise TypeError("callable union dispatch case tag arity mismatch")
            call_block = thunk.append_basic_block(f"callable_union_case_{case_index}")
            next_block = thunk.append_basic_block(f"callable_union_next_{case_index}")
            self._builder.position_at_end(current_block)
            is_case = None
            for tag_index, (position, expected_tag) in enumerate(zip(positions, case_tags)):
                tag_matches = self._builder.icmp_signed(
                    "==",
                    tags_by_position[position],
                    ll.Constant(self._int64, int(expected_tag)),
                    name=f"callable_union_is_case_{case_index}_{tag_index}",
                )
                is_case = tag_matches if is_case is None else self._builder.and_(
                    is_case,
                    tag_matches,
                    name=f"callable_union_case_match_{case_index}_{tag_index}",
                )
            if is_case is None:
                is_case = ll.Constant(ll.IntType(1), 1)
            self._builder.cbranch(is_case, call_block, next_block)

            self._builder.position_at_end(call_block)
            result = self._emit_callable_union_case_call(thunk, case, func_type, hir_func, positions)
            case_end = self._builder.block
            if not case_end.is_terminated:
                self._builder.branch(end_block)
            if not isinstance(ret_type, ll.VoidType) and result is not None:
                result_incomings.append((self._coerce_value_to_type(result, ret_type), case_end))
            current_block = next_block

        self._builder.position_at_end(current_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()

        self._builder.position_at_end(end_block)
        if isinstance(ret_type, ll.VoidType):
            self._builder.ret_void()
        else:
            result_phi = self._builder.phi(ret_type, name="callable_union_result")
            for value, block in result_incomings:
                result_phi.add_incoming(value, block)
            self._builder.ret(result_phi)

    def _emit_callable_union_case_call(self, thunk: ll.Function, case, func_type: HirFuncType, hir_func, positions: tuple[int, ...]):
        target = case.get("function")
        target_name = getattr(target, "name", None)
        real_fn = self._func_cache.get(target_name) if target_name else None
        if not isinstance(real_fn, ll.Function):
            raise NameError(f"Unknown callable union case function: {target_name}")
        args = []
        user_arg_count = len(func_type.params)
        type_by_position = dict(zip(positions, case.get("types", ())))
        for idx, arg in enumerate(thunk.args[1:1 + user_arg_count]):
            param_type = func_type.params[idx]
            if isinstance(param_type, HirUnionType):
                arg = self._extract_callable_union_arg(arg, type_by_position[idx])
            if idx < len(real_fn.function_type.args):
                arg = self._coerce_callable_union_arg(arg, real_fn.function_type.args[idx])
            args.append(arg)
        capture_types = self._closure_capture_types(hir_func)
        if capture_types:
            env = thunk.args[0]
            env_typed = self._builder.bitcast(env, ll.PointerType(self._closure_env_type(capture_types)), name="callable_union_env_typed")
            zero = ll.Constant(self._int32, 0)
            by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
            for idx, _capture_type in enumerate(capture_types):
                slot = self._builder.gep(env_typed, [zero, ll.Constant(self._int32, idx + 2)], name=f"callable_union_capture_{idx}_ptr")
                param_idx = len(args)
                captured_decl = hir_func.captured_vars[idx] if idx < len(getattr(hir_func, "captured_vars", [])) else None
                target_arg_type = real_fn.function_type.args[param_idx] if param_idx < len(real_fn.function_type.args) else None
                captured = self._closure_capture_call_arg(
                    slot,
                    captured_decl,
                    capture_types[idx],
                    target_arg_type,
                    by_ref_ids,
                    f"callable_union_capture_{idx}",
                )
                if param_idx < len(real_fn.function_type.args):
                    captured = self._coerce_value_to_type(captured, real_fn.function_type.args[param_idx])
                args.append(captured)
        for arg in thunk.args[1 + user_arg_count:]:
            param_idx = len(args)
            if param_idx < len(real_fn.function_type.args):
                arg = self._coerce_value_to_type(arg, real_fn.function_type.args[param_idx])
            args.append(arg)
        return self._builder.call(real_fn, args)

    def _coerce_callable_union_arg(self, arg, target_type):
        if hasattr(target_type, "pointee") and not hasattr(arg.type, "pointee"):
            if str(arg.type) == str(target_type.pointee):
                slot = self._builder.alloca(arg.type, name="callable_union_class_arg")
                self._builder.store(arg, slot)
                return slot
        return self._coerce_value_to_type(arg, target_type)

    def _extract_callable_union_arg(self, variant_value, member_type):
        if isinstance(member_type, HirPrimitiveType) and member_type.kind == PrimitiveKind.NONETYPE:
            return ll.Constant(self._llvm_param_type(member_type), 0)
        llvm_member_type = self._llvm_type_for_callable_storage_abi(
            member_type,
            clean_callable_storage_abi_for_type(member_type),
        )
        data = self._builder.extract_value(variant_value, 1, name="callable_union_data")
        data_slot = self._builder.alloca(data.type, name="callable_union_data_slot")
        self._builder.store(data, data_slot)
        typed_ptr = self._builder.bitcast(data_slot, ll.PointerType(llvm_member_type), name="callable_union_arg_ptr")
        return self._builder.load(typed_ptr, name="callable_union_arg")

    def _record_closure_capture_abi_metadata(self, hir_func, capture_sources: list) -> None:
        if not isinstance(hir_func, HirFunction):
            return
        callable_abis: list[str | None] = []
        tuple_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_list_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_tuple_elem_callable_abis: list[tuple[tuple[str | None, ...] | None, ...] | None] = []
        tuple_elem_dict_value_callable_abis: list[tuple[str | None, ...] | None] = []
        callable_storage_abis: list[CallableStorageAbi | None] = []
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        captured_vars = list(getattr(hir_func, "captured_vars", []) or [])
        for index, source in enumerate(capture_sources):
            source_var = source if isinstance(source, MirVar) else None
            captured_decl = captured_vars[index] if index < len(captured_vars) else None
            storage_abi = getattr(source_var, "callable_storage_abi", None)
            if captured_decl is not None and id(captured_decl) in by_ref_ids:
                storage_abi = self._closure_by_ref_capture_storage_abi(source_var, storage_abi)
            meta = with_projected_callable_storage_fields({
                "callable_storage_abi": storage_abi,
                "callable_abi": getattr(source_var, "callable_abi", None),
                "tuple_elem_callable_abis": getattr(source_var, "tuple_elem_callable_abis", None),
                "tuple_elem_list_elem_callable_abis": getattr(source_var, "tuple_elem_list_elem_callable_abis", None),
                "tuple_elem_tuple_elem_callable_abis": getattr(source_var, "tuple_elem_tuple_elem_callable_abis", None),
                "tuple_elem_dict_value_callable_abis": getattr(source_var, "tuple_elem_dict_value_callable_abis", None),
            })
            callable_abis.append(meta.get("callable_abi"))
            tuple_elem_callable_abis.append(meta.get("tuple_elem_callable_abis"))
            tuple_elem_list_elem_callable_abis.append(meta.get("tuple_elem_list_elem_callable_abis"))
            tuple_elem_tuple_elem_callable_abis.append(meta.get("tuple_elem_tuple_elem_callable_abis"))
            tuple_elem_dict_value_callable_abis.append(meta.get("tuple_elem_dict_value_callable_abis"))
            callable_storage_abis.append(meta.get("callable_storage_abi"))
        hir_func._capture_callable_abis = tuple(callable_abis)
        hir_func._capture_tuple_elem_callable_abis = tuple(tuple_elem_callable_abis)
        hir_func._capture_tuple_elem_list_elem_callable_abis = tuple(tuple_elem_list_elem_callable_abis)
        hir_func._capture_tuple_elem_tuple_elem_callable_abis = tuple(tuple_elem_tuple_elem_callable_abis)
        hir_func._capture_tuple_elem_dict_value_callable_abis = tuple(tuple_elem_dict_value_callable_abis)
        hir_func._capture_callable_storage_abis = tuple(callable_storage_abis)

    def _closure_by_ref_capture_storage_abi(
        self,
        source_var: MirVar | None,
        source_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageAbi | None:
        if source_storage_abi is not None and source_storage_abi.kind == "ref":
            return source_storage_abi
        inner_storage_abi = getattr(source_var, "ref_inner_callable_storage_abi", None)
        if inner_storage_abi is None:
            return None
        return CallableStorageAbi.ref(inner_storage_abi)

    def _closure_capture_callable_abi(self, hir_func, index: int) -> str | None:
        abis = getattr(hir_func, "_capture_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_callable_abis(self, hir_func, index: int) -> tuple[str | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_list_elem_callable_abis(self, hir_func, index: int) -> tuple[str | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_list_elem_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_tuple_elem_callable_abis(
        self,
        hir_func,
        index: int,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_tuple_elem_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_dict_value_callable_abis(self, hir_func, index: int) -> tuple[str | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_dict_value_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_callable_storage_abi(self, hir_func, index: int) -> CallableStorageAbi | None:
        abis = getattr(hir_func, "_capture_callable_storage_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_lifecycle_suffix(self, hir_func, capture_types: list[ll.Type]) -> str:
        captured_vars = tuple(getattr(hir_func, "captured_vars", ()) or ())
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        storage_abis = tuple(
            abi.describe() if abi is not None else None
            for abi in (getattr(hir_func, "_capture_callable_storage_abis", ()) or ())
        )
        key = (
            tuple(str(capture_type) for capture_type in capture_types),
            tuple(id(captured) in by_ref_ids for captured in captured_vars),
            storage_abis,
            tuple(getattr(hir_func, "_capture_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_list_elem_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_tuple_elem_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_dict_value_callable_abis", ()) or ()),
        )
        return f"_{abi_identity_hash(repr(key)):016x}"

    def _closure_capture_types(self, hir_func) -> list[ll.Type]:
        if not isinstance(hir_func, HirFunction):
            return []
        types = []
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for index, captured in enumerate(getattr(hir_func, "captured_vars", [])):
            captured_type = captured.type_annotation or captured.resolved_type
            storage_abi = self._closure_capture_callable_storage_abi(hir_func, index)
            if id(captured) in by_ref_ids:
                ref_type = HirRefType(inner=captured_type)
                types.append(self._llvm_type_for_callable_storage_abi(
                    ref_type,
                    storage_abi if storage_abi is not None and storage_abi.kind == "ref" else None,
                ))
            elif isinstance(captured_type, HirFuncType) and (
                self._closure_capture_callable_abi(hir_func, index) == "clean"
                or (storage_abi is not None and storage_abi.kind == "callable")
            ):
                types.append(self._llvm_clean_callable_type(captured_type))
            elif isinstance(captured_type, HirTupleType):
                elem_abis = self._closure_capture_tuple_elem_callable_abis(hir_func, index)
                if elem_abis is not None or (storage_abi is not None and storage_abi.kind == "tuple"):
                    types.append(self._llvm_tuple_type_for_abi(
                        captured_type,
                        callable_storage_abi=storage_abi if storage_abi is not None and storage_abi.kind == "tuple" else None,
                        elem_callable_abis=elem_abis,
                        elem_tuple_elem_callable_abis=self._closure_capture_tuple_elem_tuple_elem_callable_abis(hir_func, index),
                    ))
                else:
                    types.append(self._llvm_type(captured_type))
            elif is_variant_family_type(captured_type):
                types.append(self._llvm_variant_type(
                    captured_type,
                    callable_storage_abi=storage_abi if storage_abi is not None and storage_abi.kind == "variant" else None,
                ))
            else:
                types.append(self._llvm_type(captured_type))
        return types

    def _closure_env_type(self, capture_types: list[ll.Type]) -> ll.Type:
        return ll.LiteralStructType([ll.PointerType(self._int8), ll.PointerType(self._int8), *capture_types])

    def _allocate_closure_env(self, hir_func: HirFunction, captured_values: list[ll.Value]) -> ll.Value:
        capture_types = self._closure_capture_types(hir_func)
        if not capture_types:
            return ll.Constant(ll.PointerType(self._int8), None)
        env_type = self._closure_env_type(capture_types)
        env_size = self._abi_sizeof(env_type)
        raw = self._builder.call(
            self._llvm_module.get_global("cy_alloc"),
            [ll.Constant(self._int64, env_size), ll.Constant(self._int64, 8)],
            name="closure_env_raw",
        )
        env = self._builder.bitcast(raw, ll.PointerType(env_type), name="closure_env")
        zero = ll.Constant(self._int32, 0)
        copy_slot = self._builder.gep(env, [zero, ll.Constant(self._int32, 0)], name="closure_copy_fn")
        copy_fn = self._closure_capture_copy_fn(hir_func, capture_types)
        copy_value = self._builder.bitcast(copy_fn, ll.PointerType(self._int8), name="closure_copy_fn_ptr")
        self._builder.store(copy_value, copy_slot)
        release_slot = self._builder.gep(env, [zero, ll.Constant(self._int32, 1)], name="closure_release_fn")
        release_fn = self._closure_capture_release_fn(hir_func, capture_types)
        if release_fn is None:
            release_value = ll.Constant(ll.PointerType(self._int8), None)
        else:
            release_value = self._builder.bitcast(release_fn, ll.PointerType(self._int8), name="closure_release_fn_ptr")
        self._builder.store(release_value, release_slot)
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for idx, value in enumerate(captured_values):
            slot = self._builder.gep(env, [zero, ll.Constant(self._int32, idx + 2)], name=f"closure_capture_{idx}")
            captured_decl = hir_func.captured_vars[idx] if idx < len(getattr(hir_func, "captured_vars", [])) else None
            if captured_decl is not None and id(captured_decl) not in by_ref_ids:
                value = self._closure_capture_store_value(
                    value,
                    captured_decl.resolved_type,
                    capture_types[idx],
                    callable_storage_abi=self._closure_capture_callable_storage_abi(hir_func, idx),
                    callable_abi=self._closure_capture_callable_abi(hir_func, idx),
                    tuple_elem_callable_abis=self._closure_capture_tuple_elem_callable_abis(hir_func, idx),
                    tuple_elem_list_elem_callable_abis=self._closure_capture_tuple_elem_list_elem_callable_abis(hir_func, idx),
                    tuple_elem_tuple_elem_callable_abis=self._closure_capture_tuple_elem_tuple_elem_callable_abis(hir_func, idx),
                    tuple_elem_dict_value_callable_abis=self._closure_capture_tuple_elem_dict_value_callable_abis(hir_func, idx),
                )
            self._builder.store(self._coerce_value_to_type(value, capture_types[idx]), slot)
        return raw

    def _closure_capture_store_value(
        self,
        value: ll.Value,
        hir_type,
        capture_type: ll.Type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        if isinstance(hir_type, HirFuncType):
            return self._emit_callable_copy_value(
                value,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
            and hasattr(value.type, "pointee")
            and str(value.type.pointee) == str(capture_type)
        ):
            return self._builder.load(value, name="closure_capture_class_value")
        if isinstance(hir_type, HirListType):
            return self._clone_list_with_retained_values(
                value,
                hir_type.inner,
                "closure_capture_list",
                callable_storage_abi=list_element_callable_storage_abi(callable_storage_abi),
            )
        if isinstance(hir_type, HirDictType):
            return self._emit_dict_copy_value(
                value,
                hir_type,
                "closure_capture_dict",
                callable_storage_abi=dict_value_callable_storage_abi(callable_storage_abi),
            )
        if isinstance(hir_type, HirSetType):
            return self._emit_set_copy_value(
                value,
                hir_type,
                "closure_capture_set",
                callable_storage_abi=set_element_callable_storage_abi(callable_storage_abi),
            )
        if isinstance(hir_type, HirTupleType):
            if hasattr(value.type, "pointee"):
                value = self._builder.load(value, name="closure_capture_tuple_value")
            return self._emit_closure_tuple_capture_copy(
                value,
                hir_type,
                "closure_capture_tuple",
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if is_variant_family_type(hir_type):
            if hasattr(value.type, "pointee"):
                value = self._builder.load(value, name="closure_capture_variant_value")
            return self._emit_variant_copy_value(
                value,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "variant" else None,
                ),
            )
        return value

    def _emit_callable_copy_value(
        self,
        callable_value: ll.Value,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> ll.Value:
        if not clean:
            self._reject_legacy_callable_value_generation("callable copy helper")
        if isinstance(callable_type, HirFuncType):
            callable_value = self._coerce_value_to_type(
                callable_value,
                self._llvm_clean_callable_type(callable_type),
            )
        env_ptr = self._builder.extract_value(callable_value, 1, name="callable_copy_env")
        is_null = self._builder.icmp_unsigned("==", env_ptr, ll.Constant(env_ptr.type, None), name="callable_copy_is_null")
        current = self._builder.block
        copy_block = current.function.append_basic_block("callable_copy")
        done = current.function.append_basic_block("callable_copy_done")
        self._builder.cbranch(is_null, done, copy_block)

        self._builder.position_at_end(copy_block)
        copied_env = self._emit_closure_env_copy(env_ptr, "callable_copy")
        self._builder.branch(done)
        copy_end = self._builder.block

        self._builder.position_at_end(done)
        phi = self._builder.phi(env_ptr.type, name="callable_copied_env")
        phi.add_incoming(env_ptr, current)
        phi.add_incoming(copied_env, copy_end)
        return self._builder.insert_value(callable_value, phi, 1, name="callable_copy_value")

    def _emit_indirect_function_call(self, instr, args_raw: list) -> None:
        func_type = instr.lhs.type
        if not isinstance(func_type, HirFuncType):
            raise TypeError("indirect function call requires callable type")
        if not self._callable_value_uses_clean_abi(instr.lhs.value):
            self._reject_legacy_callable_value_generation("indirect callable call")
        callable_value = self._get_operand(instr.lhs)
        callable_value = self._coerce_value_to_type(callable_value, self._llvm_clean_callable_type(func_type))
        fn_ptr = self._builder.extract_value(callable_value, 0, name="callable_code")
        env_ptr = self._builder.extract_value(callable_value, 1, name="callable_env")
        args = []
        pointee = getattr(fn_ptr.type, "pointee", None)
        arg_types = list(getattr(pointee, "args", [])) if isinstance(pointee, ll.FunctionType) else []
        args.append(env_ptr)
        for idx, arg in enumerate(args_raw):
            value = self._get_operand(MirOperand(kind="var", value=arg)) if isinstance(arg, MirVar) else self._get_operand(arg)
            arg_idx = idx + 1
            if arg_idx < len(arg_types):
                target_hir_type = func_type.params[idx] if idx < len(func_type.params) else None
                value = self._coerce_value_to_type(
                    value,
                    arg_types[arg_idx],
                    target_unsigned=self._is_unsigned_type(target_hir_type),
                )
            args.append(value)
        ret_type = getattr(pointee, "return_type", None)
        if isinstance(ret_type, ll.VoidType):
            self._builder.call(fn_ptr, args)
        else:
            result = self._builder.call(fn_ptr, args, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)
            if isinstance(getattr(instr.dest, "type", None), HirFuncType):
                instr.dest._callable_env_owned = True

    def _emit_callable_free(self, instr) -> None:
        if not self._callable_value_uses_clean_abi(instr.lhs.value if instr.lhs else None):
            self._reject_legacy_callable_value_generation("top-level callable free")
        callable_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        callable_type = meta.get("type") or getattr(instr.lhs, "type", None)
        self._emit_callable_free_value(
            callable_value,
            callable_type,
            clean=True,
        )

    def _emit_callable_copy(self, instr) -> None:
        clean = self._callable_value_uses_clean_abi(instr.lhs.value if instr.lhs else None) or self._callable_value_uses_clean_abi(instr.dest)
        if not clean:
            self._reject_legacy_callable_value_generation("top-level callable copy")
        callable_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        callable_type = meta.get("type") or getattr(instr.lhs, "type", None)
        copied = self._emit_callable_copy_value(
            callable_value,
            callable_type,
            clean=True,
        )
        self._bind_mir_var(instr.dest, copied)
        instr.dest._callable_env_owned = isinstance(callable_type, HirFuncType)

    def _emit_callable_free_value(self, callable_value: ll.Value, callable_type=None, *, clean: bool) -> None:
        if not clean:
            self._reject_legacy_callable_value_generation("callable free helper")
        if isinstance(callable_type, HirFuncType):
            callable_value = self._coerce_value_to_type(
                callable_value,
                self._llvm_clean_callable_type(callable_type),
            )
        env_ptr = self._builder.extract_value(callable_value, 1, name="callable_free_env")
        self._emit_closure_env_destroy(env_ptr, "callable_free")

    def _emit_closure_env_copy(self, env_ptr: ll.Value, name: str) -> ll.Value:
        header_type = ll.LiteralStructType([ll.PointerType(self._int8), ll.PointerType(self._int8)])
        header = self._builder.bitcast(env_ptr, ll.PointerType(header_type), name=f"{name}_copy_header")
        copy_slot = self._builder.gep(header, [ll.Constant(self._int32, 0), ll.Constant(self._int32, 0)], name=f"{name}_copy_slot")
        copy_raw = self._builder.load(copy_slot, name=f"{name}_copy_raw")
        copy_type = ll.FunctionType(ll.PointerType(self._int8), [ll.PointerType(self._int8)])
        copy_fn = self._builder.bitcast(copy_raw, ll.PointerType(copy_type), name=f"{name}_copy_fn")
        return self._builder.call(copy_fn, [env_ptr], name=f"{name}_env")

    def _emit_closure_env_destroy(self, env_ptr: ll.Value, name: str) -> None:
        is_null = self._builder.icmp_unsigned("==", env_ptr, ll.Constant(env_ptr.type, None), name="callable_free_is_null")
        current = self._builder.block
        done = current.function.append_basic_block(f"{name}_done")
        destroy_block = current.function.append_basic_block(name)
        self._builder.cbranch(is_null, done, destroy_block)

        self._builder.position_at_end(destroy_block)
        self._emit_closure_env_release_callback(env_ptr, name)
        self._builder.call(self._llvm_module.get_global("cy_dealloc"), [env_ptr])
        self._builder.branch(done)
        self._builder.position_at_end(done)

    def _emit_closure_env_release_callback(self, env_ptr: ll.Value, name: str) -> None:
        header_type = ll.LiteralStructType([ll.PointerType(self._int8), ll.PointerType(self._int8)])
        header = self._builder.bitcast(env_ptr, ll.PointerType(header_type), name=f"{name}_release_header")
        release_slot = self._builder.gep(header, [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)], name=f"{name}_release_slot")
        release_raw = self._builder.load(release_slot, name=f"{name}_release_raw")
        is_null = self._builder.icmp_unsigned("==", release_raw, ll.Constant(release_raw.type, None), name=f"{name}_release_is_null")
        current = self._builder.block
        call_block = current.function.append_basic_block(f"{name}_release_call")
        done = current.function.append_basic_block(f"{name}_release_done")
        self._builder.cbranch(is_null, done, call_block)

        self._builder.position_at_end(call_block)
        release_type = ll.FunctionType(self._void, [ll.PointerType(self._int8)])
        release_fn = self._builder.bitcast(release_raw, ll.PointerType(release_type), name=f"{name}_release_fn")
        self._builder.call(release_fn, [env_ptr])
        self._builder.branch(done)
        self._builder.position_at_end(done)

    def _closure_capture_release_fn(self, hir_func: HirFunction, capture_types: list[ll.Type]):
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        releasable_captures = [
            captured
            for captured in getattr(hir_func, "captured_vars", [])
            if id(captured) not in by_ref_ids and self._closure_capture_needs_release(captured.resolved_type)
        ]
        if not releasable_captures:
            return None
        releasable_ids = {id(captured) for captured in releasable_captures}
        fn_name = f"__cy_closure_release_{hir_func.name}{self._closure_capture_lifecycle_suffix(hir_func, capture_types)}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return existing
        fn_type = ll.FunctionType(self._void, [ll.PointerType(self._int8)])
        fn = ll.Function(self._llvm_module, fn_type, fn_name)
        fn.linkage = "internal"
        self._func_cache[fn_name] = fn

        saved_builder = self._builder
        block = fn.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        env_ptr = fn.args[0]
        env_ptr.name = "env"
        env_typed = self._builder.bitcast(env_ptr, ll.PointerType(self._closure_env_type(capture_types)), name="env_typed")
        zero = ll.Constant(self._int32, 0)
        for idx, captured_decl in enumerate(getattr(hir_func, "captured_vars", [])):
            if id(captured_decl) not in releasable_ids:
                continue
            slot = self._builder.gep(env_typed, [zero, ll.Constant(self._int32, idx + 2)], name="callable_capture_slot")
            self._emit_closure_capture_release_from_slot(
                slot,
                captured_decl.resolved_type,
                callable_storage_abi=self._closure_capture_callable_storage_abi(hir_func, idx),
                callable_abi=self._closure_capture_callable_abi(hir_func, idx),
                tuple_elem_callable_abis=self._closure_capture_tuple_elem_callable_abis(hir_func, idx),
                tuple_elem_list_elem_callable_abis=self._closure_capture_tuple_elem_list_elem_callable_abis(hir_func, idx),
                tuple_elem_tuple_elem_callable_abis=self._closure_capture_tuple_elem_tuple_elem_callable_abis(hir_func, idx),
                tuple_elem_dict_value_callable_abis=self._closure_capture_tuple_elem_dict_value_callable_abis(hir_func, idx),
            )
        if not self._builder.block.is_terminated:
            self._builder.ret_void()
        self._builder = saved_builder
        return fn

    def _closure_capture_needs_release(self, hir_type) -> bool:
        if isinstance(hir_type, HirFuncType):
            return True
        if isinstance(hir_type, (HirListType, HirDictType, HirSetType)):
            return True
        if is_variant_family_type(hir_type):
            return self._variant_member_type_needs_cleanup(hir_type)
        if isinstance(hir_type, HirTupleType):
            return any(self._closure_capture_needs_release(element) for element in hir_type.elements)
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return self._class_destructor_function(hir_type.name) is not None
        return False

    def _emit_closure_capture_release_from_slot(
        self,
        slot: ll.Value,
        hir_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None:
        if isinstance(hir_type, HirFuncType):
            captured = self._builder.load(slot, name="callable_capture_value")
            self._emit_callable_free_value(
                captured,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
            return
        if isinstance(hir_type, HirListType):
            captured = self._builder.load(slot, name="callable_capture_list")
            self._emit_container_free_value(
                captured,
                "list",
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "list" else None,
                elem_callable_abi=list_elem_callable_abi if isinstance(hir_type.inner, HirFuncType) else None,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis if isinstance(hir_type.inner, HirTupleType) else None,
            )
            return
        if isinstance(hir_type, HirDictType):
            captured = self._builder.load(slot, name="callable_capture_dict")
            self._emit_container_free_value(
                captured,
                "dict",
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "dict_value" else None,
                value_callable_abi=dict_value_callable_abi if isinstance(hir_type.value, HirFuncType) else None,
                value_tuple_elem_callable_abis=tuple_elem_callable_abis if isinstance(hir_type.value, HirTupleType) else None,
            )
            return
        if isinstance(hir_type, HirSetType):
            captured = self._builder.load(slot, name="callable_capture_set")
            self._emit_container_free_value(
                captured,
                "set",
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "set" else None,
            )
            return
        if is_variant_family_type(hir_type):
            self._emit_variant_destroy_for_ptr(
                slot,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "variant" else None,
                ),
            )
            return
        if isinstance(hir_type, HirTupleType):
            self._emit_closure_tuple_capture_release_from_slot(
                slot,
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            return
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            dtor = self._class_destructor_function(hir_type.name)
            if dtor is not None:
                self._builder.call(dtor, [slot])

    def _closure_capture_copy_fn(self, hir_func: HirFunction, capture_types: list[ll.Type]):
        fn_name = f"__cy_closure_copy_{hir_func.name}{self._closure_capture_lifecycle_suffix(hir_func, capture_types)}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return existing
        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(i8_ptr, [i8_ptr])
        fn = ll.Function(self._llvm_module, fn_type, fn_name)
        fn.linkage = "internal"
        self._func_cache[fn_name] = fn

        saved_builder = self._builder
        block = fn.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        env_ptr = fn.args[0]
        env_ptr.name = "env"
        env_type = self._closure_env_type(capture_types)
        size = self._abi_sizeof(env_type)
        raw = self._builder.call(
            self._llvm_module.get_global("cy_alloc"),
            [ll.Constant(self._int64, size), ll.Constant(self._int64, 8)],
            name="closure_env_copy_raw",
        )
        src = self._builder.bitcast(env_ptr, ll.PointerType(env_type), name="closure_env_copy_src")
        dst = self._builder.bitcast(raw, ll.PointerType(env_type), name="closure_env_copy_dst")
        zero = ll.Constant(self._int32, 0)
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for idx, captured_decl in enumerate(getattr(hir_func, "captured_vars", [])):
            slot = self._builder.gep(src, [zero, ll.Constant(self._int32, idx + 2)], name="closure_copy_src_slot")
            captured = self._builder.load(slot, name="closure_copy_capture")
            if id(captured_decl) not in by_ref_ids:
                captured = self._closure_capture_copy_value(
                    captured,
                    captured_decl.resolved_type,
                    callable_storage_abi=self._closure_capture_callable_storage_abi(hir_func, idx),
                    callable_abi=self._closure_capture_callable_abi(hir_func, idx),
                    tuple_elem_callable_abis=self._closure_capture_tuple_elem_callable_abis(hir_func, idx),
                    tuple_elem_list_elem_callable_abis=self._closure_capture_tuple_elem_list_elem_callable_abis(hir_func, idx),
                    tuple_elem_tuple_elem_callable_abis=self._closure_capture_tuple_elem_tuple_elem_callable_abis(hir_func, idx),
                    tuple_elem_dict_value_callable_abis=self._closure_capture_tuple_elem_dict_value_callable_abis(hir_func, idx),
                )
            dst_slot = self._builder.gep(dst, [zero, ll.Constant(self._int32, idx + 2)], name="closure_copy_dst_slot")
            self._builder.store(self._coerce_value_to_type(captured, capture_types[idx]), dst_slot)
        copy_slot = self._builder.gep(dst, [zero, ll.Constant(self._int32, 0)], name="closure_copy_copy_fn")
        self._builder.store(self._builder.bitcast(fn, i8_ptr, name="closure_copy_copy_fn_ptr"), copy_slot)
        release_slot = self._builder.gep(dst, [zero, ll.Constant(self._int32, 1)], name="closure_copy_release_fn")
        release_fn = self._closure_capture_release_fn(hir_func, capture_types)
        release_value = ll.Constant(i8_ptr, None) if release_fn is None else self._builder.bitcast(release_fn, i8_ptr, name="closure_copy_release_fn_ptr")
        self._builder.store(release_value, release_slot)
        self._builder.ret(raw)
        self._builder = saved_builder
        return fn

    def _closure_capture_copy_value(
        self,
        captured: ll.Value,
        hir_type,
        name: str = "closure_copy",
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> ll.Value:
        if isinstance(hir_type, HirFuncType):
            return self._emit_callable_copy_value(
                captured,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if isinstance(hir_type, HirListType):
            return self._clone_list_with_retained_values(
                captured,
                hir_type.inner,
                f"{name}_list",
                callable_storage_abi=list_element_callable_storage_abi(callable_storage_abi),
                elem_callable_abi=list_elem_callable_abi if isinstance(hir_type.inner, HirFuncType) else None,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis if isinstance(hir_type.inner, HirTupleType) else None,
            )
        if isinstance(hir_type, HirDictType):
            return self._emit_dict_copy_value(
                captured,
                hir_type,
                f"{name}_dict",
                callable_storage_abi=dict_value_callable_storage_abi(callable_storage_abi),
                value_callable_abi=dict_value_callable_abi if isinstance(hir_type.value, HirFuncType) else None,
                value_tuple_elem_callable_abis=tuple_elem_callable_abis if isinstance(hir_type.value, HirTupleType) else None,
            )
        if isinstance(hir_type, HirSetType):
            return self._emit_set_copy_value(
                captured,
                hir_type,
                f"{name}_set",
                callable_storage_abi=set_element_callable_storage_abi(callable_storage_abi),
            )
        if isinstance(hir_type, HirTupleType):
            return self._emit_closure_tuple_capture_copy(
                captured,
                hir_type,
                f"{name}_tuple",
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if is_variant_family_type(hir_type):
            return self._emit_variant_copy_value(
                captured,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "variant" else None,
                ),
            )
        return captured

    def _emit_closure_tuple_capture_copy(
        self,
        tuple_value: ll.Value,
        tuple_type: HirTupleType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        copied = tuple_value
        for index, element_type in enumerate(tuple_type.elements):
            elem_meta = tuple_child_callable_storage_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=elem_callable_abis,
                elem_list_elem_callable_abis=elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=elem_dict_value_callable_abis,
            )
            if not self._closure_capture_needs_release(element_type):
                continue
            element = self._builder.extract_value(copied, index, name=f"{name}_elem")
            retained = self._closure_capture_copy_value(
                element,
                element_type,
                f"{name}_elem_{index}",
                callable_storage_abi=elem_meta.get("callable_storage_abi"),
                callable_abi=elem_meta.get("callable_abi"),
                list_elem_callable_abi=elem_meta.get("list_elem_callable_abi"),
                tuple_elem_callable_abis=elem_meta.get("tuple_elem_callable_abis"),
                dict_value_callable_abi=elem_meta.get("dict_value_callable_abi"),
            )
            copied = self._builder.insert_value(copied, retained, index, name=f"{name}_value")
        return copied

    def _emit_closure_tuple_capture_release_from_slot(
        self,
        tuple_ptr: ll.Value,
        tuple_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None:
        for index, element_type in reversed(list(enumerate(tuple_type.elements))):
            elem_meta = tuple_child_callable_storage_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=elem_callable_abis,
                elem_list_elem_callable_abis=elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=elem_dict_value_callable_abis,
            )
            if not self._closure_capture_needs_release(element_type):
                continue
            elem_ptr = self._builder.gep(
                tuple_ptr,
                [ll.Constant(self._int32, 0), ll.Constant(self._int32, index)],
                name="closure_tuple_capture_elem",
            )
            self._emit_closure_capture_release_from_slot(
                elem_ptr,
                element_type,
                callable_storage_abi=elem_meta.get("callable_storage_abi"),
                callable_abi=elem_meta.get("callable_abi"),
                list_elem_callable_abi=elem_meta.get("list_elem_callable_abi"),
                tuple_elem_callable_abis=elem_meta.get("tuple_elem_callable_abis"),
                dict_value_callable_abi=elem_meta.get("dict_value_callable_abi"),
            )
