"""MIR lowering for resolved interface type-object constructors."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

__all__: list[str] = ["InterfaceTypeObjectConstructorLoweringMixin"]

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFuncType,
    HirLiteral,
    HirNameRef,
    HirParam,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, Opcode
from cyc.mir.variant_contract import (
    ConstructorDefaultArgumentKey,
    ConstructorTableArguments,
    TypeObjectConstructorCase,
    VariantLoweringResult,
    VariantNewPayload,
    resolved_type_object_constructor_cases,
)
from cyc.mir.variant_host import VariantLoweringHost


class InterfaceTypeObjectConstructorLoweringMixin:
    """Encapsulates MIR tag dispatch for type_object_constructor."""

    if TYPE_CHECKING:

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, _value: MirBasicBlock) -> None: ...

    def _param_declared_type(
        self: VariantLoweringHost,
        param: HirParam,
    ) -> HirType | None:
        return param.type_annotation or param.resolved_type

    def _lower_interface_type_object_constructor_call(
        self: VariantLoweringHost,
        expr: HirCall,
    ) -> VariantLoweringResult | None:
        cases = resolved_type_object_constructor_cases(
            expr.runtime_dispatch.interface_type_object_constructor_cases
        )
        if not cases:
            return None

        type_object_value, _ = self._lower_expr(expr.callee)
        result_type = expr.resolved_type
        dispatch = expr.runtime_dispatch
        target_name = dispatch.type_object_constructor_target_name
        table_symbol = None
        if target_name is not None:
            table_symbol = self._register_type_object_constructor_table(
                target_name=target_name, cases=cases
            )
            dispatch.type_object_constructor_table_symbol = table_symbol
        if self._can_emit_interface_type_object_constructor_table_call(
            expr, cases, table_symbol
        ):
            return self._emit_interface_type_object_constructor_table_call(
                expr, type_object_value, cases, table_symbol, result_type
            )

        result_slot = self._current_func.new_var("interface_type_ctor_result_addr")
        result_slot.type = result_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )

        merge_block = self._current_func.new_block("interface_type_ctor_merge")
        case_blocks = [
            self._current_func.new_block(f"interface_type_ctor_case{index}")
            for index, _ in enumerate(cases)
        ]
        trap_block = self._current_func.new_block("interface_type_ctor_bad_type")
        self._emit_interface_type_object_constructor_dispatch(
            type_object_value, cases, case_blocks, trap_block, table_symbol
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
            boxed = self._current_func.new_var("interface_type_ctor_boxed")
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
        result_var = self._current_func.new_var("interface_type_ctor_result")
        result_var.type = result_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result_var,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result_var, result_type

    def _can_emit_interface_type_object_constructor_table_call(
        self: VariantLoweringHost,
        expr: HirCall,
        cases: Sequence[TypeObjectConstructorCase],
        table_symbol: str | None,
        *,
        owned_result: bool | None = None,
    ) -> bool:
        if table_symbol is None:
            return False
        table_args = self._interface_type_object_constructor_table_args(expr, cases)
        if table_args is None:
            return False
        constructor_may_unwind = (
            self._interface_type_object_constructor_cases_may_unwind(cases)
        )
        if owned_result is None:
            owned_result = self._interface_type_object_constructor_uses_owned_result(
                expr, expr.resolved_type
            )
        if (
            not self._current_function_can_use_clean_dynamic_dispatch()
            and constructor_may_unwind
        ):
            return False
        if constructor_may_unwind and not self._uses_zero_cost_exceptions():
            return False
        arg_exprs, expected_arg_types = table_args
        clean_callable_arg_indices = (
            self._interface_type_object_constructor_clean_callable_arg_indices(
                cases, expected_arg_types
            )
        )
        if clean_callable_arg_indices is None:
            return False
        for index in clean_callable_arg_indices:
            if index >= len(arg_exprs) or index >= len(expected_arg_types or ()):
                continue
            expected_type = self._canonical_type(expected_arg_types[index])
            if isinstance(
                expected_type, HirFuncType
            ) and not self._expr_lowers_to_clean_callable(arg_exprs[index]):
                return False
        for index, arg_type in enumerate(expected_arg_types or ()):
            if (
                index not in clean_callable_arg_indices
                and self._type_contains_runtime_callable_storage(arg_type)
            ):
                return False
        for case in cases:
            ctor = case.constructor
            if ctor is None:
                continue
            if not self._function_supports_zero_cost_fast_path(ctor):
                return False
        return True

    def _interface_type_object_constructor_clean_callable_arg_indices(
        self: VariantLoweringHost,
        cases: Sequence[TypeObjectConstructorCase],
        expected_arg_types: Sequence[HirType | None],
    ) -> set[int] | None:
        clean_indices: set[int] = set()
        for index, expected_type in enumerate(expected_arg_types or ()):
            expected_type = self._canonical_type(expected_type)
            if not self._type_object_param_type_can_use_clean_callable_storage_abi(
                expected_type
            ):
                continue
            for case in cases:
                ctor = case.constructor
                if ctor is None:
                    return None
                if not self._function_supports_zero_cost_fast_path(ctor):
                    return None
                params = list(ctor.params)
                param_offset = 1 if params and params[0].name == "self" else 0
                param_index = param_offset + index
                if param_index >= len(params):
                    return None
                actual_type = self._canonical_type(
                    self._param_declared_type(params[param_index])
                )
                if not self._type_object_param_type_can_use_clean_callable_storage_abi(
                    actual_type
                ) or not semantic_types_equal(actual_type, expected_type):
                    return None
            clean_indices.add(index)
        return clean_indices

    def _type_object_clean_callable_storage_abis_for_args(
        self: VariantLoweringHost,
        arg_types: Sequence[HirType | None],
        clean_indices: set[int],
    ) -> tuple[CallableStorageAbi | None, ...]:
        return tuple(
            self._callable_storage_abi_for_clean_signature(arg_type)
            if index in clean_indices
            else None
            for index, arg_type in enumerate(arg_types or ())
        )

    def _interface_type_object_constructor_table_args(
        self: VariantLoweringHost,
        _expr: HirCall,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> ConstructorTableArguments | None:
        """Return the single positional ABI argument list usable by a table call.

        The boxed constructor helper ABI is shared by all entries in a dispatch
        table.  It is safe to lower the fast path for multiple cases only when
        every case consumes the same user-provided expressions in the same
        constructor-parameter order and with the same closed parameter types.
        Defaults are accepted only when there is no runtime choice between
        actual-specific defaults, or when every actual contributes the same
        side-effect-free literal default at the same ABI position.
        """
        allow_defaults = len(cases) == 1
        expected_args: list[HirExpression] | None = None
        expected_arg_keys: (
            tuple[tuple[str, int | ConstructorDefaultArgumentKey], ...] | None
        ) = None
        expected_arg_types: tuple[HirType | None, ...] | None = None
        for case in cases:
            ctor = case.constructor
            case_args = list(case.arguments)
            case_kwargs = dict(case.keyword_arguments)
            if ctor is None:
                completed_args: list[HirExpression] = []
                arg_keys: list[tuple[str, int | ConstructorDefaultArgumentKey]] = []
                arg_types: tuple[HirType | None, ...] = ()
                if case_args or case_kwargs:
                    return None
            else:
                completed_args = self._complete_call_args(
                    ctor, case_args, case_kwargs, skip_self=True
                )
                params = list(ctor.params)
                param_offset = 1 if params and params[0].name == "self" else 0
                params = params[param_offset : param_offset + len(completed_args)]
                if len(params) != len(completed_args):
                    return None
                arg_types = tuple(self._param_declared_type(param) for param in params)
                arg_keys = []
                for index, (arg, param) in enumerate(zip(completed_args, params)):
                    if index < len(case_args) or param.name in case_kwargs:
                        arg_keys.append(("provided", id(arg)))
                    elif allow_defaults:
                        arg_keys.append(("default", id(arg)))
                    else:
                        default_key = (
                            self._interface_type_object_constructor_default_arg_key(arg)
                        )
                        if default_key is None:
                            return None
                        arg_keys.append(("default", default_key))
                for arg, param_type in zip(completed_args, arg_types):
                    arg_type = arg.resolved_type
                    if not semantic_types_equal(
                        self._canonical_type(arg_type),
                        self._canonical_type(param_type),
                    ):
                        return None
            if expected_args is None:
                expected_args = completed_args
                expected_arg_keys = tuple(arg_keys)
                expected_arg_types = arg_types
                continue
            if len(completed_args) != len(expected_args):
                return None
            if tuple(arg_keys) != expected_arg_keys:
                return None
            if expected_arg_types is None:
                return None
            if len(arg_types) != len(expected_arg_types):
                return None
            for left_type, right_type in zip(arg_types, expected_arg_types):
                if not semantic_types_equal(
                    self._canonical_type(left_type),
                    self._canonical_type(right_type),
                ):
                    return None
        if expected_args is None:
            return None
        return list(expected_args), tuple(expected_arg_types or ())

    def _interface_type_object_constructor_default_arg_key(
        self: VariantLoweringHost,
        arg: HirExpression,
    ) -> ConstructorDefaultArgumentKey | None:
        if isinstance(arg, HirLiteral):
            return ConstructorDefaultArgumentKey.from_literal(arg)
        return None

    def _interface_type_object_constructor_cases_may_unwind(
        self: VariantLoweringHost,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> bool:
        for case in cases:
            ctor = case.constructor
            if ctor is None:
                continue
            if self._function_exception_effect_summary(ctor, set()).may_unwind:
                return True
        return False
