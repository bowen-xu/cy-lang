"""VRef table codegen 的 constructor_dispatch 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.vref_tables import (
    MirOperand,
    TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
)

class _VrefTableCodegenConstructorDispatch01:
    """封装 constructor_dispatch 相关的表生成与 dispatch。"""

    def _emit_type_object_constructor_call(self, instr) -> None:
        type_id = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        table_symbol = meta.get("table_symbol")
        args_raw = list(meta.get("args") or [])
        arg_types = list(meta.get("arg_types") or [])
        arg_callable_abis = tuple(meta.get("arg_callable_abis") or ())
        arg_callable_storage_abis = tuple(meta.get("arg_callable_storage_abis") or ())
        variant_type = meta.get("variant_type") or getattr(instr.dest, "type", None)
        result_address = meta.get("result_address")
        unwind_label = meta.get("unwind_label")
        owned_result = (
            meta.get("result_kind") == "owned"
            or getattr(variant_type, "name", None) == "__cy_type_object_owned_result"
        )
        if not table_symbol or (not owned_result and variant_type is None):
            raise TypeError("TYPE_OBJECT_CONSTRUCTOR_CALL requires table symbol and variant type")
        descriptor = self._find_global(table_symbol)
        if not self._is_global_variable_value(descriptor):
            raise TypeError(f"Missing type-object constructor dispatch table descriptor: {table_symbol}")

        result_name = instr.dest.name.strip("%") or "type_object_constructor_result"
        result_type = (
            self._type_object_owned_result_type
            if owned_result
            else self._llvm_type_object_constructor_result_type(variant_type)
        )
        if owned_result and result_address is not None:
            result_slot = self._get_operand(MirOperand(kind="var", value=result_address))
            self._store(self._null(result_type), result_slot)
        else:
            result_slot = self._alloca(result_type, name=f"{result_name}_slot")
        current_func = self._current_function()
        done_block = self._append_basic_block(current_func, f"{result_name}_done")
        trap_block = self._append_basic_block(current_func, f"{result_name}_bad_type")

        descriptor_value = self._load(descriptor, name="type_object_ctor_call_table")
        entry_count = self._extract_value(descriptor_value, 3, name="type_object_dispatch_entry_count")
        entries_raw = self._extract_value(descriptor_value, 4, name="type_object_dispatch_entries_raw")
        entries = self._bitcast(
            entries_raw,
            self._ptr_to(self._type_object_constructor_entry_type),
            name="type_object_dispatch_entries",
        )
        index_slot = self._alloca(self._int64, name="type_object_dispatch_index")
        self._store(self._const_i64(0), index_slot)
        cond_block = self._append_basic_block(current_func, f"{result_name}_scan")
        check_block = self._append_basic_block(current_func, f"{result_name}_check")
        next_block = self._append_basic_block(current_func, f"{result_name}_next")
        call_block = self._append_basic_block(current_func, f"{result_name}_case")
        self._branch(cond_block)

        self._position_at_end(cond_block)
        index = self._load(index_slot, name="type_object_dispatch_index_value")
        has_entry = self._icmp_unsigned(
            "<",
            index,
            entry_count,
            name="type_object_dispatch_has_entry",
        )
        self._cbranch(has_entry, check_block, trap_block)

        self._position_at_end(check_block)
        entry_ptr = self._gep(
            entries,
            [index],
            name="type_object_dispatch_entry",
        )
        entry = self._load(entry_ptr, name="type_object_dispatch_entry_value")
        actual_type_id = self._extract_value(entry, 0, name="type_object_dispatch_entry_type")
        result_index = self._extract_value(entry, 1, name="type_object_dispatch_entry_result_index")
        constructor_raw = self._extract_value(entry, 2, name="type_object_dispatch_entry_constructor")
        is_match = self._icmp_unsigned(
            "==",
            type_id,
            actual_type_id,
            name="type_object_dispatch_match",
        )
        self._cbranch(is_match, call_block, next_block)

        self._position_at_end(next_block)
        next_index = self._add(index, self._const_i64(1), name="type_object_dispatch_next_index")
        self._store(next_index, index_slot)
        self._branch(cond_block)

        self._position_at_end(call_block)
        if owned_result:
            layout_ptr = self._emit_type_object_result_layout_lookup_value(
                actual_type_id,
                name=f"{result_name}_layout",
            )
            alloc_fn = self._get_global(TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL)
            data_i8_ptr = self._call(
                alloc_fn,
                [result_slot, layout_ptr],
                name="type_object_owned_ctor_data",
            )
            alloc_ok_block = self._append_basic_block(current_func, f"{result_name}_owned_alloc_ok")
            alloc_failed = self._icmp_unsigned(
                "==",
                data_i8_ptr,
                self._null(self._ptr_to(self._int8)),
                name="type_object_owned_ctor_alloc_failed",
            )
            self._cbranch(alloc_failed, trap_block, alloc_ok_block)
            self._position_at_end(alloc_ok_block)
            tag_ptr = self._alloca(self._int64, name="type_object_owned_ctor_scratch_tag")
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
        helper_arg_types = [
            self._ptr_to(self._int64),
            self._ptr_to(self._int8),
            self._int64,
        ]
        helper_arg_types.extend(
            self._llvm_type_object_static_param_type(
                arg_type,
                arg_callable_abis[index] if index < len(arg_callable_abis) else None,
                arg_callable_storage_abis[index] if index < len(arg_callable_storage_abis) else None,
            )
            for index, arg_type in enumerate(arg_types)
        )
        helper_type = self._fn_type(self._void, helper_arg_types)
        helper_ptr = self._bitcast(
            constructor_raw,
            self._ptr_to(helper_type),
            name="type_object_ctor_box_fn",
        )
        helper_args = [tag_ptr, data_i8_ptr, result_index]
        helper_arg_types = self._function_type_arg_types(helper_type)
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
                expected_param_type=arg_types[arg_index] if arg_index < len(arg_types) else None,
                callable_storage_abi=callable_storage_abi,
                clean_callable=callable_abi == "clean",
            )
            target_index = arg_index + 3
            if target_index < len(helper_arg_types):
                value = self._coerce_value_to_type(value, helper_arg_types[target_index])
            helper_args.append(value)
        if unwind_label is not None:
            normal_block = self._append_basic_block(current_func, f"{result_name}_ctor_ok")
            unwind_block = self._block_cache.get(unwind_label)
            if unwind_block is None:
                raise TypeError(f"unknown type-object constructor unwind label: {unwind_label}")
            self._invoke(helper_ptr, helper_args, normal_block, unwind_block)
            self._position_at_end(normal_block)
        else:
            self._call(helper_ptr, helper_args)
        if owned_result:
            actual_type_id_ptr = self._gep(
                result_slot,
                [self._const_i32(0), self._const_i32(0)],
                name="type_object_owned_ctor_actual_type_id",
            )
            self._store(actual_type_id, actual_type_id_ptr)
        self._branch(done_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        self._call(panic, [])
        self._unreachable()

        self._position_at_end(done_block)
        result = self._load(result_slot, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)
