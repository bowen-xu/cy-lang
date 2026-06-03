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
        elif target_name in getattr(self, "_hir_protocol_map", {}):
            methods = self._vref_protocol_interface_methods(target_name)
        else:
            raise TypeError(f"Unknown vref target class or protocol {target_name}")
        entries = [
            self._vref_wrapper(actual_name, method)
            for method in methods
        ]
        array_type = ll.ArrayType(self._vfn_ptr_type, len(entries) or 1)
        global_name = f"__cy_vtable_{actual_name}_as_{target_name}"
        slots_name = f"{global_name}_slots"
        existing = self._llvm_module.globals.get(global_name)
        if existing is None:
            slots_initializer = ll.Constant(array_type, entries or [ll.Constant(self._vfn_ptr_type, None)])
            slots = ll.GlobalVariable(self._llvm_module, array_type, name=slots_name)
            slots.linkage = "internal"
            slots.global_constant = True
            slots.initializer = slots_initializer

            zero = ll.Constant(self._int32, 0)
            slots_ptr = slots.gep([zero, zero])
            initializer = ll.Constant(self._vtable_type, [
                slots_ptr,
                ll.Constant(self._int64, len(entries)),
                ll.Constant(self._int64, self._static_class_type_id(actual_name)),
            ])
            existing = ll.GlobalVariable(self._llvm_module, self._vtable_type, name=global_name)
            existing.linkage = "internal"
            existing.global_constant = True
            existing.initializer = initializer
        return existing
