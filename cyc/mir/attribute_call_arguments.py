"""Argument ABI and receiver adjustment lowering for attribute calls."""

from __future__ import annotations

from typing import cast

from cyc.hir.class_layout import class_base_field_offset
from cyc.hir.decorators import DECORATOR_HANDLERS
from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.attribute_call_contract import (
    mir_hir_type,
)
from cyc.mir.attribute_call_host import AttributeCallLoweringContext
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    snapshot_by_value_class_arg,
)
from cyc.mir.call_ordered_args import (
    OrderedCallLoweringHost,
    lower_ordered_call_arguments,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["AttributeCallArgumentsAndReceiverLoweringMixin"]


class AttributeCallArgumentsAndReceiverLoweringMixin:
    """Lower attribute call arguments and adjust receivers for inherited methods."""

    def _lower_attr_call_args_with_callable_abi(
        self: AttributeCallLoweringContext,
        args: list[HirExpression],
        resolved_func: HirFunction | None,
        *,
        param_offset: int = 0,
        allow_clean_callable_arg: bool | None = None,
        clean_callable_param_indices: set[int] | None = None,
        load_class_value_args: bool = False,
        call_expr: HirCall | None = None,
    ) -> list[MirVar]:
        params = resolved_func.params if resolved_func is not None else []
        if allow_clean_callable_arg is None:
            allow_clean_callable_arg = self._call_site_uses_clean_value_param_abi(
                resolved_func
            )
        if call_expr is not None:
            return lower_ordered_call_arguments(
                cast(OrderedCallLoweringHost, cast(object, self)),
                call_expr,
                args,
                resolved_func=resolved_func,
                param_offset=param_offset,
                allow_clean_callable_arg=allow_clean_callable_arg,
                clean_callable_param_indices=clean_callable_param_indices,
                post_process=(
                    self._load_closed_class_value_arg
                    if load_class_value_args
                    else None
                ),
            )

        non_captured_limit = (
            max(0, len(params) - len(resolved_func.captured_vars))
            if resolved_func is not None
            else len(params)
        )
        lowered: list[MirVar] = []
        for index, argument in enumerate(args):
            param_index = index + param_offset
            param_node = params[param_index] if param_index < len(params) else None
            expected_type = (
                params[param_index].type_annotation or params[param_index].resolved_type
                if param_index < len(params)
                else argument.resolved_type
            )
            allow_clean = (
                param_index in clean_callable_param_indices
                if clean_callable_param_indices is not None
                else allow_clean_callable_arg
            )
            argument_var, _ = self._lower_expr_with_callable_abi_context(
                argument,
                expected_type=expected_type,
                allow_clean_callable=allow_clean,
            )
            argument_var = snapshot_by_value_class_arg(
                cast(CallClassSnapshotHost, cast(object, self)),
                argument_var,
                expected_type,
                param=param_node,
                is_captured_param=(
                    param_node is not None and param_index >= non_captured_limit
                ),
                is_lvalue_arg=False,
            )
            if load_class_value_args:
                argument_var = self._load_closed_class_value_arg(
                    argument_var,
                    expected_type,
                )
            lowered.append(argument_var)
        return lowered

    def _materialize_owned_attr_call_args(
        self: AttributeCallLoweringContext,
        lowered_args: list[MirVar],
        arg_exprs: list[HirExpression],
        resolved_func: HirFunction | None,
        *,
        param_offset: int = 0,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]:
        if not self._attr_call_needs_owned_arg_cleanup():
            return lowered_args
        params = resolved_func.params if resolved_func is not None else []
        return self._materialize_owned_call_args(
            lowered_args,
            arg_exprs,
            params,
            param_offset=param_offset,
            clean_callable_params=self._call_site_uses_clean_value_param_abi(
                resolved_func
            ),
            clean_callable_param_indices=clean_callable_param_indices,
        )

    def _attr_call_needs_owned_arg_cleanup(self: AttributeCallLoweringContext) -> bool:
        return self._current_function_uses_zero_cost_call_cleanup()

    def _load_closed_class_value_arg(
        self: AttributeCallLoweringContext,
        argument_var: MirVar,
        expected_type: HirType | None,
    ) -> MirVar:
        canonical_type = self._canonical_type(expected_type)
        if not isinstance(canonical_type, HirUnresolvedType):
            return argument_var
        if canonical_type.name not in self._classes or argument_var.type_hint is None:
            return argument_var

        loaded = self._current_func.new_var("class_arg")
        loaded.type = canonical_type
        loaded.mark_cleanup_resource_owned("class")
        loaded.call_class_snapshot_guard = argument_var.call_class_snapshot_guard
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded,
                lhs=MirOperand(kind="var", value=argument_var),
            )
        )
        return loaded

    def _mark_attr_call_callable_return_abi(
        self: AttributeCallLoweringContext,
        result: MirVar,
        resolved_func: HirFunction | None,
    ) -> None:
        result_type = self._canonical_type(mir_hir_type(result))
        self._mark_callable_result_storage_abi_from_function(
            result,
            result_type,
            resolved_func,
        )

    def _method_binds_receiver(
        self, method: HirFunction | None
    ) -> bool:
        if method is None:
            return True
        decorators = method.decorator_calls
        return not any(
            (handler := DECORATOR_HANDLERS.get(decorator.name)) is not None
            and handler.strips_implicit_self
            for decorator in decorators
        )

    def _adjust_method_receiver_to_owner(
        self: AttributeCallLoweringContext,
        obj_var: MirVar,
        cls_name: str,
        owner_cls_name: str,
    ) -> MirVar:
        if cls_name == owner_cls_name:
            return obj_var
        cls = self._classes.get(cls_name)
        if cls is None or owner_cls_name not in self._class_fields:
            return obj_var
        offset = class_base_field_offset(cls, owner_cls_name, self._classes)
        if offset is None or offset == 0:
            return obj_var

        receiver = self._current_func.new_var("base_receiver")
        receiver.type = HirUnresolvedType(name=owner_cls_name)
        receiver.type_hint = owner_cls_name
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=receiver,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=offset),
            )
        )
        return receiver
