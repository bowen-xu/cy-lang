"""LLVM helpers for vref table globals."""

from __future__ import annotations

from cyc.codegen.vref_wrappers import VrefWrapperCodegenMixin
from cyc.hir.nodes import HirCrefType, HirRefType
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.ir import MirOperand, MirVar
from cyc.vref_abi import (
    INTERFACE_ABI_MANIFEST_COUNT_SYMBOL,
    INTERFACE_ABI_MANIFEST_INDEX_SYMBOL,
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL,
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
    abi_identity_hash,
    module_interface_abi_manifest_count_symbol,
    module_interface_abi_manifest_index_symbol,
    module_interface_abi_manifest_symbol,
    module_type_object_constructor_table_count_symbol,
    module_type_object_constructor_table_index_symbol,
    module_type_object_result_layout_count_symbol,
    module_type_object_result_layout_index_symbol,
    module_type_object_static_witness_table_count_symbol,
    module_type_object_static_witness_table_index_symbol,
    module_vref_witness_descriptor_count_symbol,
    module_vref_witness_descriptor_index_symbol,
    type_object_result_drop_symbol,
    type_object_result_layout_symbol,
    vtable_clean_slots_symbol,
    vtable_descriptor_symbol,
    vtable_handle_symbol,
    vtable_slots_symbol,
    vtable_symbol,
)


class VrefTableCodegenMixin(VrefWrapperCodegenMixin):
    """Build vtable slot arrays and concrete vtable globals."""

    def _vtable_pointer(self, target_name: str, actual_name: str):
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
        existing = self._find_global(global_name)
        if existing is None:
            existing = self._global_variable(global_name, self._vtable_type)
            self._set_linkage(existing, "internal")
            self._set_global_constant(existing, True)
        elif getattr(existing, "initializer", None) is not None:
            return existing

        entries = [self._null(self._vfn_ptr_type) for _ in methods]
        clean_entries = [
            self._vref_clean_wrapper(actual_name, method)
            for method in methods
        ]
        array_type = self._array_type(self._vfn_ptr_type, len(entries) or 1)
        slots_name = vtable_slots_symbol(global_name)
        slots_initializer = self._const(array_type, entries or [self._null(self._vfn_ptr_type)])
        slots = self._global_variable(slots_name, array_type)
        self._set_linkage(slots, "internal")
        self._set_global_constant(slots, True)
        self._set_initializer(slots, slots_initializer)

        clean_slots_name = vtable_clean_slots_symbol(global_name)
        clean_slots_initializer = self._const(array_type, clean_entries or [self._null(self._vfn_ptr_type)])
        clean_slots = self._global_variable(clean_slots_name, array_type)
        self._set_linkage(clean_slots, "internal")
        self._set_global_constant(clean_slots, True)
        self._set_initializer(clean_slots, clean_slots_initializer)

        zero = self._const_i32(0)
        slots_ptr = self._gep_value(slots, [zero, zero])
        clean_slots_ptr = self._gep_value(clean_slots, [zero, zero])
        self._set_initializer(
            existing,
            self._const(self._vtable_type, [
                slots_ptr,
                clean_slots_ptr,
                self._const_i64(len(entries)),
                self._const_i64(self._static_class_type_id(actual_name)),
            ]),
        )
        target_key_hash = abi_identity_hash(target_name)
        actual_type_id = self._static_class_type_id(actual_name)
        handle = self._emit_vtable_handle(
            target_key_hash=target_key_hash,
            actual_type_id=actual_type_id,
            slot_count=len(entries),
            slots_ptr=slots_ptr,
            clean_slots_ptr=clean_slots_ptr,
        )
        self._emit_vtable_descriptor(
            vtable_name=global_name,
            target_name=target_name,
            actual_name=actual_name,
            slot_count=len(entries),
            slots_ptr=slots_ptr,
            clean_slots_ptr=clean_slots_ptr,
            vtable_handle=handle,
        )
        self._vref_witness_lookup_entries[(target_key_hash, actual_type_id)] = existing
        return existing

    def _emit_vtable_handle(
        self,
        *,
        target_key_hash: int,
        actual_type_id: int,
        slot_count: int,
        slots_ptr,
        clean_slots_ptr,
    ):
        handle_name = vtable_handle_symbol(
            module_name=self._module_name,
            target_key_hash=target_key_hash,
            actual_type_id=actual_type_id,
        )
        existing = self._find_global(handle_name)
        if self._is_global_variable_value(existing):
            return existing
        handle = self._global_variable(handle_name, self._vtable_type)
        self._set_global_constant(handle, True)
        self._set_initializer(
            handle,
            self._const(self._vtable_type, [
                slots_ptr,
                clean_slots_ptr,
                self._const_i64(slot_count),
                self._const_i64(actual_type_id),
            ]),
        )
        return handle

    def _emit_vtable_descriptor(
        self,
        *,
        vtable_name: str,
        target_name: str,
        actual_name: str,
        slot_count: int,
        slots_ptr,
        clean_slots_ptr,
        vtable_handle,
    ):
        descriptor_name = vtable_descriptor_symbol(vtable_name)
        existing = self._find_global(descriptor_name)
        if self._is_global_variable_value(existing):
            self._vref_witness_descriptors.setdefault(descriptor_name, existing)
            return existing
        descriptor_type = self._vref_witness_descriptor_type
        descriptor = self._global_variable(descriptor_name, descriptor_type)
        self._set_linkage(descriptor, "internal")
        self._set_global_constant(descriptor, True)
        self._set_initializer(
            descriptor,
            self._const(descriptor_type, [
                self._const_i64(VREF_WITNESS_DESCRIPTOR_ABI_VERSION),
                self._const_i64(abi_identity_hash(target_name)),
                self._const_i64(slot_count),
                self._const_i64(self._static_class_type_id(actual_name)),
                slots_ptr,
                clean_slots_ptr,
                vtable_handle,
            ]),
        )
        self._vref_witness_descriptors[descriptor_name] = descriptor
        return descriptor

    def _emit_vref_witness_descriptor_index(self) -> None:
        descriptors = [
            self._vref_witness_descriptors[name]
            for name in sorted(getattr(self, "_vref_witness_descriptors", {}))
        ]
        if not descriptors:
            return
        descriptor_ptr_type = self._ptr_to(self._vref_witness_descriptor_type)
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

    def _emit_vref_witness_lookup_index(self) -> None:
        entries = []
        for target_key_hash, actual_type_id in sorted(getattr(self, "_vref_witness_lookup_entries", {})):
            vtable = self._vref_witness_lookup_entries[(target_key_hash, actual_type_id)]
            entries.append(self._const(self._vref_witness_lookup_entry_type, [
                self._const_i64(target_key_hash),
                self._const_i64(actual_type_id),
                vtable,
            ]))

        pointer_global, count_global = self._ensure_vref_witness_lookup_globals()
        if not entries:
            self._set_linkage(pointer_global, "internal")
            self._set_global_constant(pointer_global, True)
            self._set_initializer(
                pointer_global,
                self._null(self._ptr_to(self._vref_witness_lookup_entry_type)),
            )
            self._set_linkage(count_global, "internal")
            self._set_global_constant(count_global, True)
            self._set_initializer(count_global, self._const_i64(0))
            return

        data_symbol = f"{VREF_WITNESS_LOOKUP_INDEX_SYMBOL}_data"
        data = self._find_global(data_symbol)
        array_type = self._array_type(self._vref_witness_lookup_entry_type, len(entries))
        if data is None:
            data = self._global_variable(data_symbol, array_type)
            self._set_linkage(data, "internal")
            self._set_global_constant(data, True)
        self._set_initializer(data, self._const(array_type, entries))
        zero = self._const_i32(0)
        self._set_linkage(pointer_global, "internal")
        self._set_global_constant(pointer_global, True)
        self._set_initializer(pointer_global, self._gep_value(data, [zero, zero]))
        self._set_linkage(count_global, "internal")
        self._set_global_constant(count_global, True)
        self._set_initializer(count_global, self._const_i64(len(entries)))

    def _ensure_vref_witness_lookup_globals(self):
        pointer_type = self._ptr_to(self._vref_witness_lookup_entry_type)
        pointer_global = self._find_global(VREF_WITNESS_LOOKUP_INDEX_SYMBOL)
        if pointer_global is None:
            pointer_global = self._global_variable(VREF_WITNESS_LOOKUP_INDEX_SYMBOL, pointer_type)
        count_global = self._find_global(VREF_WITNESS_LOOKUP_COUNT_SYMBOL)
        if count_global is None:
            count_global = self._global_variable(VREF_WITNESS_LOOKUP_COUNT_SYMBOL, self._int64)
        return pointer_global, count_global

    def _emit_type_object_dispatch_tables(self, mir) -> None:
        for table in getattr(mir, "type_object_static_witness_tables", []) or []:
            self._emit_type_object_static_witness_table(table)
        for table in getattr(mir, "type_object_constructor_tables", []) or []:
            self._emit_type_object_constructor_table(table)
        self._emit_type_object_result_layout_index(
            descriptors=getattr(self, "_type_object_result_layout_descriptors", {}),
            index_symbol=TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
            count_symbol=TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_type_object_result_layout_index(
            descriptors=getattr(self, "_type_object_result_layout_descriptors", {}),
            index_symbol=module_type_object_result_layout_index_symbol(self._module_name),
            count_symbol=module_type_object_result_layout_count_symbol(self._module_name),
            linkage="external",
        )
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
        existing = self._find_global(table.symbol)
        if self._is_global_variable_value(existing):
            self._type_object_static_witness_table_descriptors.setdefault(table.symbol, existing)
            return
        entry_type = self._type_object_static_witness_entry_type
        entries = [
            self._const(entry_type, [
                self._const_i64(entry.actual_type_id),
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
        existing = self._find_global(table.symbol)
        if self._is_global_variable_value(existing):
            self._type_object_constructor_table_descriptors.setdefault(table.symbol, existing)
            return
        entry_type = self._type_object_constructor_entry_type
        entries = [
            self._const(entry_type, [
                self._const_i64(entry.actual_type_id),
                self._const_i64(entry.result_index),
                (
                    self._erased_function_global(entry.helper_name)
                    if entry.helper_name is not None and self._emit_type_object_constructor_helper(entry) is not None
                    else self._erased_function_global(entry.constructor_name)
                    if entry.constructor_name is not None
                    else self._null(self._ptr_to(self._int8))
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
        for entry in table.entries:
            if getattr(entry, "class_name", None):
                self._emit_type_object_result_layout(entry.class_name)

    def _emit_type_object_constructor_helper(self, entry):
        helper_name = getattr(entry, "helper_name", None)
        class_name = getattr(entry, "class_name", None)
        if helper_name is None:
            return None
        if class_name is None:
            raise TypeError(f"type-object constructor helper {helper_name} missing class name")
        existing = self._func_cache.get(helper_name)
        if self._is_function_value(existing):
            return existing
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"type-object constructor helper {helper_name} missing class layout for {class_name}")
        arg_types = tuple(getattr(entry, "arg_types", ()) or ())
        arg_callable_abis = tuple(getattr(entry, "arg_callable_abis", ()) or ())
        arg_callable_storage_abis = tuple(getattr(entry, "arg_callable_storage_abis", ()) or ())
        llvm_arg_types = [
            self._llvm_type_object_static_param_type(
                arg_type,
                arg_callable_abis[index] if index < len(arg_callable_abis) else None,
                arg_callable_storage_abis[index] if index < len(arg_callable_storage_abis) else None,
            )
            for index, arg_type in enumerate(arg_types)
        ]
        helper_type = self._fn_type(
            self._void,
            [
                self._ptr_to(self._int64),
                self._ptr_to(self._int8),
                self._int64,
                *llvm_arg_types,
            ],
        )
        helper = self._create_function_from_type(helper_name, helper_type)
        self._func_cache[helper_name] = helper

        saved_builder = self._builder
        entry_block = self._append_basic_block(helper, "entry")
        self._builder = self._ir_builder_at(entry_block)
        tag_ptr, data_ptr, result_index, *constructor_args = self._function_args(helper)
        self._store(result_index, tag_ptr)
        obj_slot = self._alloca(struct_type, name="type_object_ctor_box_obj")
        self._store(self._null(struct_type), obj_slot)
        constructor_name = getattr(entry, "constructor_name", None)
        if constructor_name is not None:
            ctor = self._func_cache.get(constructor_name)
            if ctor is None:
                ctor_arg_types = [self._ptr_to(struct_type), *llvm_arg_types]
                ctor_type = self._fn_type(self._void, ctor_arg_types)
                ctor = self._create_function_from_type(constructor_name, ctor_type)
                self._func_cache[constructor_name] = ctor
            call_args = [obj_slot]
            for value, target_type in zip(constructor_args, self._function_arg_types(ctor)[1:]):
                call_args.append(self._coerce_value_to_type(value, target_type))
            self._call(ctor, call_args)
        typed_data_ptr = self._bitcast(
            data_ptr,
            self._ptr_to(struct_type),
            name="type_object_ctor_box_data",
        )
        value = self._load(obj_slot, name="type_object_ctor_box_value")
        self._store(value, typed_data_ptr)
        self._ret_void()
        self._builder = saved_builder
        return helper

    def _emit_type_object_result_layout(self, class_name: str):
        actual_cls = self._hir_class_map.get(class_name)
        module_name = (
            getattr(actual_cls, "_origin_module_name", None)
            if actual_cls is not None
            else None
        ) or self._module_name
        symbol = type_object_result_layout_symbol(module_name=module_name, actual_name=class_name)
        existing = self._find_global(symbol)
        if self._is_global_variable_value(existing):
            self._type_object_result_layout_descriptors.setdefault(symbol, existing)
            return existing
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            return None
        drop_fn = self._emit_type_object_result_drop_helper(module_name=module_name, class_name=class_name)
        descriptor = self._global_variable(symbol, self._type_object_result_layout_descriptor_type)
        self._set_linkage(descriptor, "internal")
        self._set_global_constant(descriptor, True)
        self._set_initializer(
            descriptor,
            self._const(self._type_object_result_layout_descriptor_type, [
                self._const_i64(TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION),
                self._const_i64(self._static_class_type_id(class_name)),
                self._const_i64(self._abi_sizeof(struct_type)),
                self._const_i64(8),
                self._bitcast_value(drop_fn, self._ptr_to(self._int8)),
            ]),
        )
        self._type_object_result_layout_descriptors[symbol] = descriptor
        return descriptor

    def _emit_type_object_result_drop_helper(self, *, module_name: str, class_name: str):
        helper_name = type_object_result_drop_symbol(module_name=module_name, actual_name=class_name)
        existing = self._func_cache.get(helper_name)
        if self._is_function_value(existing):
            return existing
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"type-object result drop helper {helper_name} missing class layout for {class_name}")
        helper_type = self._fn_type(self._void, [self._ptr_to(self._int8)])
        helper = self._create_function_from_type(helper_name, helper_type)
        self._func_cache[helper_name] = helper

        saved_builder = self._builder
        entry_block = self._append_basic_block(helper, "entry")
        self._builder = self._ir_builder_at(entry_block)
        raw_ptr = self._function_args(helper)[0]
        dtor = self._class_destructor_function(class_name)
        if dtor is not None:
            typed_ptr = self._bitcast(raw_ptr, self._ptr_to(struct_type), name="type_object_result_drop_ptr")
            self._call(dtor, [typed_ptr])
        self._ret_void()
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
    ):
        entry_count = len(entries)
        array_type = self._array_type(entry_type, entry_count or 1)
        entries_symbol = f"{symbol}_entries"
        entries_global = self._global_variable(entries_symbol, array_type)
        self._set_linkage(entries_global, "internal")
        self._set_global_constant(entries_global, True)
        self._set_initializer(
            entries_global,
            self._const(
                array_type,
                entries or [self._null(entry_type)],
            ),
        )

        descriptor = self._global_variable(symbol, self._type_object_dispatch_table_descriptor_type)
        self._set_linkage(descriptor, "internal")
        self._set_global_constant(descriptor, True)
        self._set_initializer(
            descriptor,
            self._const(self._type_object_dispatch_table_descriptor_type, [
                self._const_i64(abi_version),
                self._const_i64(abi_identity_hash(target_key)),
                self._const_i64(abi_identity_hash(member_key) if member_key is not None else 0),
                self._const_i64(entry_count),
                self._bitcast_value(entries_global, self._ptr_to(self._int8)),
            ]),
        )
        return descriptor

    def _emit_type_object_dispatch_table_index(
        self,
        *,
        descriptors,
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
        descriptor_ptr_type = self._ptr_to(self._type_object_dispatch_table_descriptor_type)
        self._emit_descriptor_index_globals(
            descriptors=descriptor_values,
            descriptor_ptr_type=descriptor_ptr_type,
            index_symbol=index_symbol,
            count_symbol=count_symbol,
            linkage=linkage,
        )

    def _emit_type_object_result_layout_index(
        self,
        *,
        descriptors,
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
        descriptor_ptr_type = self._ptr_to(self._type_object_result_layout_descriptor_type)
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
        descriptors,
        descriptor_ptr_type,
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None:
        if self._find_global(index_symbol) is not None:
            return
        array_type = self._array_type(descriptor_ptr_type, len(descriptors))
        index = self._global_variable(index_symbol, array_type)
        if linkage != "external":
            self._set_linkage(index, linkage)
        self._set_global_constant(index, True)
        self._set_initializer(index, self._const(array_type, descriptors))

        count = self._global_variable(count_symbol, self._int64)
        if linkage != "external":
            self._set_linkage(count, linkage)
        self._set_global_constant(count, True)
        self._set_initializer(count, self._const_i64(len(descriptors)))

    def _emit_interface_abi_module_manifest(self) -> None:
        symbol = module_interface_abi_manifest_symbol(self._module_name)
        if self._find_global(symbol) is not None:
            return

        vref_count = len(getattr(self, "_vref_witness_descriptors", {}) or {})
        static_count = len(getattr(self, "_type_object_static_witness_table_descriptors", {}) or {})
        ctor_count = len(getattr(self, "_type_object_constructor_table_descriptors", {}) or {})

        manifest = self._global_variable(symbol, self._interface_abi_module_manifest_type)
        self._set_global_constant(manifest, True)
        self._set_initializer(
            manifest,
            self._const(self._interface_abi_module_manifest_type, [
                self._const_i64(INTERFACE_ABI_MODULE_MANIFEST_VERSION),
                self._const_i64(abi_identity_hash(self._module_name)),
                self._const_i64(vref_count),
                self._global_as_i8_ptr(module_vref_witness_descriptor_index_symbol(self._module_name)),
                self._const_i64(static_count),
                self._global_as_i8_ptr(module_type_object_static_witness_table_index_symbol(self._module_name)),
                self._const_i64(ctor_count),
                self._global_as_i8_ptr(module_type_object_constructor_table_index_symbol(self._module_name)),
            ]),
        )
        self._emit_interface_abi_manifest_index(manifest)

    def _emit_interface_abi_manifest_index(self, manifest) -> None:
        manifest_ptr_type = self._ptr_to(self._interface_abi_module_manifest_type)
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

    def _global_as_i8_ptr(self, symbol: str):
        global_value = self._find_global(symbol)
        if not self._is_global_variable_value(global_value):
            return self._null(self._ptr_to(self._int8))
        return self._bitcast_value(global_value, self._ptr_to(self._int8))

    def _erased_function_global(self, function_name: str):
        fn = self._func_cache.get(function_name)
        if fn is None:
            raise TypeError(f"Missing function for type-object witness table: {function_name}")
        return self._bitcast_value(fn, self._ptr_to(self._int8))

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
