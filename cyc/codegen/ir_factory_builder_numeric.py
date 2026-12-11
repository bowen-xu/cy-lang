"""Provide LLVM numeric, compare, and cast instruction construction adapters."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.ir_factory_host import IRFactoryCapabilityHost

__all__: list[str] = ["LLVMIRNumericBuilderFactoryMixin"]


class LLVMIRNumericBuilderFactoryMixin(IRFactoryCapabilityHost):
    """Construct LLVM numeric, compare, and cast instructions."""

    @staticmethod
    def _numeric_result(value: object) -> ContainerIRValueLike:
        return cast(ContainerIRValueLike, value)

    def _add(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_add(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _sub(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_sub(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _mul(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_mul(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _sdiv(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_sdiv(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _udiv(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_udiv(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _srem(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_srem(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _urem(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_urem(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _fadd(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_fadd(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _fsub(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_fsub(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _fmul(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_fmul(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _fdiv(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_fdiv(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _and_(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_and_(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _or_(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_or_(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _xor(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_xor(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _shl(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_shl(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _lshr(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_lshr(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _ashr(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_ashr(
                self._builder if builder is None else builder,
                left,
                right,
                name,
            )
        )

    def _not_(
        self,
        value: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_not_(
                self._builder if builder is None else builder,
                value,
                name,
            )
        )

    def _icmp_signed(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_icmp_signed(
                self._builder if builder is None else builder,
                operator,
                left,
                right,
                name,
            )
        )

    def _icmp_unsigned(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_icmp_unsigned(
                self._builder if builder is None else builder,
                operator,
                left,
                right,
                name,
            )
        )

    def _fcmp_ordered(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_fcmp_ordered(
                self._builder if builder is None else builder,
                operator,
                left,
                right,
                name,
            )
        )

    def _inttoptr(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_inttoptr(
                self._builder if builder is None else builder,
                value,
                target_type,
                name,
            )
        )

    def _ptrtoint(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_ptrtoint(
                self._builder if builder is None else builder,
                value,
                target_type,
                name,
            )
        )

    def _zext(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_zext(
                self._builder if builder is None else builder,
                value,
                target_type,
                name,
            )
        )

    def _sext(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_sext(
                self._builder if builder is None else builder,
                value,
                target_type,
                name,
            )
        )

    def _trunc(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return self._numeric_result(
            self.ir_backend().builder_trunc(
                self._builder if builder is None else builder,
                value,
                target_type,
                name,
            )
        )

    def _sitofp(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self.ir_backend().builder_sitofp(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _uitofp(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self.ir_backend().builder_uitofp(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _fptrunc(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self.ir_backend().builder_fptrunc(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _fpext(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self.ir_backend().builder_fpext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )
