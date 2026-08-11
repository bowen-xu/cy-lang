"""生成 variant 成员所拥有递归值的 cleanup LLVM IR。"""

from __future__ import annotations

from typing import override

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.variant_codegen_contracts import (
    VariantCleanupMetadata,
    VariantInstructionMetadata,
    normalize_variant_type,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
    variant_members,
)
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["VariantCodegenOwnedValueCleanupMixin"]


class VariantCodegenOwnedValueCleanupMixin(VariantCodegenHost):
    """实现 variant/tuple 成员的递归 ownership cleanup。"""

    @override
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool:
        """判断成员类型是否拥有需要销毁的运行时资源。"""

        if isinstance(member_type, HirUnresolvedType) and (
            member_type.name in self._class_types
            or member_type.name in self._external_dependency_value_type_origins
        ):
            return True
        if isinstance(member_type, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if isinstance(member_type, (HirVariantType, HirUnionType)):
            return any(
                self._variant_member_type_needs_cleanup(member)
                for member in member_type.members
            )
        if isinstance(member_type, HirTupleType):
            return any(
                self._variant_member_type_needs_cleanup(element)
                for element in member_type.elements
            )
        if isinstance(member_type, HirArrayType):
            return self._variant_member_type_needs_cleanup(member_type.inner)
        return False

    @override
    def _emit_owned_value_cleanup_from_ptr(
        self,
        typed_ptr: ContainerIRValueLike,
        member_type: HirType,
        *,
        callable_only: bool = False,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None:
        """从成员地址按 HIR 类型发射对应的 ownership cleanup。"""

        if callable_only and not self._tuple_member_needs_callable_cleanup(member_type):
            return
        if isinstance(member_type, HirUnresolvedType) and (
            member_type.name in self._class_types
        ):
            destructor = self._class_destructor_function(member_type.name)
            if destructor is not None:
                _ = self._call(destructor, [typed_ptr])
            return
        if isinstance(member_type, HirUnresolvedType) and (
            member_type.name in self._external_dependency_value_type_origins
        ):
            destructor = self._external_dependency_class_destructor_function(
                member_type.name,
                member_type,
            )
            if destructor is not None:
                destructor_arg = typed_ptr
                expected_type = self._function_arg_types(destructor)[0]
                if destructor_arg.type != expected_type:
                    destructor_arg = self._coerce_value_to_type(
                        destructor_arg,
                        expected_type,
                    )
                _ = self._call(destructor, [destructor_arg])
            return

        value = self._load(typed_ptr, name="variant_destroy_owned_value")
        if isinstance(member_type, HirListType):
            self._emit_container_free_value(
                value,
                "list",
                member_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "list"
                    else None
                ),
                elem_callable_abi=list_elem_callable_abi,
            )
        elif isinstance(member_type, HirDictType):
            self._emit_dict_cleanup(
                value,
                member_type,
                callable_storage_abi=callable_storage_abi,
                dict_value_callable_abi=dict_value_callable_abi,
            )
        elif isinstance(member_type, HirSetType):
            self._emit_container_free_value(
                value,
                "set",
                member_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "set"
                    else None
                ),
            )
        elif isinstance(member_type, HirFuncType):
            self._emit_callable_free_value(
                value,
                member_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        elif is_variant_family_type(member_type):
            self._emit_variant_destroy_for_ptr(
                typed_ptr,
                member_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    member_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        elif isinstance(member_type, HirTupleType):
            self._emit_tuple_destroy_for_ptr(
                typed_ptr,
                member_type,
                callable_only=callable_only,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "tuple"
                    else None
                ),
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )
        elif isinstance(member_type, HirArrayType):
            array_metadata = VariantInstructionMetadata(array_type=member_type)
            if callable_storage_abi is not None:
                array_metadata["callable_storage_abi"] = callable_storage_abi
            self._emit_array_element_dtors_prefix(
                typed_ptr,
                member_type,
                self._array_static_size(member_type),
                array_metadata,
            )

    def _emit_dict_cleanup(
        self,
        value: ContainerIRValueLike,
        member_type: HirDictType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
        dict_value_callable_abi: str | None,
    ) -> None:
        """生成 dict variant member 的递归 value cleanup metadata。"""

        value_type = member_type.value
        self._emit_container_free_value(
            value,
            "dict",
            member_type,
            callable_storage_abi=(
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "dict_value"
                else None
            ),
            value_callable_abi=(
                dict_value_callable_abi if isinstance(value_type, HirFuncType) else None
            ),
            value_list_elem_callable_abi=(
                dict_value_callable_abi
                if isinstance(value_type, (HirListType, HirDictType))
                else None
            ),
            value_tuple_elem_callable_abis=(
                self._dict_value_tuple_callable_abis_for_clean_signature(member_type)
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
            value_tuple_elem_list_elem_callable_abis=(
                self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                    member_type
                )
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
            value_tuple_elem_tuple_elem_callable_abis=(
                self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                    member_type
                )
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
            value_tuple_elem_dict_value_callable_abis=(
                self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                    member_type
                )
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
        )

    @override
    def _owned_value_cleanup_metadata(
        self,
        metadata: VariantInstructionMetadata,
    ) -> VariantCleanupMetadata:
        """裁剪 owned-value cleanup 所消费的固定 metadata 字段。"""

        return VariantCleanupMetadata(
            callable_storage_abi=metadata.get("callable_storage_abi"),
            callable_abi=metadata.get("callable_abi"),
            list_elem_callable_abi=metadata.get("list_elem_callable_abi"),
            tuple_elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
            dict_value_callable_abi=metadata.get("dict_value_callable_abi"),
        )

    @override
    def _emit_owned_value_cleanup_from_ptr_with_meta(
        self,
        typed_ptr: ContainerIRValueLike,
        member_type: HirType,
        metadata: VariantInstructionMetadata,
        *,
        callable_only: bool = False,
    ) -> None:
        """从固定 metadata 生成成员地址 cleanup。"""

        cleanup = self._owned_value_cleanup_metadata(metadata)
        self._emit_owned_value_cleanup_from_ptr(
            typed_ptr,
            member_type,
            callable_only=callable_only,
            callable_storage_abi=cleanup["callable_storage_abi"],
            callable_abi=cleanup["callable_abi"],
            list_elem_callable_abi=cleanup["list_elem_callable_abi"],
            tuple_elem_callable_abis=cleanup["tuple_elem_callable_abis"],
            dict_value_callable_abi=cleanup["dict_value_callable_abi"],
        )

    @override
    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object:
        """构造保持 tag+max-payload ABI 的 variant LLVM struct 类型。"""

        original_members = variant_members(hir_type)
        normalized_type = normalize_variant_type(hir_type)
        if member_callable_storage_abis is None:
            member_callable_storage_abis = variant_member_callable_storage_abis(
                callable_storage_abi
            )
        member_callable_storage_abis = (
            self._normalize_variant_member_callable_storage_abis(
                original_members,
                member_callable_storage_abis,
            )
        )

        def member_llvm_type(index: int, member: HirType) -> object:
            member_storage_abi = variant_member_callable_storage_abi(
                member_callable_storage_abis,
                index,
            )
            return self._llvm_variant_member_value_type_from_storage_abi(
                member,
                member_storage_abi,
            )

        max_size = max(
            (
                self._abi_sizeof(member_llvm_type(index, member))
                for index, member in enumerate(normalized_type.members)
            ),
            default=1,
        )
        return self._struct_type([self._int64, self._array_type(self._int8, max_size)])
