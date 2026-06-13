"""LLVM helpers for vref table globals."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.vref_wrappers import VrefWrapperCodegenMixin


class VrefTableCodegenMixin(VrefWrapperCodegenMixin):
    """Build vtable slot arrays and concrete vtable globals."""

    def _vtable_pointer(self, target_name: str, actual_name: str) -> ll.Value:
        target = self._hir_class_map.get(target_name)
        if target is not None:
            methods = self._vref_interface_methods(target)
        elif self._protocol_for_vref_key(target_name) is not None:
            methods = self._vref_protocol_interface_methods(target_name)
        elif self._class_for_vref_key(target_name) is not None:
            methods = self._vref_protocol_interface_methods(target_name)
        else:
            raise TypeError(f"Unknown vref target class or protocol {target_name}")
        global_name = f"__cy_vtable_{actual_name}_as_{target_name}"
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
        slots_name = f"{global_name}_slots"
        slots_initializer = ll.Constant(array_type, entries or [ll.Constant(self._vfn_ptr_type, None)])
        slots = ll.GlobalVariable(self._llvm_module, array_type, name=slots_name)
        slots.linkage = "internal"
        slots.global_constant = True
        slots.initializer = slots_initializer

        clean_slots_name = f"{global_name}_clean_slots"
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
        return existing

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
