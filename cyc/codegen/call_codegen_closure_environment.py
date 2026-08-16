"""解析 closure capture ABI 并生成 environment storage。"""

from __future__ import annotations

from cyc.codegen.call_codegen_contracts import (
    CallableStorageAbi,
    CallArgument,
    ClosureCaptureMetadata,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    MirVar,
    abi_identity_hash,
    dict_value_callable_storage_abi,
    is_variant_family_type,
    list_element_callable_storage_abi,
    resolved_capture_type,
    set_element_callable_storage_abi,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    container_lifecycle_callable_metadata,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.hir.type_identity import storage_abi_type_key

__all__: list[str] = ["CallCodegenClosureEnvironmentMixin"]


class CallCodegenClosureEnvironmentMixin:
    """封装 closure_metadata 相关的 LLVM 调用生成。"""

    def _closure_capture_metadata(
        self: CallCodegenHost,
        hir_func: HirFunction,
        capture_sources: list[CallArgument],
    ) -> ClosureCaptureMetadata:
        """从 capture source 构造不可变 recursive callable ABI metadata。"""

        callable_abis: list[str | None] = []
        tuple_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_list_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_tuple_elem_callable_abis: list[
            tuple[tuple[str | None, ...] | None, ...] | None
        ] = []
        tuple_elem_dict_value_callable_abis: list[tuple[str | None, ...] | None] = []
        callable_storage_abis: list[CallableStorageAbi | None] = []
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        captured_vars = hir_func.captured_vars
        for index, source in enumerate(capture_sources):
            source_var = source if isinstance(source, MirVar) else None
            captured_decl = captured_vars[index] if index < len(captured_vars) else None
            storage_abi = (
                source_var.callable_storage_abi if source_var is not None else None
            )
            if captured_decl is not None and id(captured_decl) in by_ref_ids:
                storage_abi = self._closure_by_ref_capture_storage_abi(
                    source_var, storage_abi
                )
            projected = (
                container_lifecycle_callable_metadata(storage_abi)
                if storage_abi is not None
                else None
            )
            callable_abis.append(
                projected.callable_abi
                if projected is not None and projected.callable_abi is not None
                else source_var.callable_abi
                if source_var is not None
                else None
            )
            tuple_elem_callable_abis.append(
                projected.tuple_elem_callable_abis
                if projected is not None
                and projected.tuple_elem_callable_abis is not None
                else source_var.tuple_elem_callable_abis
                if source_var is not None
                else None
            )
            tuple_elem_list_elem_callable_abis.append(
                projected.tuple_elem_list_elem_callable_abis
                if projected is not None
                and projected.tuple_elem_list_elem_callable_abis is not None
                else source_var.tuple_elem_list_elem_callable_abis
                if source_var is not None
                else None
            )
            tuple_elem_tuple_elem_callable_abis.append(
                projected.tuple_elem_tuple_elem_callable_abis
                if projected is not None
                and projected.tuple_elem_tuple_elem_callable_abis is not None
                else source_var.tuple_elem_tuple_elem_callable_abis
                if source_var is not None
                else None
            )
            tuple_elem_dict_value_callable_abis.append(
                projected.tuple_elem_dict_value_callable_abis
                if projected is not None
                and projected.tuple_elem_dict_value_callable_abis is not None
                else source_var.tuple_elem_dict_value_callable_abis
                if source_var is not None
                else None
            )
            callable_storage_abis.append(storage_abi)
        return ClosureCaptureMetadata(
            callable_abis=tuple(callable_abis),
            tuple_elem_callable_abis=tuple(tuple_elem_callable_abis),
            tuple_elem_list_elem_callable_abis=tuple(
                tuple_elem_list_elem_callable_abis
            ),
            tuple_elem_tuple_elem_callable_abis=tuple(
                tuple_elem_tuple_elem_callable_abis
            ),
            tuple_elem_dict_value_callable_abis=tuple(
                tuple_elem_dict_value_callable_abis
            ),
            callable_storage_abis=tuple(callable_storage_abis),
        )

    def _closure_by_ref_capture_storage_abi(
        self: CallCodegenHost,
        source_var: MirVar | None,
        source_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageAbi | None:
        """将 by-reference capture 的 inner ABI 包装成 ref ABI。"""

        if source_storage_abi is not None and source_storage_abi.kind == "ref":
            return source_storage_abi
        inner_storage_abi = (
            source_var.ref_inner_callable_storage_abi
            if source_var is not None
            else None
        )
        if inner_storage_abi is None:
            return None
        return CallableStorageAbi.ref(inner_storage_abi)

    def _closure_capture_callable_abi(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> str | None:
        abis = metadata.callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None:
        abis = metadata.tuple_elem_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_list_elem_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None:
        abis = metadata.tuple_elem_list_elem_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_tuple_elem_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        abis = metadata.tuple_elem_tuple_elem_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_dict_value_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None:
        abis = metadata.tuple_elem_dict_value_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_callable_storage_abi(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> CallableStorageAbi | None:
        abis = metadata.callable_storage_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_lifecycle_suffix(
        self: CallCodegenHost,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> str:
        """为 capture layout 与 recursive ABI 生成稳定 lifecycle symbol 后缀。"""

        captured_vars = tuple(hir_func.captured_vars)
        if len(captured_vars) != len(capture_types):
            raise ValueError("closure capture HIR types and LLVM layouts diverged")
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        storage_abis = tuple(
            abi.describe() if abi is not None else None
            for abi in metadata.callable_storage_abis
        )
        key = (
            tuple(
                storage_abi_type_key(resolved_capture_type(captured)).stable_text()
                for captured in captured_vars
            ),
            tuple(id(captured) in by_ref_ids for captured in captured_vars),
            storage_abis,
            metadata.callable_abis,
            metadata.tuple_elem_callable_abis,
            metadata.tuple_elem_list_elem_callable_abis,
            metadata.tuple_elem_tuple_elem_callable_abis,
            metadata.tuple_elem_dict_value_callable_abis,
        )
        return f"_{abi_identity_hash(repr(key)):016x}"

    def _closure_capture_types(
        self: CallCodegenHost,
        hir_func: HirFunction | None,
        metadata: ClosureCaptureMetadata,
    ) -> list[object]:
        """根据 HIR capture 与显式 recursive ABI 计算 environment fields。"""

        if hir_func is None:
            return []
        types: list[object] = []
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        for index, captured in enumerate(hir_func.captured_vars):
            captured_type = resolved_capture_type(captured)
            storage_abi = self._closure_capture_callable_storage_abi(metadata, index)
            if id(captured) in by_ref_ids:
                ref_type = HirRefType(inner=captured_type)
                types.append(
                    self._llvm_type_for_callable_storage_abi(
                        ref_type,
                        storage_abi
                        if storage_abi is not None and storage_abi.kind == "ref"
                        else None,
                    )
                )
            elif isinstance(captured_type, HirFuncType) and (
                self._closure_capture_callable_abi(metadata, index) == "clean"
                or (storage_abi is not None and storage_abi.kind == "callable")
            ):
                types.append(self._llvm_clean_callable_type(captured_type))
            elif isinstance(captured_type, HirTupleType):
                elem_abis = self._closure_capture_tuple_elem_callable_abis(
                    metadata, index
                )
                if elem_abis is not None or (
                    storage_abi is not None and storage_abi.kind == "tuple"
                ):
                    types.append(
                        self._llvm_tuple_type_for_abi(
                            captured_type,
                            callable_storage_abi=storage_abi
                            if storage_abi is not None and storage_abi.kind == "tuple"
                            else None,
                            elem_callable_abis=elem_abis,
                            elem_tuple_elem_callable_abis=(
                                self._closure_capture_tuple_elem_tuple_elem_callable_abis(
                                    metadata,
                                    index,
                                )
                            ),
                        )
                    )
                else:
                    types.append(self._llvm_type(captured_type))
            elif is_variant_family_type(captured_type):
                types.append(
                    self._llvm_variant_type(
                        captured_type,
                        callable_storage_abi=storage_abi
                        if storage_abi is not None and storage_abi.kind == "variant"
                        else None,
                    )
                )
            else:
                types.append(self._llvm_type(captured_type))
        return types

    def _closure_env_type(self: CallCodegenHost, capture_types: list[object]) -> object:
        """构造 copy/release header 加 capture fields 的 environment layout。"""

        return self._struct_type(
            [self._ptr_to(self._int8), self._ptr_to(self._int8), *capture_types]
        )

    def _allocate_closure_env(
        self: CallCodegenHost,
        hir_func: HirFunction,
        captured_values: list[ContainerIRValueLike],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRValueLike:
        """分配 closure environment，并写入 lifecycle callbacks 与 captures。"""

        capture_types = self._closure_capture_types(hir_func, metadata)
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
        copy_fn = self._closure_capture_copy_fn(hir_func, capture_types, metadata)
        copy_value = self._bitcast(
            copy_fn, self._ptr_to(self._int8), name="closure_copy_fn_ptr"
        )
        self._store(copy_value, copy_slot)
        release_slot = self._gep(
            env, [zero, self._const_i32(1)], name="closure_release_fn"
        )
        release_fn = self._closure_capture_release_fn(hir_func, capture_types, metadata)
        if release_fn is None:
            release_value = self._null(self._ptr_to(self._int8))
        else:
            release_value = self._bitcast(
                release_fn, self._ptr_to(self._int8), name="closure_release_fn_ptr"
            )
        self._store(release_value, release_slot)
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        for idx, value in enumerate(captured_values):
            slot = self._gep(
                env, [zero, self._const_i32(idx + 2)], name=f"closure_capture_{idx}"
            )
            captured_decl = (
                hir_func.captured_vars[idx]
                if idx < len(hir_func.captured_vars)
                else None
            )
            if captured_decl is not None and id(captured_decl) not in by_ref_ids:
                tuple_list_abis = (
                    self._closure_capture_tuple_elem_list_elem_callable_abis(
                        metadata,
                        idx,
                    )
                )
                tuple_tuple_abis = (
                    self._closure_capture_tuple_elem_tuple_elem_callable_abis(
                        metadata,
                        idx,
                    )
                )
                tuple_dict_abis = (
                    self._closure_capture_tuple_elem_dict_value_callable_abis(
                        metadata,
                        idx,
                    )
                )
                value = self._closure_capture_store_value(
                    value,
                    resolved_capture_type(captured_decl),
                    capture_types[idx],
                    callable_storage_abi=self._closure_capture_callable_storage_abi(
                        metadata, idx
                    ),
                    callable_abi=self._closure_capture_callable_abi(metadata, idx),
                    tuple_elem_callable_abis=self._closure_capture_tuple_elem_callable_abis(
                        metadata, idx
                    ),
                    tuple_elem_list_elem_callable_abis=tuple_list_abis,
                    tuple_elem_tuple_elem_callable_abis=tuple_tuple_abis,
                    tuple_elem_dict_value_callable_abis=tuple_dict_abis,
                )
            self._store(self._coerce_value_to_type(value, capture_types[idx]), slot)
        return raw

    def _closure_capture_store_value(
        self: CallCodegenHost,
        value: ContainerIRValueLike,
        hir_type: HirType,
        capture_type: object,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike:
        """按 capture 类型复制一个值并转换到 environment field layout。"""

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
            and self._llvm_types_equivalent(
                optional_ir_pointer_pointee(ir_value_type(value)),
                capture_type,
            )
        ):
            return self._load(value, name="closure_capture_class_value")
        if isinstance(hir_type, HirListType):
            return self._clone_list_with_retained_values(
                value,
                hir_type.inner,
                "closure_capture_list",
                callable_storage_abi=list_element_callable_storage_abi(
                    callable_storage_abi
                ),
            )
        if isinstance(hir_type, HirDictType):
            return self._emit_dict_copy_value(
                value,
                hir_type,
                "closure_capture_dict",
                callable_storage_abi=dict_value_callable_storage_abi(
                    callable_storage_abi
                ),
            )
        if isinstance(hir_type, HirSetType):
            return self._emit_set_copy_value(
                value,
                hir_type,
                "closure_capture_set",
                callable_storage_abi=set_element_callable_storage_abi(
                    callable_storage_abi
                ),
            )
        if isinstance(hir_type, HirTupleType):
            if optional_ir_pointer_pointee(ir_value_type(value)) is not None:
                value = self._load(value, name="closure_capture_tuple_value")
            return self._emit_closure_tuple_capture_copy(
                value,
                hir_type,
                "closure_capture_tuple",
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if is_variant_family_type(hir_type):
            if optional_ir_pointer_pointee(ir_value_type(value)) is not None:
                value = self._load(value, name="closure_capture_variant_value")
            return self._emit_variant_copy_value(
                value,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "variant"
                    else None,
                ),
            )
        return value
