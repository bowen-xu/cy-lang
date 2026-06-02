"""MIR lowering helpers for variant-specific operations."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirFunction,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class VariantLoweringMixin:
    """Lower variant operations that require tag-based control flow."""

    def _lower_variant_method_call(self, expr: HirCall):
        cases = getattr(expr, "_variant_method_cases", None) or []
        if not cases:
            raise NotImplementedError("variant method call has no resolved cases")
        variant_addr = self._variant_method_object_addr(expr.callee.obj)
        if variant_addr is not None:
            variant_value = self._current_func.new_var("variant_method_value")
            variant_value.type = expr.callee.obj.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=variant_value,
                lhs=MirOperand(kind="var", value=variant_addr),
            ))
        else:
            variant_value, _ = self._lower_expr(expr.callee.obj)
        result_type = expr.resolved_type
        needs_result_slot = result_type is not None and not self._is_none_type(result_type)
        result_slot = None
        if needs_result_slot:
            result_slot = self._current_func.new_var("variant_method_result_addr")
            result_slot.type = result_type
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))

        merge_block = self._current_func.new_block("variant_method_merge")
        case_blocks = [self._current_func.new_block(f"variant_method_case{index}") for index, _, _ in cases]
        trap_block = self._current_func.new_block("variant_method_bad_tag")

        tag_var = self._current_func.new_var("variant_method_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_TAG,
            dest=tag_var,
            lhs=MirOperand(kind="var", value=variant_value),
        ))
        self._emit_variant_method_dispatch(tag_var, cases, case_blocks, trap_block)

        for case_block, (member_index, member_type, method) in zip(case_blocks, cases):
            self._current_block = case_block
            receiver = self._emit_variant_method_receiver(
                expr,
                variant_addr,
                variant_value,
                member_index,
                member_type,
            )
            call_result = self._emit_variant_member_method_call(expr, receiver, method, result_type)
            if self._current_block.terminator is not None:
                continue
            if needs_result_slot:
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=call_result),
                    rhs=MirOperand(kind="var", value=result_slot),
                ))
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
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result_var,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result_var, result_type

    def _emit_variant_method_dispatch(self, tag_var: MirVar, cases, case_blocks, trap_block) -> None:
        for idx, ((member_index, _, _), case_block) in enumerate(zip(cases, case_blocks)):
            next_block = self._current_func.new_block(f"variant_method_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("variant_method_is_tag")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=tag_var),
                rhs=MirOperand(kind="const", value=member_index),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block

    def _emit_variant_member_method_call(self, expr: HirCall, receiver: MirVar, method: HirFunction, result_type) -> MirVar:
        lowered_args = [receiver]
        method_args = self._complete_call_args(method, list(expr.args), expr.kwargs, skip_self=True)
        for arg in method_args:
            av, _ = self._lower_expr(arg)
            lowered_args.append(av)
        result = self._current_func.new_var("variant_method_call")
        result.type = result_type
        owner_cls_name = getattr(method, "_owner_class_name", None)
        mangled = method.name if owner_cls_name is None or method.name.startswith(f"{owner_cls_name}__") else f"{owner_cls_name}__{method.name}"
        uses_exception_abi = self._append_exception_abi_args_for_call(method, mangled, lowered_args)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            dest=result,
            lhs=MirOperand(kind="const", value=mangled),
            rhs=MirOperand(kind="const", value=lowered_args),
        ))
        if uses_exception_abi:
            self._emit_exception_check_after_call()
        return result

    def _variant_method_object_addr(self, obj) -> MirVar | None:
        if isinstance(obj, HirNameRef):
            return self._lower_lvalue_addr(obj)
        return None

    def _emit_variant_method_receiver(
        self,
        expr: HirCall,
        variant_addr: MirVar | None,
        variant_value: MirVar,
        member_index: int,
        member_type: HirType,
    ) -> MirVar:
        receiver = self._current_func.new_var("variant_method_receiver")
        receiver.type = member_type
        receiver_class = self._variant_method_receiver_class(member_type)
        if receiver_class:
            receiver.type_hint = receiver_class
        opcode = Opcode.VARIANT_MEMBER_ADDR if self._is_class_value_variant_member(member_type) and variant_addr is not None else Opcode.VARIANT_UNWRAP
        lhs = variant_addr if opcode == Opcode.VARIANT_MEMBER_ADDR else variant_value
        self._current_block.instructions.append(MirInstr(
            opcode=opcode,
            dest=receiver,
            lhs=MirOperand(kind="var", value=lhs),
            rhs=MirOperand(kind="const", value={
                "variant_type": expr.callee.obj.resolved_type,
                "member_index": member_index,
                "member_type": member_type,
            }),
        ))
        return receiver

    def _is_class_value_variant_member(self, member_type: HirType) -> bool:
        member_type = self._canonical_type(member_type)
        return isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_fields

    def _variant_method_receiver_class(self, member_type: HirType) -> str | None:
        member_type = self._canonical_type(member_type)
        if isinstance(member_type, HirRefType):
            inner = self._canonical_type(member_type.inner)
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(member_type, HirUnresolvedType):
            return member_type.name
        return None

    def _is_none_type(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirPrimitiveType) and typ.kind == PrimitiveKind.NONETYPE
