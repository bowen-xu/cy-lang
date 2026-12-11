"""Emit LLVM IR for UTF-8 decoding and byte boundary validation."""

from __future__ import annotations

from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike

__all__: list[str] = ["CallCodegenUtf8OperationsMixin"]


class CallCodegenUtf8OperationsMixin:
    """Encapsulate UTF-8 codepoint decoding and validation."""

    def _decode_utf8_codepoint(
        self: CallCodegenHost,
        ptr: ContainerIRValueLike,
        index: ContainerIRValueLike,
        length: ContainerIRValueLike,
        name: str,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]:
        """Decode a UTF-8 codepoint and byte width at a bounds-checked position."""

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
