"""实现 native IR provider 的 arithmetic、comparison 与 cast 职责。"""

from __future__ import annotations

from cyc.codegen.native_ir_provider_contracts import NativeIRSymbol
from cyc.codegen.native_ir_provider_handles import NativeIRHandle, native_ir_pointer
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderArithmeticAndCastsMixin"]


class NativeIRProviderArithmeticAndCastsMixin(NativeIRProviderHost):
    """提供 scalar arithmetic、comparison、cast、select 与 PHI capability。"""

    def builder_add(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成整数加法。"""

        return self._binary("lljit_cy_ir_builder_add", builder, lhs, rhs, name)

    def builder_sub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成整数减法。"""

        return self._binary("lljit_cy_ir_builder_sub", builder, lhs, rhs, name)

    def builder_mul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成整数乘法。"""

        return self._binary("lljit_cy_ir_builder_mul", builder, lhs, rhs, name)

    def builder_fadd(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成浮点加法。"""

        return self._binary("lljit_cy_ir_builder_fadd", builder, lhs, rhs, name)

    def builder_fsub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成浮点减法。"""

        return self._binary("lljit_cy_ir_builder_fsub", builder, lhs, rhs, name)

    def builder_fmul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成浮点乘法。"""

        return self._binary("lljit_cy_ir_builder_fmul", builder, lhs, rhs, name)

    def builder_fdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成浮点除法。"""

        return self._binary("lljit_cy_ir_builder_fdiv", builder, lhs, rhs, name)

    def builder_sdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成有符号整数除法。"""

        return self._binary("lljit_cy_ir_builder_sdiv", builder, lhs, rhs, name)

    def builder_udiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成无符号整数除法。"""

        return self._binary("lljit_cy_ir_builder_udiv", builder, lhs, rhs, name)

    def builder_srem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成有符号整数余数。"""

        return self._binary("lljit_cy_ir_builder_srem", builder, lhs, rhs, name)

    def builder_urem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成无符号整数余数。"""

        return self._binary("lljit_cy_ir_builder_urem", builder, lhs, rhs, name)

    def builder_and_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成按位与。"""

        return self._binary("lljit_cy_ir_builder_and", builder, lhs, rhs, name)

    def builder_or_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成按位或。"""

        return self._binary("lljit_cy_ir_builder_or", builder, lhs, rhs, name)

    def builder_xor(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成按位异或。"""

        return self._binary("lljit_cy_ir_builder_xor", builder, lhs, rhs, name)

    def builder_shl(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成左移。"""

        return self._binary("lljit_cy_ir_builder_shl", builder, lhs, rhs, name)

    def builder_lshr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成逻辑右移。"""

        return self._binary("lljit_cy_ir_builder_lshr", builder, lhs, rhs, name)

    def builder_ashr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成算术右移。"""

        return self._binary("lljit_cy_ir_builder_ashr", builder, lhs, rhs, name)

    def builder_not_(
        self, builder: object, value: object, name: str = ""
    ) -> NativeIRHandle:
        """生成按位取反。"""

        return self._named_instruction(
            "lljit_cy_ir_builder_not", builder, native_ir_pointer(value), name=name
        )

    def builder_icmp_signed(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成有符号整数比较。"""

        return self._comparison(
            "lljit_cy_ir_builder_icmp_signed", builder, op, lhs, rhs, name
        )

    def builder_icmp_unsigned(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成无符号整数比较。"""

        return self._comparison(
            "lljit_cy_ir_builder_icmp_unsigned", builder, op, lhs, rhs, name
        )

    def builder_fcmp_ordered(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 ordered 浮点比较。"""

        return self._comparison(
            "lljit_cy_ir_builder_fcmp_ordered", builder, op, lhs, rhs, name
        )

    def builder_inttoptr(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 integer-to-pointer cast。"""

        return self._cast(
            "lljit_cy_ir_builder_inttoptr", builder, value, target_type, name
        )

    def builder_ptrtoint(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 pointer-to-integer cast。"""

        return self._cast(
            "lljit_cy_ir_builder_ptrtoint", builder, value, target_type, name
        )

    def builder_zext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 zero extension。"""

        return self._cast("lljit_cy_ir_builder_zext", builder, value, target_type, name)

    def builder_sext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 sign extension。"""

        return self._cast("lljit_cy_ir_builder_sext", builder, value, target_type, name)

    def builder_trunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 integer truncation。"""

        return self._cast(
            "lljit_cy_ir_builder_trunc", builder, value, target_type, name
        )

    def builder_sitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 signed-integer-to-float cast。"""

        return self._cast(
            "lljit_cy_ir_builder_sitofp", builder, value, target_type, name
        )

    def builder_uitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 unsigned-integer-to-float cast。"""

        return self._cast(
            "lljit_cy_ir_builder_uitofp", builder, value, target_type, name
        )

    def builder_fptrunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 float truncation。"""

        return self._cast(
            "lljit_cy_ir_builder_fptrunc", builder, value, target_type, name
        )

    def builder_fpext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """生成 float extension。"""

        return self._cast(
            "lljit_cy_ir_builder_fpext", builder, value, target_type, name
        )

    def builder_select(
        self,
        builder: object,
        condition: object,
        true_value: object,
        false_value: object,
        name: str = "",
    ) -> NativeIRHandle:
        """生成 select instruction。"""

        return self._named_instruction(
            "lljit_cy_ir_builder_select",
            builder,
            native_ir_pointer(condition),
            native_ir_pointer(true_value),
            native_ir_pointer(false_value),
            name=name,
        )

    def builder_phi(
        self, builder: object, typ: object, name: str = ""
    ) -> NativeIRHandle:
        """生成可继续添加 incoming edge 的 PHI。"""

        return self.native_call_handle(
            "lljit_cy_ir_builder_phi",
            native_ir_pointer(builder),
            native_ir_pointer(typ),
            name.encode("utf-8"),
            kind="value",
            class_names=("PHINode", "Instruction", "Value"),
            supports_add_incoming=True,
        )

    def phi_add_incoming(
        self, phi: NativeIRHandle, value: NativeIRHandle, block: NativeIRHandle
    ) -> None:
        """向 PHI 添加 incoming edge。"""

        self.native_call_status(
            "lljit_cy_ir_phi_add_incoming",
            native_ir_pointer(phi),
            native_ir_pointer(value),
            native_ir_pointer(block),
        )

    def _binary(
        self,
        symbol: NativeIRSymbol,
        builder: object,
        lhs: object,
        rhs: object,
        name: str,
    ) -> NativeIRHandle:
        return self._named_instruction(
            symbol,
            builder,
            native_ir_pointer(lhs),
            native_ir_pointer(rhs),
            name=name,
        )

    def _comparison(
        self,
        symbol: NativeIRSymbol,
        builder: object,
        operation: str,
        lhs: object,
        rhs: object,
        name: str,
    ) -> NativeIRHandle:
        return self._named_instruction(
            symbol,
            builder,
            operation.encode("utf-8"),
            native_ir_pointer(lhs),
            native_ir_pointer(rhs),
            name=name,
        )

    def _cast(
        self,
        symbol: NativeIRSymbol,
        builder: object,
        value: object,
        target_type: object,
        name: str,
    ) -> NativeIRHandle:
        return self._named_instruction(
            symbol,
            builder,
            native_ir_pointer(value),
            native_ir_pointer(target_type),
            name=name,
        )

    def _named_instruction(
        self,
        symbol: NativeIRSymbol,
        builder: object,
        *arguments: object,
        name: str,
    ) -> NativeIRHandle:
        return self.native_call_handle(
            symbol,
            native_ir_pointer(builder),
            *arguments,
            name.encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )
