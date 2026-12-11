"""Variant member invocation and receiver projection."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

__all__: list[str] = ["VariantMemberCallLoweringMixin"]

from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.symbol_identity import function_abi_symbol_name
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.variant_contract import (
    VariantMemberProjectionPayload,
    VariantMethodCase,
    variant_call_receiver,
)
from cyc.mir.variant_host import VariantLoweringHost


class VariantMemberCallLoweringMixin:
    """Encapsulate MIR tag dispatch for member_dispatch."""

    if TYPE_CHECKING:

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, _value: MirBasicBlock) -> None: ...

    def _emit_variant_method_dispatch(
        self: VariantLoweringHost,
        tag_var: MirVar,
        cases: Sequence[VariantMethodCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
    ) -> None:
        for idx, (case, case_block) in enumerate(zip(cases, case_blocks)):
            next_block = (
                self._current_func.new_block(f"variant_method_check{idx + 1}")
                if idx + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("variant_method_is_tag")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=tag_var),
                    rhs=MirOperand(kind="const", value=case.member_index),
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

    def _emit_variant_member_method_call(
        self: VariantLoweringHost,
        expr: HirCall,
        receiver: MirVar,
        method: HirFunction,
        result_type: HirType | None,
        member_type: HirType | None = None,
    ) -> MirVar:
        lowered_args = [receiver]
        method_args = self._complete_call_args(
            method, list(expr.args), expr.kwargs, skip_self=True
        )
        lowered_method_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            method,
            param_offset=1,
            call_expr=expr,
        )
        lowered_method_args = self._materialize_owned_variant_call_args(
            lowered_method_args,
            method_args,
            method,
            param_offset=1,
        )
        lowered_args.extend(lowered_method_args)
        result = self._current_func.new_var("variant_method_call")
        result.type = result_type
        owner_cls_name = (
            method.symbol_identity.owner_name
            or self._variant_method_receiver_class(member_type)
        )
        mangled = function_abi_symbol_name(
            method,
            fallback_owner_name=owner_cls_name,
            origin_module=method.provenance.origin_module_name,
            current_module=self._module_name,
            externalize_imported=self._externalize_imported_dependencies,
        )
        _ = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method),
        )
        return result

    def _emit_variant_member_staticmethod_call(
        self: VariantLoweringHost,
        expr: HirCall,
        method: HirFunction,
        result_type: HirType | None,
    ) -> MirVar:
        method_args = self._complete_call_args(method, list(expr.args), expr.kwargs)
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            method,
            call_expr=expr,
        )
        lowered_args = self._materialize_owned_variant_call_args(
            lowered_args, method_args, method
        )
        result = self._current_func.new_var("variant_static_call")
        result.type = result_type
        owner_cls_name = method.symbol_identity.owner_name
        mangled = function_abi_symbol_name(
            method,
            fallback_owner_name=owner_cls_name,
            origin_module=method.provenance.origin_module_name,
            current_module=self._module_name,
            externalize_imported=self._externalize_imported_dependencies,
        )
        _ = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method),
        )
        return result

    def _variant_method_object_addr(
        self: VariantLoweringHost,
        obj: HirExpression,
    ) -> MirVar | None:
        if self._is_lowerable_lvalue_expr(obj):
            return self._lower_lvalue_addr(obj)
        return None

    def _variant_method_needs_member_addr(
        self: VariantLoweringHost,
        cases: Sequence[VariantMethodCase],
    ) -> bool:
        return any(
            not decorators_mark_staticmethod(case.method.decorator_calls)
            and self._is_class_value_variant_member(case.member_type)
            for case in cases
        )

    def _emit_variant_method_receiver(
        self: VariantLoweringHost,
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
        opcode = (
            Opcode.VARIANT_MEMBER_ADDR
            if self._is_class_value_variant_member(member_type)
            and variant_addr is not None
            else Opcode.VARIANT_UNWRAP
        )
        lhs = variant_addr if opcode == Opcode.VARIANT_MEMBER_ADDR else variant_value
        self._current_block.instructions.append(
            MirInstr(
                opcode=opcode,
                dest=receiver,
                lhs=MirOperand(kind="var", value=lhs),
                rhs=MirOperand(
                    kind="const",
                    value=VariantMemberProjectionPayload(
                        variant_type=variant_call_receiver(expr).resolved_type,
                        member_index=member_index,
                        member_type=member_type,
                    ),
                ),
            )
        )
        return receiver

    def _is_class_value_variant_member(
        self: VariantLoweringHost,
        member_type: HirType,
    ) -> bool:
        canonical_type = self._canonical_type(member_type)
        return (
            isinstance(canonical_type, HirUnresolvedType)
            and canonical_type.name in self._class_fields
        )

    def _variant_method_receiver_class(
        self: VariantLoweringHost,
        member_type: HirType | None,
    ) -> str | None:
        if member_type is None:
            return None
        member_type = self._canonical_type(member_type)
        if isinstance(member_type, HirTypeObjectType):
            inner = self._canonical_type(member_type.inner)
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(member_type, HirRefType):
            inner = self._canonical_type(member_type.inner)
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(member_type, HirUnresolvedType):
            return member_type.name
        return None

    def _is_none_type(
        self: VariantLoweringHost,
        typ: HirType | None,
    ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirPrimitiveType) and typ.kind == PrimitiveKind.NONETYPE
