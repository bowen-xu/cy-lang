"""Vref dispatch and primitive method lowering for attribute calls."""

from __future__ import annotations

from typing import cast

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUrefType,
    HirVrefType,
)
from cyc.mir.attribute_call_contract import (
    AttributeCallResult,
    VrefCallPayload,
    VrefMethodPointerPayload,
    VrefRawObjectPayload,
    resolved_call_function,
)
from cyc.mir.attribute_call_host import AttributeCallLoweringContext
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    release_call_class_arg_snapshots,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["AttributeCallVrefAndPrimitiveLoweringMixin"]


class AttributeCallVrefAndPrimitiveLoweringMixin:
    """Lower clean-vref indirect calls and primitive built-in methods."""

    def _lower_vref_method_call(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult:
        obj_var, _ = self._lower_expr(obj)
        resolved_method = resolved_call_function(expr)
        if resolved_method is None:
            raise NotImplementedError(f"unresolved vref method call: {method_name}")

        clean_vref_call = (
            self._vref_dynamic_call_can_use_clean_abi(expr)
            and self._current_function_can_use_clean_dynamic_dispatch()
        )
        if not clean_vref_call:
            name = resolved_method.source_name or resolved_method.name or method_name
            raise TypeError(
                f"{name}: unsupported legacy vref dynamic call; use clean vref ABI"
            )
        obj_var.vref_abi = "clean"

        method_args = self._complete_call_args(
            resolved_method,
            list(expr.args),
            expr.kwargs,
            skip_self=True,
        )
        clean_param_indices = {
            index
            for index in range(len(resolved_method.params))
            if self._vref_method_param_uses_clean_callable_abi(
                resolved_method,
                index,
            )
        }
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            resolved_method,
            param_offset=1,
            allow_clean_callable_arg=False,
            clean_callable_param_indices=clean_param_indices,
            load_class_value_args=True,
            call_expr=expr,
        )
        lowered_args = self._materialize_owned_attr_call_args(
            lowered_args,
            method_args,
            resolved_method,
            param_offset=1,
            clean_callable_param_indices=clean_param_indices,
        )

        vref_type = self._canonical_type(obj.resolved_type)
        if not isinstance(vref_type, HirVrefType):
            raise TypeError("vref method lowering requires HirVrefType receiver")
        payload = VrefCallPayload(
            method=resolved_method,
            args=lowered_args,
            target_type=vref_type.inner,
            vref_abi="clean",
        )

        result = self._current_func.new_var("vcall")
        result.type = expr.resolved_type
        result_type = self._canonical_type(expr.resolved_type)
        self._mark_callable_result_storage_abi(
            result,
            result_type,
            returns_clean_callable=isinstance(result_type, HirFuncType),
            returns_clean_list=isinstance(result_type, HirListType),
            returns_clean_dict=isinstance(result_type, HirDictType),
            returns_clean_set=isinstance(result_type, HirSetType),
            returns_clean_tuple=isinstance(result_type, HirTupleType),
        )
        self._mark_ref_inner_clean_callable_storage_abi(result, result_type)

        unwind_label = self._clean_vref_call_unwind_label()
        release_call_class_arg_snapshots(
            cast(CallClassSnapshotHost, cast(object, self)),
            lowered_args,
        )
        if unwind_label is not None:
            self._emit_clean_vref_invoke(
                obj_var=obj_var,
                method=resolved_method,
                target_type=vref_type.inner,
                lowered_args=lowered_args,
                result=result,
                return_type=expr.resolved_type,
                unwind_label=unwind_label,
            )
            return result, expr.resolved_type

        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=result,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=payload),
            )
        )
        return result, expr.resolved_type

    def _clean_vref_call_unwind_label(self: AttributeCallLoweringContext) -> str | None:
        active_label = self._active_zero_cost_call_unwind_label()
        if active_label is not None:
            return active_label
        if not self._clean_vref_call_may_unwind_for_function_cleanup(True):
            return None
        return self._zero_cost_function_cleanup_unwind_label(force=True)

    def _emit_clean_vref_invoke(
        self: AttributeCallLoweringContext,
        *,
        obj_var: MirVar,
        method: HirFunction,
        target_type: HirType,
        lowered_args: list[MirVar],
        result: MirVar,
        return_type: HirType | None,
        unwind_label: str,
    ) -> None:
        raw_obj = self._current_func.new_var("vref_obj")
        raw_obj.type = HirUrefType()
        raw_payload = VrefRawObjectPayload(extract_raw_object=True)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=raw_obj,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=raw_payload),
            )
        )
        function_var = self._current_func.new_var("vref_fn")
        pointer_payload = VrefMethodPointerPayload(
            extract_method_ptr=True,
            method=method,
            target_type=target_type,
            vref_abi="clean",
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=function_var,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=pointer_payload),
            )
        )
        _ = self._emit_zero_cost_invoke_call(
            callee=MirOperand(kind="var", value=function_var),
            args=[raw_obj, *lowered_args],
            dest=result,
            return_type=return_type,
            unwind_label=unwind_label,
        )

    def _clean_vref_call_may_unwind_for_function_cleanup(
        self: AttributeCallLoweringContext,
        clean_vref_call: bool,
    ) -> bool:
        if not clean_vref_call:
            return False
        if self._active_zero_cost_unwind_label() is not None:
            return False
        if self._active_zero_cost_catch_cleanup_label() is not None:
            return False
        return self._zero_cost_function_needs_cleanup()

    def _lower_primitive_method_call(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult | None:
        obj_type = self._canonical_type(obj.resolved_type)
        primitive_target = self._primitive_method_target(obj_type, method_name)
        if primitive_target is False:
            return None

        obj_var, _ = self._lower_expr(obj)
        if primitive_target is None:
            return obj_var, expr.resolved_type

        result = self._current_func.new_var("method")
        result.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                dest=result,
                lhs=MirOperand(kind="const", value=primitive_target),
                rhs=MirOperand(kind="const", value=[obj_var]),
            )
        )
        return result, expr.resolved_type
