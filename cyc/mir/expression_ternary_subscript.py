"""MIR ternary expression and subscript read lowering."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

__all__: list[str] = ["ExpressionTernaryAndSubscriptLoweringMixin"]

from cyc.mir.expression_host import ExpressionLoweringContext

if TYPE_CHECKING:
    from cyc.mir.ir import MirBasicBlock

    _ExpressionTernarySubscriptHostBase = ExpressionLoweringContext
else:

    class _ExpressionTernarySubscriptHostBase:
        pass

from cyc.hir.nodes import (
    HirFunction,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTupleType,
    HirUnresolvedType,
)
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirInstr,
    MirOperand,
    Opcode,
)
from cyc.mir.std_container_literals import stage_rvalue_class_receiver


class ExpressionTernaryAndSubscriptLoweringMixin(
    _ExpressionTernarySubscriptHostBase,
    ABC,
):
    """Lower control-flow ternary expressions and sequence/subscript reads."""

    if TYPE_CHECKING:

        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...

        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

    @override
    def _lower_ternary_expr(
        self, expr: HirTernary
    ) -> ExpressionLoweringResult:
        mf = self._current_func
        cond_val, _ = self._lower_expr(expr.cond)
        cond_i1 = self._ensure_i1(cond_val)
        tmp_var = mf.new_var("tern_tmp")
        tmp_var.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=tmp_var)
        )

        true_block = mf.new_block("tern_true")
        false_block = mf.new_block("tern_false")
        merge_block = mf.new_block("tern_merge")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(true_block.label, false_block.label)),
        )

        self._current_block = true_block
        true_val, _ = self._lower_expr(expr.true_val)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=true_val),
                rhs=MirOperand(kind="var", value=tmp_var),
            )
        )
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=merge_block.label)
            )

        self._current_block = false_block
        false_val, _ = self._lower_expr(expr.false_val)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=false_val),
                rhs=MirOperand(kind="var", value=tmp_var),
            )
        )
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=merge_block.label)
            )

        self._current_block = merge_block
        v = self._current_func.new_var("tern")
        v.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=tmp_var),
            )
        )
        return v, expr.resolved_type

    @override
    def _lower_subscript_expr(
        self, expr: HirSubscript
    ) -> ExpressionLoweringResult:
        narrowed = self._match_narrowed_expr_var(expr)
        if narrowed is not None:
            return self._lower_match_narrowed_expr_value(expr, narrowed)
        if (
            isinstance(expr.index, HirSlice) or expr.is_slice_value_subscript
        ) and expr.resolved_getitem_function is None:
            raise TypeError(
                "Slice subscript requires a resolved __getitem__(slice) method"
            )
        obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if isinstance(obj_type, HirTupleType):
            return self._lower_tuple_subscript_value(expr, obj_type)
        resolved_getitem = expr.resolved_getitem_function
        if isinstance(resolved_getitem, HirFunction):
            obj_var, _ = self._lower_expr(expr.obj)
            if self._current_block.terminator is None:
                receiver_cls_name = self._class_hint_for_expr(expr.obj)
                if receiver_cls_name is not None:
                    full_host = cast(FunctionLoweringHost, cast(object, self))
                    obj_var, _ = stage_rvalue_class_receiver(
                        full_host,
                        expr.obj,
                        obj_var,
                        receiver_cls_name,
                    )
            idx_var, _ = self._lower_expr(expr.index)
            return self._emit_sequence_protocol_getitem(
                obj_var,
                idx_var,
                resolved_getitem,
                expr.resolved_type,
            ), expr.resolved_type
        elem_addr = self._lower_subscript_addr(expr)
        if elem_addr is not None:
            inner_type = self._canonical_type(expr.resolved_type)
            if (
                isinstance(inner_type, HirUnresolvedType)
                and inner_type.name in self._class_fields
            ):
                elem_addr.type = inner_type
                elem_addr.type_hint = inner_type.name
                return elem_addr, expr.resolved_type
            v = self._current_func.new_var("subscript")
            v.type = expr.resolved_type
            self._copy_callable_storage_abi(v, elem_addr)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=v,
                    lhs=MirOperand(kind="var", value=elem_addr),
                )
            )
            return v, expr.resolved_type

        _ = self._lower_expr(expr.obj)
        _ = self._lower_expr(expr.index)
        raise NotImplementedError("subscript lowering not implemented for this type")
