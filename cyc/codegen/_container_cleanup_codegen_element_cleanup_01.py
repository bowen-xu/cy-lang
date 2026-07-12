"""Container cleanup codegen 的 element_cleanup 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_cleanup import (
    CallableStorageAbi,
    HirDictType,
    HirListType,
)

class _ContainerCleanupCodegenElementCleanup01:
    """封装 element_cleanup 相关的 cleanup 与析构生成。"""

    def _emit_list_element_dtors(
        self,
        list_ptr,
        list_type,
        *,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        if not isinstance(list_type, HirListType):
            return
        dtor = self._cleanup_fn_for_type(
            list_type.inner,
            callable_storage_abi=callable_storage_abi,
            callable_abi=elem_list_elem_callable_abi if isinstance(list_type.inner, HirListType) else elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=elem_dict_value_tuple_elem_list_elem_callable_abis,
            dict_value_tuple_elem_tuple_elem_callable_abis=elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            dict_value_tuple_elem_dict_value_callable_abis=elem_dict_value_tuple_elem_dict_value_callable_abis,
        )
        if dtor is None:
            return
        len_fn = self._get_global("cy_list_len")
        get_fn = self._get_global("cy_list_get_ref")
        length = self._call(len_fn, [list_ptr], name="list_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._call(get_fn, [list_ptr, index], name="list_cleanup_elem"),
            dtor,
            self._llvm_list_elem_type(
                list_type.inner,
                callable_storage_abi=callable_storage_abi,
                clean_callable=elem_callable_abi == "clean",
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            ),
            "list_cleanup",
        )

    def _emit_dict_value_dtors(
        self,
        dict_ptr,
        dict_type,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        if not isinstance(dict_type, HirDictType):
            return
        dtor = self._cleanup_fn_for_type(
            dict_type.value,
            callable_storage_abi=callable_storage_abi,
            callable_abi=(
                value_list_elem_callable_abi
                if isinstance(dict_type.value, (HirListType, HirDictType))
                else value_callable_abi
            ),
            tuple_elem_callable_abis=value_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
        )
        if dtor is None:
            return
        len_fn = self._get_global("cy_dict_len")
        value_fn = self._get_global("cy_dict_value_ref")
        length = self._call(len_fn, [dict_ptr], name="dict_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._call(value_fn, [dict_ptr, index], name="dict_cleanup_value"),
            dtor,
            self._llvm_dict_value_type(
                dict_type.value,
                callable_storage_abi=callable_storage_abi,
                clean_callable=value_callable_abi == "clean",
                tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            ),
            "dict_cleanup",
        )

    def _emit_indexed_cleanup_loop(self, length, get_raw_ptr, dtor, elem_type, name: str) -> None:
        current_func = self._current_function()
        cond_block = self._append_basic_block(current_func, f"{name}_cond")
        body_block = self._append_basic_block(current_func, f"{name}_body")
        done_block = self._append_basic_block(current_func, f"{name}_done")
        idx_slot = self._alloca(self._int64, name=f"{name}_idx")
        self._store(length, idx_slot)
        self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._load(idx_slot, name=f"{name}_idx_value")
        has_next = self._icmp_unsigned(">", idx, self._const_i64(0), name=f"{name}_has_next")
        self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        next_idx = self._sub(idx, self._const_i64(1), name=f"{name}_next_idx")
        self._store(next_idx, idx_slot)
        raw = get_raw_ptr(next_idx)
        elem_ptr = self._bitcast(raw, self._ptr_to(elem_type), name=f"{name}_elem")
        dtor_arg_type = self._function_arg_types(dtor)[0]
        dtor_arg = raw if dtor_arg_type == self._ptr_to(self._int8) else elem_ptr
        if dtor_arg.type != dtor_arg_type:
            dtor_arg = self._coerce_value_to_type(dtor_arg, dtor_arg_type)
        self._call(dtor, [dtor_arg])
        self._branch(cond_block)

        self._position_at_end(done_block)

    def _class_dtor_for_type(self, hir_type):
        class_name = self._type_name(hir_type)
        if class_name is None:
            return None
        if class_name in getattr(self, "_external_dependency_value_type_origins", {}):
            return self._external_dependency_class_destructor_function(class_name, hir_type)
        return self._class_destructor_function(class_name)

    def _external_dependency_class_destructor_function(self, class_name: str, hir_type):
        origin = getattr(self, "_external_dependency_value_type_origins", {}).get(class_name)
        if not origin:
            return None
        symbol = f"{origin}__{class_name}____del__"
        existing = self._func_cache.get(symbol)
        if existing is not None:
            return existing
        ptr_type = self._ptr_to(self._llvm_type(hir_type))
        fn = self._create_function(symbol, self._void, [ptr_type])
        self._func_cache[symbol] = fn
        return fn
