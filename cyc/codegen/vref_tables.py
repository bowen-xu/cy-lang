"""LLVM helpers for vref table globals."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.vref_wrappers import VrefWrapperCodegenMixin
from cyc.mir.ir import MirOperand, MirVar
from cyc.vref_abi import (
    INTERFACE_ABI_MANIFEST_COUNT_SYMBOL,
    INTERFACE_ABI_MANIFEST_INDEX_SYMBOL,
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL,
    abi_identity_hash,
    module_interface_abi_manifest_count_symbol,
    module_interface_abi_manifest_index_symbol,
    module_interface_abi_manifest_symbol,
    module_type_object_constructor_table_count_symbol,
    module_type_object_constructor_table_index_symbol,
    module_type_object_static_witness_table_count_symbol,
    module_type_object_static_witness_table_index_symbol,
    module_vref_witness_descriptor_count_symbol,
    module_vref_witness_descriptor_index_symbol,
    vtable_clean_slots_symbol,
    vtable_descriptor_symbol,
    vtable_slots_symbol,
    vtable_symbol,
)


class VrefTableCodegenMixin(VrefWrapperCodegenMixin):
    """Build vtable slot arrays and concrete vtable globals."""

    def _vtable_pointer(self, target_name: str, actual_name: str) -> ll.Value:
        target = self._hir_class_map.get(target_name)
        if (
            target is not None
            or self._protocol_for_vref_key(target_name) is not None
            or self._class_for_vref_key(target_name) is not None
        ):
            methods = self._vref_protocol_interface_methods(target_name)
        else:
            raise TypeError(f"Unknown vref target class or protocol {target_name}")
        global_name = vtable_symbol(actual_name, target_name)
        existing = self._llvm_module.globals.get(global_name)
        if existing is None:
            existing = ll.GlobalVariable(self._llvm_module, self._vtable_type, name=global_name)
            existing.linkage = "internal"
            existing.global_constant = True
        else:
            return existing

        entries = [
            self._vref_wrapper(actual_name, method)
            for method in methods
        ]
        clean_entries = [
            self._vref_clean_wrapper(actual_name, method)
            for method in methods
        ]
        array_type = ll.ArrayType(self._vfn_ptr_type, len(entries) or 1)
        slots_name = vtable_slots_symbol(global_name)
        slots_initializer = ll.Constant(array_type, entries or [ll.Constant(self._vfn_ptr_type, None)])
        slots = ll.GlobalVariable(self._llvm_module, array_type, name=slots_name)
        slots.linkage = "internal"
        slots.global_constant = True
        slots.initializer = slots_initializer

        clean_slots_name = vtable_clean_slots_symbol(global_name)
        clean_slots_initializer = ll.Constant(array_type, clean_entries or [ll.Constant(self._vfn_ptr_type, None)])
        clean_slots = ll.GlobalVariable(self._llvm_module, array_type, name=clean_slots_name)
        clean_slots.linkage = "internal"
        clean_slots.global_constant = True
        clean_slots.initializer = clean_slots_initializer

        zero = ll.Constant(self._int32, 0)
        slots_ptr = slots.gep([zero, zero])
        clean_slots_ptr = clean_slots.gep([zero, zero])
        existing.initializer = ll.Constant(self._vtable_type, [
            slots_ptr,
            clean_slots_ptr,
            ll.Constant(self._int64, len(entries)),
            ll.Constant(self._int64, self._static_class_type_id(actual_name)),
        ])
        self._emit_vtable_descriptor(
            vtable_name=global_name,
            actual_name=actual_name,
            slot_count=len(entries),
            slots_ptr=slots_ptr,
            clean_slots_ptr=clean_slots_ptr,
        )
        return existing

    def _emit_vtable_descriptor(
        self,
        *,
        vtable_name: str,
        actual_name: str,
        slot_count: int,
        slots_ptr: ll.Value,
        clean_slots_ptr: ll.Value,
    ) -> ll.GlobalVariable:
        descriptor_name = vtable_descriptor_symbol(vtable_name)
        existing = self._llvm_module.globals.get(descriptor_name)
        if isinstance(existing, ll.GlobalVariable):
            self._vref_witness_descriptors.setdefault(descriptor_name, existing)
            return existing
        descriptor_type = self._vref_witness_descriptor_type
        descriptor = ll.GlobalVariable(self._llvm_module, descriptor_type, name=descriptor_name)
        descriptor.linkage = "internal"
        descriptor.global_constant = True
        descriptor.initializer = ll.Constant(descriptor_type, [
            ll.Constant(self._int64, VREF_WITNESS_DESCRIPTOR_ABI_VERSION),
            ll.Constant(self._int64, slot_count),
            ll.Constant(self._int64, self._static_class_type_id(actual_name)),
            slots_ptr,
            clean_slots_ptr,
        ])
        self._vref_witness_descriptors[descriptor_name] = descriptor
        return descriptor

    def _emit_vref_witness_descriptor_index(self) -> None:
        descriptors = [
            self._vref_witness_descriptors[name]
            for name in sorted(getattr(self, "_vref_witness_descriptors", {}))
        ]
        if not descriptors:
            return
        descriptor_ptr_type = ll.PointerType(self._vref_witness_descriptor_type)
        self._emit_descriptor_index_globals(
            descriptors=descriptors,
            descriptor_ptr_type=descriptor_ptr_type,
            index_symbol=VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL,
            count_symbol=VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_descriptor_index_globals(
            descriptors=descriptors,
            descriptor_ptr_type=descriptor_ptr_type,
            index_symbol=module_vref_witness_descriptor_index_symbol(self._module_name),
            count_symbol=module_vref_witness_descriptor_count_symbol(self._module_name),
            linkage="external",
        )

    def _emit_type_object_dispatch_tables(self, mir) -> None:
        for table in getattr(mir, "type_object_static_witness_tables", []) or []:
            self._emit_type_object_static_witness_table(table)
        for table in getattr(mir, "type_object_constructor_tables", []) or []:
            self._emit_type_object_constructor_table(table)
        self._emit_type_object_dispatch_table_index(
            descriptors=getattr(self, "_type_object_static_witness_table_descriptors", {}),
            index_symbol=TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL,
            count_symbol=TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_type_object_dispatch_table_index(
            descriptors=getattr(self, "_type_object_static_witness_table_descriptors", {}),
            index_symbol=module_type_object_static_witness_table_index_symbol(self._module_name),
            count_symbol=module_type_object_static_witness_table_count_symbol(self._module_name),
            linkage="external",
        )
        self._emit_type_object_dispatch_table_index(
            descriptors=getattr(self, "_type_object_constructor_table_descriptors", {}),
            index_symbol=TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL,
            count_symbol=TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_type_object_dispatch_table_index(
            descriptors=getattr(self, "_type_object_constructor_table_descriptors", {}),
            index_symbol=module_type_object_constructor_table_index_symbol(self._module_name),
            count_symbol=module_type_object_constructor_table_count_symbol(self._module_name),
            linkage="external",
        )

    def _emit_type_object_static_witness_table(self, table) -> None:
        existing = self._llvm_module.globals.get(table.symbol)
        if isinstance(existing, ll.GlobalVariable):
            self._type_object_static_witness_table_descriptors.setdefault(table.symbol, existing)
            return
        entry_type = self._type_object_static_witness_entry_type
        entries = [
            ll.Constant(entry_type, [
                ll.Constant(self._int64, entry.actual_type_id),
                self._erased_function_global(entry.function_name),
            ])
            for entry in table.entries
        ]
        descriptor = self._emit_type_object_dispatch_table_globals(
            symbol=table.symbol,
            abi_version=TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
            target_key=table.target_name,
            member_key=table.method_name,
            entry_type=entry_type,
            entries=entries,
        )
        self._type_object_static_witness_table_descriptors[table.symbol] = descriptor

    def _emit_type_object_constructor_table(self, table) -> None:
        existing = self._llvm_module.globals.get(table.symbol)
        if isinstance(existing, ll.GlobalVariable):
            self._type_object_constructor_table_descriptors.setdefault(table.symbol, existing)
            return
        entry_type = self._type_object_constructor_entry_type
        entries = [
            ll.Constant(entry_type, [
                ll.Constant(self._int64, entry.actual_type_id),
                ll.Constant(self._int64, entry.result_index),
                (
                    self._erased_function_global(entry.helper_name)
                    if entry.helper_name is not None and self._emit_type_object_constructor_helper(entry) is not None
                    else self._erased_function_global(entry.constructor_name)
                    if entry.constructor_name is not None
                    else ll.Constant(ll.PointerType(self._int8), None)
                ),
            ])
            for entry in table.entries
        ]
        descriptor = self._emit_type_object_dispatch_table_globals(
            symbol=table.symbol,
            abi_version=TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
            target_key=table.target_name,
            member_key=None,
            entry_type=entry_type,
            entries=entries,
        )
        self._type_object_constructor_table_descriptors[table.symbol] = descriptor

    def _emit_type_object_constructor_helper(self, entry) -> ll.Function | None:
        helper_name = getattr(entry, "helper_name", None)
        class_name = getattr(entry, "class_name", None)
        if helper_name is None:
            return None
        if class_name is None:
            raise TypeError(f"type-object constructor helper {helper_name} missing class name")
        existing = self._func_cache.get(helper_name)
        if isinstance(existing, ll.Function):
            return existing
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"type-object constructor helper {helper_name} missing class layout for {class_name}")
        arg_types = tuple(getattr(entry, "arg_types", ()) or ())
        llvm_arg_types = [self._llvm_param_type(arg_type) for arg_type in arg_types]
        helper_type = ll.FunctionType(
            ll.VoidType(),
            [
                ll.PointerType(self._int64),
                ll.PointerType(self._int8),
                self._int64,
                *llvm_arg_types,
            ],
        )
        helper = ll.Function(self._llvm_module, helper_type, name=helper_name)
        self._func_cache[helper_name] = helper

        saved_builder = self._builder
        entry_block = helper.append_basic_block("entry")
        self._builder = ll.IRBuilder(entry_block)
        tag_ptr, data_ptr, result_index, *constructor_args = helper.args
        self._builder.store(result_index, tag_ptr)
        obj_slot = self._builder.alloca(struct_type, name="type_object_ctor_box_obj")
        self._builder.store(ll.Constant(struct_type, None), obj_slot)
        constructor_name = getattr(entry, "constructor_name", None)
        if constructor_name is not None:
            ctor = self._func_cache.get(constructor_name)
            if ctor is None:
                ctor_arg_types = [ll.PointerType(struct_type), *llvm_arg_types]
                ctor_type = ll.FunctionType(ll.VoidType(), ctor_arg_types)
                ctor = ll.Function(self._llvm_module, ctor_type, name=constructor_name)
                self._func_cache[constructor_name] = ctor
            call_args = [obj_slot]
            for value, target_type in zip(constructor_args, ctor.function_type.args[1:]):
                call_args.append(self._coerce_value_to_type(value, target_type))
            self._builder.call(ctor, call_args)
        typed_data_ptr = self._builder.bitcast(
            data_ptr,
            ll.PointerType(struct_type),
            name="type_object_ctor_box_data",
        )
        value = self._builder.load(obj_slot, name="type_object_ctor_box_value")
        self._builder.store(value, typed_data_ptr)
        self._builder.ret_void()
        self._builder = saved_builder
        return helper

    def _emit_type_object_dispatch_table_globals(
        self,
        *,
        symbol: str,
        abi_version: int,
        target_key: str,
        member_key: str | None,
        entry_type,
        entries,
    ) -> ll.GlobalVariable:
        entry_count = len(entries)
        array_type = ll.ArrayType(entry_type, entry_count or 1)
        entries_symbol = f"{symbol}_entries"
        entries_global = ll.GlobalVariable(self._llvm_module, array_type, name=entries_symbol)
        entries_global.linkage = "internal"
        entries_global.global_constant = True
        entries_global.initializer = ll.Constant(
            array_type,
            entries or [ll.Constant(entry_type, None)],
        )

        descriptor = ll.GlobalVariable(
            self._llvm_module,
            self._type_object_dispatch_table_descriptor_type,
            name=symbol,
        )
        descriptor.linkage = "internal"
        descriptor.global_constant = True
        descriptor.initializer = ll.Constant(self._type_object_dispatch_table_descriptor_type, [
            ll.Constant(self._int64, abi_version),
            ll.Constant(self._int64, abi_identity_hash(target_key)),
            ll.Constant(self._int64, abi_identity_hash(member_key) if member_key is not None else 0),
            ll.Constant(self._int64, entry_count),
            entries_global.bitcast(ll.PointerType(self._int8)),
        ])
        return descriptor

    def _emit_type_object_dispatch_table_index(
        self,
        *,
        descriptors: dict[str, ll.GlobalVariable],
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None:
        descriptor_values = [
            descriptors[name]
            for name in sorted(descriptors)
        ]
        if not descriptor_values:
            return
        descriptor_ptr_type = ll.PointerType(self._type_object_dispatch_table_descriptor_type)
        self._emit_descriptor_index_globals(
            descriptors=descriptor_values,
            descriptor_ptr_type=descriptor_ptr_type,
            index_symbol=index_symbol,
            count_symbol=count_symbol,
            linkage=linkage,
        )

    def _emit_descriptor_index_globals(
        self,
        *,
        descriptors: list[ll.GlobalVariable],
        descriptor_ptr_type: ll.Type,
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None:
        if self._llvm_module.globals.get(index_symbol) is not None:
            return
        array_type = ll.ArrayType(descriptor_ptr_type, len(descriptors))
        index = ll.GlobalVariable(self._llvm_module, array_type, name=index_symbol)
        if linkage != "external":
            index.linkage = linkage
        index.global_constant = True
        index.initializer = ll.Constant(array_type, descriptors)

        count = ll.GlobalVariable(self._llvm_module, self._int64, name=count_symbol)
        if linkage != "external":
            count.linkage = linkage
        count.global_constant = True
        count.initializer = ll.Constant(self._int64, len(descriptors))

    def _emit_interface_abi_module_manifest(self) -> None:
        symbol = module_interface_abi_manifest_symbol(self._module_name)
        if self._llvm_module.globals.get(symbol) is not None:
            return

        vref_count = len(getattr(self, "_vref_witness_descriptors", {}) or {})
        static_count = len(getattr(self, "_type_object_static_witness_table_descriptors", {}) or {})
        ctor_count = len(getattr(self, "_type_object_constructor_table_descriptors", {}) or {})

        manifest = ll.GlobalVariable(
            self._llvm_module,
            self._interface_abi_module_manifest_type,
            name=symbol,
        )
        manifest.global_constant = True
        manifest.initializer = ll.Constant(self._interface_abi_module_manifest_type, [
            ll.Constant(self._int64, INTERFACE_ABI_MODULE_MANIFEST_VERSION),
            ll.Constant(self._int64, abi_identity_hash(self._module_name)),
            ll.Constant(self._int64, vref_count),
            self._global_as_i8_ptr(module_vref_witness_descriptor_index_symbol(self._module_name)),
            ll.Constant(self._int64, static_count),
            self._global_as_i8_ptr(module_type_object_static_witness_table_index_symbol(self._module_name)),
            ll.Constant(self._int64, ctor_count),
            self._global_as_i8_ptr(module_type_object_constructor_table_index_symbol(self._module_name)),
        ])
        self._emit_interface_abi_manifest_index(manifest)

    def _emit_interface_abi_manifest_index(self, manifest: ll.GlobalVariable) -> None:
        manifest_ptr_type = ll.PointerType(self._interface_abi_module_manifest_type)
        self._emit_descriptor_index_globals(
            descriptors=[manifest],
            descriptor_ptr_type=manifest_ptr_type,
            index_symbol=INTERFACE_ABI_MANIFEST_INDEX_SYMBOL,
            count_symbol=INTERFACE_ABI_MANIFEST_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_descriptor_index_globals(
            descriptors=[manifest],
            descriptor_ptr_type=manifest_ptr_type,
            index_symbol=module_interface_abi_manifest_index_symbol(self._module_name),
            count_symbol=module_interface_abi_manifest_count_symbol(self._module_name),
            linkage="external",
        )

    def _global_as_i8_ptr(self, symbol: str) -> ll.Value:
        global_value = self._llvm_module.globals.get(symbol)
        if not isinstance(global_value, ll.GlobalVariable):
            return ll.Constant(ll.PointerType(self._int8), None)
        return global_value.bitcast(ll.PointerType(self._int8))

    def _erased_function_global(self, function_name: str) -> ll.Value:
        fn = self._func_cache.get(function_name)
        if fn is None:
            raise TypeError(f"Missing function for type-object witness table: {function_name}")
        return fn.bitcast(ll.PointerType(self._int8))

    def _emit_type_object_table_dispatch(self, instr) -> None:
        type_id = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        table_symbol = meta.get("table_symbol")
        entry_kind = meta.get("entry_kind")
        case_labels = list(meta.get("case_labels") or [])
        trap_label = meta.get("trap_label")
        if not table_symbol or not entry_kind or not case_labels or not trap_label:
            raise TypeError("TYPE_OBJECT_TABLE_DISPATCH requires table symbol, entry kind, cases and trap label")
        descriptor = self._llvm_module.globals.get(table_symbol)
        if not isinstance(descriptor, ll.GlobalVariable):
            raise TypeError(f"Missing type-object dispatch table descriptor: {table_symbol}")
        entry_type = (
            self._type_object_constructor_entry_type
            if entry_kind == "constructor"
            else self._type_object_static_witness_entry_type
        )
        entry_ptr_type = ll.PointerType(entry_type)
        descriptor_value = self._builder.load(descriptor, name="type_object_dispatch_table")
        entries_raw = self._builder.extract_value(descriptor_value, 4, name="type_object_dispatch_entries_raw")
        entries = self._builder.bitcast(entries_raw, entry_ptr_type, name="type_object_dispatch_entries")

        for index, case_label in enumerate(case_labels):
            next_label = (
                f"{self._builder.block.name}_type_object_table_check{index + 1}"
                if index + 1 < len(case_labels)
                else trap_label
            )
            next_block = (
                self._builder.block.function.append_basic_block(next_label)
                if index + 1 < len(case_labels)
                else self._block_cache[trap_label]
            )
            entry_ptr = self._builder.gep(
                entries,
                [ll.Constant(self._int32, index)],
                name=f"type_object_dispatch_entry{index}",
            )
            entry = self._builder.load(entry_ptr, name=f"type_object_dispatch_entry{index}_value")
            actual_type_id = self._builder.extract_value(entry, 0, name=f"type_object_dispatch_entry{index}_type")
            if entry_kind == "constructor":
                self._builder.extract_value(entry, 1, name=f"type_object_dispatch_entry{index}_result_index")
                self._builder.extract_value(entry, 2, name=f"type_object_dispatch_entry{index}_constructor")
            else:
                self._builder.extract_value(entry, 1, name=f"type_object_dispatch_entry{index}_function")
            is_match = self._builder.icmp_unsigned(
                "==",
                type_id,
                actual_type_id,
                name=f"type_object_dispatch_match{index}",
            )
            self._builder.cbranch(is_match, self._block_cache[case_label], next_block)
            if index + 1 < len(case_labels):
                self._builder.position_at_end(next_block)

    def _emit_type_object_static_call(self, instr) -> None:
        type_id = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        table_symbol = meta.get("table_symbol")
        args_raw = list(meta.get("args") or [])
        hir_func_type = meta.get("function_type")
        if not table_symbol or hir_func_type is None:
            raise TypeError("TYPE_OBJECT_STATIC_CALL requires table symbol and function type")
        descriptor = self._llvm_module.globals.get(table_symbol)
        if not isinstance(descriptor, ll.GlobalVariable):
            raise TypeError(f"Missing type-object static dispatch table descriptor: {table_symbol}")

        ret_type = self._llvm_type(hir_func_type.return_type)
        fn_type = ll.FunctionType(
            ll.VoidType() if isinstance(ret_type, ll.VoidType) else ret_type,
            [self._llvm_param_type(param) for param in hir_func_type.params],
        )
        fn_ptr_type = ll.PointerType(fn_type)
        result_slot = None
        if not isinstance(fn_type.return_type, ll.VoidType):
            result_slot = self._builder.alloca(fn_type.return_type, name=f"{instr.dest.name.strip('%')}_slot")

        current_func = self._builder.block.function
        done_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_done")
        trap_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_bad_type")

        descriptor_value = self._builder.load(descriptor, name="type_object_static_call_table")
        entry_count = self._builder.extract_value(descriptor_value, 3, name="type_object_dispatch_entry_count")
        entries_raw = self._builder.extract_value(descriptor_value, 4, name="type_object_dispatch_entries_raw")
        entries = self._builder.bitcast(
            entries_raw,
            ll.PointerType(self._type_object_static_witness_entry_type),
            name="type_object_dispatch_entries",
        )
        index_slot = self._builder.alloca(self._int64, name="type_object_dispatch_index")
        self._builder.store(ll.Constant(self._int64, 0), index_slot)
        cond_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_scan")
        check_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_check")
        next_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_next")
        call_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_case")
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        index = self._builder.load(index_slot, name="type_object_dispatch_index_value")
        has_entry = self._builder.icmp_unsigned(
            "<",
            index,
            entry_count,
            name="type_object_dispatch_has_entry",
        )
        self._builder.cbranch(has_entry, check_block, trap_block)

        self._builder.position_at_end(check_block)
        entry_ptr = self._builder.gep(
            entries,
            [index],
            name="type_object_dispatch_entry",
        )
        entry = self._builder.load(entry_ptr, name="type_object_dispatch_entry_value")
        actual_type_id = self._builder.extract_value(entry, 0, name="type_object_dispatch_entry_type")
        function_raw = self._builder.extract_value(entry, 1, name="type_object_dispatch_entry_function")
        is_match = self._builder.icmp_unsigned(
            "==",
            type_id,
            actual_type_id,
            name="type_object_dispatch_match",
        )
        self._builder.cbranch(is_match, call_block, next_block)

        self._builder.position_at_end(next_block)
        next_index = self._builder.add(index, ll.Constant(self._int64, 1), name="type_object_dispatch_next_index")
        self._builder.store(next_index, index_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(call_block)
        fn_ptr = self._builder.bitcast(function_raw, fn_ptr_type, name="type_object_static_call_fn")
        args = []
        for arg_index, arg in enumerate(args_raw):
            value = self._get_operand(MirOperand(kind="var", value=arg)) if isinstance(arg, MirVar) else self._get_operand(arg)
            if arg_index < len(fn_type.args):
                value = self._coerce_value_to_type(value, fn_type.args[arg_index])
            args.append(value)
        if isinstance(fn_type.return_type, ll.VoidType):
            self._builder.call(fn_ptr, args)
        else:
            result = self._builder.call(fn_ptr, args, name="type_object_static_call_result")
            self._builder.store(self._coerce_value_to_type(result, fn_type.return_type), result_slot)
        self._builder.branch(done_block)

        self._builder.position_at_end(trap_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()

        self._builder.position_at_end(done_block)
        if result_slot is not None:
            result = self._builder.load(result_slot, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)

    def _emit_type_object_constructor_call(self, instr) -> None:
        type_id = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        table_symbol = meta.get("table_symbol")
        args_raw = list(meta.get("args") or [])
        arg_types = list(meta.get("arg_types") or [])
        variant_type = meta.get("variant_type") or getattr(instr.dest, "type", None)
        if not table_symbol or variant_type is None:
            raise TypeError("TYPE_OBJECT_CONSTRUCTOR_CALL requires table symbol and variant type")
        descriptor = self._llvm_module.globals.get(table_symbol)
        if not isinstance(descriptor, ll.GlobalVariable):
            raise TypeError(f"Missing type-object constructor dispatch table descriptor: {table_symbol}")

        llvm_variant_type = self._llvm_type(variant_type)
        result_slot = self._builder.alloca(llvm_variant_type, name=f"{instr.dest.name.strip('%')}_slot")
        current_func = self._builder.block.function
        done_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_done")
        trap_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_bad_type")

        descriptor_value = self._builder.load(descriptor, name="type_object_ctor_call_table")
        entry_count = self._builder.extract_value(descriptor_value, 3, name="type_object_dispatch_entry_count")
        entries_raw = self._builder.extract_value(descriptor_value, 4, name="type_object_dispatch_entries_raw")
        entries = self._builder.bitcast(
            entries_raw,
            ll.PointerType(self._type_object_constructor_entry_type),
            name="type_object_dispatch_entries",
        )
        index_slot = self._builder.alloca(self._int64, name="type_object_dispatch_index")
        self._builder.store(ll.Constant(self._int64, 0), index_slot)
        cond_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_scan")
        check_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_check")
        next_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_next")
        call_block = current_func.append_basic_block(f"{instr.dest.name.strip('%')}_case")
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        index = self._builder.load(index_slot, name="type_object_dispatch_index_value")
        has_entry = self._builder.icmp_unsigned(
            "<",
            index,
            entry_count,
            name="type_object_dispatch_has_entry",
        )
        self._builder.cbranch(has_entry, check_block, trap_block)

        self._builder.position_at_end(check_block)
        entry_ptr = self._builder.gep(
            entries,
            [index],
            name="type_object_dispatch_entry",
        )
        entry = self._builder.load(entry_ptr, name="type_object_dispatch_entry_value")
        actual_type_id = self._builder.extract_value(entry, 0, name="type_object_dispatch_entry_type")
        result_index = self._builder.extract_value(entry, 1, name="type_object_dispatch_entry_result_index")
        constructor_raw = self._builder.extract_value(entry, 2, name="type_object_dispatch_entry_constructor")
        is_match = self._builder.icmp_unsigned(
            "==",
            type_id,
            actual_type_id,
            name="type_object_dispatch_match",
        )
        self._builder.cbranch(is_match, call_block, next_block)

        self._builder.position_at_end(next_block)
        next_index = self._builder.add(index, ll.Constant(self._int64, 1), name="type_object_dispatch_next_index")
        self._builder.store(next_index, index_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(call_block)
        tag_ptr = self._builder.gep(
            result_slot,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 0)],
            name="type_object_ctor_variant_tag",
        )
        data_ptr = self._builder.gep(
            result_slot,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name="type_object_ctor_variant_data",
        )
        data_i8_ptr = self._builder.bitcast(
            data_ptr,
            ll.PointerType(self._int8),
            name="type_object_ctor_variant_data_i8",
        )
        helper_arg_types = [
            ll.PointerType(self._int64),
            ll.PointerType(self._int8),
            self._int64,
        ]
        helper_arg_types.extend(self._llvm_param_type(arg_type) for arg_type in arg_types)
        helper_type = ll.FunctionType(ll.VoidType(), helper_arg_types)
        helper_ptr = self._builder.bitcast(
            constructor_raw,
            ll.PointerType(helper_type),
            name="type_object_ctor_box_fn",
        )
        helper_args = [tag_ptr, data_i8_ptr, result_index]
        for arg_index, arg in enumerate(args_raw):
            value = self._get_operand(MirOperand(kind="var", value=arg)) if isinstance(arg, MirVar) else self._get_operand(arg)
            target_index = arg_index + 3
            if target_index < len(helper_type.args):
                value = self._coerce_value_to_type(value, helper_type.args[target_index])
            helper_args.append(value)
        self._builder.call(helper_ptr, helper_args)
        self._builder.branch(done_block)

        self._builder.position_at_end(trap_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()

        self._builder.position_at_end(done_block)
        result = self._builder.load(result_slot, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _protocol_for_vref_key(self, key: str):
        protocols = getattr(self, "_hir_protocol_map", {})
        if key in protocols:
            return protocols[key]
        for protocol in protocols.values():
            if key in getattr(protocol, "_vref_interface_methods_by_key", {}):
                return protocol
        return None

    def _class_for_vref_key(self, key: str):
        classes = getattr(self, "_hir_class_map", {})
        if key in classes:
            return classes[key]
        for cls in classes.values():
            if key in getattr(cls, "_vref_interface_methods_by_key", {}):
                return cls
        return None
