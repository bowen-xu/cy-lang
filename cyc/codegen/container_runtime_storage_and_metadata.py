"""解析容器 LLVM storage layout 与 runtime callback metadata。"""

from __future__ import annotations

import re
from typing import Protocol

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    container_lifecycle_callable_metadata,
    ir_integer_width,
    ir_value_type,
    optional_ir_pointer_pointee,
    variant_member_callable_storage_abis,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_type_spelling
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerRuntimeStorageAndMetadataMixin"]


class _ContainerStorageHost(Protocol):
    """声明容器 storage 规范化使用的基础类型与 IR 能力。"""

    _int8: object
    _int64: object

    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
    ) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_types_equivalent(self, left: object, right: object) -> bool: ...
    def _load(self, pointer: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_array_type(self, typ: object) -> bool: ...
    def _is_literal_struct_type(self, typ: object) -> bool: ...
    def _coerce_store_value(
        self,
        source: ContainerIRValueLike,
        destination_pointee: object,
        destination_hir_type: HirType | None = None,
    ) -> ContainerIRValueLike: ...
    def _alloca(self, typ: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _bitcast(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _is_int_type(self, typ: object) -> bool: ...


class _ClassTypeIndexHost(Protocol):
    """声明 class callback 查询使用的 HIR class 索引。"""

    _class_types: dict[str, object]


class _HashCallbacksHost(Protocol):
    """声明 hash/equality callback 选择所需的最小能力。"""

    _int8: object
    _int64: object

    def _ptr_to(self, typ: object) -> object: ...
    def _fn_type(self, return_type: object, argument_types: list[object]) -> object: ...
    def _hash_wrapper_for_variant(
        self,
        variant_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _eq_wrapper_for_variant(
        self,
        variant_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _hashable_class_name(self, hir_type: HirType) -> str | None: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _hash_wrapper_for_class(self, cls_name: str) -> ContainerIRFunctionLike: ...
    def _eq_wrapper_for_class(self, cls_name: str) -> ContainerIRFunctionLike: ...


class _HashLifecycleHost(Protocol):
    """声明 lifecycle callback 选择所需的 cleanup 与 wrapper 能力。"""

    _int8: object
    _void: object

    def _hash_callbacks_for_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[ContainerIRFunctionLike, ContainerIRFunctionLike]: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _fn_type(self, return_type: object, argument_types: list[object]) -> object: ...
    def _cleanup_fn_for_type(
        self,
        hir_type: HirType,
        *,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike | None: ...
    def _tuple_owned_dtor_for_type(
        self,
        hir_type: HirTupleType,
        *,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _callable_dtor_for_type(
        self,
        hir_type: HirFuncType,
        *,
        clean: bool,
    ) -> ContainerIRFunctionLike: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool: ...
    def _dtor_wrapper_for_variant(
        self,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _hashable_class_name(self, hir_type: HirType) -> str | None: ...
    def _class_destructor_function(
        self,
        cls_name: str,
    ) -> ContainerIRFunctionLike | None: ...
    def _dtor_wrapper_for_class(
        self,
        cls_name: str,
        dtor: ContainerIRFunctionLike,
    ) -> ContainerIRFunctionLike: ...


class ContainerRuntimeStorageAndMetadataMixin:
    """解析容器 storage layout，并选择 hash、equality 与 cleanup callback。"""

    def _llvm_container_storage_type(
        self: _ContainerStorageHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
    ) -> object:
        """按 callable-storage ABI 解析容器元素的 LLVM 存储类型。

        list 元素和 dict value 必须遵守同一套递归 ABI 规则。将规则集中在
        容器协作 mixin 中，可避免两条 lowering 路径随 ABI 演进而产生偏差。
        """
        ref_child_abi = (
            callable_storage_abi.child("ref")
            if callable_storage_abi is not None
            else None
        )
        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or self._callable_metadata_uses_clean_abi(
                callable_storage_abi=callable_storage_abi
            )
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and isinstance(hir_type.inner, HirFuncType)
            and (
                ref_inner_callable_abi == "clean"
                or (ref_child_abi is not None and ref_child_abi.kind == "callable")
            )
        ):
            return self._ptr_to(self._llvm_clean_callable_type(hir_type.inner))
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or (
                callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
            )
        ):
            tuple_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None
            )
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=tuple_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )
        if (
            isinstance(hir_type, HirArrayType)
            and callable_storage_abi is not None
            and callable_storage_abi.kind == "array"
        ):
            return self._llvm_type_for_callable_storage_abi(
                hir_type, callable_storage_abi
            )
        return self._llvm_type(hir_type)

    def _emit_temp_ptr(
        self: _ContainerStorageHost,
        value: ContainerIRValueLike,
        target_type: object,
        name: str,
    ) -> ContainerIRValueLike:
        """将 value 规范化到临时 slot，并返回 ``i8*`` callback 参数。"""

        value_type = ir_value_type(value)
        pointee = optional_ir_pointer_pointee(value_type)
        if pointee is not None and self._llvm_types_equivalent(pointee, target_type):
            value = self._load(value, name=name + "_value")
        if ir_value_type(value) != target_type:
            value = self._coerce_value_to_type(value, target_type)
        if self._is_pointer_type(ir_value_type(value)) and (
            self._is_array_type(target_type)
            or self._is_literal_struct_type(target_type)
        ):
            value = self._coerce_store_value(value, target_type)
        slot = self._alloca(target_type, name=name + "_tmp")
        _ = self._store(value, slot)
        return self._bitcast(slot, self._ptr_to(self._int8), name=name)

    def _coerce_index_to_i64(
        self: _ContainerStorageHost,
        value: ContainerIRValueLike,
    ) -> ContainerIRValueLike:
        """将整数容器索引规范化为 runtime ABI 使用的 ``i64``。"""

        value_type = ir_value_type(value)
        if self._is_int_type(value_type) and ir_integer_width(
            value_type
        ) != ir_integer_width(self._int64):
            return self._coerce_value_to_type(value, self._int64)
        return value

    def _bool_from_i64(
        self: ContainerRuntimeHost,
        value: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        """将 runtime 的 ``i64`` truth value 规范化为 LLVM boolean。"""

        return self._icmp_unsigned(
            "!=", value, self._const_i64(0), name=name.strip("%") + "_bool"
        )

    def _hash_key_kind(self: object, hir_type: HirType) -> int:
        """返回 builtin runtime 约定的 key kind 编码。"""

        if (
            isinstance(hir_type, HirPrimitiveType)
            and hir_type.kind == PrimitiveKind.STR
        ):
            return 1
        return 0

    def _hash_callbacks_for_type(
        self: _HashCallbacksHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[ContainerIRFunctionLike, ContainerIRFunctionLike]:
        """返回指定 key 类型的 hash 与 equality callback。"""

        hash_fn_type = self._ptr_to(
            self._fn_type(self._int64, [self._ptr_to(self._int8)])
        )
        eq_fn_type = self._ptr_to(
            self._fn_type(
                self._int64, [self._ptr_to(self._int8), self._ptr_to(self._int8)]
            )
        )
        if is_variant_family_type(hir_type):
            return (
                self._hash_wrapper_for_variant(
                    hir_type,
                    callable_storage_abi=callable_storage_abi,
                ),
                self._eq_wrapper_for_variant(
                    hir_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return self._null(hash_fn_type), self._null(eq_fn_type)
        return self._hash_wrapper_for_class(cls_name), self._eq_wrapper_for_class(
            cls_name
        )

    def _hash_lifecycle_callbacks_for_type(
        self: _HashLifecycleHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> tuple[
        ContainerIRFunctionLike,
        ContainerIRFunctionLike,
        ContainerIRFunctionLike,
    ]:
        """返回容器元素的 hash、equality 与 destructor callback。"""

        if callable_storage_abi is not None:
            projected = container_lifecycle_callable_metadata(callable_storage_abi)
            callable_abi = projected.callable_abi or callable_abi
            tuple_elem_callable_abis = (
                projected.tuple_elem_callable_abis or tuple_elem_callable_abis
            )
            tuple_elem_list_elem_callable_abis = (
                projected.tuple_elem_list_elem_callable_abis
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.tuple_elem_tuple_elem_callable_abis
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.tuple_elem_dict_value_callable_abis
                or tuple_elem_dict_value_callable_abis
            )
        hash_fn, eq_fn = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        dtor_fn_type = self._ptr_to(
            self._fn_type(self._void, [self._ptr_to(self._int8)])
        )
        if callable_storage_abi is not None:
            dtor = self._cleanup_fn_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                callable_abi=callable_abi,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if dtor is not None:
                return hash_fn, eq_fn, dtor
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_list_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or tuple_elem_dict_value_callable_abis is not None
        ):
            dtor = self._tuple_owned_dtor_for_type(
                hir_type,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if dtor is not None:
                return hash_fn, eq_fn, dtor
        if isinstance(hir_type, HirFuncType):
            return (
                hash_fn,
                eq_fn,
                self._callable_dtor_for_type(
                    hir_type,
                    clean=self._callable_metadata_uses_clean_abi(
                        callable_abi=callable_abi,
                        callable_storage_abi=callable_storage_abi,
                    ),
                ),
            )
        if is_variant_family_type(hir_type):
            if self._variant_member_type_needs_cleanup(hir_type):
                return (
                    hash_fn,
                    eq_fn,
                    self._dtor_wrapper_for_variant(
                        hir_type,
                        member_callable_storage_abis=variant_member_callable_storage_abis(
                            callable_storage_abi
                        ),
                    ),
                )
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        dtor = self._class_destructor_function(cls_name)
        if dtor is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        return hash_fn, eq_fn, self._dtor_wrapper_for_class(cls_name, dtor)

    def _hashable_class_name(
        self: _ClassTypeIndexHost, hir_type: HirType
    ) -> str | None:
        """返回可生成 class callback 的 unresolved class 名称。"""

        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            return hir_type.name
        return None

    def _hash_type_key(self: object, hir_type: HirType) -> str:
        """返回 callback symbol 使用的稳定 ABI 类型键。"""

        raw_text = semantic_type_spelling(hir_type)
        text = re.sub(r"[^0-9A-Za-z_]+", "_", raw_text).strip("_")
        text = text.removeprefix("variant_")
        prefix = text or "value"
        return f"{prefix}_{abi_identity_hash(raw_text):016x}"

    def _variant_member_abi_suffix(
        self: object,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    ) -> str:
        """返回区分 variant callable storage layout 的稳定 symbol 后缀。"""

        if member_callable_storage_abis is None:
            return ""
        key = tuple(
            abi.describe() if abi is not None else None
            for abi in member_callable_storage_abis
        )
        return f"_clean_{abi_identity_hash(repr(key)):016x}"
