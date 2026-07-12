"""LLVMIRBuilderFactoryMixin 的 producer capability 实现。"""

from __future__ import annotations

__all__: list[str] = []

class LLVMIRBuilderFactoryMixin:
    """Construct instruction builders at explicit insertion points."""

    def _ir_builder_at(self, block):
        return self._get_ir_backend().builder_at(block)

    def _alloca(self, typ, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_alloca(
            self._builder if builder is None else builder,
            typ,
            name,
        )

    def _load(self, ptr, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_load(
            self._builder if builder is None else builder,
            ptr,
            name,
        )

    def _store(self, value, ptr, *, builder=None):
        return self._get_ir_backend().builder_store(
            self._builder if builder is None else builder,
            value,
            ptr,
        )

    def _position_at_end(self, block, *, builder=None) -> None:
        self._get_ir_backend().builder_position_at_end(
            self._builder if builder is None else builder,
            block,
        )

    def _extract_value(self, aggregate, index, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_extract_value(
            self._builder if builder is None else builder,
            aggregate,
            index,
            name,
        )

    def _insert_value(self, aggregate, value, index, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_insert_value(
            self._builder if builder is None else builder,
            aggregate,
            value,
            index,
            name,
        )

    def _select(self, condition, true_value, false_value, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_select(
            self._builder if builder is None else builder,
            condition,
            true_value,
            false_value,
            name,
        )

    def _phi(self, typ, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_phi(
            self._builder if builder is None else builder,
            typ,
            name,
        )

    def _call(self, function, args, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_call(
            self._builder if builder is None else builder,
            function,
            args,
            name,
        )

    def _add(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_add(self._builder if builder is None else builder, lhs, rhs, name)

    def _sub(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sub(self._builder if builder is None else builder, lhs, rhs, name)

    def _mul(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_mul(self._builder if builder is None else builder, lhs, rhs, name)

    def _sdiv(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sdiv(self._builder if builder is None else builder, lhs, rhs, name)

    def _udiv(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_udiv(self._builder if builder is None else builder, lhs, rhs, name)

    def _srem(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_srem(self._builder if builder is None else builder, lhs, rhs, name)

    def _urem(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_urem(self._builder if builder is None else builder, lhs, rhs, name)

    def _fadd(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fadd(self._builder if builder is None else builder, lhs, rhs, name)

    def _fsub(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fsub(self._builder if builder is None else builder, lhs, rhs, name)

    def _fmul(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fmul(self._builder if builder is None else builder, lhs, rhs, name)

    def _fdiv(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fdiv(self._builder if builder is None else builder, lhs, rhs, name)

    def _and_(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_and_(self._builder if builder is None else builder, lhs, rhs, name)

    def _or_(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_or_(self._builder if builder is None else builder, lhs, rhs, name)

    def _xor(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_xor(self._builder if builder is None else builder, lhs, rhs, name)

    def _shl(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_shl(self._builder if builder is None else builder, lhs, rhs, name)

    def _lshr(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_lshr(self._builder if builder is None else builder, lhs, rhs, name)

    def _ashr(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_ashr(self._builder if builder is None else builder, lhs, rhs, name)

    def _not_(self, value, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_not_(self._builder if builder is None else builder, value, name)

    def _icmp_signed(self, op: str, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_icmp_signed(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _icmp_unsigned(self, op: str, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_icmp_unsigned(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _fcmp_ordered(self, op: str, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fcmp_ordered(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _inttoptr(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_inttoptr(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _ptrtoint(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_ptrtoint(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _zext(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_zext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _sext(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _trunc(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_trunc(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _sitofp(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sitofp(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _uitofp(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_uitofp(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _fptrunc(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fptrunc(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _fpext(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fpext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _current_block(self, builder=None):
        return self._get_ir_backend().builder_current_block(self._builder if builder is None else builder)

    def _current_function(self, builder=None):
        return self._get_ir_backend().builder_current_function(self._builder if builder is None else builder)

    def _block_is_terminated(self, block=None):
        return self._get_ir_backend().block_is_terminated(self._current_block() if block is None else block)

    def _block_is_empty(self, block):
        backend = self._get_ir_backend()
        checker = getattr(backend, "block_is_empty", None)
        if checker is not None:
            return checker(block)
        return not bool(getattr(block, "instructions", ()))

    def _block_name(self, block):
        return self._get_ir_backend().block_name(block)

    def _branch(self, target_block, *, builder=None):
        return self._get_ir_backend().builder_branch(self._builder if builder is None else builder, target_block)

    def _cbranch(self, condition, true_block, false_block, *, builder=None):
        return self._get_ir_backend().builder_conditional_branch(
            self._builder if builder is None else builder,
            condition,
            true_block,
            false_block,
        )

    def _ret(self, value, *, builder=None):
        return self._get_ir_backend().builder_return(self._builder if builder is None else builder, value)

    def _ret_void(self, *, builder=None):
        return self._get_ir_backend().builder_return_void(self._builder if builder is None else builder)

    def _unreachable(self, *, builder=None):
        return self._get_ir_backend().builder_unreachable(self._builder if builder is None else builder)

    def _invoke(self, function, args, normal_block, unwind_block, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_invoke(
            self._builder if builder is None else builder,
            function,
            args,
            normal_block,
            unwind_block,
            name,
        )

    def _landingpad(self, typ, *, name: str = "", cleanup: bool = False, builder=None):
        return self._get_ir_backend().builder_landingpad(
            self._builder if builder is None else builder,
            typ,
            name,
            cleanup,
        )

    def _resume(self, value, *, builder=None):
        return self._get_ir_backend().builder_resume(
            self._builder if builder is None else builder,
            value,
        )

    def _switch(self, value, default_block, *, builder=None):
        return self._get_ir_backend().builder_switch(
            self._builder if builder is None else builder,
            value,
            default_block,
        )

    def _bitcast(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_bitcast(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _gep(self, value, indices, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_gep(
            self._builder if builder is None else builder,
            value,
            indices,
            name,
        )
