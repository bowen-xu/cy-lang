"""Variant lowering 的 member_dispatch 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.symbol_identity import function_abi_symbol_name

from cyc.mir.variants import (
    HirCall,
    HirFunction,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    PrimitiveKind,
    decorators_mark_staticmethod,
)

class _VariantLoweringMemberDispatch01:
    """封装 member_dispatch 相关的 MIR tag dispatch。"""

    def _emit_variant_method_dispatch(self, tag_var: MirVar, cases, case_blocks, trap_block) -> None:
        for idx, (case, case_block) in enumerate(zip(cases, case_blocks)):
            next_block = self._current_func.new_block(f"variant_method_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("variant_method_is_tag")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=tag_var),
                rhs=MirOperand(kind="const", value=case.member_index),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block

    def _emit_variant_member_method_call(
        self,
        expr: HirCall,
        receiver: MirVar,
        method: HirFunction,
        result_type,
        member_type: HirType | None = None,
    ) -> MirVar:
        lowered_args = [receiver]
        method_args = self._complete_call_args(method, list(expr.args), expr.kwargs, skip_self=True)
        lowered_method_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            method,
            param_offset=1,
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
        owner_cls_name = getattr(method, "_owner_class_name", None) or self._variant_method_receiver_class(member_type)
        mangled = function_abi_symbol_name(
            method,
            fallback_owner_name=owner_cls_name,
            origin_module=method.provenance.origin_module_name,
            current_module=getattr(self, "_module_name", None),
            externalize_imported=getattr(
                self,
                "_externalize_imported_dependencies",
                False,
            ),
        )
        self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method),
        )
        return result

    def _emit_variant_member_staticmethod_call(self, expr: HirCall, method: HirFunction, result_type) -> MirVar:
        method_args = self._complete_call_args(method, list(expr.args), expr.kwargs)
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            method,
        )
        lowered_args = self._materialize_owned_variant_call_args(lowered_args, method_args, method)
        result = self._current_func.new_var("variant_static_call")
        result.type = result_type
        owner_cls_name = getattr(method, "_owner_class_name", None)
        mangled = function_abi_symbol_name(
            method,
            fallback_owner_name=owner_cls_name,
            origin_module=method.provenance.origin_module_name,
            current_module=getattr(self, "_module_name", None),
            externalize_imported=getattr(
                self,
                "_externalize_imported_dependencies",
                False,
            ),
        )
        self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method),
        )
        return result

    def _variant_method_object_addr(self, obj) -> MirVar | None:
        if self._is_lowerable_lvalue_expr(obj):
            return self._lower_lvalue_addr(obj)
        return None

    def _variant_method_needs_member_addr(self, cases) -> bool:
        return any(
            not decorators_mark_staticmethod(
                getattr(case.method, "decorator_calls", [])
            )
            and self._is_class_value_variant_member(case.member_type)
            for case in cases
        )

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

    def _is_none_type(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirPrimitiveType) and typ.kind == PrimitiveKind.NONETYPE
