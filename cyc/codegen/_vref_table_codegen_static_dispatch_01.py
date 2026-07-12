"""VRef table codegen 的 static_dispatch 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.vref_tables import (
    HirCrefType,
    HirRefType,
    MirOperand,
    MirVar,
    clean_callable_storage_abi_for_type,
)

class _VrefTableCodegenStaticDispatch01:
    """封装 static_dispatch 相关的表生成与 dispatch。"""

    def _emit_type_object_table_dispatch(self, instr) -> None:
        type_id = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        table_symbol = meta.get("table_symbol")
        entry_kind = meta.get("entry_kind")
        case_labels = list(meta.get("case_labels") or [])
        trap_label = meta.get("trap_label")
        if not table_symbol or not entry_kind or not case_labels or not trap_label:
            raise TypeError("TYPE_OBJECT_TABLE_DISPATCH requires table symbol, entry kind, cases and trap label")
        descriptor = self._find_global(table_symbol)
        if not self._is_global_variable_value(descriptor):
            raise TypeError(f"Missing type-object dispatch table descriptor: {table_symbol}")
        entry_type = (
            self._type_object_constructor_entry_type
            if entry_kind == "constructor"
            else self._type_object_static_witness_entry_type
        )
        entry_ptr_type = self._ptr_to(entry_type)
        descriptor_value = self._load(descriptor, name="type_object_dispatch_table")
        entries_raw = self._extract_value(descriptor_value, 4, name="type_object_dispatch_entries_raw")
        entries = self._bitcast(entries_raw, entry_ptr_type, name="type_object_dispatch_entries")

        for index, case_label in enumerate(case_labels):
            next_label = (
                f"{self._block_name(self._current_block())}_type_object_table_check{index + 1}"
                if index + 1 < len(case_labels)
                else trap_label
            )
            next_block = (
                self._append_basic_block(self._current_function(), next_label)
                if index + 1 < len(case_labels)
                else self._block_cache[trap_label]
            )
            entry_ptr = self._gep(
                entries,
                [self._const_i32(index)],
                name=f"type_object_dispatch_entry{index}",
            )
            entry = self._load(entry_ptr, name=f"type_object_dispatch_entry{index}_value")
            actual_type_id = self._extract_value(entry, 0, name=f"type_object_dispatch_entry{index}_type")
            if entry_kind == "constructor":
                self._extract_value(entry, 1, name=f"type_object_dispatch_entry{index}_result_index")
                self._extract_value(entry, 2, name=f"type_object_dispatch_entry{index}_constructor")
            else:
                self._extract_value(entry, 1, name=f"type_object_dispatch_entry{index}_function")
            is_match = self._icmp_unsigned(
                "==",
                type_id,
                actual_type_id,
                name=f"type_object_dispatch_match{index}",
            )
            self._cbranch(is_match, self._block_cache[case_label], next_block)
            if index + 1 < len(case_labels):
                self._position_at_end(next_block)

    def _emit_type_object_static_call(self, instr) -> None:
        type_id = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        table_symbol = meta.get("table_symbol")
        args_raw = list(meta.get("args") or [])
        hir_func_type = meta.get("function_type")
        callable_param_abis = tuple(meta.get("callable_param_abis") or ())
        callable_param_storage_abis = tuple(meta.get("callable_param_storage_abis") or ())
        unwind_label = meta.get("unwind_label")
        if not table_symbol or hir_func_type is None:
            raise TypeError("TYPE_OBJECT_STATIC_CALL requires table symbol and function type")
        descriptor = self._find_global(table_symbol)
        if not self._is_global_variable_value(descriptor):
            raise TypeError(f"Missing type-object static dispatch table descriptor: {table_symbol}")

        ret_type = self._llvm_type_object_static_return_type(
            hir_func_type.return_type,
            getattr(instr.dest, "callable_storage_abi", None),
        )
        fn_type = self._fn_type(
            self._void if self._is_void_type(ret_type) else ret_type,
            [
                self._llvm_type_object_static_param_type(
                    param,
                    callable_param_abis[index] if index < len(callable_param_abis) else None,
                    callable_param_storage_abis[index] if index < len(callable_param_storage_abis) else None,
                )
                for index, param in enumerate(hir_func_type.params)
            ],
        )
        fn_ptr_type = self._ptr_to(fn_type)
        fn_arg_types = self._function_type_arg_types(fn_type)
        fn_return_type = self._function_type_return_type(fn_type)
        result_slot = None
        if not self._is_void_type(fn_return_type):
            result_slot = self._alloca(fn_return_type, name=f"{instr.dest.name.strip('%')}_slot")

        current_func = self._current_function()
        done_block = self._append_basic_block(current_func, f"{instr.dest.name.strip('%')}_done")
        trap_block = self._append_basic_block(current_func, f"{instr.dest.name.strip('%')}_bad_type")

        descriptor_value = self._load(descriptor, name="type_object_static_call_table")
        entry_count = self._extract_value(descriptor_value, 3, name="type_object_dispatch_entry_count")
        entries_raw = self._extract_value(descriptor_value, 4, name="type_object_dispatch_entries_raw")
        entries = self._bitcast(
            entries_raw,
            self._ptr_to(self._type_object_static_witness_entry_type),
            name="type_object_dispatch_entries",
        )
        index_slot = self._alloca(self._int64, name="type_object_dispatch_index")
        self._store(self._const_i64(0), index_slot)
        cond_block = self._append_basic_block(current_func, f"{instr.dest.name.strip('%')}_scan")
        check_block = self._append_basic_block(current_func, f"{instr.dest.name.strip('%')}_check")
        next_block = self._append_basic_block(current_func, f"{instr.dest.name.strip('%')}_next")
        call_block = self._append_basic_block(current_func, f"{instr.dest.name.strip('%')}_case")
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
        function_raw = self._extract_value(entry, 1, name="type_object_dispatch_entry_function")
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
        fn_ptr = self._bitcast(function_raw, fn_ptr_type, name="type_object_static_call_fn")
        args = []
        for arg_index, arg in enumerate(args_raw):
            callable_storage_abi = (
                callable_param_storage_abis[arg_index]
                if arg_index < len(callable_param_storage_abis)
                else None
            )
            callable_abi = (
                callable_param_abis[arg_index]
                if arg_index < len(callable_param_abis)
                else None
            )
            value = self._type_object_dispatch_arg_value(
                arg,
                expected_param_type=hir_func_type.params[arg_index] if arg_index < len(hir_func_type.params) else None,
                callable_storage_abi=callable_storage_abi,
                clean_callable=callable_abi == "clean",
            )
            if arg_index < len(fn_arg_types):
                value = self._coerce_value_to_type(value, fn_arg_types[arg_index])
            args.append(value)
        if unwind_label is not None:
            normal_block = self._append_basic_block(current_func, f"{instr.dest.name.strip('%')}_call_ok")
            unwind_block = self._block_cache.get(unwind_label)
            if unwind_block is None:
                raise TypeError(f"unknown type-object static unwind label: {unwind_label}")
            if self._is_void_type(fn_return_type):
                self._invoke(fn_ptr, args, normal_block, unwind_block)
                self._position_at_end(normal_block)
            else:
                result = self._invoke(
                    fn_ptr,
                    args,
                    normal_block,
                    unwind_block,
                    name="type_object_static_call_result",
                )
                self._position_at_end(normal_block)
                self._store(self._coerce_value_to_type(result, fn_return_type), result_slot)
        elif self._is_void_type(fn_return_type):
            self._call(fn_ptr, args)
        else:
            result = self._call(fn_ptr, args, name="type_object_static_call_result")
            self._store(self._coerce_value_to_type(result, fn_return_type), result_slot)
        self._branch(done_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        self._call(panic, [])
        self._unreachable()

        self._position_at_end(done_block)
        if result_slot is not None:
            result = self._load(result_slot, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)

    def _type_object_dispatch_arg_value(
        self,
        arg,
        *,
        expected_param_type=None,
        callable_storage_abi=None,
        clean_callable: bool = False,
    ):
        if isinstance(arg, MirVar):
            value = self._get_operand(MirOperand(kind="var", value=arg))
            if isinstance(expected_param_type, (HirRefType, HirCrefType)):
                return value
            return self._retain_value_for_container_boundary(
                value,
                arg.type,
                arg,
                callable_storage_abi=callable_storage_abi,
                clean_callable=clean_callable,
            )
        return self._get_operand(arg)

    def _llvm_type_object_static_param_type(
        self,
        hir_type,
        callable_abi: str | None,
        callable_storage_abi=None,
    ):
        if callable_storage_abi is not None or callable_abi == "clean":
            storage_abi = callable_storage_abi or clean_callable_storage_abi_for_type(hir_type)
            if storage_abi is not None:
                return self._llvm_type_for_callable_storage_abi(hir_type, storage_abi)
        return self._llvm_param_type(hir_type)

    def _llvm_type_object_static_return_type(self, hir_type, callable_storage_abi):
        return self._llvm_type_for_callable_storage_abi(
            hir_type,
            callable_storage_abi or clean_callable_storage_abi_for_type(hir_type),
        )

    def _llvm_type_object_constructor_result_type(self, hir_type):
        return self._llvm_type_for_callable_storage_abi(
            hir_type,
            clean_callable_storage_abi_for_type(hir_type),
        )
