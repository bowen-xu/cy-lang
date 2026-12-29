"""Return statement dispatch and return-type ownership selection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirExpression,
    HirFuncType,
    HirRefType,
    HirReturn,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUrefType,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.exception_lowering_state import ReturnStagingCleanupHost
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower_contract import (
    ReturnCopyPayload,
    mir_function_return_callable_storage_abi,
    mir_function_return_type,
    required_mir_function_return_type,
)
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = [
    "ReturnDispatchLoweringMixin",
    "ReturnDispatchLoweringOrchestrator",
]


@dataclass(slots=True)
class ReturnDispatchLoweringOrchestrator:
    """Own return dispatch and return-value ownership selection."""

    host: LoweringHost

    def lower(self, stmt: HirReturn) -> None:
        """Lower a return statement and emit exit cleanup according to the function ABI."""

        host = self.host
        host._emit_finally_override_exception_cleanup()
        host._emit_zero_cost_finally_override_exception_cleanup()
        if host._current_block.terminator is not None:
            return

        mir_function = host._current_func
        assert mir_function is not None, (
            "return lowering requires an active MIR function"
        )
        return_type = mir_function_return_type(mir_function)
        if stmt.value and host._is_none_type(return_type):
            _ = host._lower_expr(stmt.value)
            if not host._emit_return_exit_cleanups():
                return
            host._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        elif stmt.value:
            pre_cleanup_len = len(host._cleanup_vars)
            value, value_type = host._lower_expr(stmt.value)
            moved_class_temp = self._direct_return_rvalue_class_temp(
                value=value,
                mir_function=mir_function,
                min_cleanup_index=pre_cleanup_len,
            )
            if moved_class_temp is not None:
                value = self._load_direct_return_class_temp(
                    moved_class_temp,
                    mir_function,
                )
            else:
                value = self.prepare_value(
                    source_expr=stmt.value,
                    value=value,
                    value_type=value_type,
                    mir_function=mir_function,
                )
                if host._finally_stack and self._needs_finally_return_staging(
                    value=value,
                    return_type=return_type,
                ):
                    staged_value = self._run_finally_with_staged_return_value(
                        value=value,
                        return_type=return_type,
                        mir_function=mir_function,
                    )
                    if staged_value is None:
                        return
                    host._current_block.terminator = MirInstr(
                        opcode=Opcode.RET,
                        lhs=MirOperand(kind="var", value=staged_value),
                    )
                    return
            if not host._emit_return_exit_cleanups(
                moved_class_temp=moved_class_temp
            ):
                return
            host._current_block.terminator = MirInstr(
                opcode=Opcode.RET,
                lhs=MirOperand(kind="var", value=value),
            )
        else:
            if not host._emit_return_exit_cleanups():
                return
            host._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)

    def prepare_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        """Convert an expression result into a MIR value conforming to the function return ownership convention."""

        # Step 1: class/tuple address temporaries only need materialization; they already have independent return ownership.
        materialized = self.materialize_direct_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )
        if materialized is not None:
            return materialized

        # Step 2: select copy/move rules by return type and synchronize recursive callable ABI metadata.
        host = self.host
        return_type = host._canonical_type(mir_function_return_type(mir_function))
        if isinstance(return_type, HirArrayType):
            return self.prepare_array_value(value, mir_function)
        if isinstance(return_type, HirFuncType):
            return host._prepare_callable_return_value(value, mir_function)
        if isinstance(return_type, HirTupleType):
            return host._prepare_tuple_return_value(value, mir_function)
        if is_variant_family_type(return_type):
            return host._prepare_variant_return_value(value, mir_function)
        return_class_name = host._class_name_from_type(return_type)
        if (
            return_class_name is not None
            and return_type is not None
            and not value.owns_cleanup_resource("class")
            and host._class_needs_owned_value_copy(return_class_name)
        ):
            return self._copy_class_return_value(value, return_type, mir_function)
        return value

    def _direct_return_rvalue_class_temp(
        self,
        *,
        value: MirVar,
        mir_function: MirFunction,
        min_cleanup_index: int = 0,
    ) -> MirVar | None:
        """Return an anonymous class temporary slot created during the return expression for direct ownership transfer."""

        host = self.host
        return_type = mir_function_return_type(mir_function)
        if isinstance(return_type, (HirRefType, HirCrefType, HirVrefType)):
            return None
        return_class_name = host._class_name_from_type(host._canonical_type(return_type))
        if (
            return_class_name is None
            or value.type_hint != return_class_name
            or not host._class_has_cleanup_effect(return_class_name)
        ):
            return None
        if not host._cleanup_vars or any(
            bound is value for bound in host._var_map.values()
        ):
            return None
        for entry in reversed(host._cleanup_vars[min_cleanup_index:]):
            if entry.kind == "class" and entry.variable_name == value.name:
                return value
        return None

    def _load_direct_return_class_temp(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Load the return value from an anonymous class temporary slot about to transfer ownership, avoiding redundant copies and temporary destruction."""

        return_type = mir_function_return_type(mir_function)
        loaded_value = mir_function.new_var("retval")
        loaded_value.type = return_type
        loaded_value.mark_cleanup_resource_owned("class")
        self.host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        return loaded_value

    def prepare_callable_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Move an owned callable environment, or copy it before returning for borrowed values."""

        host = self.host
        if value.consume_callable_environment_ownership():
            host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        copied_value = mir_function.new_var("callable_ret")
        return_type = required_mir_function_return_type(mir_function)
        copied_value.type = return_type
        host._copy_callable_storage_abi(copied_value, value)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALLABLE_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=ReturnCopyPayload(
                        value_type=return_type,
                        callable_storage_abi=value.callable_storage_abi,
                    ).as_metadata(),
                ),
            )
        )
        return copied_value

    def _copy_class_return_value(
        self,
        value: MirVar,
        return_type: HirType,
        mir_function: MirFunction,
    ) -> MirVar:
        """Deep-copy a class return value containing managed fields before function exit cleanup."""

        copied_value = mir_function.new_var("class_ret")
        copied_value.type = return_type
        self.host._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.mark_cleanup_resource_owned("class")
        self.host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CLASS_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="const", value=return_type),
            )
        )
        return copied_value

    def materialize_direct_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        """Materialize address values that already have independent ownership; delegate other values to type-specific paths."""

        is_reference_return = isinstance(
            mir_function_return_type(mir_function),
            (HirRefType, HirCrefType, HirVrefType),
        )
        if value.type_hint and not is_reference_return:
            return_type = mir_function_return_type(mir_function)
            loaded_value = mir_function.new_var("retval")
            loaded_value.type = return_type
            self.host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=loaded_value,
                    lhs=MirOperand(kind="var", value=value),
                )
            )
            canonical_return = self.host._canonical_type(return_type)
            return_class_name = self.host._class_name_from_type(canonical_return)
            if (
                return_class_name is not None
                and canonical_return is not None
                and self.host._class_needs_owned_value_copy(return_class_name)
            ):
                return self._copy_class_return_value(
                    loaded_value, canonical_return, mir_function
                )
            return loaded_value

        if not isinstance(source_expr, HirTupleLiteral):
            return None

        loaded_value = mir_function.new_var("retval")
        loaded_value.type = value_type
        self.host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        return loaded_value

    def prepare_array_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Copy an array return value while preserving element recursive callable ABI metadata."""

        loaded_value = mir_function.new_var("retval")
        return_type = required_mir_function_return_type(mir_function)
        loaded_value.type = return_type
        host = self.host
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        host._copy_callable_storage_abi_preserving_existing(loaded_value, value)
        return_storage_abi = (
            loaded_value.callable_storage_abi
            or value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        copied_value = mir_function.new_var("array_ret")
        copied_value.type = return_type
        host._copy_callable_storage_abi_preserving_existing(copied_value, loaded_value)
        copied_value.callable_storage_abi = return_storage_abi
        if return_storage_abi is not None:
            host._apply_projected_callable_storage_metadata(
                copied_value,
                return_type,
                {"callable_storage_abi": return_storage_abi},
            )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ARRAY_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=loaded_value),
                rhs=MirOperand(
                    kind="const",
                    value=ReturnCopyPayload(
                        value_type=return_type,
                        callable_storage_abi=return_storage_abi,
                    ).as_metadata(),
                ),
            )
        )
        return copied_value

    def _needs_finally_return_staging(
        self,
        *,
        value: MirVar,
        return_type: HirType | None,
    ) -> bool:
        host = self.host
        canonical = host._canonical_type(return_type)
        if canonical is None or isinstance(
            canonical, (HirRefType, HirCrefType, HirUrefType, HirVrefType)
        ):
            return False
        staging_host = cast(ReturnStagingCleanupHost, cast(object, host))
        if isinstance(canonical, HirArrayType):
            return staging_host.return_type_needs_cleanup(canonical)
        if isinstance(canonical, HirFuncType):
            return True
        if isinstance(canonical, HirTupleType):
            return staging_host.return_tuple_needs_cleanup(canonical)
        if is_variant_family_type(canonical):
            return staging_host.return_variant_needs_cleanup(canonical)
        return_class_name = host._class_name_from_type(canonical)
        return (
            return_class_name is not None
            and host._class_has_cleanup_effect(return_class_name)
            and value.owns_cleanup_resource("class")
        )

    def _run_finally_with_staged_return_value(
        self,
        *,
        value: MirVar,
        return_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        host = self.host
        canonical = host._canonical_type(return_type)
        assert canonical is not None
        staging_host = cast(ReturnStagingCleanupHost, cast(object, host))

        staging_slot = mir_function.new_var("finally_return_staging")
        staging_slot.type = canonical
        host._copy_callable_storage_abi_preserving_existing(staging_slot, value)
        if value.callable_abi is not None:
            staging_slot.callable_abi = value.callable_abi
        elif mir_function.return_callable_abi is not None:
            staging_slot.callable_abi = mir_function.return_callable_abi
            value.callable_abi = mir_function.return_callable_abi
        return_class_name = host._class_name_from_type(canonical)
        if return_class_name is not None:
            staging_slot.type_hint = return_class_name

        entry_block = mir_function.entry_block or host._current_block
        insert_idx = 0
        while insert_idx < len(entry_block.instructions):
            instr = entry_block.instructions[insert_idx]
            if not isinstance(instr, MirInstr) or instr.opcode != Opcode.ALLOCA:
                break
            insert_idx += 1
        entry_block.instructions.insert(
            insert_idx, MirInstr(opcode=Opcode.ALLOCA, dest=staging_slot)
        )
        mir_function.locals.append(staging_slot)

        if isinstance(canonical, HirArrayType):
            value.mark_cleanup_resource_owned("array")
        elif isinstance(canonical, HirFuncType):
            value.mark_callable_environment_owned(True)
        elif isinstance(canonical, HirTupleType):
            value.mark_tuple_environment_owned(True)
        elif is_variant_family_type(canonical):
            value.mark_cleanup_resource_owned("variant")

        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=staging_slot),
            )
        )

        reusable_pads = staging_host.reusable_return_cleanup_landing_pads()
        saved_pads_len = len(reusable_pads)
        staging_host.register_return_staging_temp_slot(staging_slot.name, canonical)
        try:
            host._emit_active_finally_bodies()
            if host._current_block.terminator is not None:
                return None
            host._emit_dynamic_cleanup_deactivate_for_alloc(staging_slot)
            self._remove_staging_cleanup_entries(staging_slot.name)
            del reusable_pads[saved_pads_len:]
        finally:
            self._remove_staging_cleanup_entries(staging_slot.name)
            del reusable_pads[saved_pads_len:]

        loaded_value = mir_function.new_var("staged_retval")
        loaded_value.type = return_type
        host._copy_callable_storage_abi_preserving_existing(loaded_value, staging_slot)
        if staging_slot.callable_abi is not None:
            loaded_value.callable_abi = staging_slot.callable_abi
        if return_class_name is not None:
            loaded_value.mark_cleanup_resource_owned("class")
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=staging_slot),
            )
        )

        saved_finally_stack = list(host._finally_stack)
        host._finally_stack.clear()
        try:
            if not host._emit_return_exit_cleanups():
                return None
        finally:
            host._finally_stack[:] = saved_finally_stack
        return loaded_value

    def _remove_staging_cleanup_entries(self, slot_name: str) -> None:
        cleanup_vars = self.host._cleanup_vars
        for index in range(len(cleanup_vars) - 1, -1, -1):
            if cleanup_vars[index].variable_name == slot_name:
                del cleanup_vars[index]


class ReturnDispatchLoweringMixin:
    """Compatibility facade delegating to the return lowering collaborator."""

    def _lower_return(self: LoweringHost, stmt: HirReturn) -> None:
        ReturnDispatchLoweringOrchestrator(self).lower(stmt)

    def _prepare_return_value(
        self: LoweringHost,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        return ReturnDispatchLoweringOrchestrator(self).prepare_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )

    def _materialize_direct_return_value(
        self: LoweringHost,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        return ReturnDispatchLoweringOrchestrator(self).materialize_direct_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )

    def _prepare_array_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return ReturnDispatchLoweringOrchestrator(self).prepare_array_value(
            value,
            mir_function,
        )

    def _prepare_callable_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return ReturnDispatchLoweringOrchestrator(self).prepare_callable_value(
            value,
            mir_function,
        )
