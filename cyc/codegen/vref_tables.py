"""LLVM helpers for vref table globals."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.vref_wrappers import VrefWrapperCodegenMixin
from cyc.vref_abi import (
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
                    self._erased_function_global(entry.constructor_name)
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
            is_match = self._builder.icmp_unsigned(
                "==",
                type_id,
                actual_type_id,
                name=f"type_object_dispatch_match{index}",
            )
            self._builder.cbranch(is_match, self._block_cache[case_label], next_block)
            if index + 1 < len(case_labels):
                self._builder.position_at_end(next_block)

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
