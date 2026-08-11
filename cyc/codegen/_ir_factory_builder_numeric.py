"""提供 LLVM numeric、compare 与 cast instruction 构造适配。"""

from __future__ import annotations

from cyc.codegen._ir_factory_provider import IRFactoryProviderMixin

__all__: list[str] = ["LLVMIRNumericBuilderFactoryMixin"]


class LLVMIRNumericBuilderFactoryMixin(IRFactoryProviderMixin):
    """构造 LLVM numeric、compare 与 cast instruction。"""

    _builder: object | None = None

    def _add(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_add(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _sub(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_sub(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _mul(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_mul(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _sdiv(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_sdiv(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _udiv(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_udiv(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _srem(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_srem(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _urem(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_urem(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _fadd(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_fadd(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _fsub(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_fsub(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _fmul(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_fmul(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _fdiv(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_fdiv(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _and_(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_and_(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _or_(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_or_(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _xor(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_xor(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _shl(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_shl(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _lshr(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_lshr(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _ashr(
        self,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_ashr(
            self._builder if builder is None else builder,
            lhs,
            rhs,
            name,
        )

    def _not_(
        self,
        value: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_not_(
            self._builder if builder is None else builder,
            value,
            name,
        )

    def _icmp_signed(
        self,
        op: str,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_icmp_signed(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _icmp_unsigned(
        self,
        op: str,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_icmp_unsigned(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _fcmp_ordered(
        self,
        op: str,
        lhs: object,
        rhs: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_fcmp_ordered(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _inttoptr(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_inttoptr(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _ptrtoint(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_ptrtoint(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _zext(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_zext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _sext(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_sext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _trunc(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_trunc(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _sitofp(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object:
        return self._get_ir_backend().builder_sitofp(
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
        return self._get_ir_backend().builder_uitofp(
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
        return self._get_ir_backend().builder_fptrunc(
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
        return self._get_ir_backend().builder_fpext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )
