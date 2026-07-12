"""Native IR provider 的 arithmetic_and_casts capability 分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.native_ir_provider import (
    _NativeIRCatchClause,
    ctypes,
)

class _NativeIrProviderArithmeticAndCasts01:
    """封装 arithmetic_and_casts 相关的 native provider 适配。"""

    def _builder_binary(self, native_function, builder, lhs, rhs, name: str = ""):
        return self._call_handle(
            native_function,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_add(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_add, builder, lhs, rhs, name)

    def builder_sub(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_sub, builder, lhs, rhs, name)

    def builder_mul(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_mul, builder, lhs, rhs, name)

    def builder_fadd(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fadd, builder, lhs, rhs, name)

    def builder_fsub(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fsub, builder, lhs, rhs, name)

    def builder_fmul(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fmul, builder, lhs, rhs, name)

    def builder_fdiv(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fdiv, builder, lhs, rhs, name)

    def builder_sdiv(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_sdiv, builder, lhs, rhs, name)

    def builder_udiv(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_udiv, builder, lhs, rhs, name)

    def builder_srem(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_srem, builder, lhs, rhs, name)

    def builder_urem(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_urem, builder, lhs, rhs, name)

    def builder_and_(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_and, builder, lhs, rhs, name)

    def builder_or_(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_or, builder, lhs, rhs, name)

    def builder_xor(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_xor, builder, lhs, rhs, name)

    def builder_shl(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_shl, builder, lhs, rhs, name)

    def builder_lshr(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_lshr, builder, lhs, rhs, name)

    def builder_ashr(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_ashr, builder, lhs, rhs, name)

    def builder_not_(self, builder, value, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_not,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_icmp_signed(self, builder, op: str, lhs, rhs, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_icmp_signed,
            ctypes.c_void_p(builder.ptr),
            str(op).encode("utf-8"),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_icmp_unsigned(self, builder, op: str, lhs, rhs, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_icmp_unsigned,
            ctypes.c_void_p(builder.ptr),
            str(op).encode("utf-8"),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_fcmp_ordered(self, builder, op: str, lhs, rhs, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_fcmp_ordered,
            ctypes.c_void_p(builder.ptr),
            str(op).encode("utf-8"),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def _builder_cast(self, native_function, builder, value, target_type, name: str = ""):
        return self._call_handle(
            native_function,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(target_type.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_inttoptr(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_inttoptr, builder, value, target_type, name)

    def builder_ptrtoint(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_ptrtoint, builder, value, target_type, name)

    def builder_zext(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_zext, builder, value, target_type, name)

    def builder_sext(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_sext, builder, value, target_type, name)

    def builder_trunc(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_trunc, builder, value, target_type, name)

    def builder_sitofp(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_sitofp, builder, value, target_type, name)

    def builder_uitofp(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_uitofp, builder, value, target_type, name)

    def builder_fptrunc(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_fptrunc, builder, value, target_type, name)

    def builder_fpext(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_fpext, builder, value, target_type, name)

    def builder_select(self, builder, condition, true_value, false_value, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_select,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(condition.ptr),
            ctypes.c_void_p(true_value.ptr),
            ctypes.c_void_p(false_value.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_phi(self, builder, typ, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_phi,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("PHINode", "Instruction", "Value"),
            supports_add_incoming=True,
        )

    def _phi_add_incoming(self, phi, value, block) -> None:
        self._call_status(
            self._native.lljit_cy_ir_phi_add_incoming,
            ctypes.c_void_p(phi.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(block.ptr),
        )

    def _landingpad_add_clause(self, landingpad, clause) -> None:
        if not isinstance(clause, _NativeIRCatchClause):
            raise TypeError("native landingpad.add_clause expects a native catch_clause value")
        self._call_status(
            self._native.lljit_cy_ir_landingpad_add_catch_clause,
            ctypes.c_void_p(landingpad.ptr),
            ctypes.c_void_p(clause.value.ptr),
        )

    def _switch_add_case(self, switch, value, block) -> None:
        self._call_status(
            self._native.lljit_cy_ir_switch_add_case,
            ctypes.c_void_p(switch.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(block.ptr),
        )
