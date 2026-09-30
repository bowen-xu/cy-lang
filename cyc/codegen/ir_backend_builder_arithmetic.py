"""LLVM IR builder arithmetic、comparison 与 cast contract。"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendBuilderArithmeticProvider"]


@runtime_checkable
class IRBackendBuilderArithmeticProvider(Protocol):
    """声明 builder 的算术、比较、位运算与数值转换能力。"""

    def builder_add(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成整数加法。"""

        ...

    def builder_sub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成整数减法。"""

        ...

    def builder_mul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成整数乘法。"""

        ...

    def builder_sdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成有符号除法。"""

        ...

    def builder_udiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成无符号除法。"""

        ...

    def builder_srem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成有符号余数。"""

        ...

    def builder_urem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成无符号余数。"""

        ...

    def builder_fadd(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点加法。"""

        ...

    def builder_fsub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点减法。"""

        ...

    def builder_fmul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点乘法。"""

        ...

    def builder_fdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点除法。"""

        ...

    def builder_and_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成按位与。"""

        ...

    def builder_or_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成按位或。"""

        ...

    def builder_xor(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成按位异或。"""

        ...

    def builder_shl(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成左移。"""

        ...

    def builder_lshr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成逻辑右移。"""

        ...

    def builder_ashr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成算术右移。"""

        ...

    def builder_not_(
        self, builder: object, value: object, name: str = ""
    ) -> object:
        """生成按位取反。"""

        ...

    def builder_icmp_signed(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成有符号整数比较。"""

        ...

    def builder_icmp_unsigned(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成无符号整数比较。"""

        ...

    def builder_fcmp_ordered(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成 ordered 浮点比较。"""

        ...

    def builder_inttoptr(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 integer-to-pointer cast。"""

        ...

    def builder_ptrtoint(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 pointer-to-integer cast。"""

        ...

    def builder_zext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 zero extension。"""

        ...

    def builder_sext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 sign extension。"""

        ...

    def builder_trunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 integer truncation。"""

        ...

    def builder_sitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 signed-integer-to-float cast。"""

        ...

    def builder_uitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 unsigned-integer-to-float cast。"""

        ...

    def builder_fptrunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 float truncation。"""

        ...

    def builder_fpext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 float extension。"""

        ...
