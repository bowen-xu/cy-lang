"""Tag dispatch for variant type-object constructors."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

__all__: list[str] = ["VariantTypeObjectConstructorLoweringMixin"]

from cyc.hir.nodes import (
    HirCall,
    HirNameRef,
    HirPrimitiveType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.variant_contract import (
    TypeObjectConstructorCase,
    VariantLoweringResult,
    VariantNewPayload,
    VariantTypePayload,
    resolved_type_object_constructor_cases,
)
from cyc.mir.variant_host import VariantLoweringHost


class VariantTypeObjectConstructorLoweringMixin:
    """Encapsulate MIR tag dispatch for variant_constructor."""

    if TYPE_CHECKING:

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, _value: MirBasicBlock) -> None: ...

    def _lower_variant_type_object_constructor_call(
        self: VariantLoweringHost,
        expr: HirCall,
    ) -> VariantLoweringResult | None:
        cases = resolved_type_object_constructor_cases(
            expr.runtime_dispatch.variant_type_object_constructor_cases
        )
        if not cases:
            return None

        type_object_value, _ = self._lower_expr(expr.callee)
        result_type = expr.resolved_type
        result_slot = self._current_func.new_var("variant_type_ctor_result_addr")
        result_slot.type = result_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )

        merge_block = self._current_func.new_block("variant_type_ctor_merge")
        case_blocks = [
            self._current_func.new_block(
                f"variant_type_ctor_case{case.type_object_index}"
            )
            for case in cases
        ]
        trap_block = self._current_func.new_block("variant_type_ctor_bad_tag")

        tag_var = self._current_func.new_var("variant_type_ctor_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(
                    kind="const",
                    value=VariantTypePayload(
                        variant_type=expr.callee.resolved_type,
                    ),
                ),
            )
        )
        self._emit_variant_type_object_constructor_dispatch(
            tag_var, cases, case_blocks, trap_block
        )

        for case_block, case in zip(case_blocks, cases):
            self._current_block = case_block
            case_cleanup_start = len(self._cleanup_vars)
            class_obj = case.class_definition
            class_name = class_obj.name
            class_type = HirUnresolvedType(name=class_name)
            struct_var = self._current_func.new_var(f"{class_name}_ctor")
            struct_var.type = class_type
            struct_var.type_hint = class_name
            self._cleanup_vars.append(
                CleanupEntry("class", struct_var.name, class_name)
            )
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=struct_var)
            )

            ctor = case.constructor
            case_call = HirCall(
                callee=HirNameRef(name=class_name, resolved_def=class_obj),
                args=list(case.arguments),
                kwargs=dict(case.keyword_arguments),
            )
            self._emit_constructor_call(
                class_name=class_name,
                self_var=struct_var,
                ctor=ctor,
                args=self._lower_constructor_arg_exprs(ctor, case_call),
            )
            if self._current_block.terminator is not None:
                self._discard_variant_case_cleanup(case_cleanup_start)
                continue
            boxed = self._current_func.new_var("variant_type_ctor_boxed")
            boxed.type = result_type
            self._discard_class_cleanup_for_var(struct_var)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.VARIANT_NEW,
                    dest=boxed,
                    lhs=MirOperand(kind="var", value=struct_var),
                    rhs=MirOperand(
                        kind="const",
                        value=VariantNewPayload(
                            variant_type=result_type,
                            selected_index=case.result_index,
                            value_type=class_type,
                        ),
                    ),
                )
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=boxed),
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
        result_var = self._current_func.new_var("variant_type_ctor_result")
        result_var.type = result_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result_var,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result_var, result_type

    def _emit_variant_type_object_constructor_dispatch(
        self: VariantLoweringHost,
        tag_var: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
    ) -> None:
        for idx, (case, case_block) in enumerate(zip(cases, case_blocks)):
            next_block = (
                self._current_func.new_block(f"variant_type_ctor_check{idx + 1}")
                if idx + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("variant_type_ctor_is_tag")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=tag_var),
                    rhs=MirOperand(kind="const", value=case.type_object_index),
                )
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(
                    kind="const", value=(case_block.label, next_block.label)
                ),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block
