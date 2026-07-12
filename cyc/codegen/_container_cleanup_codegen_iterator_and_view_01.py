"""Container cleanup codegen 的 iterator_and_view 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_cleanup import (
    HirDictType,
    HirListType,
    HirSetType,
    HirUnresolvedType,
)

class _ContainerCleanupCodegenIteratorAndView01:
    """封装 iterator_and_view 相关的 cleanup 与析构生成。"""

    def _emit_dict_view_free(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        view_type = meta.get("type")
        if view_type is None:
            return
        view_ptr = self._get_operand(instr.lhs)
        typed_view = self._bitcast(
            view_ptr,
            self._ptr_to(self._llvm_type(self._dict_view_storage_type(view_type))),
            name="dict_view_cleanup",
        )
        owned = self._load_iterator_i64_slot(typed_view, 1, "dict_view_owned")
        is_owned = self._icmp_unsigned("!=", owned, self._const_i64(0), name="dict_view_is_owned")
        current_func = self._current_function()
        free_block = self._append_basic_block(current_func, "dict_view_free")
        done = self._append_basic_block(current_func, "dict_view_free_done")
        self._cbranch(is_owned, free_block, done)

        self._position_at_end(free_block)
        dict_ptr = self._load_iterator_raw_slot(typed_view, 0, "dict_view_dict")
        self._emit_container_free_value(
            dict_ptr,
            "dict",
            HirDictType(key=getattr(view_type, "key", None), value=getattr(view_type, "value", None)),
            **self._container_free_kwargs_from_meta(meta),
        )
        self._branch(done)
        self._position_at_end(done)

    def _emit_iterator_free(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        iterator_type = meta.get("type")
        if iterator_type is None:
            return
        iter_ptr = self._get_operand(instr.lhs)
        lhs_var = instr.lhs.value if instr.lhs and instr.lhs.kind == "var" else None
        if self._iterator_cleanup_operand_is_storage_slot(lhs_var, iter_ptr):
            iter_ptr = self._load(iter_ptr, name="iterator_cleanup_value")
        typed_iter = self._bitcast(iter_ptr, self._ptr_to(self._llvm_type(self._iterator_storage_type(iterator_type))), name="iterator_cleanup")
        owned = self._load_iterator_i64_slot(typed_iter, 2, "iterator_owned")
        is_owned = self._icmp_unsigned("!=", owned, self._const_i64(0), name="iterator_is_owned")
        current_func = self._current_function()
        free_block = self._append_basic_block(current_func, "iterator_free")
        done = self._append_basic_block(current_func, "iterator_free_done")
        self._cbranch(is_owned, free_block, done)

        self._position_at_end(free_block)
        container = self._load_iterator_container(typed_iter)
        kind, container_type = self._iterator_container_cleanup_meta(iterator_type)
        self._emit_container_free_value(
            container,
            kind,
            container_type,
            **self._container_free_kwargs_from_meta(meta),
        )
        self._branch(done)
        self._position_at_end(done)

    def _iterator_cleanup_operand_is_storage_slot(self, lhs_var, iter_ptr) -> bool:
        lhs_type = getattr(lhs_var, "type", None) if lhs_var is not None else None
        if lhs_type is not None and any(
            self._is_codegen_iterator_type(lhs_type, name)
            for name in (
                "list.iterator",
                "dict.iterator",
                "set.iterator",
                "dict.values.iterator",
                "dict.items.iterator",
                "tuple.iterator",
            )
        ):
            return True
        return (
            hasattr(iter_ptr, "type")
            and hasattr(iter_ptr.type, "pointee")
            and hasattr(iter_ptr.type.pointee, "pointee")
        )

    def _load_iterator_container(self, iter_ptr):
        raw_ptr = self._load_iterator_raw_slot(iter_ptr, 0, "iterator_container")
        return raw_ptr

    def _load_iterator_i64_slot(self, iter_ptr, index: int, name: str):
        slot = self._iterator_slot(iter_ptr, index, name)
        return self._load(slot, name=name)

    def _load_iterator_raw_slot(self, iter_ptr, index: int, name: str):
        slot = self._iterator_slot(iter_ptr, index, name)
        return self._load(slot, name=name)

    def _iterator_slot(self, iter_ptr, index: int, name: str):
        return self._gep(
            iter_ptr,
            [self._const_i32(0), self._const_i32(index)],
            name=f"{name}_slot",
        )

    def _iterator_container_cleanup_meta(self, iterator_type):
        if self._is_codegen_iterator_type(iterator_type, "list.iterator"):
            return "list", HirListType(inner=getattr(iterator_type, "inner", None))
        if self._is_codegen_iterator_type(iterator_type, "dict.iterator"):
            return "dict", HirDictType(
                key=getattr(iterator_type, "key", None),
                value=getattr(iterator_type, "value", None),
            )
        if self._is_codegen_iterator_type(iterator_type, "set.iterator"):
            return "set", HirSetType(inner=getattr(iterator_type, "inner", None))
        if self._is_codegen_iterator_type(iterator_type, "dict.values.iterator") or self._is_codegen_iterator_type(iterator_type, "dict.items.iterator"):
            return "dict", HirDictType(
                key=getattr(iterator_type, "key", None),
                value=getattr(iterator_type, "value", None),
            )
        raise TypeError(f"Unsupported iterator cleanup type: {iterator_type}")

    def _is_codegen_iterator_type(self, iterator_type, name: str) -> bool:
        return isinstance(iterator_type, HirUnresolvedType) and iterator_type.name == name

    def _dict_view_storage_type(self, view_type):
        if not isinstance(view_type, HirUnresolvedType) or view_type.name not in {"dict.values", "dict.items"}:
            raise TypeError(f"Unsupported dict view cleanup type: {view_type}")
        storage = HirUnresolvedType(name=f"{view_type.name}.view.storage")
        storage.key = getattr(view_type, "key", None)
        storage.value = getattr(view_type, "value", None)
        return storage

    def _iterator_storage_type(self, iterator_type):
        if not isinstance(iterator_type, HirUnresolvedType):
            raise TypeError(f"Unsupported iterator cleanup type: {iterator_type}")
        storage = HirUnresolvedType(name=f"{iterator_type.name}.storage")
        for attr in ("inner", "key", "value"):
            if hasattr(iterator_type, attr):
                setattr(storage, attr, getattr(iterator_type, attr))
        return storage
