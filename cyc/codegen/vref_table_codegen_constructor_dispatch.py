"""Emit type-object constructor table scan and boxed result IR."""

from __future__ import annotations

from cyc.codegen.vref_table_codegen_contracts import (
    VrefTableIRValueLike,
    constructor_call_payload,
    mir_instruction_dest,
    mir_instruction_lhs,
)
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.mir.ir import MirInstr, MirOperand
from cyc.vref_abi import (
    TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
    module_abi_symbol_component,
)

__all__: list[str] = ["VrefTableCodegenConstructorDispatchMixin"]


class VrefTableCodegenConstructorDispatchMixin:
    """Invoke the constructor helper by runtime type id and store the result."""

    def _select_fresh_constructor(
        self: VrefTableCodegenHost, original: VrefTableIRValueLike,
        old_layout: VrefTableIRValueLike,
    ) -> tuple[VrefTableIRValueLike, VrefTableIRValueLike]:
        """Use the fresh-storage helper on a versioned capability index hit; otherwise keep the legacy helper."""
        module = module_abi_symbol_component(self._module_name or "module")
        prefix = f"__cy_module_{module}_owned_fresh"
        pointer = self._find_global(f"{prefix}_lookup")
        count = self._find_global(f"{prefix}_count")
        if pointer is None or count is None:
            raise TypeError("fresh constructor lookup globals are missing")
        current = self._current_function()
        loop = self._append_basic_block(current, "fresh_ctor_scan")
        check = self._append_basic_block(current, "fresh_ctor_check")
        found = self._append_basic_block(current, "fresh_ctor_found")
        advance = self._append_basic_block(current, "fresh_ctor_advance")
        done = self._append_basic_block(current, "fresh_ctor_done")
        index = self._alloca(self._int64, name="fresh_ctor_index")
        result = self._alloca(self._ptr_to(self._int8), name="fresh_ctor_selected")
        _ = self._store(self._const_i64(0), index)
        _ = self._store(original, result)
        # Must keep both the legacy helper and legacy drop descriptor on a capability miss.
        selected_layout = self._alloca(self._ptr_to(self._int8), name="fresh_layout_selected")
        _ = self._store(self._bitcast(old_layout, self._ptr_to(self._int8)), selected_layout)
        entries = self._load(pointer, name="fresh_ctor_entries")
        pair_type = self._struct_type(
            [self._ptr_to(self._int8)] * 4
        )
        entries = self._bitcast(
            entries, self._ptr_to(self._ptr_to(self._int8)), name="fresh_ctor_entries_typed"
        )
        total = self._load(count, name="fresh_ctor_count")
        _ = self._branch(loop)
        self._position_at_end(loop)
        value = self._load(index, name="fresh_ctor_index_value")
        within = self._icmp_unsigned("<", value, total, name="fresh_ctor_within")
        _ = self._cbranch(within, check, done)
        self._position_at_end(check)
        entry_slot = self._gep(entries, [value], name="fresh_ctor_entry_slot")
        entry = self._bitcast(
            self._load(entry_slot), self._ptr_to(pair_type), name="fresh_ctor_entry"
        )
        # Read the non-preemptible alias from the raw provider entry; fall back to the legacy path if addresses differ.
        old_ptr = self._gep(
            entry, [self._const_i32(0), self._const_i32(1)], name="fresh_ctor_old_ptr"
        )
        old = self._load(old_ptr, name="fresh_ctor_old")
        match = self._icmp_unsigned("==", original, old, name="fresh_ctor_match")
        _ = self._cbranch(match, found, advance)
        self._position_at_end(found)
        new_ptr = self._gep(
            entry, [self._const_i32(0), self._const_i32(2)], name="fresh_ctor_new_ptr"
        )
        new = self._load(new_ptr, name="fresh_ctor_new")
        _ = self._store(new, result)
        layout_ptr = self._gep(entry, [self._const_i32(0), self._const_i32(3)])
        _ = self._store(self._load(layout_ptr), selected_layout)
        _ = self._branch(done)
        self._position_at_end(advance)
        following = self._add(value, self._const_i64(1), name="fresh_ctor_next")
        _ = self._store(following, index)
        _ = self._branch(loop)
        self._position_at_end(done)
        layout = self._bitcast(
            self._load(selected_layout),
            self._ptr_to(self._type_object_result_layout_descriptor_type),
        )
        return self._load(result, name="fresh_ctor_helper"), layout

    def _emit_type_object_constructor_call(
        self: VrefTableCodegenHost, instr: MirInstr
    ) -> None:
        """Emit a MIR type-object constructor call instruction."""

        type_id = self._get_operand(mir_instruction_lhs(instr))
        destination = mir_instruction_dest(instr)
        meta = constructor_call_payload(instr)
        table_symbol = meta["table_symbol"]
        args_raw = meta["args"]
        arg_types = meta["arg_types"]
        arg_callable_abis = meta["arg_callable_abis"]
        arg_callable_storage_abis = meta["arg_callable_storage_abis"]
        variant_type = meta["variant_type"]
        result_address = meta["result_address"]
        unwind_label = meta["unwind_label"]
        owned_result = meta["result_kind"] == "owned"
        if not table_symbol or (not owned_result and variant_type is None):
            raise TypeError(
                "TYPE_OBJECT_CONSTRUCTOR_CALL requires table symbol and variant type"
            )
        descriptor = self._find_global(table_symbol)
        if not self._is_global_variable_value(descriptor):
            raise TypeError(
                "Missing type-object constructor dispatch table descriptor: "
                + table_symbol
            )

        result_name = destination.name.strip("%") or "type_object_constructor_result"
        result_type = (
            self._type_object_owned_result_type
            if owned_result
            else self._llvm_type_object_constructor_result_type(variant_type)
        )
        if owned_result and result_address is not None:
            result_slot = self._get_operand(
                MirOperand(kind="var", value=result_address)
            )
            _ = self._store(self._null(result_type), result_slot)
        else:
            result_slot = self._alloca(result_type, name=f"{result_name}_slot")
        current_func = self._current_function()
        done_block = self._append_basic_block(current_func, f"{result_name}_done")
        trap_block = self._append_basic_block(current_func, f"{result_name}_bad_type")

        descriptor_value = self._load(descriptor, name="type_object_ctor_call_table")
        entry_count = self._extract_value(
            descriptor_value,
            3,
            name="type_object_dispatch_entry_count",
        )
        entries_raw = self._extract_value(
            descriptor_value,
            4,
            name="type_object_dispatch_entries_raw",
        )
        entries = self._bitcast(
            entries_raw,
            self._ptr_to(self._type_object_constructor_entry_type),
            name="type_object_dispatch_entries",
        )
        index_slot = self._alloca(self._int64, name="type_object_dispatch_index")
        _ = self._store(self._const_i64(0), index_slot)
        cond_block = self._append_basic_block(current_func, f"{result_name}_scan")
        check_block = self._append_basic_block(current_func, f"{result_name}_check")
        next_block = self._append_basic_block(current_func, f"{result_name}_next")
        call_block = self._append_basic_block(current_func, f"{result_name}_case")
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        index = self._load(index_slot, name="type_object_dispatch_index_value")
        has_entry = self._icmp_unsigned(
            "<",
            index,
            entry_count,
            name="type_object_dispatch_has_entry",
        )
        _ = self._cbranch(has_entry, check_block, trap_block)

        self._position_at_end(check_block)
        entry_ptr = self._gep(
            entries,
            [index],
            name="type_object_dispatch_entry",
        )
        entry = self._load(entry_ptr, name="type_object_dispatch_entry_value")
        actual_type_id = self._extract_value(
            entry,
            0,
            name="type_object_dispatch_entry_type",
        )
        result_index = self._extract_value(
            entry,
            1,
            name="type_object_dispatch_entry_result_index",
        )
        constructor_raw = self._extract_value(
            entry,
            2,
            name="type_object_dispatch_entry_constructor",
        )
        is_match = self._icmp_unsigned(
            "==",
            type_id,
            actual_type_id,
            name="type_object_dispatch_match",
        )
        _ = self._cbranch(is_match, call_block, next_block)

        self._position_at_end(next_block)
        next_index = self._add(
            index,
            self._const_i64(1),
            name="type_object_dispatch_next_index",
        )
        _ = self._store(next_index, index_slot)
        _ = self._branch(cond_block)

        self._position_at_end(call_block)
        if owned_result:
            layout_ptr = self._emit_type_object_result_layout_lookup_value(
                actual_type_id,
                name=f"{result_name}_layout",
            )
            constructor_raw, layout_ptr = self._select_fresh_constructor(
                constructor_raw, layout_ptr
            )
            alloc_fn = self._get_global(TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL)
            data_i8_ptr = self._call(
                alloc_fn,
                [result_slot, layout_ptr],
                name="type_object_owned_ctor_data",
            )
            alloc_ok_block = self._append_basic_block(
                current_func,
                f"{result_name}_owned_alloc_ok",
            )
            alloc_failed = self._icmp_unsigned(
                "==",
                data_i8_ptr,
                self._null(self._ptr_to(self._int8)),
                name="type_object_owned_ctor_alloc_failed",
            )
            _ = self._cbranch(alloc_failed, trap_block, alloc_ok_block)
            self._position_at_end(alloc_ok_block)
            tag_ptr = self._alloca(
                self._int64, name="type_object_owned_ctor_scratch_tag"
            )
        else:
            tag_ptr = self._gep(
                result_slot,
                [self._const_i32(0), self._const_i32(0)],
                name="type_object_ctor_variant_tag",
            )
            data_ptr = self._gep(
                result_slot,
                [self._const_i32(0), self._const_i32(1)],
                name="type_object_ctor_variant_data",
            )
            data_i8_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(self._int8),
                name="type_object_ctor_variant_data_i8",
            )
        helper_arg_types: list[object] = [
            self._ptr_to(self._int64),
            self._ptr_to(self._int8),
            self._int64,
        ]
        helper_arg_types.extend(
            self._llvm_type_object_static_param_type(
                arg_type,
                arg_callable_abis[index] if index < len(arg_callable_abis) else None,
                (
                    arg_callable_storage_abis[index]
                    if index < len(arg_callable_storage_abis)
                    else None
                ),
            )
            for index, arg_type in enumerate(arg_types)
        )
        helper_type = self._fn_type(self._void, helper_arg_types)
        helper_ptr = self._bitcast(
            constructor_raw,
            self._ptr_to(helper_type),
            name="type_object_ctor_box_fn",
        )
        helper_args: list[VrefTableIRValueLike] = [
            tag_ptr,
            data_i8_ptr,
            result_index,
        ]
        function_arg_types = self._function_type_arg_types(helper_type)
        for arg_index, arg in enumerate(args_raw):
            callable_storage_abi = (
                arg_callable_storage_abis[arg_index]
                if arg_index < len(arg_callable_storage_abis)
                else None
            )
            callable_abi = (
                arg_callable_abis[arg_index]
                if arg_index < len(arg_callable_abis)
                else None
            )
            value = self._type_object_dispatch_arg_value(
                arg,
                expected_param_type=(
                    arg_types[arg_index] if arg_index < len(arg_types) else None
                ),
                callable_storage_abi=callable_storage_abi,
                clean_callable=callable_abi == "clean",
            )
            target_index = arg_index + 3
            if target_index < len(function_arg_types):
                value = self._coerce_value_to_type(
                    value,
                    function_arg_types[target_index],
                )
            helper_args.append(value)
        if unwind_label is not None:
            normal_block = self._append_basic_block(
                current_func, f"{result_name}_ctor_ok"
            )
            unwind_block = self._block_cache.get(unwind_label)
            if unwind_block is None:
                raise TypeError(
                    f"unknown type-object constructor unwind label: {unwind_label}"
                )
            _ = self._invoke(helper_ptr, helper_args, normal_block, unwind_block)
            self._position_at_end(normal_block)
        else:
            _ = self._call(helper_ptr, helper_args)
        if owned_result:
            actual_type_id_ptr = self._gep(
                result_slot,
                [self._const_i32(0), self._const_i32(0)],
                name="type_object_owned_ctor_actual_type_id",
            )
            _ = self._store(actual_type_id, actual_type_id_ptr)
        _ = self._branch(done_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()

        self._position_at_end(done_block)
        result = self._load(result_slot, name=destination.name.strip("%"))
        _ = self._bind_mir_var(destination, result)
