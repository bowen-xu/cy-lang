"""生成 UTF-8 解码与 Unicode grapheme string 运算的 LLVM IR。"""

from __future__ import annotations

from collections.abc import Sequence

from cyc.codegen.call_codegen_contracts import (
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
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike

__all__: list[str] = ["CallCodegenUnicodeOperationsMixin"]


class CallCodegenUnicodeOperationsMixin:
    """封装 dispatch_and_strings 相关的 LLVM 调用生成。"""

    def _decode_utf8_codepoint(
        self: CallCodegenHost,
        ptr: ContainerIRValueLike,
        index: ContainerIRValueLike,
        length: ContainerIRValueLike,
        name: str,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]:
        """解码一个已范围检查位置上的 UTF-8 codepoint 与 byte width。"""

        first = self._load_str_byte_i64(ptr, index, f"{name}_b0")
        is_ascii = self._icmp_unsigned(
            "<", first, self._const_i64(0x80), name=f"{name}_is_ascii"
        )
        is_two = self._byte_in_range(first, 0xC2, 0xDF, f"{name}_is_two")
        is_three = self._byte_in_range(first, 0xE0, 0xEF, f"{name}_is_three")
        is_four = self._byte_in_range(first, 0xF0, 0xF4, f"{name}_is_four")
        has_known_width = self._or_(is_ascii, is_two, name=f"{name}_known_12")
        has_known_width = self._or_(has_known_width, is_three, name=f"{name}_known_123")
        has_known_width = self._or_(has_known_width, is_four, name=f"{name}_known")
        self._trap_if_condition(
            self._not_(has_known_width, name=f"{name}_bad_lead"), name
        )

        one = self._const_i64(1)
        width = self._select(
            is_ascii, one, self._const_i64(4), name=f"{name}_width_init"
        )
        width = self._select(
            is_two, self._const_i64(2), width, name=f"{name}_width_two"
        )
        width = self._select(is_three, self._const_i64(3), width, name=f"{name}_width")
        stop = self._add(index, width, name=f"{name}_stop")
        truncated = self._icmp_signed(">", stop, length, name=f"{name}_truncated")
        self._trap_if_condition(truncated, f"{name}_truncated")

        i1 = self._add(index, one, name=f"{name}_i1_raw")
        i2 = self._add(index, self._const_i64(2), name=f"{name}_i2_raw")
        i3 = self._add(index, self._const_i64(3), name=f"{name}_i3_raw")
        needs_b1 = self._not_(is_ascii, name=f"{name}_needs_b1")
        needs_b2 = self._or_(is_three, is_four, name=f"{name}_needs_b2")
        b1_index = self._select(needs_b1, i1, index, name=f"{name}_i1")
        b2_index = self._select(needs_b2, i2, index, name=f"{name}_i2")
        b3_index = self._select(is_four, i3, index, name=f"{name}_i3")
        b1 = self._load_str_byte_i64(ptr, b1_index, f"{name}_b1")
        b2 = self._load_str_byte_i64(ptr, b2_index, f"{name}_b2")
        b3 = self._load_str_byte_i64(ptr, b3_index, f"{name}_b3")

        cont1_ok = self._or_(
            is_ascii,
            self._is_utf8_continuation(b1, f"{name}_cont1"),
            name=f"{name}_cont1_ok",
        )
        cont2_ok = self._or_(
            self._not_(needs_b2, name=f"{name}_no_b2"),
            self._is_utf8_continuation(b2, f"{name}_cont2"),
            name=f"{name}_cont2_ok",
        )
        cont3_ok = self._or_(
            self._not_(is_four, name=f"{name}_no_b3"),
            self._is_utf8_continuation(b3, f"{name}_cont3"),
            name=f"{name}_cont3_ok",
        )
        continuation_ok = self._and_(cont1_ok, cont2_ok, name=f"{name}_cont12_ok")
        continuation_ok = self._and_(continuation_ok, cont3_ok, name=f"{name}_cont_ok")

        special_ok = self._utf8_special_range_ok(
            first, b1, is_ascii, is_two, is_three, is_four, name
        )
        valid = self._and_(continuation_ok, special_ok, name=f"{name}_valid")
        self._trap_if_condition(
            self._not_(valid, name=f"{name}_invalid_utf8"), f"{name}_invalid"
        )

        cp_two = self._or_(
            self._shl(
                self._and_(first, self._const_i64(0x1F), name=f"{name}_two_hi"),
                self._const_i64(6),
                name=f"{name}_two_shift",
            ),
            self._and_(b1, self._const_i64(0x3F), name=f"{name}_two_lo"),
            name=f"{name}_cp_two",
        )
        cp_three = self._or_(
            self._shl(
                self._and_(first, self._const_i64(0x0F), name=f"{name}_three_hi"),
                self._const_i64(12),
                name=f"{name}_three_shift_hi",
            ),
            self._shl(
                self._and_(b1, self._const_i64(0x3F), name=f"{name}_three_mid"),
                self._const_i64(6),
                name=f"{name}_three_shift_mid",
            ),
            name=f"{name}_cp_three_hi",
        )
        cp_three = self._or_(
            cp_three,
            self._and_(b2, self._const_i64(0x3F), name=f"{name}_three_lo"),
            name=f"{name}_cp_three",
        )
        cp_four = self._or_(
            self._shl(
                self._and_(first, self._const_i64(0x07), name=f"{name}_four_hi"),
                self._const_i64(18),
                name=f"{name}_four_shift_hi",
            ),
            self._shl(
                self._and_(b1, self._const_i64(0x3F), name=f"{name}_four_mid1"),
                self._const_i64(12),
                name=f"{name}_four_shift_mid1",
            ),
            name=f"{name}_cp_four_hi",
        )
        cp_four = self._or_(
            cp_four,
            self._shl(
                self._and_(b2, self._const_i64(0x3F), name=f"{name}_four_mid2"),
                self._const_i64(6),
                name=f"{name}_four_shift_mid2",
            ),
            name=f"{name}_cp_four_mid",
        )
        cp_four = self._or_(
            cp_four,
            self._and_(b3, self._const_i64(0x3F), name=f"{name}_four_lo"),
            name=f"{name}_cp_four",
        )

        codepoint = self._select(is_ascii, first, cp_four, name=f"{name}_cp_init")
        codepoint = self._select(is_two, cp_two, codepoint, name=f"{name}_cp_2")
        codepoint = self._select(is_three, cp_three, codepoint, name=f"{name}_cp")
        return codepoint, width

    def _load_str_byte_i64(
        self: CallCodegenHost,
        ptr: ContainerIRValueLike,
        index: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        byte_ptr = self._gep(ptr, [index], name=f"{name}_ptr")
        byte = self._load(byte_ptr, name=name)
        return self._zext(byte, self._int64, name=f"{name}_i64")

    def _byte_in_range(
        self: CallCodegenHost,
        value: ContainerIRValueLike,
        low: int,
        high: int,
        name: str,
    ) -> ContainerIRValueLike:
        ge_low = self._icmp_unsigned(
            ">=", value, self._const_i64(low), name=f"{name}_ge"
        )
        le_high = self._icmp_unsigned(
            "<=", value, self._const_i64(high), name=f"{name}_le"
        )
        return self._and_(ge_low, le_high, name=name)

    def _is_utf8_continuation(
        self: CallCodegenHost,
        value: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._byte_in_range(value, 0x80, 0xBF, name)

    def _utf8_special_range_ok(
        self: CallCodegenHost,
        first: ContainerIRValueLike,
        second: ContainerIRValueLike,
        is_ascii: ContainerIRValueLike,
        is_two: ContainerIRValueLike,
        is_three: ContainerIRValueLike,
        is_four: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        first_e0 = self._icmp_unsigned(
            "==", first, self._const_i64(0xE0), name=f"{name}_is_e0"
        )
        first_ed = self._icmp_unsigned(
            "==", first, self._const_i64(0xED), name=f"{name}_is_ed"
        )
        first_f0 = self._icmp_unsigned(
            "==", first, self._const_i64(0xF0), name=f"{name}_is_f0"
        )
        first_f4 = self._icmp_unsigned(
            "==", first, self._const_i64(0xF4), name=f"{name}_is_f4"
        )

        e0_ok = self._byte_in_range(second, 0xA0, 0xBF, f"{name}_e0_second")
        ed_ok = self._byte_in_range(second, 0x80, 0x9F, f"{name}_ed_second")
        f0_ok = self._byte_in_range(second, 0x90, 0xBF, f"{name}_f0_second")
        f4_ok = self._byte_in_range(second, 0x80, 0x8F, f"{name}_f4_second")

        three_default = self._not_(
            self._or_(first_e0, first_ed, name=f"{name}_three_special"),
            name=f"{name}_three_default",
        )
        three_ok = self._or_(
            three_default,
            self._or_(
                self._and_(first_e0, e0_ok, name=f"{name}_e0_ok"),
                self._and_(first_ed, ed_ok, name=f"{name}_ed_ok"),
                name=f"{name}_three_special_ok",
            ),
            name=f"{name}_three_ok",
        )

        four_default = self._not_(
            self._or_(first_f0, first_f4, name=f"{name}_four_special"),
            name=f"{name}_four_default",
        )
        four_ok = self._or_(
            four_default,
            self._or_(
                self._and_(first_f0, f0_ok, name=f"{name}_f0_ok"),
                self._and_(first_f4, f4_ok, name=f"{name}_f4_ok"),
                name=f"{name}_four_special_ok",
            ),
            name=f"{name}_four_ok",
        )

        ascii_or_two = self._or_(is_ascii, is_two, name=f"{name}_simple_width_ok")
        special_ok = self._or_(
            ascii_or_two,
            self._and_(is_three, three_ok, name=f"{name}_three_width_ok"),
            name=f"{name}_up_to_three_ok",
        )
        return self._or_(
            special_ok,
            self._and_(is_four, four_ok, name=f"{name}_four_width_ok"),
            name=f"{name}_special_ok",
        )

    def _is_grapheme_extend_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(codepoint, GRAPHEME_EXTEND_RANGES, name)

    def _is_regional_indicator_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(
            codepoint, GRAPHEME_REGIONAL_INDICATOR_RANGES, name
        )

    def _is_grapheme_control_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(codepoint, GRAPHEME_CONTROL_RANGES, name)

    def _is_grapheme_cr_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(codepoint, GRAPHEME_CR_RANGES, name)

    def _is_grapheme_lf_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(codepoint, GRAPHEME_LF_RANGES, name)

    def _is_extended_pictographic_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(
            codepoint, EXTENDED_PICTOGRAPHIC_RANGES, name
        )

    def _is_grapheme_prepend_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(codepoint, GRAPHEME_PREPEND_RANGES, name)

    def _is_grapheme_zwj_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(codepoint, GRAPHEME_ZWJ_RANGES, name)

    def _is_grapheme_incb_consonant_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(
            codepoint, GRAPHEME_INCB_CONSONANT_RANGES, name
        )

    def _is_grapheme_incb_extend_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(
            codepoint, GRAPHEME_INCB_EXTEND_RANGES, name
        )

    def _is_grapheme_incb_linker_codepoint(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        return self._codepoint_in_any_range(
            codepoint, GRAPHEME_INCB_LINKER_RANGES, name
        )

    def _next_grapheme_incb_state(
        self: CallCodegenHost,
        previous: ContainerIRValueLike,
        is_consonant: ContainerIRValueLike,
        is_extend: ContainerIRValueLike,
        is_linker: ContainerIRValueLike,
        starts_cluster: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        # 0 none, 1 current cluster has trailing InCB consonant, 2 has consonant + linker.
        prev_ready = self._icmp_unsigned(
            "==", previous, self._const_i64(1), name=f"{name}_prev_ready"
        )
        prev_linker = self._icmp_unsigned(
            "==", previous, self._const_i64(2), name=f"{name}_prev_linker"
        )
        keep = self._and_(
            self._or_(prev_ready, prev_linker, name=f"{name}_prev_has_incb"),
            is_extend,
            name=f"{name}_keep",
        )
        can_mark_linker = self._or_(
            prev_ready, prev_linker, name=f"{name}_can_mark_linker"
        )
        mark_linker = self._and_(can_mark_linker, is_linker, name=f"{name}_mark_linker")
        next_state = self._const_i64(0)
        next_state = self._select(
            keep, previous, next_state, name=f"{name}_keep_select"
        )
        next_state = self._select(
            is_consonant, self._const_i64(1), next_state, name=f"{name}_consonant"
        )
        next_state = self._select(
            mark_linker, self._const_i64(2), next_state, name=f"{name}_linker"
        )
        return self._select(
            starts_cluster,
            self._select(
                is_consonant,
                self._const_i64(1),
                self._const_i64(0),
                name=f"{name}_new_cluster",
            ),
            next_state,
            name=name,
        )

    def _hangul_grapheme_category(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        # 0 none, 1 L, 2 V, 3 T, 4 LV, 5 LVT.
        is_l = self._codepoint_in_any_range(
            codepoint, GRAPHEME_HANGUL_L_RANGES, f"{name}_is_l"
        )
        is_v = self._codepoint_in_any_range(
            codepoint, GRAPHEME_HANGUL_V_RANGES, f"{name}_is_v"
        )
        is_t = self._codepoint_in_any_range(
            codepoint, GRAPHEME_HANGUL_T_RANGES, f"{name}_is_t"
        )
        is_syllable = self._codepoint_in_range(
            codepoint, 0xAC00, 0xD7A3, f"{name}_syllable"
        )
        syllable_offset = self._sub(
            codepoint, self._const_i64(0xAC00), name=f"{name}_syllable_offset"
        )
        trailing_index = self._urem(
            syllable_offset, self._const_i64(28), name=f"{name}_trailing_index"
        )
        has_trailing = self._icmp_unsigned(
            "!=", trailing_index, self._const_i64(0), name=f"{name}_has_trailing"
        )
        is_lv = self._and_(
            is_syllable,
            self._not_(has_trailing, name=f"{name}_no_trailing"),
            name=f"{name}_is_lv",
        )
        is_lvt = self._and_(is_syllable, has_trailing, name=f"{name}_is_lvt")
        category = self._const_i64(0)
        category = self._select(
            is_l, self._const_i64(1), category, name=f"{name}_cat_l"
        )
        category = self._select(
            is_v, self._const_i64(2), category, name=f"{name}_cat_v"
        )
        category = self._select(
            is_t, self._const_i64(3), category, name=f"{name}_cat_t"
        )
        category = self._select(
            is_lv, self._const_i64(4), category, name=f"{name}_cat_lv"
        )
        return self._select(is_lvt, self._const_i64(5), category, name=f"{name}_cat")

    def _hangul_no_break(
        self: CallCodegenHost,
        previous: ContainerIRValueLike,
        current: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        prev_l = self._icmp_unsigned(
            "==", previous, self._const_i64(1), name=f"{name}_prev_l"
        )
        prev_v = self._icmp_unsigned(
            "==", previous, self._const_i64(2), name=f"{name}_prev_v"
        )
        prev_t = self._icmp_unsigned(
            "==", previous, self._const_i64(3), name=f"{name}_prev_t"
        )
        prev_lv = self._icmp_unsigned(
            "==", previous, self._const_i64(4), name=f"{name}_prev_lv"
        )
        prev_lvt = self._icmp_unsigned(
            "==", previous, self._const_i64(5), name=f"{name}_prev_lvt"
        )
        curr_l = self._icmp_unsigned(
            "==", current, self._const_i64(1), name=f"{name}_curr_l"
        )
        curr_v = self._icmp_unsigned(
            "==", current, self._const_i64(2), name=f"{name}_curr_v"
        )
        curr_t = self._icmp_unsigned(
            "==", current, self._const_i64(3), name=f"{name}_curr_t"
        )
        curr_lv = self._icmp_unsigned(
            "==", current, self._const_i64(4), name=f"{name}_curr_lv"
        )
        curr_lvt = self._icmp_unsigned(
            "==", current, self._const_i64(5), name=f"{name}_curr_lvt"
        )
        curr_l_v_lv_lvt = self._or_(curr_l, curr_v, name=f"{name}_curr_l_v")
        curr_l_v_lv_lvt = self._or_(
            curr_l_v_lv_lvt, curr_lv, name=f"{name}_curr_l_v_lv"
        )
        curr_l_v_lv_lvt = self._or_(
            curr_l_v_lv_lvt, curr_lvt, name=f"{name}_curr_l_v_lv_lvt"
        )
        l_rule = self._and_(prev_l, curr_l_v_lv_lvt, name=f"{name}_l_rule")
        prev_lv_or_v = self._or_(prev_lv, prev_v, name=f"{name}_prev_lv_or_v")
        curr_v_or_t = self._or_(curr_v, curr_t, name=f"{name}_curr_v_or_t")
        lv_v_rule = self._and_(prev_lv_or_v, curr_v_or_t, name=f"{name}_lv_v_rule")
        prev_lvt_or_t = self._or_(prev_lvt, prev_t, name=f"{name}_prev_lvt_or_t")
        lvt_t_rule = self._and_(prev_lvt_or_t, curr_t, name=f"{name}_lvt_t_rule")
        return self._or_(
            self._or_(l_rule, lv_v_rule, name=f"{name}_first"), lvt_t_rule, name=name
        )

    def _codepoint_in_range(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        low: int,
        high: int,
        name: str,
    ) -> ContainerIRValueLike:
        ge_low = self._icmp_unsigned(
            ">=", codepoint, self._const_i64(low), name=f"{name}_ge"
        )
        le_high = self._icmp_unsigned(
            "<=", codepoint, self._const_i64(high), name=f"{name}_le"
        )
        return self._and_(ge_low, le_high, name=name)

    def _codepoint_in_any_range(
        self: CallCodegenHost,
        codepoint: ContainerIRValueLike,
        ranges: Sequence[tuple[int, int, str]],
        name: str,
    ) -> ContainerIRValueLike:
        result = None
        for idx, (low, high, suffix) in enumerate(ranges):
            check = self._codepoint_in_range(codepoint, low, high, f"{name}_{suffix}")
            result = (
                check
                if result is None
                else self._or_(result, check, name=f"{name}_{idx}")
            )
        return result if result is not None else self._const_i1(0)

    def _trap_if_str_range_invalid(
        self: CallCodegenHost,
        start: ContainerIRValueLike,
        stop: ContainerIRValueLike,
        length: ContainerIRValueLike,
        *,
        allow_equal_stop: bool,
        name: str,
    ) -> None:
        is_start_negative = self._icmp_signed(
            "<", start, self._const_i64(0), name=f"{name}_start_neg"
        )
        is_stop_negative = self._icmp_signed(
            "<", stop, self._const_i64(0), name=f"{name}_stop_neg"
        )
        is_reversed = self._icmp_signed(">", start, stop, name=f"{name}_reversed")
        predicate = ">" if allow_equal_stop else ">="
        is_stop_oob = self._icmp_signed(
            predicate, stop, length, name=f"{name}_stop_oob"
        )
        invalid = self._or_(
            is_start_negative, is_stop_negative, name=f"{name}_neg_invalid"
        )
        invalid = self._or_(invalid, is_reversed, name=f"{name}_order_invalid")
        invalid = self._or_(invalid, is_stop_oob, name=f"{name}_invalid")
        self._trap_if_condition(invalid, name)

    def _trap_if_condition(
        self: CallCodegenHost,
        cond: ContainerIRValueLike,
        name: str,
    ) -> None:
        current_func = self._current_function()
        trap_block = self._append_basic_block(current_func, f"{name}_trap")
        ok_block = self._append_basic_block(current_func, f"{name}_ok")
        self._cbranch(cond, trap_block, ok_block)
        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        self._unreachable()
        self._position_at_end(ok_block)
