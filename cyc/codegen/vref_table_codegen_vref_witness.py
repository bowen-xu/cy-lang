"""Emit vref witness vtables, descriptors, and runtime lookup indexes."""

from __future__ import annotations

from cyc.codegen.vref_table_codegen_contracts import (
    VrefTableIRValueLike,
)
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.vref_abi import (
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL,
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
    abi_identity_hash,
    module_vref_witness_descriptor_count_symbol,
    module_vref_witness_descriptor_index_symbol,
    vtable_clean_slots_symbol,
    vtable_descriptor_symbol,
    vtable_handle_symbol,
    vtable_slots_symbol,
    vtable_symbol,
)

__all__: list[str] = ["VrefTableCodegenVrefWitnessMixin"]


class VrefTableCodegenVrefWitnessMixin:
    """Emit vref witness vtables, descriptors, and lookup globals."""

    def _vtable_pointer(
        self: VrefTableCodegenHost,
        target_name: str,
        actual_name: str,
    ) -> VrefTableIRValueLike:
        """Return or emit the vtable global from a concrete type to an interface."""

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
        descriptor_name = vtable_descriptor_symbol(global_name)
        if existing is None:
            existing = self._global_variable(global_name, self._vtable_type)
            self._set_linkage(existing, "internal")
            self._set_global_constant(existing, True)
        elif self._is_global_variable_value(self._find_global(descriptor_name)):
            # Descriptors are emitted only after the vtable initializer completes; check via the provider's
            # symbol table to avoid relying on dynamic Python attributes on the backend handle.
            return existing

        entries = [self._null(self._vfn_ptr_type) for _ in methods]
        clean_entries = [
            self._vref_clean_wrapper(actual_name, method) for method in methods
        ]
        array_type = self._array_type(self._vfn_ptr_type, len(entries) or 1)
        slots_name = vtable_slots_symbol(global_name)
        slots_initializer = self._const(
            array_type,
            entries or [self._null(self._vfn_ptr_type)],
        )
        slots = self._global_variable(slots_name, array_type)
        self._set_linkage(slots, "internal")
        self._set_global_constant(slots, True)
        self._set_initializer(slots, slots_initializer)

        clean_slots_name = vtable_clean_slots_symbol(global_name)
        clean_slots_initializer = self._const(
            array_type,
            clean_entries or [self._null(self._vfn_ptr_type)],
        )
        clean_slots = self._global_variable(clean_slots_name, array_type)
        self._set_linkage(clean_slots, "internal")
        self._set_global_constant(clean_slots, True)
        self._set_initializer(clean_slots, clean_slots_initializer)

        zero = self._const_i32(0)
        slots_ptr = self._gep_value(slots, [zero, zero])
        clean_slots_ptr = self._gep_value(clean_slots, [zero, zero])
        self._set_initializer(
            existing,
            self._const(
                self._vtable_type,
                [
                    slots_ptr,
                    clean_slots_ptr,
                    self._const_i64(len(entries)),
                    self._const_i64(self._static_class_type_id(actual_name)),
                ],
            ),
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
        _ = self._emit_vtable_descriptor(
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
        self: VrefTableCodegenHost,
        *,
        target_key_hash: int,
        actual_type_id: int,
        slot_count: int,
        slots_ptr: VrefTableIRValueLike,
        clean_slots_ptr: VrefTableIRValueLike,
    ) -> VrefTableIRValueLike:
        """Emit a stable vtable handle held by the runtime."""

        handle_name = vtable_handle_symbol(
            module_name=self._module_name or "module",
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
            self._const(
                self._vtable_type,
                [
                    slots_ptr,
                    clean_slots_ptr,
                    self._const_i64(slot_count),
                    self._const_i64(actual_type_id),
                ],
            ),
        )
        return handle

    def _emit_vtable_descriptor(
        self: VrefTableCodegenHost,
        *,
        vtable_name: str,
        target_name: str,
        actual_name: str,
        slot_count: int,
        slots_ptr: VrefTableIRValueLike,
        clean_slots_ptr: VrefTableIRValueLike,
        vtable_handle: VrefTableIRValueLike,
    ) -> VrefTableIRValueLike:
        """Emit a witness descriptor with ABI version and identity hash."""

        descriptor_name = vtable_descriptor_symbol(vtable_name)
        existing = self._find_global(descriptor_name)
        if self._is_global_variable_value(existing):
            _ = self._vref_witness_descriptors.setdefault(
                descriptor_name,
                existing,
            )
            return existing
        descriptor_type = self._vref_witness_descriptor_type
        descriptor = self._global_variable(descriptor_name, descriptor_type)
        self._set_linkage(descriptor, "internal")
        self._set_global_constant(descriptor, True)
        self._set_initializer(
            descriptor,
            self._const(
                descriptor_type,
                [
                    self._const_i64(VREF_WITNESS_DESCRIPTOR_ABI_VERSION),
                    self._const_i64(abi_identity_hash(target_name)),
                    self._const_i64(slot_count),
                    self._const_i64(self._static_class_type_id(actual_name)),
                    slots_ptr,
                    clean_slots_ptr,
                    vtable_handle,
                ],
            ),
        )
        self._vref_witness_descriptors[descriptor_name] = descriptor
        return descriptor

    def _emit_vref_witness_descriptor_index(self: VrefTableCodegenHost) -> None:
        """Emit vref witness descriptor indexes for the current module."""

        module_name = self._module_name or "module"
        descriptors = [
            self._vref_witness_descriptors[name]
            for name in sorted(self._vref_witness_descriptors)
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
            index_symbol=module_vref_witness_descriptor_index_symbol(module_name),
            count_symbol=module_vref_witness_descriptor_count_symbol(module_name),
            linkage="external",
        )

    def _emit_vref_witness_lookup_index(self: VrefTableCodegenHost) -> None:
        """Emit the index for runtime vtable lookup by interface/type id."""

        entries: list[VrefTableIRValueLike] = []
        for target_key_hash, actual_type_id in sorted(
            self._vref_witness_lookup_entries
        ):
            vtable = self._vref_witness_lookup_entries[
                (target_key_hash, actual_type_id)
            ]
            entries.append(
                self._const(
                    self._vref_witness_lookup_entry_type,
                    [
                        self._const_i64(target_key_hash),
                        self._const_i64(actual_type_id),
                        vtable,
                    ],
                )
            )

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
        array_type = self._array_type(
            self._vref_witness_lookup_entry_type, len(entries)
        )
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

    def _ensure_vref_witness_lookup_globals(
        self: VrefTableCodegenHost,
    ) -> tuple[VrefTableIRValueLike, VrefTableIRValueLike]:
        """Return or create runtime vref witness lookup pointer/count globals."""

        pointer_type = self._ptr_to(self._vref_witness_lookup_entry_type)
        pointer_global = self._find_global(VREF_WITNESS_LOOKUP_INDEX_SYMBOL)
        if pointer_global is None:
            pointer_global = self._global_variable(
                VREF_WITNESS_LOOKUP_INDEX_SYMBOL, pointer_type
            )
        count_global = self._find_global(VREF_WITNESS_LOOKUP_COUNT_SYMBOL)
        if count_global is None:
            count_global = self._global_variable(
                VREF_WITNESS_LOOKUP_COUNT_SYMBOL, self._int64
            )
        return pointer_global, count_global
