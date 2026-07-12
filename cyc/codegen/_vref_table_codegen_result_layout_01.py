"""VRef table codegen 的 result_layout 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.vref_tables import (
    TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
)

class _VrefTableCodegenResultLayout01:
    """封装 result_layout 相关的表生成与 dispatch。"""

    def _emit_type_object_result_layout_lookup_value(self, type_id, *, name: str):
        index_global = self._find_global(TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL)
        count_global = self._find_global(TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL)
        if not self._is_global_variable_value(index_global) or not self._is_global_variable_value(count_global):
            raise TypeError("TYPE_OBJECT_RESULT_LAYOUT_LOOKUP requires emitted result layout index globals")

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
        self._store(self._const_i64(0), index_slot)

        entry_ptr_type = self._ptr_to(self._type_object_result_layout_descriptor_type)
        layouts_ptr = self._bitcast(
            index_global,
            self._ptr_to(entry_ptr_type),
            name="type_object_result_layouts",
        )
        layout_count = self._load(count_global, name="type_object_result_layout_count")
        self._branch(cond_block)

        self._position_at_end(cond_block)
        index = self._load(index_slot, name="type_object_result_layout_index_value")
        has_entry = self._icmp_unsigned(
            "<",
            index,
            layout_count,
            name="type_object_result_layout_has_entry",
        )
        self._cbranch(has_entry, check_block, trap_block)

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
        actual_type_id = self._load(actual_type_id_ptr, name="type_object_result_layout_actual_type_id")
        is_match = self._icmp_unsigned(
            "==",
            type_id,
            actual_type_id,
            name="type_object_result_layout_match",
        )
        self._cbranch(is_match, found_block, next_block)

        self._position_at_end(next_block)
        next_index = self._add(index, self._const_i64(1), name="type_object_result_layout_next_index")
        self._store(next_index, index_slot)
        self._branch(cond_block)

        self._position_at_end(found_block)
        self._store(layout_ptr, result_slot)
        self._branch(done_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        self._call(panic, [])
        self._unreachable()

        self._position_at_end(done_block)
        return self._load(result_slot, name=result_name)

    def _emit_type_object_result_layout_lookup(self, instr) -> None:
        type_id = self._get_operand(instr.lhs)
        result = self._emit_type_object_result_layout_lookup_value(
            type_id,
            name=instr.dest.name.strip("%"),
        )
        self._bind_mir_var(instr.dest, result)

    def _emit_type_object_owned_result_field(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        field = instr.rhs.value if instr.rhs is not None else None
        result = self._type_object_owned_result_field_value(
            value,
            field,
            name=instr.dest.name.strip("%"),
        )
        self._bind_mir_var(instr.dest, result)

    def _type_object_owned_result_field_value(self, value, field: str, *, name: str):
        field_indexes = {
            "actual_type_id": 0,
            "data": 1,
            "layout": 2,
        }
        if field not in field_indexes:
            raise TypeError(f"unknown type-object owned result field: {field!r}")
        result_name = name or f"type_object_owned_result_{field}"
        if hasattr(value.type, "pointee"):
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

    def _emit_type_object_owned_result_destroy(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        if not hasattr(value.type, "pointee"):
            slot = self._alloca(
                self._type_object_owned_result_type,
                name="type_object_owned_result_destroy_slot",
            )
            value = self._coerce_value_to_type(value, self._type_object_owned_result_type)
            self._store(value, slot)
            value = slot
        destroy_fn = self._get_global(TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL)
        self._call(destroy_fn, [value])
