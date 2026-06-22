"""LLVM type mapping and ABI size helpers."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirTypeObjectType,
    HirUrefType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.codegen.values import LLVMValueCodegenMixin
from cyc.codegen.callable_storage_meta import array_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import ref_inner_callable_storage_abi
from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata
from cyc.hir.type_normalization import is_variant_family_type, normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.exception_abi import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_OBJECT_TYPE_NAME,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_RECORD_TYPE_NAME,
)


class LLVMTypeCodegenMixin(LLVMValueCodegenMixin):
    """Shared helpers for mapping Cy/HIR types onto LLVM IR types."""

    def _llvm_legacy_exception_state_type(self) -> ll.LiteralStructType:
        return ll.LiteralStructType([
            self._int64,
            self._llvm_type(HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)),
        ])

    def _llvm_legacy_exception_state_param_type(self) -> ll.Type:
        return ll.PointerType(self._llvm_legacy_exception_state_type())

    def _llvm_legacy_callable_function_type(self, hir_type: HirFuncType) -> ll.FunctionType:
        ret_type = self._llvm_legacy_signature_type(hir_type.return_type)
        if isinstance(ret_type, ll.VoidType):
            ret_type = ll.VoidType()
        arg_types = [ll.PointerType(self._int8)]
        arg_types.extend(self._llvm_legacy_signature_type(param) for param in hir_type.params)
        arg_types.append(self._llvm_legacy_exception_state_param_type())
        return ll.FunctionType(ret_type, arg_types)

    def _llvm_clean_function_type(self, hir_type: HirFuncType) -> ll.FunctionType:
        ret_type = self._llvm_clean_signature_type(hir_type.return_type)
        if isinstance(ret_type, ll.VoidType):
            ret_type = ll.VoidType()
        arg_types = [ll.PointerType(self._int8)]
        arg_types.extend(self._llvm_clean_signature_type(param) for param in hir_type.params)
        return ll.FunctionType(ret_type, arg_types)

    def _llvm_legacy_signature_type(self, hir_type) -> ll.Type:
        if isinstance(hir_type, HirFuncType):
            return self._llvm_legacy_callable_type(hir_type)
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner = self._llvm_legacy_signature_type(hir_type.inner)
            if isinstance(inner, ll.VoidType):
                inner = self._int8
            return ll.PointerType(inner)
        if isinstance(hir_type, HirConstType):
            return self._llvm_legacy_signature_type(hir_type.inner)
        if isinstance(hir_type, HirTupleType):
            elem_types = [self._llvm_legacy_signature_type(elem) for elem in hir_type.elements]
            return ll.LiteralStructType(elem_types or [self._int64])
        if isinstance(hir_type, HirArrayType):
            size = hir_type.size
            if size == "..." or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return ll.ArrayType(self._llvm_legacy_signature_type(hir_type.inner), int(size))
        if is_variant_family_type(hir_type):
            return self._llvm_legacy_variant_type(hir_type)
        return self._llvm_type(hir_type)

    def _llvm_legacy_variant_type(self, hir_type) -> ll.LiteralStructType:
        hir_type = normalize_variant_family_type(hir_type, lambda typ: typ)
        max_size = max(
            (self._abi_sizeof(self._llvm_legacy_signature_type(member)) for member in hir_type.members),
            default=1,
        )
        return ll.LiteralStructType([self._int64, ll.ArrayType(self._int8, max_size)])

    def _llvm_legacy_callable_type(self, hir_type: HirFuncType) -> ll.Type:
        code_ptr = ll.PointerType(self._llvm_legacy_callable_function_type(hir_type))
        return ll.LiteralStructType([code_ptr, ll.PointerType(self._int8)])

    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> ll.Type:
        code_ptr = ll.PointerType(self._llvm_clean_function_type(hir_type))
        return ll.LiteralStructType([code_ptr, ll.PointerType(self._int8)])

    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool:
        return (
            callable_abi == "clean"
            or (callable_storage_abi is not None and callable_storage_abi.kind == "callable")
        )

    def _callable_value_uses_clean_abi(self, value) -> bool:
        return self._callable_metadata_uses_clean_abi(
            callable_abi=getattr(value, "callable_abi", None),
            callable_storage_abi=getattr(value, "callable_storage_abi", None),
        )

    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> ll.Type:
        if callable_storage_abi is None:
            return self._llvm_type(hir_type)
        if isinstance(hir_type, HirFuncType) and callable_storage_abi.kind == "callable":
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and callable_storage_abi.kind == "ref"
        ):
            child_abi = ref_inner_callable_storage_abi(callable_storage_abi)
            if child_abi is None:
                return self._llvm_type(hir_type)
            inner_type = self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                child_abi,
            )
            if isinstance(inner_type, ll.VoidType):
                inner_type = self._int8
            return ll.PointerType(inner_type)
        if (
            isinstance(hir_type, HirArrayType)
            and callable_storage_abi.kind == "array"
        ):
            child_abi = array_element_callable_storage_abi(hir_type, callable_storage_abi)
            if child_abi is None:
                return self._llvm_type(hir_type)
            size = hir_type.size
            if size == "..." or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return ll.ArrayType(
                self._llvm_type_for_callable_storage_abi(hir_type.inner, child_abi),
                int(size),
            )
        if isinstance(hir_type, HirTupleType) and callable_storage_abi.kind == "tuple":
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi,
            )
        if is_variant_family_type(hir_type) and callable_storage_abi.kind == "variant":
            return self._llvm_variant_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
            )
        return self._llvm_type(hir_type)

    def _llvm_clean_signature_type(self, hir_type) -> ll.Type:
        return self._llvm_type_for_callable_storage_abi(
            hir_type,
            clean_callable_storage_abi_for_type(hir_type),
        )

    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Type:
        elem_types = []
        for index, elem_type in enumerate(hir_type.elements):
            elem_meta = tuple_child_callable_storage_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=elem_callable_abis,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_ref_inner_callable_abis=elem_ref_inner_callable_abis,
            )
            elem_storage_abi = elem_meta.get("callable_storage_abi")
            elem_abi = elem_meta.get("callable_abi")
            elem_tuple_abis = elem_meta.get("tuple_elem_callable_abis")
            elem_ref_inner_abi = elem_meta.get("ref_inner_callable_abi")
            if isinstance(elem_type, HirFuncType) and (
                elem_abi == "clean"
                or (elem_storage_abi is not None and elem_storage_abi.kind == "callable")
            ):
                elem_types.append(self._llvm_clean_callable_type(elem_type))
            elif (
                isinstance(elem_type, (HirRefType, HirCrefType))
                and elem_storage_abi is not None
                and elem_storage_abi.kind == "ref"
            ):
                elem_types.append(self._llvm_type_for_callable_storage_abi(elem_type, elem_storage_abi))
            elif (
                isinstance(elem_type, (HirRefType, HirCrefType))
                and isinstance(getattr(elem_type, "inner", None), HirFuncType)
                and elem_ref_inner_abi == "clean"
            ):
                elem_types.append(ll.PointerType(self._llvm_clean_callable_type(elem_type.inner)))
            elif isinstance(elem_type, HirTupleType) and (
                elem_tuple_abis is not None
                or (elem_storage_abi is not None and elem_storage_abi.kind == "tuple")
            ):
                elem_types.append(self._llvm_tuple_type_for_abi(
                    elem_type,
                    callable_storage_abi=elem_storage_abi if elem_storage_abi is not None and elem_storage_abi.kind == "tuple" else None,
                    elem_callable_abis=elem_tuple_abis,
                ))
            elif (
                is_variant_family_type(elem_type)
                and elem_storage_abi is not None
                and elem_storage_abi.kind == "variant"
            ):
                elem_types.append(self._llvm_variant_type(
                    elem_type,
                    callable_storage_abi=elem_storage_abi,
                ))
            elif elem_storage_abi is not None:
                elem_types.append(self._llvm_type_for_callable_storage_abi(elem_type, elem_storage_abi))
            else:
                elem_types.append(self._llvm_legacy_signature_type(elem_type))
        return ll.LiteralStructType(elem_types or [self._int64])

    def _dict_value_callable_abi_for_clean_signature(self, dict_type) -> str | None:
        return (
            "clean"
            if isinstance(dict_type, HirDictType) and isinstance(dict_type.value, HirFuncType)
            else None
        )

    def _dict_value_list_elem_callable_abi_for_clean_signature(self, dict_type) -> str | None:
        if not isinstance(dict_type, HirDictType):
            return None
        value_type = dict_type.value
        if isinstance(value_type, HirDictType):
            if self._dict_value_callable_abi_for_clean_signature(value_type) == "clean":
                return "clean"
            return self._dict_value_list_elem_callable_abi_for_clean_signature(value_type)
        if not isinstance(value_type, HirListType):
            return None
        value_inner = value_type.inner
        if isinstance(value_inner, HirFuncType):
            return "clean"
        if isinstance(value_inner, HirListType):
            return self._list_elem_list_elem_callable_abi_for_clean_signature(value_type)
        if isinstance(value_inner, HirDictType):
            return self._list_elem_dict_value_callable_abi_for_clean_signature(value_type)
        return None

    def _list_elem_list_elem_callable_abi_for_clean_signature(self, list_type) -> str | None:
        if not isinstance(list_type, HirListType):
            return None
        inner_list = list_type.inner
        if not isinstance(inner_list, HirListType):
            return None
        inner_elem = inner_list.inner
        if isinstance(inner_elem, HirFuncType):
            return "clean"
        if isinstance(inner_elem, HirListType):
            return self._list_elem_list_elem_callable_abi_for_clean_signature(inner_list)
        return None

    def _list_elem_dict_value_callable_abi_for_clean_signature(self, list_type) -> str | None:
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = list_type.inner
        if not isinstance(inner_dict, HirDictType):
            return None
        if self._dict_value_callable_abi_for_clean_signature(inner_dict) == "clean":
            return "clean"
        return self._dict_value_list_elem_callable_abi_for_clean_signature(inner_dict)

    def _tuple_type_callable_abis_for_clean_signature(
        self,
        tuple_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis = tuple("clean" if isinstance(elem_type, HirFuncType) else None for elem_type in tuple_type.elements)
        return abis if any(abi == "clean" for abi in abis) else None

    def _tuple_type_list_elem_callable_abis_for_clean_signature(
        self,
        tuple_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis = tuple(
            "clean"
            if isinstance(elem_type, HirListType) and isinstance(elem_type.inner, HirFuncType)
            else None
            for elem_type in tuple_type.elements
        )
        return abis if any(abi == "clean" for abi in abis) else None

    def _tuple_type_dict_value_callable_abis_for_clean_signature(
        self,
        tuple_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis = []
        for elem_type in tuple_type.elements:
            if (
                isinstance(elem_type, HirDictType)
                and (
                    self._dict_value_callable_abi_for_clean_signature(elem_type) == "clean"
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(elem_type) is not None
                )
            ):
                abis.append("clean")
            else:
                abis.append(None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_tuple_elem_callable_abis_for_clean_signature(
        self,
        tuple_type,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis = tuple(
            self._tuple_type_callable_abis_for_clean_signature(elem_type)
            if isinstance(elem_type, HirTupleType)
            else None
            for elem_type in tuple_type.elements
        )
        return abis if any(abi is not None for abi in abis) else None

    def _list_elem_tuple_callable_abis_for_clean_signature(
        self,
        list_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(list_type.inner)
        return None

    def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        list_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_list_elem_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(list_type.inner)
        return None

    def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        list_type,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_tuple_elem_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(list_type.inner)
        return None

    def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        list_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_dict_value_callable_abis_for_clean_signature(list_type.inner)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(list_type.inner)
        return None

    def _dict_value_tuple_callable_abis_for_clean_signature(
        self,
        dict_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(dict_type.value)
        return None

    def _dict_value_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        dict_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_list_elem_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(dict_type.value)
        return None

    def _dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        dict_type,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_tuple_elem_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(dict_type.value)
        return None

    def _dict_value_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        dict_type,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_dict_value_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(dict_type.value)
        return None

    def _llvm_type_for_mir_var(self, var) -> ll.Type:
        if isinstance(getattr(var, "type", None), HirFuncType):
            if not self._callable_value_uses_clean_abi(var):
                self._reject_legacy_callable_value_generation("MIR callable value layout")
            return self._llvm_clean_callable_type(var.type)
        if (
            isinstance(getattr(var, "type", None), (HirRefType, HirCrefType))
            and isinstance(getattr(var.type, "inner", None), HirFuncType)
            and getattr(var, "ref_inner_callable_abi", None) == "clean"
        ):
            return ll.PointerType(self._llvm_clean_callable_type(var.type.inner))
        if (
            isinstance(getattr(var, "type", None), (HirRefType, HirCrefType))
            and getattr(var, "ref_inner_callable_storage_abi", None) is not None
        ):
            inner_type = self._llvm_type_for_callable_storage_abi(
                var.type.inner,
                getattr(var, "ref_inner_callable_storage_abi", None),
            )
            if isinstance(inner_type, ll.VoidType):
                inner_type = self._int8
            return ll.PointerType(inner_type)
        if (
            getattr(var, "callable_storage_abi", None) is not None
            and not isinstance(getattr(var, "type", None), HirUnresolvedType)
        ):
            return self._llvm_type_for_callable_storage_abi(
                var.type,
                getattr(var, "callable_storage_abi", None),
            )
        if isinstance(getattr(var, "type", None), HirTupleType):
            return self._llvm_tuple_type_for_abi(
                var.type,
                callable_storage_abi=getattr(var, "callable_storage_abi", None),
                elem_callable_abis=getattr(var, "tuple_elem_callable_abis", None),
                elem_tuple_elem_callable_abis=getattr(var, "tuple_elem_tuple_elem_callable_abis", None),
                elem_ref_inner_callable_abis=getattr(var, "tuple_elem_ref_inner_callable_abis", None),
            )
        if (
            is_variant_family_type(getattr(var, "type", None))
            and getattr(var, "callable_storage_abi", None) is not None
        ):
            return self._llvm_variant_type(
                var.type,
                callable_storage_abi=getattr(var, "callable_storage_abi", None),
            )
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "tuple.iterator.storage":
            tuple_type = HirTupleType(elements=list(getattr(var.type, "elements", [])))
            return ll.LiteralStructType([
                ll.PointerType(self._llvm_tuple_type_for_abi(
                    tuple_type,
                    callable_storage_abi=getattr(var, "callable_storage_abi", None),
                    elem_callable_abis=getattr(var, "tuple_elem_callable_abis", None),
                    elem_tuple_elem_callable_abis=getattr(var, "tuple_elem_tuple_elem_callable_abis", None),
                    elem_ref_inner_callable_abis=getattr(var, "tuple_elem_ref_inner_callable_abis", None),
                )),
                self._int64,
            ])
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "tuple.iterator":
            tuple_type = HirTupleType(elements=list(getattr(var.type, "elements", [])))
            storage_type = ll.LiteralStructType([
                ll.PointerType(self._llvm_tuple_type_for_abi(
                    tuple_type,
                    callable_storage_abi=getattr(var, "callable_storage_abi", None),
                    elem_callable_abis=getattr(var, "tuple_elem_callable_abis", None),
                    elem_tuple_elem_callable_abis=getattr(var, "tuple_elem_tuple_elem_callable_abis", None),
                    elem_ref_inner_callable_abis=getattr(var, "tuple_elem_ref_inner_callable_abis", None),
                )),
                self._int64,
            ])
            return ll.PointerType(storage_type)
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "array.iterator.storage":
            array_type = HirArrayType(
                inner=getattr(var.type, "inner", HirPrimitiveType(kind=PrimitiveKind.INT64)),
                size=getattr(var.type, "size", 0),
            )
            array_storage_type = self._llvm_type_for_callable_storage_abi(
                array_type,
                getattr(var, "callable_storage_abi", None),
            )
            return ll.LiteralStructType([ll.PointerType(array_storage_type), self._int64])
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "array.iterator":
            array_type = HirArrayType(
                inner=getattr(var.type, "inner", HirPrimitiveType(kind=PrimitiveKind.INT64)),
                size=getattr(var.type, "size", 0),
            )
            array_storage_type = self._llvm_type_for_callable_storage_abi(
                array_type,
                getattr(var, "callable_storage_abi", None),
            )
            return ll.PointerType(ll.LiteralStructType([ll.PointerType(array_storage_type), self._int64]))
        return self._llvm_type(var.type)

    def _llvm_slice_type(self) -> ll.Type:
        return ll.LiteralStructType([
            self._int64,
            self._int64,
            self._int64,
            self._int1,
            self._int1,
            self._int1,
        ])

    def _llvm_param_type(self, hir_type) -> ll.Type:
        if isinstance(hir_type, HirFuncType):
            raise TypeError(
                "callable parameter type requires an explicit named callable ABI helper; "
                "use _llvm_clean_callable_type(...) or _llvm_legacy_callable_type(...)"
            )
        else:
            llvm_type = self._llvm_type(hir_type)
        if isinstance(llvm_type, ll.VoidType):
            return self._int8
        return llvm_type

    def _exception_state_zero_value(self, field_type) -> ll.Constant:
        return self._zero_constant_for_type(field_type)

    def _llvm_type(self, hir_type) -> ll.Type:
        """Map HIR type to LLVM type."""
        if hir_type is None:
            return self._int64
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "__cy_type_object_owned_result":
            return self._type_object_owned_result_type
        if isinstance(hir_type, HirPrimitiveType):
            kind = hir_type.kind
            if kind in (PrimitiveKind.INT64, PrimitiveKind.UINT64):
                return self._int64
            if kind in (PrimitiveKind.INT32, PrimitiveKind.UINT32):
                return self._int32
            if kind in (PrimitiveKind.INT16, PrimitiveKind.UINT16):
                return ll.IntType(16)
            if kind in (PrimitiveKind.INT8, PrimitiveKind.UINT8):
                return self._int8
            if kind == PrimitiveKind.BOOL:
                return self._int1
            if kind == PrimitiveKind.FLOAT32:
                return ll.FloatType()
            if kind == PrimitiveKind.FLOAT64:
                return self._double
            if kind == PrimitiveKind.STR:
                return self._str_type
            if kind == PrimitiveKind.NONETYPE:
                return self._void
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner = self._llvm_type(hir_type.inner)
            if isinstance(inner, ll.VoidType):
                inner = self._int8
            return ll.PointerType(inner)
        if isinstance(hir_type, HirUrefType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirVrefType):
            return self._vref_type
        if isinstance(hir_type, HirListType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, (HirDictType, HirSetType)):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirConstType):
            return self._llvm_type(hir_type.inner)
        if isinstance(hir_type, HirTypeObjectType):
            return self._int64
        if isinstance(hir_type, HirFuncType):
            raise TypeError(
                "callable type requires explicit callable ABI; "
                "use _llvm_clean_callable_type(...) or _llvm_legacy_callable_type(...)"
            )
        if isinstance(hir_type, HirTupleType):
            return self._llvm_tuple_type_for_abi(hir_type)
        if is_variant_family_type(hir_type):
            return self._llvm_variant_type(hir_type)
        if isinstance(hir_type, HirArrayType):
            size = hir_type.size
            if size == "..." or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return ll.ArrayType(self._llvm_type(hir_type.inner), int(size))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "slice":
            return self._llvm_slice_type()
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "list.iterator.storage":
            return ll.LiteralStructType([ll.PointerType(self._int8), self._int64, self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "list.iterator":
            return ll.PointerType(self._llvm_type(HirUnresolvedType(name="list.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "array.iterator.storage":
            array_type = HirArrayType(
                inner=getattr(hir_type, "inner", HirPrimitiveType(kind=PrimitiveKind.INT64)),
                size=getattr(hir_type, "size", 0),
            )
            return ll.LiteralStructType([ll.PointerType(self._llvm_type(array_type)), self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "array.iterator":
            storage_type = HirUnresolvedType(name="array.iterator.storage")
            storage_type.inner = getattr(hir_type, "inner", None)
            storage_type.size = getattr(hir_type, "size", None)
            return ll.PointerType(self._llvm_type(storage_type))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {"dict.iterator.storage", "set.iterator.storage"}:
            return ll.LiteralStructType([ll.PointerType(self._int8), self._int64, self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "dict.iterator":
            return ll.PointerType(self._llvm_type(HirUnresolvedType(name="dict.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "set.iterator":
            return ll.PointerType(self._llvm_type(HirUnresolvedType(name="set.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {"dict.values.iterator.storage", "dict.items.iterator.storage"}:
            return ll.LiteralStructType([ll.PointerType(self._int8), self._int64, self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "dict.values.iterator":
            return ll.PointerType(self._llvm_type(HirUnresolvedType(name="dict.values.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "dict.items.iterator":
            return ll.PointerType(self._llvm_type(HirUnresolvedType(name="dict.items.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {"dict.values.view.storage", "dict.items.view.storage"}:
            return ll.LiteralStructType([ll.PointerType(self._int8), self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == EXCEPTION_OBJECT_TYPE_NAME:
            return ll.LiteralStructType([self._llvm_type(field.type) for field in EXCEPTION_OBJECT_FIELDS])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == EXCEPTION_RECORD_TYPE_NAME:
            return ll.LiteralStructType([self._llvm_type(field.type) for field in EXCEPTION_RECORD_FIELDS])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "tuple.iterator.storage":
            tuple_type = HirTupleType(elements=list(getattr(hir_type, "elements", [])))
            return ll.LiteralStructType([ll.PointerType(self._llvm_type(tuple_type)), self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "tuple.iterator":
            storage_type = HirUnresolvedType(name="tuple.iterator.storage")
            storage_type.elements = list(getattr(hir_type, "elements", []))
            return ll.PointerType(self._llvm_type(storage_type))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return self._class_types[hir_type.name]
        return self._int64

    def _abi_sizeof(self, typ: ll.Type) -> int:
        if isinstance(typ, ll.IntType):
            return max(1, (typ.width + 7) // 8)
        if isinstance(typ, ll.FloatType):
            return 4
        if isinstance(typ, ll.DoubleType):
            return 8
        if hasattr(typ, "pointee"):
            return 8
        if isinstance(typ, ll.ArrayType):
            return self._abi_sizeof(typ.element) * typ.count
        if isinstance(typ, ll.LiteralStructType):
            return sum(self._abi_sizeof(elem) for elem in typ.elements)
        return 8
