"""Tag dispatch and cleanup for variant method calls."""

from __future__ import annotations

from typing import TYPE_CHECKING

__all__: list[str] = ["VariantMethodCallLoweringMixin"]

from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import HirCall, HirPrimitiveType, PrimitiveKind
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, Opcode
from cyc.mir.variant_contract import (
    VariantLoweringResult,
    resolved_variant_method_cases,
    variant_call_receiver,
)
from cyc.mir.variant_host import VariantLoweringHost


class VariantMethodCallLoweringMixin:
    """Encapsulate MIR tag dispatch for variant_method."""

    if TYPE_CHECKING:

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, _value: MirBasicBlock) -> None: ...

    def _lower_variant_method_call(
        self: VariantLoweringHost,
        expr: HirCall,
    ) -> VariantLoweringResult:
        cases = resolved_variant_method_cases(
            expr.runtime_dispatch.variant_method_cases
        )
        if not cases:
            raise NotImplementedError("variant method call has no resolved cases")
        receiver_expr = variant_call_receiver(expr)
        variant_addr = self._variant_method_object_addr(receiver_expr)
        if variant_addr is not None:
            variant_value = self._current_func.new_var("variant_method_value")
            variant_value.type = receiver_expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=variant_value,
                    lhs=MirOperand(kind="var", value=variant_addr),
                )
            )
        else:
            variant_value, _ = self._lower_expr(receiver_expr)
            if self._variant_method_needs_member_addr(cases):
                variant_addr = self._current_func.new_var("variant_method_value_addr")
                variant_addr.type = receiver_expr.resolved_type
                self._current_block.instructions.append(
                    MirInstr(opcode=Opcode.ALLOCA, dest=variant_addr)
                )
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=variant_value),
                        rhs=MirOperand(kind="var", value=variant_addr),
                    )
                )
        result_type = expr.resolved_type
        needs_result_slot = result_type is not None and not self._is_none_type(
            result_type
        )
        result_slot = None
        if needs_result_slot:
            result_slot = self._current_func.new_var("variant_method_result_addr")
            result_slot.type = result_type
            self._mark_dispatch_call_result_abi(
                result_slot,
                result_type,
                [case.method for case in cases],
            )
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
            )

        merge_block = self._current_func.new_block("variant_method_merge")
        case_blocks = [
            self._current_func.new_block(f"variant_method_case{case.member_index}")
            for case in cases
        ]
        trap_block = self._current_func.new_block("variant_method_bad_tag")

        tag_var = self._current_func.new_var("variant_method_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=variant_value),
            )
        )
        self._emit_variant_method_dispatch(tag_var, cases, case_blocks, trap_block)

        for case_block, case in zip(case_blocks, cases):
            member_index = case.member_index
            member_type = case.member_type
            method = case.method
            self._current_block = case_block
            case_cleanup_start = len(self._cleanup_vars)
            if decorators_mark_staticmethod(method.decorator_calls):
                call_result = self._emit_variant_member_staticmethod_call(
                    expr, method, result_type
                )
            else:
                receiver = self._emit_variant_method_receiver(
                    expr,
                    variant_addr,
                    variant_value,
                    member_index,
                    member_type,
                )
                call_result = self._emit_variant_member_method_call(
                    expr, receiver, method, result_type, member_type
                )
            if self._current_block.terminator is not None:
                self._discard_variant_case_cleanup(case_cleanup_start)
                continue
            if needs_result_slot:
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=call_result),
                        rhs=MirOperand(kind="var", value=result_slot),
                    )
                )
            self._emit_and_discard_variant_case_cleanup(case_cleanup_start)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=merge_block.label),
                )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        if not needs_result_slot:
            result_var = self._current_func.new_var("variant_method_void")
            result_var.type = result_type
            return result_var, result_type
        result_var = self._current_func.new_var("variant_method_result")
        result_var.type = result_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result_var,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        self._mark_dispatch_call_result_abi(
            result_var,
            result_type,
            [case.method for case in cases],
        )
        return result_var, result_type

    def _discard_variant_case_cleanup(
        self: VariantLoweringHost,
        start: int,
    ) -> None:
        cleanup_vars = self._cleanup_vars
        if len(cleanup_vars) > start:
            del cleanup_vars[start:]

    def _emit_and_discard_variant_case_cleanup(
        self: VariantLoweringHost,
        start: int,
    ) -> None:
        cleanup_vars = self._cleanup_vars
        end = len(cleanup_vars)
        if end <= start:
            return
        self._emit_cleanup_range(start, end)
        del cleanup_vars[start:end]
