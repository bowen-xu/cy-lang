"""Memory codegen 的 store_and_retain 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.memory import (
    CallableStorageAbi,
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirUrefType,
    dict_value_callable_storage_abi,
    is_variant_family_type,
    list_element_callable_storage_abi,
)


class _MemoryCodegenStoreAndRetain:
    """封装 memory codegen 的 store_and_retain 阶段。"""

    def _emit_store(self, instr) -> None:
        src = self._get_operand(instr.lhs)
        dst = self._get_operand(instr.rhs)
        if self._is_llvm_value(dst) and self._is_int_type(dst.type):
            self._trap_if_null(dst, "null_ref_store")
            dst = self._inttoptr(dst, self._ptr_to(self._int64))
        elif self._is_nullable_ref_value(dst):
            self._trap_if_null(dst, "null_ref_store")

        if self._is_llvm_value(src) and self._is_llvm_value(dst):
            if hasattr(dst, "type") and self._is_pointer_type(dst.type):
                target_var = instr.rhs.value if instr.rhs.kind == "var" else None
                dst_pointee = dst.type.pointee
                if isinstance(getattr(target_var, "type", None), (HirRefType, HirCrefType, HirUrefType)):
                    ref_layout = self._llvm_type_for_mir_var(target_var)
                    # ref slot 的 pointee 是 ref layout；through-ref 写值的 pointee
                    # 则是 referent layout。只在两者结构一致时采用 metadata layout。
                    if self._llvm_types_equivalent(dst_pointee, ref_layout):
                        dst_pointee = ref_layout
                src = self._coerce_store_value(src, dst_pointee, getattr(target_var, "type", None))
                lhs_var = instr.lhs.value if instr.lhs.kind == "var" else None
                if isinstance(getattr(lhs_var, "type", None), HirFuncType):
                    clean_callable = (
                        self._callable_value_uses_clean_abi(lhs_var)
                        or self._callable_value_uses_clean_abi(target_var)
                    )
                    if not clean_callable:
                        self._reject_legacy_callable_value_generation("callable store value")
                    if bool(getattr(lhs_var, "_callable_env_owned", False)):
                        lhs_var._callable_env_moved = True
                    else:
                        src = self._emit_callable_copy_value(
                            src,
                            lhs_var.type,
                            clean=True,
                        )
                elif isinstance(getattr(lhs_var, "type", None), HirListType):
                    src = self._retain_list_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            list_element_callable_storage_abi(getattr(lhs_var, "callable_storage_abi", None))
                            or list_element_callable_storage_abi(getattr(target_var, "callable_storage_abi", None))
                        ),
                    )
                elif isinstance(getattr(lhs_var, "type", None), HirDictType):
                    src = self._retain_dict_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            dict_value_callable_storage_abi(getattr(lhs_var, "callable_storage_abi", None))
                            or dict_value_callable_storage_abi(getattr(target_var, "callable_storage_abi", None))
                        ),
                    )
                elif isinstance(getattr(lhs_var, "type", None), HirSetType):
                    src = self._retain_set_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
                elif (
                    isinstance(getattr(lhs_var, "type", None), HirArrayType)
                    and not isinstance(getattr(target_var, "type", None), (HirRefType, HirCrefType, HirUrefType))
                    and not bool(getattr(lhs_var, "_address_value", False))
                    and not self._store_is_pointer_value(src, dst)
                ):
                    src = self._retain_array_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
                elif (
                    isinstance(getattr(lhs_var, "type", None), HirTupleType)
                    and not isinstance(getattr(target_var, "type", None), (HirRefType, HirCrefType, HirUrefType))
                    and not bool(getattr(lhs_var, "_address_value", False))
                    and not self._store_is_pointer_value(src, dst)
                ):
                    src = self._retain_tuple_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
                elif is_variant_family_type(getattr(lhs_var, "type", None)):
                    src = self._retain_variant_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
            self._store(src, dst)
        else:
            self._store(src, dst)

    def _retain_tuple_for_value_boundary(
        self,
        tuple_value,
        tuple_type: HirTupleType,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        if self._is_pointer_type(tuple_value.type):
            tuple_value = self._load(tuple_value, name="tuple_value")
        if bool(getattr(source_var, "_tuple_env_owned", False)):
            source_var._tuple_env_moved = True
            return tuple_value
        return self._emit_tuple_copy_value(
            tuple_value,
            tuple_type,
            callable_storage_abi=callable_storage_abi or getattr(source_var, "callable_storage_abi", None),
            tuple_elem_callable_abis=tuple_elem_callable_abis or getattr(source_var, "tuple_elem_callable_abis", None),
            tuple_elem_list_elem_callable_abis=(
                tuple_elem_list_elem_callable_abis
                or getattr(source_var, "tuple_elem_list_elem_callable_abis", None)
            ),
            tuple_elem_tuple_elem_callable_abis=(
                tuple_elem_tuple_elem_callable_abis
                or getattr(source_var, "tuple_elem_tuple_elem_callable_abis", None)
            ),
            tuple_elem_dict_value_callable_abis=(
                tuple_elem_dict_value_callable_abis
                or getattr(source_var, "tuple_elem_dict_value_callable_abis", None)
            ),
        )

    def _store_is_pointer_value(self, src, dst) -> bool:
        return (
            self._is_pointer_type(src.type)
            and self._is_pointer_type(dst.type)
            and self._is_pointer_type(dst.type.pointee)
            and src.type == dst.type.pointee
        )
