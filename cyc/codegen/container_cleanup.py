"""LLVM lowering helpers for container element cleanup."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi
from cyc.codegen.callable_storage_meta import list_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import projected_dict_value_fields
from cyc.codegen.callable_storage_meta import projected_list_element_fields
from cyc.codegen.callable_storage_meta import projected_set_element_fields
from cyc.codegen.callable_storage_meta import set_element_callable_storage_abi
from cyc.codegen.container_slice_cleanup import ContainerSliceCleanupCodegenMixin
from cyc.hir.nodes import HirArrayType, HirDictType, HirFuncType, HirListType, HirSetType, HirTupleType, HirUnresolvedType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash


class ContainerCleanupCodegenMixin(ContainerSliceCleanupCodegenMixin):
    """Emit destructor loops for runtime-backed containers."""

    def _emit_dict_view_free(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        view_type = meta.get("type")
        if view_type is None:
            return
        view_ptr = self._get_operand(instr.lhs)
        typed_view = self._builder.bitcast(
            view_ptr,
            ll.PointerType(self._llvm_type(self._dict_view_storage_type(view_type))),
            name="dict_view_cleanup",
        )
        owned = self._load_iterator_i64_slot(typed_view, 1, "dict_view_owned")
        is_owned = self._builder.icmp_unsigned("!=", owned, ll.Constant(self._int64, 0), name="dict_view_is_owned")
        current = self._builder.block
        free_block = current.function.append_basic_block("dict_view_free")
        done = current.function.append_basic_block("dict_view_free_done")
        self._builder.cbranch(is_owned, free_block, done)

        self._builder.position_at_end(free_block)
        dict_ptr = self._load_iterator_raw_slot(typed_view, 0, "dict_view_dict")
        self._emit_container_free_value(
            dict_ptr,
            "dict",
            HirDictType(key=getattr(view_type, "key", None), value=getattr(view_type, "value", None)),
            **self._container_free_kwargs_from_meta(meta),
        )
        self._builder.branch(done)
        self._builder.position_at_end(done)

    def _emit_iterator_free(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        iterator_type = meta.get("type")
        if iterator_type is None:
            return
        iter_ptr = self._get_operand(instr.lhs)
        if hasattr(iter_ptr, "type") and hasattr(iter_ptr.type, "pointee") and hasattr(iter_ptr.type.pointee, "pointee"):
            iter_ptr = self._builder.load(iter_ptr, name="iterator_cleanup_value")
        typed_iter = self._builder.bitcast(iter_ptr, ll.PointerType(self._llvm_type(self._iterator_storage_type(iterator_type))), name="iterator_cleanup")
        owned = self._load_iterator_i64_slot(typed_iter, 2, "iterator_owned")
        is_owned = self._builder.icmp_unsigned("!=", owned, ll.Constant(self._int64, 0), name="iterator_is_owned")
        current = self._builder.block
        free_block = current.function.append_basic_block("iterator_free")
        done = current.function.append_basic_block("iterator_free_done")
        self._builder.cbranch(is_owned, free_block, done)

        self._builder.position_at_end(free_block)
        container = self._load_iterator_container(typed_iter)
        kind, container_type = self._iterator_container_cleanup_meta(iterator_type)
        self._emit_container_free_value(
            container,
            kind,
            container_type,
            **self._container_free_kwargs_from_meta(meta),
        )
        self._builder.branch(done)
        self._builder.position_at_end(done)

    def _load_iterator_container(self, iter_ptr: ll.Value) -> ll.Value:
        raw_ptr = self._load_iterator_raw_slot(iter_ptr, 0, "iterator_container")
        return raw_ptr

    def _load_iterator_i64_slot(self, iter_ptr: ll.Value, index: int, name: str) -> ll.Value:
        slot = self._iterator_slot(iter_ptr, index, name)
        return self._builder.load(slot, name=name)

    def _load_iterator_raw_slot(self, iter_ptr: ll.Value, index: int, name: str) -> ll.Value:
        slot = self._iterator_slot(iter_ptr, index, name)
        return self._builder.load(slot, name=name)

    def _iterator_slot(self, iter_ptr: ll.Value, index: int, name: str) -> ll.Value:
        return self._builder.gep(
            iter_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, index)],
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

    def _emit_container_free(self, operand, meta: dict) -> None:
        kind = meta.get("kind")
        container_type = meta.get("type")
        ptr = self._get_operand(operand)
        self._emit_container_free_value(
            ptr,
            kind,
            container_type,
            **self._container_free_kwargs_from_meta(meta),
        )

    def _container_free_kwargs_from_meta(self, meta: dict) -> dict:
        return {
            "callable_storage_abi": meta.get("callable_storage_abi"),
            "elem_callable_abi": meta.get("elem_callable_abi"),
            "elem_tuple_elem_callable_abis": meta.get("elem_tuple_elem_callable_abis"),
            "elem_tuple_elem_list_elem_callable_abis": meta.get("elem_tuple_elem_list_elem_callable_abis"),
            "elem_tuple_elem_tuple_elem_callable_abis": meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
            "elem_tuple_elem_dict_value_callable_abis": meta.get("elem_tuple_elem_dict_value_callable_abis"),
            "elem_list_elem_callable_abi": meta.get("elem_list_elem_callable_abi"),
            "elem_dict_value_callable_abi": meta.get("elem_dict_value_callable_abi"),
            "elem_dict_value_list_elem_callable_abi": meta.get("elem_dict_value_list_elem_callable_abi"),
            "elem_dict_value_tuple_elem_callable_abis": meta.get("elem_dict_value_tuple_elem_callable_abis"),
            "elem_dict_value_tuple_elem_list_elem_callable_abis": meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis": meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
            "elem_dict_value_tuple_elem_dict_value_callable_abis": meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
            "value_callable_abi": meta.get("value_callable_abi"),
            "value_list_elem_callable_abi": meta.get("value_list_elem_callable_abi"),
            "value_tuple_elem_callable_abis": meta.get("value_tuple_elem_callable_abis"),
            "value_tuple_elem_list_elem_callable_abis": meta.get("value_tuple_elem_list_elem_callable_abis"),
            "value_tuple_elem_tuple_elem_callable_abis": meta.get("value_tuple_elem_tuple_elem_callable_abis"),
            "value_tuple_elem_dict_value_callable_abis": meta.get("value_tuple_elem_dict_value_callable_abis"),
        }

    def _emit_container_free_value(
        self,
        ptr: ll.Value,
        kind: str,
        container_type,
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
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        if kind == "list":
            elem_storage_abi = list_element_callable_storage_abi(callable_storage_abi)
            self._emit_list_element_dtors(
                ptr,
                container_type,
                callable_storage_abi=elem_storage_abi,
                elem_callable_abi=elem_callable_abi,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
                elem_list_elem_callable_abi=elem_list_elem_callable_abi,
                elem_dict_value_callable_abi=elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
            fn_name = "cy_list_free"
        elif kind == "dict":
            value_storage_abi = dict_value_callable_storage_abi(callable_storage_abi)
            self._emit_dict_value_dtors(
                ptr,
                container_type,
                callable_storage_abi=value_storage_abi,
                value_callable_abi=value_callable_abi,
                value_list_elem_callable_abi=value_list_elem_callable_abi,
                value_tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                value_tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                value_tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                value_tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )
            fn_name = "cy_dict_free"
        elif kind == "set":
            fn_name = "cy_set_free"
        else:
            raise TypeError(f"Unknown container cleanup kind: {kind}")
        fn = self._llvm_module.get_global(fn_name)
        self._builder.call(fn, [self._coerce_value_to_type(ptr, ll.PointerType(self._int8))])

    def _emit_list_element_dtors(
        self,
        list_ptr: ll.Value,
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
        len_fn = self._llvm_module.get_global("cy_list_len")
        get_fn = self._llvm_module.get_global("cy_list_get_ref")
        length = self._builder.call(len_fn, [list_ptr], name="list_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._builder.call(get_fn, [list_ptr, index], name="list_cleanup_elem"),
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
        dict_ptr: ll.Value,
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
        len_fn = self._llvm_module.get_global("cy_dict_len")
        value_fn = self._llvm_module.get_global("cy_dict_value_ref")
        length = self._builder.call(len_fn, [dict_ptr], name="dict_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._builder.call(value_fn, [dict_ptr, index], name="dict_cleanup_value"),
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
        dtor_arg_type = dtor.function_type.args[0]
        dtor_arg = raw if dtor_arg_type == ll.PointerType(self._int8) else elem_ptr
        if dtor_arg.type != dtor_arg_type:
            dtor_arg = self._coerce_value_to_type(dtor_arg, dtor_arg_type)
        self._builder.call(dtor, [dtor_arg])
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)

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
        ptr_type = ll.PointerType(self._llvm_type(hir_type))
        fn = ll.Function(self._llvm_module, ll.FunctionType(self._void, [ptr_type]), symbol)
        self._func_cache[symbol] = fn
        return fn

    def _cleanup_fn_for_type(
        self,
        hir_type,
        *,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        if isinstance(hir_type, HirFuncType):
            return self._callable_dtor_for_type(
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if isinstance(hir_type, (HirListType, HirDictType, HirSetType)):
            return self._container_dtor_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abi=callable_abi,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
                elem_dict_value_callable_abi=dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=dict_value_tuple_elem_dict_value_callable_abis,
            )
        if isinstance(hir_type, HirTupleType) and self._tuple_member_needs_owned_cleanup(hir_type):
            return self._tuple_owned_dtor_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if isinstance(hir_type, HirArrayType) and self._array_element_needs_cleanup(hir_type):
            return self._array_owned_dtor_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "array" else None,
            )
        if is_variant_family_type(hir_type) and self._variant_member_type_needs_cleanup(hir_type):
            return self._dtor_wrapper_for_variant(
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        return self._class_dtor_for_type(hir_type)

    def _container_dtor_for_type(
        self,
        hir_type,
        *,
        elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        if isinstance(hir_type, HirListType):
            kind = "list"
            projected = projected_list_element_fields(list_element_callable_storage_abi(callable_storage_abi))
            elem_callable_abi = projected.get("elem_callable_abi") or elem_callable_abi
            tuple_elem_callable_abis = projected.get("elem_tuple_elem_callable_abis") or tuple_elem_callable_abis
            tuple_elem_list_elem_callable_abis = (
                projected.get("elem_tuple_elem_list_elem_callable_abis")
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_tuple_elem_tuple_elem_callable_abis")
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.get("elem_tuple_elem_dict_value_callable_abis")
                or tuple_elem_dict_value_callable_abis
            )
            elem_dict_value_callable_abi = (
                projected.get("elem_dict_value_callable_abi")
                or elem_dict_value_callable_abi
            )
            elem_dict_value_list_elem_callable_abi = (
                projected.get("elem_dict_value_list_elem_callable_abi")
                or elem_dict_value_list_elem_callable_abi
            )
            elem_dict_value_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_list_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
                or elem_dict_value_tuple_elem_list_elem_callable_abis
            )
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_dict_value_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
                or elem_dict_value_tuple_elem_dict_value_callable_abis
            )
            list_elem_callable_abi = elem_callable_abi if isinstance(hir_type.inner, HirFuncType) else None
            list_elem_list_elem_callable_abi = elem_callable_abi if isinstance(hir_type.inner, HirListType) else None
            list_elem_dict_value_callable_abi = None
            list_elem_dict_value_list_elem_callable_abi = None
            if isinstance(hir_type.inner, HirDictType):
                dict_value_type = hir_type.inner.value
                list_elem_dict_value_callable_abi = elem_dict_value_callable_abi or (
                    elem_callable_abi if isinstance(dict_value_type, HirFuncType) else None
                )
                list_elem_dict_value_list_elem_callable_abi = elem_dict_value_list_elem_callable_abi or (
                    elem_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None
                )
            list_elem_dict_value_tuple_elem_callable_abis = (
                (elem_dict_value_tuple_elem_callable_abis or tuple_elem_callable_abis)
                if isinstance(hir_type.inner, HirDictType)
                else None
            )
            list_elem_tuple_elem_list_elem_callable_abis = (
                tuple_elem_list_elem_callable_abis if isinstance(hir_type.inner, HirTupleType) else None
            )
            list_elem_tuple_elem_dict_value_callable_abis = (
                tuple_elem_dict_value_callable_abis if isinstance(hir_type.inner, HirTupleType) else None
            )
            list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
                elem_dict_value_tuple_elem_list_elem_callable_abis if isinstance(hir_type.inner, HirDictType) else None
            )
            list_elem_tuple_elem_tuple_elem_callable_abis = (
                tuple_elem_tuple_elem_callable_abis if isinstance(hir_type.inner, HirTupleType) else None
            )
            list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                elem_dict_value_tuple_elem_tuple_elem_callable_abis if isinstance(hir_type.inner, HirDictType) else None
            )
            list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
                elem_dict_value_tuple_elem_dict_value_callable_abis if isinstance(hir_type.inner, HirDictType) else None
            )
            dict_value_callable_abi = None
            dict_value_list_elem_callable_abi = None
            dict_value_tuple_elem_callable_abis = None
            dict_value_tuple_elem_list_elem_callable_abis = None
            dict_value_tuple_elem_tuple_elem_callable_abis = None
            dict_value_tuple_elem_dict_value_callable_abis = None
        elif isinstance(hir_type, HirDictType):
            kind = "dict"
            projected = projected_dict_value_fields(dict_value_callable_storage_abi(callable_storage_abi))
            elem_callable_abi = projected.get("value_callable_abi") or elem_callable_abi
            elem_dict_value_callable_abi = (
                projected.get("value_callable_abi")
                or elem_dict_value_callable_abi
            )
            elem_dict_value_list_elem_callable_abi = (
                projected.get("value_list_elem_callable_abi")
                or elem_dict_value_list_elem_callable_abi
            )
            elem_dict_value_tuple_elem_callable_abis = (
                projected.get("value_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_list_elem_callable_abis = (
                projected.get("value_tuple_elem_list_elem_callable_abis")
                or elem_dict_value_tuple_elem_list_elem_callable_abis
            )
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                projected.get("value_tuple_elem_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_dict_value_callable_abis = (
                projected.get("value_tuple_elem_dict_value_callable_abis")
                or elem_dict_value_tuple_elem_dict_value_callable_abis
            )
            value_type = hir_type.value
            list_elem_callable_abi = elem_callable_abi
            list_elem_list_elem_callable_abi = None
            list_elem_dict_value_callable_abi = None
            list_elem_dict_value_list_elem_callable_abi = None
            list_elem_dict_value_tuple_elem_callable_abis = None
            list_elem_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_dict_value_callable_abis = None
            list_elem_dict_value_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_dict_value_callable_abis = None
            dict_value_callable_abi = elem_dict_value_callable_abi or (elem_callable_abi if isinstance(value_type, HirFuncType) else None)
            dict_value_list_elem_callable_abi = elem_dict_value_list_elem_callable_abi or (
                elem_callable_abi if isinstance(value_type, (HirListType, HirDictType)) else None
            )
            dict_value_tuple_elem_callable_abis = elem_dict_value_tuple_elem_callable_abis or tuple_elem_callable_abis
            dict_value_tuple_elem_list_elem_callable_abis = elem_dict_value_tuple_elem_list_elem_callable_abis or tuple_elem_list_elem_callable_abis
            dict_value_tuple_elem_tuple_elem_callable_abis = elem_dict_value_tuple_elem_tuple_elem_callable_abis or tuple_elem_tuple_elem_callable_abis
            dict_value_tuple_elem_dict_value_callable_abis = elem_dict_value_tuple_elem_dict_value_callable_abis or tuple_elem_dict_value_callable_abis
        elif isinstance(hir_type, HirSetType):
            kind = "set"
            projected = projected_set_element_fields(set_element_callable_storage_abi(callable_storage_abi))
            elem_callable_abi = projected.get("elem_callable_abi") or elem_callable_abi
            tuple_elem_callable_abis = projected.get("elem_tuple_elem_callable_abis") or tuple_elem_callable_abis
            tuple_elem_list_elem_callable_abis = (
                projected.get("elem_tuple_elem_list_elem_callable_abis")
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_tuple_elem_tuple_elem_callable_abis")
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.get("elem_tuple_elem_dict_value_callable_abis")
                or tuple_elem_dict_value_callable_abis
            )
            elem_dict_value_callable_abi = (
                projected.get("elem_dict_value_callable_abi")
                or elem_dict_value_callable_abi
            )
            elem_dict_value_list_elem_callable_abi = (
                projected.get("elem_dict_value_list_elem_callable_abi")
                or elem_dict_value_list_elem_callable_abi
            )
            elem_dict_value_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_list_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
                or elem_dict_value_tuple_elem_list_elem_callable_abis
            )
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_dict_value_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
                or elem_dict_value_tuple_elem_dict_value_callable_abis
            )
            list_elem_callable_abi = elem_callable_abi
            list_elem_list_elem_callable_abi = None
            list_elem_dict_value_callable_abi = None
            list_elem_dict_value_list_elem_callable_abi = None
            list_elem_dict_value_tuple_elem_callable_abis = None
            list_elem_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_dict_value_callable_abis = None
            list_elem_dict_value_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_dict_value_callable_abis = None
            dict_value_callable_abi = None
            dict_value_list_elem_callable_abi = None
            dict_value_tuple_elem_callable_abis = None
            dict_value_tuple_elem_list_elem_callable_abis = None
            dict_value_tuple_elem_tuple_elem_callable_abis = None
            dict_value_tuple_elem_dict_value_callable_abis = None
        else:
            return None
        if callable_storage_abi is not None:
            abi_parts = [callable_storage_abi.describe()]
        else:
            abi_parts = []
            if list_elem_callable_abi:
                abi_parts.append(f"elem_{list_elem_callable_abi}")
            if list_elem_list_elem_callable_abi:
                abi_parts.append(f"elem_list_elem_{list_elem_list_elem_callable_abi}")
            if list_elem_dict_value_callable_abi:
                abi_parts.append(f"elem_dict_value_{list_elem_dict_value_callable_abi}")
            if list_elem_dict_value_list_elem_callable_abi:
                abi_parts.append(f"elem_dict_value_list_elem_{list_elem_dict_value_list_elem_callable_abi}")
            if list_elem_dict_value_tuple_elem_callable_abis:
                abi_parts.extend(f"elem_dict_tuple_{abi or 'legacy'}" for abi in list_elem_dict_value_tuple_elem_callable_abis)
            if list_elem_tuple_elem_list_elem_callable_abis:
                abi_parts.extend(f"elem_tuple_list_{abi or 'legacy'}" for abi in list_elem_tuple_elem_list_elem_callable_abis)
            if list_elem_tuple_elem_tuple_elem_callable_abis:
                for inner_abis in list_elem_tuple_elem_tuple_elem_callable_abis:
                    abi_parts.append("elem_tuple_tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ())))
            if list_elem_tuple_elem_dict_value_callable_abis:
                abi_parts.extend(f"elem_tuple_dict_{abi or 'legacy'}" for abi in list_elem_tuple_elem_dict_value_callable_abis)
            if list_elem_dict_value_tuple_elem_list_elem_callable_abis:
                abi_parts.extend(f"elem_dict_tuple_list_{abi or 'legacy'}" for abi in list_elem_dict_value_tuple_elem_list_elem_callable_abis)
            if list_elem_dict_value_tuple_elem_tuple_elem_callable_abis:
                for inner_abis in list_elem_dict_value_tuple_elem_tuple_elem_callable_abis:
                    abi_parts.append("elem_dict_tuple_tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ())))
            if list_elem_dict_value_tuple_elem_dict_value_callable_abis:
                abi_parts.extend(f"elem_dict_tuple_dict_{abi or 'legacy'}" for abi in list_elem_dict_value_tuple_elem_dict_value_callable_abis)
            if dict_value_callable_abi:
                abi_parts.append(f"value_{dict_value_callable_abi}")
            if dict_value_list_elem_callable_abi:
                abi_parts.append(f"value_list_elem_{dict_value_list_elem_callable_abi}")
            if dict_value_tuple_elem_callable_abis:
                abi_parts.extend(f"value_tuple_{abi or 'legacy'}" for abi in dict_value_tuple_elem_callable_abis)
            if dict_value_tuple_elem_list_elem_callable_abis:
                abi_parts.extend(f"value_tuple_list_{abi or 'legacy'}" for abi in dict_value_tuple_elem_list_elem_callable_abis)
            if dict_value_tuple_elem_tuple_elem_callable_abis:
                for inner_abis in dict_value_tuple_elem_tuple_elem_callable_abis:
                    abi_parts.append("value_tuple_tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ())))
            if dict_value_tuple_elem_dict_value_callable_abis:
                abi_parts.extend(f"value_tuple_dict_{abi or 'legacy'}" for abi in dict_value_tuple_elem_dict_value_callable_abis)
            abi_parts.extend(abi or "legacy" for abi in tuple_elem_callable_abis or ())
        abi_key = "_".join(abi_parts)
        suffix = f"_{abi_key}" if abi_key else ""
        name = f"__cy_{kind}_dtor_{abi_identity_hash(repr(hir_type) + suffix):016x}"
        existing = self._func_cache.get(name)
        if existing is not None:
            return existing
        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._void, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, name)
        wrapper.linkage = "internal"
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        raw = wrapper.args[0]
        raw.name = "raw"
        container_ptr = self._builder.bitcast(
            raw,
            ll.PointerType(self._llvm_type(hir_type)),
            name=f"{kind}_slot",
        )
        container = self._builder.load(container_ptr, name=f"{kind}_value")
        if kind == "list":
            self._emit_container_free_value(
                container,
                kind,
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "list" else None,
                elem_callable_abi=list_elem_callable_abi,
                elem_list_elem_callable_abi=list_elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=list_elem_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=list_elem_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=list_elem_tuple_elem_dict_value_callable_abis,
                elem_dict_value_callable_abi=list_elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=list_elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=list_elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=list_elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
        elif kind == "dict":
            self._emit_container_free_value(
                container,
                kind,
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "dict_value" else None,
                value_callable_abi=dict_value_callable_abi,
                value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
                value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
                value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
                value_tuple_elem_tuple_elem_callable_abis=dict_value_tuple_elem_tuple_elem_callable_abis,
                value_tuple_elem_dict_value_callable_abis=dict_value_tuple_elem_dict_value_callable_abis,
            )
        else:
            self._emit_container_free_value(
                container,
                kind,
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "set" else None,
                elem_callable_abi=list_elem_callable_abi,
                elem_list_elem_callable_abi=list_elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=list_elem_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=list_elem_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=list_elem_tuple_elem_dict_value_callable_abis,
                elem_dict_value_callable_abi=list_elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=list_elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=list_elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=list_elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
        if not self._builder.block.is_terminated:
            self._builder.ret_void()
        self._builder = saved_builder
        return wrapper

    def _callable_dtor_for_type(self, hir_type: HirFuncType, *, clean: bool):
        if not clean:
            self._reject_legacy_callable_value_generation("callable destructor wrapper")
        name = f"__cy_callable_clean_dtor_{abi_identity_hash(repr(hir_type)):016x}"
        existing = self._func_cache.get(name)
        if existing is not None:
            return existing
        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._void, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, name)
        wrapper.linkage = "internal"
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        raw = wrapper.args[0]
        raw.name = "raw"
        callable_ptr = self._builder.bitcast(
            raw,
            ll.PointerType(self._llvm_clean_callable_type(hir_type)),
            name="callable_ptr",
        )
        callable_value = self._builder.load(callable_ptr, name="callable_value")
        self._emit_callable_free_value(callable_value, hir_type, clean=True)
        if not self._builder.block.is_terminated:
            self._builder.ret_void()
        self._builder = saved_builder
        return wrapper

    def _tuple_owned_dtor_for_type(
        self,
        hir_type: HirTupleType,
        *,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        if callable_storage_abi is not None:
            abi_parts = [callable_storage_abi.describe()]
        else:
            abi_parts = [abi or "legacy" for abi in tuple_elem_callable_abis or ()]
            abi_parts.extend(f"list_{abi or 'legacy'}" for abi in tuple_elem_list_elem_callable_abis or ())
            for inner_abis in tuple_elem_tuple_elem_callable_abis or ():
                abi_parts.append("tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ())))
            abi_parts.extend(f"dict_{abi or 'legacy'}" for abi in tuple_elem_dict_value_callable_abis or ())
        abi_key = "_".join(abi_parts)
        suffix = f"_{abi_key}" if abi_key else ""
        name = f"__cy_tuple_dtor_{abi_identity_hash(repr(hir_type) + suffix):016x}"
        existing = self._func_cache.get(name)
        if existing is not None:
            return existing
        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._void, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, name)
        wrapper.linkage = "internal"
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        raw = wrapper.args[0]
        raw.name = "raw"
        tuple_ptr = self._builder.bitcast(
            raw,
            ll.PointerType(self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )),
            name="tuple_ptr",
        )
        self._emit_tuple_destroy_for_ptr(
            tuple_ptr,
            hir_type,
            callable_storage_abi=callable_storage_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
        )
        if not self._builder.block.is_terminated:
            self._builder.ret_void()
        self._builder = saved_builder
        return wrapper

    def _array_owned_dtor_for_type(
        self,
        hir_type: HirArrayType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        abi_key = callable_storage_abi.describe() if callable_storage_abi is not None else ""
        suffix = f"_{abi_key}" if abi_key else ""
        name = f"__cy_array_dtor_{abi_identity_hash(repr(hir_type) + suffix):016x}"
        existing = self._func_cache.get(name)
        if existing is not None:
            return existing
        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._void, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, name)
        wrapper.linkage = "internal"
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        raw = wrapper.args[0]
        raw.name = "raw"
        meta = {
            "array_type": hir_type,
            "callable_storage_abi": callable_storage_abi,
        }
        array_ptr = self._builder.bitcast(
            raw,
            ll.PointerType(self._llvm_array_storage_type(hir_type, meta)),
            name="array_ptr",
        )
        self._emit_array_element_dtors_prefix(
            array_ptr,
            hir_type,
            self._array_static_size(hir_type),
            meta,
        )
        if not self._builder.block.is_terminated:
            self._builder.ret_void()
        self._builder = saved_builder
        return wrapper

    def _emit_dict_value_dtor_if_present(
        self,
        dict_ptr: ll.Value,
        key_ptr: ll.Value,
        value_hir_type,
        name: str,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        dtor = self._cleanup_fn_for_type(
            value_hir_type,
            callable_storage_abi=callable_storage_abi,
            callable_abi=value_list_elem_callable_abi if isinstance(value_hir_type, HirListType) else value_callable_abi,
            tuple_elem_callable_abis=value_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
        )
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
        value_ptr = self._builder.bitcast(
            raw,
            ll.PointerType(
                self._llvm_dict_value_type(
                    value_hir_type,
                    callable_storage_abi=callable_storage_abi,
                    clean_callable=value_callable_abi == "clean",
                    tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                    tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                )
            ),
            name=f"{name}_value",
        )
        dtor_arg_type = dtor.function_type.args[0]
        dtor_arg = raw if dtor_arg_type == ll.PointerType(self._int8) else value_ptr
        if dtor_arg.type != dtor_arg_type:
            dtor_arg = self._coerce_value_to_type(dtor_arg, dtor_arg_type)
        self._builder.call(dtor, [dtor_arg])
        self._builder.branch(done_block)

        self._builder.position_at_end(done_block)
