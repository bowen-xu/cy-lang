"""Implement arithmetic, comparison, and cast responsibilities for the native IR provider."""

from __future__ import annotations

from cyc.codegen.native_ir_provider_contracts import NativeIRSymbol
from cyc.codegen.native_ir_provider_handles import NativeIRHandle, native_ir_pointer
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderArithmeticAndCastsMixin"]


class NativeIRProviderArithmeticAndCastsMixin(NativeIRProviderHost):
    """Provide scalar arithmetic, comparison, cast, select, and PHI capabilities."""

    def builder_add(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit integer addition."""

        return self._binary("lljit_cy_ir_builder_add", builder, lhs, rhs, name)

    def builder_sub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit integer subtraction."""

        return self._binary("lljit_cy_ir_builder_sub", builder, lhs, rhs, name)

    def builder_mul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit integer multiplication."""

        return self._binary("lljit_cy_ir_builder_mul", builder, lhs, rhs, name)

    def builder_fadd(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit floating-point addition."""

        return self._binary("lljit_cy_ir_builder_fadd", builder, lhs, rhs, name)

    def builder_fsub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit floating-point subtraction."""

        return self._binary("lljit_cy_ir_builder_fsub", builder, lhs, rhs, name)

    def builder_fmul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit floating-point multiplication."""

        return self._binary("lljit_cy_ir_builder_fmul", builder, lhs, rhs, name)

    def builder_fdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit floating-point division."""

        return self._binary("lljit_cy_ir_builder_fdiv", builder, lhs, rhs, name)

    def builder_sdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit signed integer division."""

        return self._binary("lljit_cy_ir_builder_sdiv", builder, lhs, rhs, name)

    def builder_udiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit unsigned integer division."""

        return self._binary("lljit_cy_ir_builder_udiv", builder, lhs, rhs, name)

    def builder_srem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit signed integer remainder."""

        return self._binary("lljit_cy_ir_builder_srem", builder, lhs, rhs, name)

    def builder_urem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit unsigned integer remainder."""

        return self._binary("lljit_cy_ir_builder_urem", builder, lhs, rhs, name)

    def builder_and_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit bitwise AND."""

        return self._binary("lljit_cy_ir_builder_and", builder, lhs, rhs, name)

    def builder_or_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit bitwise OR."""

        return self._binary("lljit_cy_ir_builder_or", builder, lhs, rhs, name)

    def builder_xor(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit bitwise XOR."""

        return self._binary("lljit_cy_ir_builder_xor", builder, lhs, rhs, name)

    def builder_shl(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit shift left."""

        return self._binary("lljit_cy_ir_builder_shl", builder, lhs, rhs, name)

    def builder_lshr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a logical right shift."""

        return self._binary("lljit_cy_ir_builder_lshr", builder, lhs, rhs, name)

    def builder_ashr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit an arithmetic right shift."""

        return self._binary("lljit_cy_ir_builder_ashr", builder, lhs, rhs, name)

    def builder_not_(
        self, builder: object, value: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a bitwise NOT."""

        return self._named_instruction(
            "lljit_cy_ir_builder_not", builder, native_ir_pointer(value), name=name
        )

    def builder_icmp_signed(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a signed integer comparison."""

        return self._comparison(
            "lljit_cy_ir_builder_icmp_signed", builder, op, lhs, rhs, name
        )

    def builder_icmp_unsigned(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit an unsigned integer comparison."""

        return self._comparison(
            "lljit_cy_ir_builder_icmp_unsigned", builder, op, lhs, rhs, name
        )

    def builder_fcmp_ordered(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit an ordered floating-point comparison."""

        return self._comparison(
            "lljit_cy_ir_builder_fcmp_ordered", builder, op, lhs, rhs, name
        )

    def builder_inttoptr(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit an integer-to-pointer cast."""

        return self._cast(
            "lljit_cy_ir_builder_inttoptr", builder, value, target_type, name
        )

    def builder_ptrtoint(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a pointer-to-integer cast."""

        return self._cast(
            "lljit_cy_ir_builder_ptrtoint", builder, value, target_type, name
        )

    def builder_zext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a zero extension."""

        return self._cast("lljit_cy_ir_builder_zext", builder, value, target_type, name)

    def builder_sext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a sign extension."""

        return self._cast("lljit_cy_ir_builder_sext", builder, value, target_type, name)

    def builder_trunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit an integer truncation."""

        return self._cast(
            "lljit_cy_ir_builder_trunc", builder, value, target_type, name
        )

    def builder_sitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a signed-integer-to-float cast."""

        return self._cast(
            "lljit_cy_ir_builder_sitofp", builder, value, target_type, name
        )

    def builder_uitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit an unsigned-integer-to-float cast."""

        return self._cast(
            "lljit_cy_ir_builder_uitofp", builder, value, target_type, name
        )

    def builder_fptrunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a float truncation."""

        return self._cast(
            "lljit_cy_ir_builder_fptrunc", builder, value, target_type, name
        )

    def builder_fpext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> NativeIRHandle:
        """Emit a float extension."""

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
        """Emit a select instruction."""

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
        """Emit a PHI node to which incoming edges can still be added."""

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
        """Add an incoming edge to a PHI node."""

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
