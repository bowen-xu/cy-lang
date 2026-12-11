"""Emit IR for querying and destroying type-object owned result layouts."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.owned_result_destroy_wrapper import owned_result_destroy_wrapper
from cyc.codegen.vref_table_codegen_contracts import (
    VrefTableIRValueLike,
    mir_instruction_dest,
    mir_instruction_lhs,
    mir_operand_string,
)
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.mir.ir import MirInstr
from cyc.vref_abi import (
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
)

__all__: list[str] = ["VrefTableCodegenResultLayoutMixin"]


class VrefTableCodegenResultLayoutMixin:
    """Emit owned result layout lookup, field projection, and destruction."""

    def _emit_type_object_result_layout_lookup_value(
        self: VrefTableCodegenHost,
        type_id: VrefTableIRValueLike,
        *,
        name: str,
    ) -> VrefTableIRValueLike:
        """Look up the owned result layout descriptor by runtime type id."""

        index_global = self._find_global(TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL)
        count_global = self._find_global(TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL)
        if not self._is_global_variable_value(
            index_global
        ) or not self._is_global_variable_value(count_global):
            raise TypeError(
                "TYPE_OBJECT_RESULT_LAYOUT_LOOKUP requires emitted result layout "
                + "index globals"
            )

        current_func = self._current_function()
        result_name = name.strip("%") or "type_object_result_layout"
        done_block = self._append_basic_block(current_func, f"{result_name}_done")
        trap_block = self._append_basic_block(current_func, f"{result_name}_bad_type")
        cond_block = self._append_basic_block(current_func, f"{result_name}_scan")
        check_block = self._append_basic_block(current_func, f"{result_name}_check")
        next_block = self._append_basic_block(current_func, f"{result_name}_next")
        found_block = self._append_basic_block(current_func, f"{result_name}_found")

        result_slot = self._alloca(
            self._ptr_to(self._type_object_result_layout_descriptor_type),
            name=f"{result_name}_slot",
        )
        index_slot = self._alloca(self._int64, name="type_object_result_layout_index")
        _ = self._store(self._const_i64(0), index_slot)

        entry_ptr_type = self._ptr_to(self._type_object_result_layout_descriptor_type)
        layouts_ptr = self._bitcast(
            index_global,
            self._ptr_to(entry_ptr_type),
            name="type_object_result_layouts",
        )
        layout_count = self._load(count_global, name="type_object_result_layout_count")
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        index = self._load(index_slot, name="type_object_result_layout_index_value")
        has_entry = self._icmp_unsigned(
            "<",
            index,
            layout_count,
            name="type_object_result_layout_has_entry",
        )
        _ = self._cbranch(has_entry, check_block, trap_block)

        self._position_at_end(check_block)
        layout_ptr_ptr = self._gep(
            layouts_ptr,
            [index],
            name="type_object_result_layout_slot",
        )
        layout_ptr = self._load(layout_ptr_ptr, name="type_object_result_layout")
        layout_ptr = self._bitcast(
            layout_ptr,
            entry_ptr_type,
            name="type_object_result_layout_typed",
        )
        actual_type_id_ptr = self._gep(
            layout_ptr,
            [self._const_i32(0), self._const_i32(1)],
            name="type_object_result_layout_actual_type_id_ptr",
        )
        actual_type_id = self._load(
            actual_type_id_ptr,
            name="type_object_result_layout_actual_type_id",
        )
        is_match = self._icmp_unsigned(
            "==",
            type_id,
            actual_type_id,
            name="type_object_result_layout_match",
        )
        _ = self._cbranch(is_match, found_block, next_block)

        self._position_at_end(next_block)
        next_index = self._add(
            index,
            self._const_i64(1),
            name="type_object_result_layout_next_index",
        )
        _ = self._store(next_index, index_slot)
        _ = self._branch(cond_block)

        self._position_at_end(found_block)
        _ = self._store(layout_ptr, result_slot)
        _ = self._branch(done_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()

        self._position_at_end(done_block)
        return self._load(result_slot, name=result_name)

    def _emit_type_object_result_layout_lookup(
        self: VrefTableCodegenHost, instr: MirInstr
    ) -> None:
        """Emit a MIR result-layout lookup instruction."""

        destination = mir_instruction_dest(instr)
        type_id = self._get_operand(mir_instruction_lhs(instr))
        result = self._emit_type_object_result_layout_lookup_value(
            type_id,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, result)

    def _emit_type_object_owned_result_field(
        self: VrefTableCodegenHost, instr: MirInstr
    ) -> None:
        """Emit a MIR owned-result field projection instruction."""

        destination = mir_instruction_dest(instr)
        value = self._get_operand(mir_instruction_lhs(instr))
        field = mir_operand_string(instr.rhs, field="owned-result field")
        result = self._type_object_owned_result_field_value(
            value,
            field,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, result)

    def _type_object_owned_result_field_value(
        self: VrefTableCodegenHost,
        value: VrefTableIRValueLike,
        field: str,
        *,
        name: str,
    ) -> VrefTableIRValueLike:
        """Load the specified field from an owned-result value or storage address."""

        field_indexes = {
            "actual_type_id": 0,
            "data": 1,
            "layout": 2,
        }
        if field not in field_indexes:
            raise TypeError(f"unknown type-object owned result field: {field!r}")
        result_name = name or f"type_object_owned_result_{field}"
        if self._is_pointer_type(value.type):
            field_ptr = self._gep(
                value,
                [self._const_i32(0), self._const_i32(field_indexes[field])],
                name=f"type_object_owned_result_{field}_ptr",
            )
            return self._load(field_ptr, name=result_name)
        value = self._coerce_value_to_type(value, self._type_object_owned_result_type)
        return self._extract_value(
            value,
            field_indexes[field],
            name=result_name,
        )

    def _emit_type_object_owned_result_destroy(
        self: VrefTableCodegenHost, instr: MirInstr
    ) -> None:
        """Emit a MIR owned-result destroy instruction."""

        value = self._get_operand(mir_instruction_lhs(instr))
        if not self._is_pointer_type(value.type):
            slot = self._alloca(
                self._type_object_owned_result_type,
                name="type_object_owned_result_destroy_slot",
            )
            value = self._coerce_value_to_type(
                value, self._type_object_owned_result_type
            )
            _ = self._store(value, slot)
            value = slot
        destroy_fn = owned_result_destroy_wrapper(
            cast(ContainerCleanupHost, cast(object, self)),
            self._type_object_owned_result_type,
        )
        _ = self._call(destroy_fn, [value])
