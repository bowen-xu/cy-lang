"""Interface type-object constructor table 与 tag dispatch。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

__all__: list[str] = ["TypeObjectConstructorDispatchLoweringMixin"]

from cyc.hir.nodes import (
    HirCall,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.variant_contract import (
    TypeObjectConstructorCallPayload,
    TypeObjectConstructorCase,
    TypeObjectDispatchPayload,
    VariantLoweringResult,
)
from cyc.mir.variant_host import VariantLoweringHost


class TypeObjectConstructorDispatchLoweringMixin:
    """封装 type_object_constructor 相关的 MIR tag dispatch。"""

    if TYPE_CHECKING:

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, _value: MirBasicBlock) -> None: ...

    def _emit_interface_type_object_constructor_table_call(
        self: VariantLoweringHost,
        expr: HirCall,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        table_symbol: str | None,
        result_type: HirType | None,
        *,
        result_address: MirVar | None = None,
    ) -> VariantLoweringResult:
        table_args = self._interface_type_object_constructor_table_args(expr, cases)
        if table_args is None:
            raise ValueError(
                "interface type-object constructor table call has no shared ABI argument list"
            )
        arg_exprs, constructor_arg_types = table_args
        clean_callable_arg_indices = (
            self._interface_type_object_constructor_clean_callable_arg_indices(
                cases,
                constructor_arg_types,
            )
            or set()
        )
        lowered_args: list[MirVar] = []
        for index, arg in enumerate(arg_exprs):
            expected_type = (
                constructor_arg_types[index]
                if index < len(constructor_arg_types)
                else arg.resolved_type
            )
            av, _ = self._lower_expr_with_callable_abi_context(
                arg,
                expected_type=expected_type,
                allow_clean_callable=index in clean_callable_arg_indices,
            )
            lowered_args.append(av)
        if self._type_object_constructor_call_needs_owned_arg_cleanup():
            lowered_args = self._materialize_owned_call_args(
                lowered_args,
                arg_exprs,
                constructor_arg_types,
                clean_callable_params=False,
                clean_callable_param_indices=clean_callable_arg_indices,
            )
        result = self._current_func.new_var("interface_type_ctor_table_call")
        owned_result = self._interface_type_object_constructor_uses_owned_result(
            expr, result_type
        )
        if owned_result:
            result_type = HirUnresolvedType(name="__cy_type_object_owned_result")
        result.type = result_type
        arg_callable_storage_abis = (
            self._type_object_clean_callable_storage_abis_for_args(
                constructor_arg_types,
                clean_callable_arg_indices,
            )
        )
        if table_symbol is not None:
            self._enable_type_object_constructor_table_helpers(
                table_symbol=table_symbol,
                cases=cases,
                arg_types=tuple(constructor_arg_types),
                arg_callable_abis=tuple(
                    "clean" if index in clean_callable_arg_indices else None
                    for index, _ in enumerate(constructor_arg_types)
                ),
                arg_callable_storage_abis=arg_callable_storage_abis,
            )
        unwind_label = None
        if (
            owned_result
            and result_address is not None
            and not any(
                kind == "type_object_owned_result" and name == result_address.name
                for kind, name, _ in self._cleanup_vars
            )
        ):
            self._cleanup_vars.append(
                CleanupEntry(
                    "type_object_owned_result",
                    result_address.name,
                    None,
                )
            )
        if self._interface_type_object_constructor_cases_may_unwind(cases):
            unwind_label = self._active_zero_cost_call_unwind_label()
            if unwind_label is None and (
                (owned_result and result_address is not None)
                or self._zero_cost_function_needs_cleanup()
                or self._type_object_constructor_args_may_need_owned_cleanup(
                    constructor_arg_types
                )
            ):
                unwind_label = self._zero_cost_function_cleanup_unwind_label(force=True)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL,
                dest=result,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(
                    kind="const",
                    value=TypeObjectConstructorCallPayload(
                        table_symbol=table_symbol,
                        case_count=len(cases),
                        args=lowered_args,
                        arg_types=constructor_arg_types,
                        arg_callable_abis=tuple(
                            "clean" if index in clean_callable_arg_indices else None
                            for index, _ in enumerate(constructor_arg_types)
                        ),
                        arg_callable_storage_abis=arg_callable_storage_abis,
                        variant_type=result_type,
                        result_kind="owned" if owned_result else "variant",
                        result_address=result_address,
                        unwind_label=unwind_label,
                    ),
                ),
            )
        )
        return result, result_type

    def _emit_interface_type_object_owned_constructor_local(
        self: VariantLoweringHost,
        expr: HirCall,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        table_symbol: str | None,
        result_type: HirType | None,
    ) -> tuple[MirVar, HirType]:
        """Emit an owned-erased constructor result into a cleanup-owned local slot.

        The owned result is a storage carrier, not a user-visible value.  Keeping it
        addressable lets later lowering build non-owning views from it while the
        cleanup stack still owns the erased object lifetime.
        """
        owned_type = HirUnresolvedType(name="__cy_type_object_owned_result")
        result_slot = self._current_func.new_var("type_object_owned_result_addr")
        result_slot.type = owned_type
        self._current_func.locals.append(result_slot)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )

        dispatch = expr.runtime_dispatch
        old_result_kind = dispatch.type_object_constructor_result_kind
        dispatch.type_object_constructor_result_kind = "owned"
        try:
            _, value_type = self._emit_interface_type_object_constructor_table_call(
                expr,
                type_object_value,
                cases,
                table_symbol,
                result_type,
                result_address=result_slot,
            )
        finally:
            dispatch.type_object_constructor_result_kind = old_result_kind

        if value_type is None:
            raise ValueError("owned type-object constructor 结果缺少类型")
        return result_slot, value_type

    def _interface_type_object_constructor_uses_owned_result(
        self: VariantLoweringHost,
        expr: HirCall,
        result_type: HirType | None,
    ) -> bool:
        if expr.runtime_dispatch.type_object_constructor_result_kind == "owned":
            return True
        result_type = self._canonical_type(result_type)
        return (
            isinstance(result_type, HirUnresolvedType)
            and result_type.name == "__cy_type_object_owned_result"
        )

    def _type_object_constructor_call_needs_owned_arg_cleanup(
        self: VariantLoweringHost,
    ) -> bool:
        return self._current_function_uses_zero_cost_call_cleanup()

    def _type_object_constructor_args_may_need_owned_cleanup(
        self: VariantLoweringHost,
        arg_types: Sequence[HirType | None],
    ) -> bool:
        return any(self._type_needs_cleanup(arg_type) for arg_type in arg_types or ())

    def _emit_interface_type_object_constructor_dispatch(
        self: VariantLoweringHost,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
        table_symbol: str | None = None,
    ) -> None:
        if table_symbol is not None:
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.TYPE_OBJECT_TABLE_DISPATCH,
                    lhs=MirOperand(kind="var", value=type_object_value),
                    rhs=MirOperand(
                        kind="const",
                        value=TypeObjectDispatchPayload(
                            table_symbol=table_symbol,
                            entry_kind="constructor",
                            case_labels=[
                                case_block.label for case_block in case_blocks
                            ],
                            trap_label=trap_block.label,
                        ),
                    ),
                )
            )
            return
        for idx, (case, case_block) in enumerate(zip(cases, case_blocks)):
            next_block = (
                self._current_func.new_block(f"interface_type_ctor_check{idx + 1}")
                if idx + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("interface_type_ctor_is_type")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=type_object_value),
                    rhs=MirOperand(
                        kind="const",
                        value=self._runtime_type_id(case.actual_type),
                    ),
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
