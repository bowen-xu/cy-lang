"""Call codegen 的 closure_metadata 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import storage_abi_type_key

from cyc.codegen.calls import (
    CallableStorageAbi,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirUnresolvedType,
    MirVar,
    abi_identity_hash,
    dict_value_callable_storage_abi,
    is_variant_family_type,
    list_element_callable_storage_abi,
    set_element_callable_storage_abi,
    with_projected_callable_storage_fields,
)

class _CallCodegenClosureMetadata01:
    """封装 closure_metadata 相关的 LLVM 调用生成。"""

    def _record_closure_capture_abi_metadata(self, hir_func, capture_sources: list) -> None:
        if not isinstance(hir_func, HirFunction):
            return
        callable_abis: list[str | None] = []
        tuple_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_list_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_tuple_elem_callable_abis: list[tuple[tuple[str | None, ...] | None, ...] | None] = []
        tuple_elem_dict_value_callable_abis: list[tuple[str | None, ...] | None] = []
        callable_storage_abis: list[CallableStorageAbi | None] = []
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        captured_vars = list(getattr(hir_func, "captured_vars", []) or [])
        for index, source in enumerate(capture_sources):
            source_var = source if isinstance(source, MirVar) else None
            captured_decl = captured_vars[index] if index < len(captured_vars) else None
            storage_abi = getattr(source_var, "callable_storage_abi", None)
            if captured_decl is not None and id(captured_decl) in by_ref_ids:
                storage_abi = self._closure_by_ref_capture_storage_abi(source_var, storage_abi)
            meta = with_projected_callable_storage_fields({
                "callable_storage_abi": storage_abi,
                "callable_abi": getattr(source_var, "callable_abi", None),
                "tuple_elem_callable_abis": getattr(source_var, "tuple_elem_callable_abis", None),
                "tuple_elem_list_elem_callable_abis": getattr(source_var, "tuple_elem_list_elem_callable_abis", None),
                "tuple_elem_tuple_elem_callable_abis": getattr(source_var, "tuple_elem_tuple_elem_callable_abis", None),
                "tuple_elem_dict_value_callable_abis": getattr(source_var, "tuple_elem_dict_value_callable_abis", None),
            })
            callable_abis.append(meta.get("callable_abi"))
            tuple_elem_callable_abis.append(meta.get("tuple_elem_callable_abis"))
            tuple_elem_list_elem_callable_abis.append(meta.get("tuple_elem_list_elem_callable_abis"))
            tuple_elem_tuple_elem_callable_abis.append(meta.get("tuple_elem_tuple_elem_callable_abis"))
            tuple_elem_dict_value_callable_abis.append(meta.get("tuple_elem_dict_value_callable_abis"))
            callable_storage_abis.append(meta.get("callable_storage_abi"))
        hir_func._capture_callable_abis = tuple(callable_abis)
        hir_func._capture_tuple_elem_callable_abis = tuple(tuple_elem_callable_abis)
        hir_func._capture_tuple_elem_list_elem_callable_abis = tuple(tuple_elem_list_elem_callable_abis)
        hir_func._capture_tuple_elem_tuple_elem_callable_abis = tuple(tuple_elem_tuple_elem_callable_abis)
        hir_func._capture_tuple_elem_dict_value_callable_abis = tuple(tuple_elem_dict_value_callable_abis)
        hir_func._capture_callable_storage_abis = tuple(callable_storage_abis)

    def _closure_by_ref_capture_storage_abi(
        self,
        source_var: MirVar | None,
        source_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageAbi | None:
        if source_storage_abi is not None and source_storage_abi.kind == "ref":
            return source_storage_abi
        inner_storage_abi = getattr(source_var, "ref_inner_callable_storage_abi", None)
        if inner_storage_abi is None:
            return None
        return CallableStorageAbi.ref(inner_storage_abi)

    def _closure_capture_callable_abi(self, hir_func, index: int) -> str | None:
        abis = getattr(hir_func, "_capture_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_callable_abis(self, hir_func, index: int) -> tuple[str | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_list_elem_callable_abis(self, hir_func, index: int) -> tuple[str | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_list_elem_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_tuple_elem_callable_abis(
        self,
        hir_func,
        index: int,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_tuple_elem_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_dict_value_callable_abis(self, hir_func, index: int) -> tuple[str | None, ...] | None:
        abis = getattr(hir_func, "_capture_tuple_elem_dict_value_callable_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_callable_storage_abi(self, hir_func, index: int) -> CallableStorageAbi | None:
        abis = getattr(hir_func, "_capture_callable_storage_abis", ()) or ()
        return abis[index] if index < len(abis) else None

    def _closure_capture_lifecycle_suffix(self, hir_func, capture_types: list) -> str:
        captured_vars = tuple(getattr(hir_func, "captured_vars", ()) or ())
        if len(captured_vars) != len(capture_types):
            raise ValueError("closure capture HIR types and LLVM layouts diverged")
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        storage_abis = tuple(
            abi.describe() if abi is not None else None
            for abi in (getattr(hir_func, "_capture_callable_storage_abis", ()) or ())
        )
        key = (
            tuple(
                storage_abi_type_key(
                    captured.type_annotation or captured.resolved_type
                ).stable_text()
                for captured in captured_vars
            ),
            tuple(id(captured) in by_ref_ids for captured in captured_vars),
            storage_abis,
            tuple(getattr(hir_func, "_capture_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_list_elem_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_tuple_elem_callable_abis", ()) or ()),
            tuple(getattr(hir_func, "_capture_tuple_elem_dict_value_callable_abis", ()) or ()),
        )
        return f"_{abi_identity_hash(repr(key)):016x}"

    def _closure_capture_types(self, hir_func) -> list:
        if not isinstance(hir_func, HirFunction):
            return []
        types = []
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for index, captured in enumerate(getattr(hir_func, "captured_vars", [])):
            captured_type = captured.type_annotation or captured.resolved_type
            storage_abi = self._closure_capture_callable_storage_abi(hir_func, index)
            if id(captured) in by_ref_ids:
                ref_type = HirRefType(inner=captured_type)
                types.append(self._llvm_type_for_callable_storage_abi(
                    ref_type,
                    storage_abi if storage_abi is not None and storage_abi.kind == "ref" else None,
                ))
            elif isinstance(captured_type, HirFuncType) and (
                self._closure_capture_callable_abi(hir_func, index) == "clean"
                or (storage_abi is not None and storage_abi.kind == "callable")
            ):
                types.append(self._llvm_clean_callable_type(captured_type))
            elif isinstance(captured_type, HirTupleType):
                elem_abis = self._closure_capture_tuple_elem_callable_abis(hir_func, index)
                if elem_abis is not None or (storage_abi is not None and storage_abi.kind == "tuple"):
                    types.append(self._llvm_tuple_type_for_abi(
                        captured_type,
                        callable_storage_abi=storage_abi if storage_abi is not None and storage_abi.kind == "tuple" else None,
                        elem_callable_abis=elem_abis,
                        elem_tuple_elem_callable_abis=self._closure_capture_tuple_elem_tuple_elem_callable_abis(hir_func, index),
                    ))
                else:
                    types.append(self._llvm_type(captured_type))
            elif is_variant_family_type(captured_type):
                types.append(self._llvm_variant_type(
                    captured_type,
                    callable_storage_abi=storage_abi if storage_abi is not None and storage_abi.kind == "variant" else None,
                ))
            else:
                types.append(self._llvm_type(captured_type))
        return types

    def _closure_env_type(self, capture_types: list):
        return self._struct_type([self._ptr_to(self._int8), self._ptr_to(self._int8), *capture_types])

    def _allocate_closure_env(self, hir_func: HirFunction, captured_values: list):
        capture_types = self._closure_capture_types(hir_func)
        if not capture_types:
            return self._null(self._ptr_to(self._int8))
        env_type = self._closure_env_type(capture_types)
        env_size = self._abi_sizeof(env_type)
        raw = self._call(
            self._get_global("cy_alloc"),
            [self._const_i64(env_size), self._const_i64(8)],
            name="closure_env_raw",
        )
        env = self._bitcast(raw, self._ptr_to(env_type), name="closure_env")
        zero = self._const_i32(0)
        copy_slot = self._gep(env, [zero, self._const_i32(0)], name="closure_copy_fn")
        copy_fn = self._closure_capture_copy_fn(hir_func, capture_types)
        copy_value = self._bitcast(copy_fn, self._ptr_to(self._int8), name="closure_copy_fn_ptr")
        self._store(copy_value, copy_slot)
        release_slot = self._gep(env, [zero, self._const_i32(1)], name="closure_release_fn")
        release_fn = self._closure_capture_release_fn(hir_func, capture_types)
        if release_fn is None:
            release_value = self._null(self._ptr_to(self._int8))
        else:
            release_value = self._bitcast(release_fn, self._ptr_to(self._int8), name="closure_release_fn_ptr")
        self._store(release_value, release_slot)
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for idx, value in enumerate(captured_values):
            slot = self._gep(env, [zero, self._const_i32(idx + 2)], name=f"closure_capture_{idx}")
            captured_decl = hir_func.captured_vars[idx] if idx < len(getattr(hir_func, "captured_vars", [])) else None
            if captured_decl is not None and id(captured_decl) not in by_ref_ids:
                value = self._closure_capture_store_value(
                    value,
                    captured_decl.resolved_type,
                    capture_types[idx],
                    callable_storage_abi=self._closure_capture_callable_storage_abi(hir_func, idx),
                    callable_abi=self._closure_capture_callable_abi(hir_func, idx),
                    tuple_elem_callable_abis=self._closure_capture_tuple_elem_callable_abis(hir_func, idx),
                    tuple_elem_list_elem_callable_abis=self._closure_capture_tuple_elem_list_elem_callable_abis(hir_func, idx),
                    tuple_elem_tuple_elem_callable_abis=self._closure_capture_tuple_elem_tuple_elem_callable_abis(hir_func, idx),
                    tuple_elem_dict_value_callable_abis=self._closure_capture_tuple_elem_dict_value_callable_abis(hir_func, idx),
                )
            self._store(self._coerce_value_to_type(value, capture_types[idx]), slot)
        return raw

    def _closure_capture_store_value(
        self,
        value,
        hir_type,
        capture_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        if isinstance(hir_type, HirFuncType):
            return self._emit_callable_copy_value(
                value,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
            and hasattr(value.type, "pointee")
            and self._llvm_types_equivalent(value.type.pointee, capture_type)
        ):
            return self._load(value, name="closure_capture_class_value")
        if isinstance(hir_type, HirListType):
            return self._clone_list_with_retained_values(
                value,
                hir_type.inner,
                "closure_capture_list",
                callable_storage_abi=list_element_callable_storage_abi(callable_storage_abi),
            )
        if isinstance(hir_type, HirDictType):
            return self._emit_dict_copy_value(
                value,
                hir_type,
                "closure_capture_dict",
                callable_storage_abi=dict_value_callable_storage_abi(callable_storage_abi),
            )
        if isinstance(hir_type, HirSetType):
            return self._emit_set_copy_value(
                value,
                hir_type,
                "closure_capture_set",
                callable_storage_abi=set_element_callable_storage_abi(callable_storage_abi),
            )
        if isinstance(hir_type, HirTupleType):
            if hasattr(value.type, "pointee"):
                value = self._load(value, name="closure_capture_tuple_value")
            return self._emit_closure_tuple_capture_copy(
                value,
                hir_type,
                "closure_capture_tuple",
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if is_variant_family_type(hir_type):
            if hasattr(value.type, "pointee"):
                value = self._load(value, name="closure_capture_variant_value")
            return self._emit_variant_copy_value(
                value,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "variant" else None,
                ),
            )
        return value
