"""Shared LLVM helpers for builtin container runtime calls."""

from __future__ import annotations

import re

from cyc.codegen.callable_storage_meta import (
    ref_inner_callable_storage_abi,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
    with_projected_callable_storage_fields,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads
from cyc.hir.type_normalization import is_variant_family_type
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerRuntimeUtilsMixin"]


class ContainerRuntimeUtilsMixin:
    """Shared utilities used by list/dict/set runtime codegen."""

    def _llvm_container_storage_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    ) -> object:
        """按 callable-storage ABI 解析容器元素的 LLVM 存储类型。

        list 元素和 dict value 必须遵守同一套递归 ABI 规则。将规则集中在
        容器协作 mixin 中，可避免两条 lowering 路径随 ABI 演进而产生偏差。
        """
        ref_child_abi = ref_inner_callable_storage_abi(callable_storage_abi)
        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or self._callable_metadata_uses_clean_abi(callable_storage_abi=callable_storage_abi)
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and isinstance(getattr(hir_type, "inner", None), HirFuncType)
            and (
                ref_inner_callable_abi == "clean"
                or (ref_child_abi is not None and ref_child_abi.kind == "callable")
            )
        ):
            return self._ptr_to(self._llvm_clean_callable_type(hir_type.inner))
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or (callable_storage_abi is not None and callable_storage_abi.kind == "tuple")
        ):
            tuple_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None and callable_storage_abi.kind == "tuple"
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
            return self._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)
        return self._llvm_type(hir_type)

    def _emit_temp_ptr(self, value, target_type, name: str):
        if hasattr(value.type, "pointee") and str(value.type.pointee) == str(target_type):
            value = self._load(value, name=name + "_value")
        if value.type != target_type:
            value = self._coerce_value_to_type(value, target_type)
        if (
            self._is_pointer_type(value.type)
            and (self._is_array_type(target_type) or self._is_literal_struct_type(target_type))
        ):
            value = self._coerce_store_value(value, target_type)
        slot = self._alloca(target_type, name=name + "_tmp")
        self._store(value, slot)
        return self._bitcast(slot, self._ptr_to(self._int8), name=name)

    def _coerce_index_to_i64(self, value):
        if self._is_int_type(value.type) and value.type.width != self._int64.width:
            return self._coerce_value_to_type(value, self._int64)
        return value

    def _bool_from_i64(self, value, name: str):
        return self._icmp_unsigned("!=", value, self._const_i64(0), name=name.strip("%") + "_bool")

    def _hash_key_kind(self, hir_type) -> int:
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            return 1
        return 0

    def _hash_callbacks_for_type(
        self,
        hir_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        hash_fn_type = self._ptr_to(self._fn_type(self._int64, [self._ptr_to(self._int8)]))
        eq_fn_type = self._ptr_to(self._fn_type(self._int64, [self._ptr_to(self._int8), self._ptr_to(self._int8)]))
        if is_variant_family_type(hir_type):
            return (
                self._hash_wrapper_for_variant(hir_type, callable_storage_abi=callable_storage_abi),
                self._eq_wrapper_for_variant(hir_type, callable_storage_abi=callable_storage_abi),
            )
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return self._null(hash_fn_type), self._null(eq_fn_type)
        return self._hash_wrapper_for_class(cls_name), self._eq_wrapper_for_class(cls_name)

    def _hash_lifecycle_callbacks_for_type(
        self,
        hir_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        if callable_storage_abi is not None:
            projected = with_projected_callable_storage_fields({"callable_storage_abi": callable_storage_abi})
            callable_abi = projected.get("callable_abi") or callable_abi
            tuple_elem_callable_abis = projected.get("tuple_elem_callable_abis") or tuple_elem_callable_abis
            tuple_elem_list_elem_callable_abis = (
                projected.get("tuple_elem_list_elem_callable_abis")
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.get("tuple_elem_tuple_elem_callable_abis")
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.get("tuple_elem_dict_value_callable_abis")
                or tuple_elem_dict_value_callable_abis
            )
        hash_fn, eq_fn = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        dtor_fn_type = self._ptr_to(self._fn_type(self._void, [self._ptr_to(self._int8)]))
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
            return hash_fn, eq_fn, self._callable_dtor_for_type(
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if is_variant_family_type(hir_type):
            if self._variant_member_type_needs_cleanup(hir_type):
                return hash_fn, eq_fn, self._dtor_wrapper_for_variant(
                    hir_type,
                    member_callable_storage_abis=variant_member_callable_storage_abis(callable_storage_abi),
                )
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        dtor = self._class_destructor_function(cls_name)
        if dtor is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        return hash_fn, eq_fn, self._dtor_wrapper_for_class(cls_name, dtor)

    def _hashable_class_name(self, hir_type) -> str | None:
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return hir_type.name
        return None

    def _hash_type_key(self, hir_type) -> str:
        raw_text = repr(hir_type)
        text = raw_text
        text = re.sub(r"[^0-9A-Za-z_]+", "_", text)
        text = text.strip("_")
        if text.startswith("variant_"):
            text = text[len("variant_"):]
        prefix = text or "value"
        return f"{prefix}_{abi_identity_hash(raw_text):016x}"

    def _variant_member_abi_suffix(
        self,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    ) -> str:
        if member_callable_storage_abis is None:
            return ""
        key = tuple(abi.describe() if abi is not None else None for abi in member_callable_storage_abis)
        return f"_clean_{abi_identity_hash(repr(key)):016x}"

    def _hash_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        original_members = tuple(getattr(variant_type, "members", ()) or ())
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = variant_member_callable_storage_abis(callable_storage_abi)
        member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)
        wrapper_name = f"__cy_hash_variant{abi_suffix}_{self._hash_type_key(variant_type)}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._int64, [i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        raw = self._function_args(wrapper)[0]
        raw.name = "value"
        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        variant_ptr = self._bitcast(raw, self._ptr_to(llvm_variant_type), name="variant")
        tag = self._load_variant_tag(variant_ptr, "variant_hash_tag")
        end_block = self._append_basic_block(wrapper, "variant_hash_done")
        incoming = []
        current_block = self._current_block()

        for index, member_type in enumerate(variant_type.members):
            case_block = self._append_basic_block(wrapper, f"variant_hash_case_{index}")
            next_block = (
                self._append_basic_block(wrapper, f"variant_hash_next_{index}")
                if index + 1 < len(variant_type.members)
                else None
            )
            self._position_at_end(current_block)
            is_member = self._icmp_signed("==", tag, self._const_i64(index), name=f"variant_hash_is_{index}")
            self._cbranch(is_member, case_block, next_block or case_block)

            self._position_at_end(case_block)
            member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, index)
            member_ptr = self._variant_member_i8_ptr(
                variant_ptr,
                member_type,
                f"variant_hash_member_{index}",
                callable_storage_abi=member_storage_abi,
            )
            member_hash = self._emit_hash_from_i8_ptr(
                member_ptr,
                member_type,
                f"variant_hash_{index}",
                callable_storage_abi=member_storage_abi,
            )
            with_tag = self._xor(member_hash, self._const_i64((index + 1) * 1099511628211), name=f"variant_hash_tagged_{index}")
            self._branch(end_block)
            incoming.append((with_tag, self._current_block()))
            if next_block is not None:
                current_block = next_block

        self._position_at_end(end_block)
        result = self._phi(self._int64, name="variant_hash")
        for value, source_block in incoming:
            result.add_incoming(value, source_block)
        self._ret(result)
        self._builder = saved_builder
        return wrapper

    def _eq_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        original_members = tuple(getattr(variant_type, "members", ()) or ())
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = variant_member_callable_storage_abis(callable_storage_abi)
        member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)
        wrapper_name = f"__cy_eq_variant{abi_suffix}_{self._hash_type_key(variant_type)}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._int64, [i8_ptr, i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        left_raw, right_raw = self._function_args(wrapper)
        left_raw.name = "left"
        right_raw.name = "right"
        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        left = self._bitcast(left_raw, self._ptr_to(llvm_variant_type), name="left_variant")
        right = self._bitcast(right_raw, self._ptr_to(llvm_variant_type), name="right_variant")
        left_tag = self._load_variant_tag(left, "variant_eq_left_tag")
        right_tag = self._load_variant_tag(right, "variant_eq_right_tag")
        same_tag = self._icmp_signed("==", left_tag, right_tag, name="variant_eq_same_tag")
        dispatch_block = self._append_basic_block(wrapper, "variant_eq_dispatch")
        false_block = self._append_basic_block(wrapper, "variant_eq_false")
        end_block = self._append_basic_block(wrapper, "variant_eq_done")
        self._cbranch(same_tag, dispatch_block, false_block)

        self._position_at_end(false_block)
        self._branch(end_block)
        incoming = [(self._const_i64(0), self._current_block())]

        current_block = dispatch_block
        for index, member_type in enumerate(variant_type.members):
            case_block = self._append_basic_block(wrapper, f"variant_eq_case_{index}")
            next_block = (
                self._append_basic_block(wrapper, f"variant_eq_next_{index}")
                if index + 1 < len(variant_type.members)
                else None
            )
            self._position_at_end(current_block)
            is_member = self._icmp_signed("==", left_tag, self._const_i64(index), name=f"variant_eq_is_{index}")
            self._cbranch(is_member, case_block, next_block or case_block)

            self._position_at_end(case_block)
            member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, index)
            left_member = self._variant_member_i8_ptr(
                left,
                member_type,
                f"variant_eq_left_{index}",
                callable_storage_abi=member_storage_abi,
            )
            right_member = self._variant_member_i8_ptr(
                right,
                member_type,
                f"variant_eq_right_{index}",
                callable_storage_abi=member_storage_abi,
            )
            member_eq = self._emit_eq_from_i8_ptr(
                left_member,
                right_member,
                member_type,
                f"variant_eq_{index}",
                callable_storage_abi=member_storage_abi,
            )
            self._branch(end_block)
            incoming.append((member_eq, self._current_block()))
            if next_block is not None:
                current_block = next_block

        self._position_at_end(end_block)
        result = self._phi(self._int64, name="variant_eq")
        for value, source_block in incoming:
            result.add_incoming(value, source_block)
        self._ret(result)
        self._builder = saved_builder
        return wrapper

    def _dtor_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
    ):
        original_members = tuple(getattr(variant_type, "members", ()) or ())
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)
        wrapper_name = f"__cy_dtor_variant{abi_suffix}_{self._hash_type_key(variant_type)}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._void, [i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        raw = self._function_args(wrapper)[0]
        raw.name = "raw"
        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        variant_ptr = self._bitcast(raw, self._ptr_to(llvm_variant_type), name="variant")
        self._emit_variant_destroy_for_ptr(
            variant_ptr,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        if not self._block_is_terminated():
            self._ret_void()
        self._builder = saved_builder
        return wrapper

    def _load_variant_tag(self, variant_ptr, name: str):
        tag_ptr = self._gep(
            variant_ptr,
            [self._const_i32(0), self._const_i32(0)],
            name=f"{name}_ptr",
        )
        return self._load(tag_ptr, name=name)

    def _variant_member_i8_ptr(
        self,
        variant_ptr,
        member_type,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        data_ptr = self._gep(
            variant_ptr,
            [self._const_i32(0), self._const_i32(1)],
            name=f"{name}_data",
        )
        member_ptr = self._bitcast(
            data_ptr,
            self._ptr_to(self._llvm_type_for_callable_storage_abi(member_type, callable_storage_abi)),
            name=f"{name}_typed",
        )
        return self._bitcast(member_ptr, self._ptr_to(self._int8), name=f"{name}_i8")

    def _emit_hash_from_i8_ptr(
        self,
        raw_ptr,
        hir_type,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        hash_fn, _ = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        if not self._is_null_constant(hash_fn):
            return self._call(hash_fn, [raw_ptr], name=name)
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            str_ptr = self._bitcast(raw_ptr, self._ptr_to(self._str_type), name=f"{name}_str")
            str_value = self._load(str_ptr, name=f"{name}_str_value")
            data = self._extract_value(str_value, 0, name=f"{name}_str_ptr")
            length = self._extract_value(str_value, 1, name=f"{name}_str_len")
            return self._emit_fnv_hash_bytes(data, length, name)
        storage_type = self._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)
        return self._emit_fnv_hash_bytes(
            raw_ptr,
            self._const_i64(self._abi_sizeof(storage_type)),
            name,
        )

    def _emit_eq_from_i8_ptr(
        self,
        left_raw,
        right_raw,
        hir_type,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        _, eq_fn = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        if not self._is_null_constant(eq_fn):
            return self._call(eq_fn, [left_raw, right_raw], name=name)
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            left_ptr = self._bitcast(left_raw, self._ptr_to(self._str_type), name=f"{name}_left_str")
            right_ptr = self._bitcast(right_raw, self._ptr_to(self._str_type), name=f"{name}_right_str")
            left = self._load(left_ptr, name=f"{name}_left_value")
            right = self._load(right_ptr, name=f"{name}_right_value")
            eq = self._emit_str_equal(left, right, f"{name}_str_eq")
            return self._zext(eq, self._int64, name=f"{name}_i64")
        storage_type = self._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)
        return self._emit_bytes_equal(
            left_raw,
            right_raw,
            self._const_i64(self._abi_sizeof(storage_type)),
            name,
        )

    def _emit_fnv_hash_bytes(self, data, length, name: str):
        func = self._current_function()
        start_block = self._current_block()
        loop_block = self._append_basic_block(func, f"{name}_hash_loop")
        body_block = self._append_basic_block(func, f"{name}_hash_body")
        done_block = self._append_basic_block(func, f"{name}_hash_done")
        self._branch(loop_block)

        self._position_at_end(loop_block)
        idx = self._phi(self._int64, name=f"{name}_idx")
        acc = self._phi(self._int64, name=f"{name}_acc")
        idx.add_incoming(self._const_i64(0), start_block)
        acc.add_incoming(self._const_i64(1469598103934665603), start_block)
        done = self._icmp_signed(">=", idx, length, name=f"{name}_hash_done_cmp")
        self._cbranch(done, done_block, body_block)

        self._position_at_end(body_block)
        byte_ptr = self._gep(data, [idx], name=f"{name}_byte_ptr")
        byte = self._load(byte_ptr, name=f"{name}_byte")
        byte64 = self._zext(byte, self._int64, name=f"{name}_byte64")
        mixed = self._xor(acc, byte64, name=f"{name}_mixed")
        next_acc = self._mul(mixed, self._const_i64(1099511628211), name=f"{name}_next_acc")
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        acc.add_incoming(next_acc, body_block)
        self._branch(loop_block)

        self._position_at_end(done_block)
        return acc

    def _emit_bytes_equal(self, left, right, length, name: str):
        func = self._current_function()
        start_block = self._current_block()
        loop_block = self._append_basic_block(func, f"{name}_eq_loop")
        body_block = self._append_basic_block(func, f"{name}_eq_body")
        mismatch_block = self._append_basic_block(func, f"{name}_eq_mismatch")
        equal_block = self._append_basic_block(func, f"{name}_eq_equal")
        done_block = self._append_basic_block(func, f"{name}_eq_done")
        self._branch(loop_block)

        self._position_at_end(loop_block)
        idx = self._phi(self._int64, name=f"{name}_idx")
        idx.add_incoming(self._const_i64(0), start_block)
        done = self._icmp_signed(">=", idx, length, name=f"{name}_eq_done_cmp")
        self._cbranch(done, equal_block, body_block)

        self._position_at_end(body_block)
        left_byte_ptr = self._gep(left, [idx], name=f"{name}_left_byte_ptr")
        right_byte_ptr = self._gep(right, [idx], name=f"{name}_right_byte_ptr")
        left_byte = self._load(left_byte_ptr, name=f"{name}_left_byte")
        right_byte = self._load(right_byte_ptr, name=f"{name}_right_byte")
        same = self._icmp_unsigned("==", left_byte, right_byte, name=f"{name}_byte_eq")
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        self._cbranch(same, loop_block, mismatch_block)

        self._position_at_end(mismatch_block)
        self._branch(done_block)
        mismatch_incoming = self._current_block()

        self._position_at_end(equal_block)
        self._branch(done_block)
        equal_incoming = self._current_block()

        self._position_at_end(done_block)
        result = self._phi(self._int64, name=name)
        result.add_incoming(self._const_i64(0), mismatch_incoming)
        result.add_incoming(self._const_i64(1), equal_incoming)
        return result

    def _hash_wrapper_for_class(self, cls_name: str):
        wrapper_name = f"__cy_hash_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._int64, [i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        method = self._hash_method_for_class(cls_name)
        real_fn = self._func_cache[self._class_method_symbol(cls_name, method)]
        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        obj = self._function_args(wrapper)[0]
        obj.name = "obj"
        typed_obj = self._bitcast(obj, self._function_arg_types(real_fn)[0], name="typed_obj")
        args = self._hash_callback_args(real_fn, [typed_obj])
        result = self._call(real_fn, args)
        self._ret(self._coerce_value_to_type(result, self._int64))
        self._builder = saved_builder
        return wrapper

    def _eq_wrapper_for_class(self, cls_name: str):
        wrapper_name = f"__cy_eq_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._int64, [i8_ptr, i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        method = self._eq_method_for_class(cls_name)
        real_fn = self._func_cache[self._class_method_symbol(cls_name, method)]
        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        left = self._function_args(wrapper)[0]
        right = self._function_args(wrapper)[1]
        left.name = "left"
        right.name = "right"
        typed_left = self._bitcast(left, self._function_arg_types(real_fn)[0], name="left_typed")
        typed_right = self._bitcast(right, self._function_arg_types(real_fn)[1], name="right_typed")
        args = self._hash_callback_args(real_fn, [typed_left, typed_right])
        result = self._call(real_fn, args)
        self._ret(self._coerce_value_to_type(result, self._int64))
        self._builder = saved_builder
        return wrapper

    def _dtor_wrapper_for_class(self, cls_name: str, dtor):
        wrapper_name = f"__cy_dtor_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._void, [i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        obj = self._function_args(wrapper)[0]
        obj.name = "obj"
        typed_obj = self._bitcast(obj, self._function_arg_types(dtor)[0], name="typed_obj")
        self._call(dtor, [typed_obj])
        self._ret_void()
        self._builder = saved_builder
        return wrapper

    def _hash_callback_args(self, real_fn, value_args: list):
        args = list(value_args)
        remaining = len(self._function_arg_types(real_fn)) - len(args)
        if remaining == 0:
            return args
        raise TypeError(
            f"Hash callback target {real_fn.name} uses legacy explicit exception-state ABI; "
            "hash/equality callbacks must be lowered with clean zero-cost ABI"
        )

    def _hash_method_for_class(self, cls_name: str):
        cls = self._hir_class_map.get(cls_name)
        overloads = lookup_method_overloads(cls, "__hash__", self._hir_class_map)
        if overloads is None:
            raise TypeError(f"Class {cls_name} cannot be used as a hash key without __hash__")
        method = overloads.resolve([], {}, resolve_type=lambda t: t, check_assignable=self._codegen_types_equal, skip_self=True)
        if method is None:
            raise TypeError(f"Class {cls_name} cannot be used as a hash key without __hash__(self)")
        return method

    def _eq_method_for_class(self, cls_name: str):
        cls = self._hir_class_map.get(cls_name)
        overloads = lookup_method_overloads(cls, "__eq__", self._hir_class_map)
        if overloads is None:
            raise TypeError(f"Class {cls_name} cannot be used as a hash key without __eq__")
        key_type = HirUnresolvedType(cls_name)
        method = overloads.resolve(
            [HirCrefType(inner=key_type)],
            {},
            resolve_type=lambda t: t,
            check_assignable=self._codegen_types_equal,
            skip_self=True,
        )
        if method is None:
            raise TypeError(f"Class {cls_name} cannot be used as a hash key without __eq__(self, other: cref[{cls_name}])")
        return method

    def _codegen_types_equal(self, declared, inferred) -> None:
        if repr(declared) != repr(inferred):
            raise TypeError(f"Cannot assign {inferred} to {declared}")

    def _class_method_symbol(self, cls_name: str, method) -> str:
        origin_module = getattr(method, "_origin_module_name", None)
        if origin_module and method.name.startswith(f"{origin_module}__"):
            base_name = method.name
        elif method.name.startswith(f"{cls_name}__"):
            base_name = method.name
        else:
            base_name = f"{cls_name}__{method.name}"
        if (
            origin_module
            and origin_module != getattr(self, "_module_name", None)
            and not base_name.startswith(f"{origin_module}__")
        ):
            external_name = f"{origin_module}__{base_name}"
            if self._func_cache.get(external_name) is not None:
                return external_name
            if self._func_cache.get(base_name) is not None:
                return base_name
            return external_name
        return base_name

    def _class_destructor_symbol(self, cls_name: str) -> str | None:
        cls = getattr(self, "_hir_class_map", {}).get(cls_name)
        if cls is None:
            legacy_name = f"{cls_name}____del__"
            return legacy_name if self._func_cache.get(legacy_name) is not None else None
        for member in getattr(cls, "members", ()):
            if getattr(member, "name", None) == "__del__" or getattr(member, "source_name", None) == "__del__":
                return self._class_method_symbol(cls_name, member)
        return None

    def _class_destructor_function(self, cls_name: str):
        symbol = self._class_destructor_symbol(cls_name)
        if symbol is None:
            return None
        return self._func_cache.get(symbol)
