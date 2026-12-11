"""LLVM IR builder arithmetic, comparison, and cast contract."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendBuilderArithmeticProvider"]


@runtime_checkable
class IRBackendBuilderArithmeticProvider(Protocol):
    """Declare arithmetic, comparison, bitwise, and numeric cast capabilities of the builder."""

    def builder_add(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit integer addition."""

        ...

    def builder_sub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit integer subtraction."""

        ...

    def builder_mul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit integer multiplication."""

        ...

    def builder_sdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit signed division."""

        ...

    def builder_udiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit unsigned division."""

        ...

    def builder_srem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit signed remainder."""

        ...

    def builder_urem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit unsigned remainder."""

        ...

    def builder_fadd(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit floating-point addition."""

        ...

    def builder_fsub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit floating-point subtraction."""

        ...

    def builder_fmul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit floating-point multiplication."""

        ...

    def builder_fdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit floating-point division."""

        ...

    def builder_and_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit bitwise AND."""

        ...

    def builder_or_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit bitwise OR."""

        ...

    def builder_xor(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit bitwise XOR."""

        ...

    def builder_shl(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit left shift."""

        ...

    def builder_lshr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit logical right shift."""

        ...

    def builder_ashr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit arithmetic right shift."""

        ...

    def builder_not_(
        self, builder: object, value: object, name: str = ""
    ) -> object:
        """Emit bitwise NOT."""

        ...

    def builder_icmp_signed(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit signed integer comparison."""

        ...

    def builder_icmp_unsigned(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit an unsigned integer comparison."""

        ...

    def builder_fcmp_ordered(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """Emit an ordered floating-point comparison."""

        ...

    def builder_inttoptr(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit an integer-to-pointer cast."""

        ...

    def builder_ptrtoint(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit a pointer-to-integer cast."""

        ...

    def builder_zext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit a zero extension."""

        ...

    def builder_sext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit a sign extension."""

        ...

    def builder_trunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit an integer truncation."""

        ...

    def builder_sitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit a signed-integer-to-float cast."""

        ...

    def builder_uitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit an unsigned-integer-to-float cast."""

        ...

    def builder_fptrunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit a float truncation."""

        ...

    def builder_fpext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit a float extension."""

        ...
