"""Emit LLVM IR for UTF-8 decoding and Unicode grapheme string operations."""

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
    """Encapsulate LLVM call emission for dispatch_and_strings."""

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
        _ = self._cbranch(cond, trap_block, ok_block)
        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()
        self._position_at_end(ok_block)
