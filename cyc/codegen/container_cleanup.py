"""LLVM lowering helpers for container element cleanup."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.container_slice_cleanup import ContainerSliceCleanupCodegenMixin
from cyc.hir.nodes import HirDictType, HirListType


class ContainerCleanupCodegenMixin(ContainerSliceCleanupCodegenMixin):
    """Emit destructor loops for runtime-backed containers."""

    def _emit_container_free(self, operand, meta: dict) -> None:
        kind = meta.get("kind")
        container_type = meta.get("type")
        ptr = self._get_operand(operand)
        if kind == "list":
            self._emit_list_element_dtors(ptr, container_type)
            fn_name = "cy_list_free"
        elif kind == "dict":
            self._emit_dict_value_dtors(ptr, container_type)
            fn_name = "cy_dict_free"
        elif kind == "set":
            fn_name = "cy_set_free"
        else:
            raise TypeError(f"Unknown container cleanup kind: {kind}")
        fn = self._llvm_module.get_global(fn_name)
        self._builder.call(fn, [self._coerce_value_to_type(ptr, ll.PointerType(self._int8))])

    def _emit_list_element_dtors(self, list_ptr: ll.Value, list_type) -> None:
        if not isinstance(list_type, HirListType):
            return
        dtor = self._class_dtor_for_type(list_type.inner)
        if dtor is None:
            return
        len_fn = self._llvm_module.get_global("cy_list_len")
        get_fn = self._llvm_module.get_global("cy_list_get_ref")
        length = self._builder.call(len_fn, [list_ptr], name="list_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._builder.call(get_fn, [list_ptr, index], name="list_cleanup_elem"),
            dtor,
            self._llvm_type(list_type.inner),
            "list_cleanup",
        )

    def _emit_dict_value_dtors(self, dict_ptr: ll.Value, dict_type) -> None:
        if not isinstance(dict_type, HirDictType):
            return
        dtor = self._class_dtor_for_type(dict_type.value)
        if dtor is None:
            return
        len_fn = self._llvm_module.get_global("cy_dict_len")
        value_fn = self._llvm_module.get_global("cy_dict_value_ref")
        length = self._builder.call(len_fn, [dict_ptr], name="dict_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._builder.call(value_fn, [dict_ptr, index], name="dict_cleanup_value"),
            dtor,
            self._llvm_type(dict_type.value),
            "dict_cleanup",
        )

    def _emit_indexed_cleanup_loop(self, length, get_raw_ptr, dtor, elem_type, name: str) -> None:
        current_func = self._builder.function
        cond_block = current_func.append_basic_block(f"{name}_cond")
        body_block = current_func.append_basic_block(f"{name}_body")
        done_block = current_func.append_basic_block(f"{name}_done")
        idx_slot = self._builder.alloca(self._int64, name=f"{name}_idx")
        self._builder.store(length, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        idx = self._builder.load(idx_slot, name=f"{name}_idx_value")
        has_next = self._builder.icmp_unsigned(">", idx, ll.Constant(self._int64, 0), name=f"{name}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        next_idx = self._builder.sub(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        raw = get_raw_ptr(next_idx)
        elem_ptr = self._builder.bitcast(raw, ll.PointerType(elem_type), name=f"{name}_elem")
        self._builder.call(dtor, [elem_ptr])
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)

    def _class_dtor_for_type(self, hir_type):
        class_name = self._type_name(hir_type)
        if class_name is None:
            return None
        return self._func_cache.get(f"{class_name}____del__")

    def _emit_dict_value_dtor_if_present(self, dict_ptr: ll.Value, key_ptr: ll.Value, value_hir_type, name: str) -> None:
        dtor = self._class_dtor_for_type(value_hir_type)
        if dtor is None:
            return
        contains = self._llvm_module.get_global("cy_dict_contains")
        has_value_i64 = self._builder.call(contains, [dict_ptr, key_ptr], name=f"{name}_has_value")
        has_value = self._builder.icmp_unsigned("!=", has_value_i64, ll.Constant(self._int64, 0), name=f"{name}_has_value_i1")
        current_func = self._builder.function
        dtor_block = current_func.append_basic_block(f"{name}_dtor")
        done_block = current_func.append_basic_block(f"{name}_done")
        self._builder.cbranch(has_value, dtor_block, done_block)

        self._builder.position_at_end(dtor_block)
        get_ref = self._llvm_module.get_global("cy_dict_get_ref")
        raw = self._builder.call(get_ref, [dict_ptr, key_ptr], name=f"{name}_value_raw")
        value_ptr = self._builder.bitcast(raw, ll.PointerType(self._llvm_type(value_hir_type)), name=f"{name}_value")
        self._builder.call(dtor, [value_ptr])
        self._builder.branch(done_block)

        self._builder.position_at_end(done_block)
