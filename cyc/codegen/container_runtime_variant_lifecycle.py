"""生成 variant-family 容器 key 的 lifecycle 与 byte fallback。"""

from __future__ import annotations

from typing import Protocol, cast

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.codegen.variant_codegen_contracts import (
    normalize_variant_member_callable_storage_abis,
)
from cyc.hir.nodes import (
    HirPrimitiveType,
    HirType,
    HirUnionType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["ContainerRuntimeVariantLifecycleMixin"]


class _VariantDestructorWrapperHost(Protocol):
    """声明 variant destructor wrapper 构造所需的 IR 与 cleanup 能力。"""

    _builder: object
    _func_cache: dict[str, object]
    _int8: object
    _void: object

    def _variant_member_abi_suffix(
        self,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    ) -> str: ...
    def _hash_type_key(self, hir_type: HirType) -> str: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _fn_type(self, return_type: object, argument_types: list[object]) -> object: ...
    def _create_function_from_type(
        self,
        name: str,
        function_type: object,
    ) -> ContainerIRFunctionLike: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _set_codegen_builder(self, builder: object) -> None: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _function_args(
        self,
        function: object,
    ) -> tuple[ContainerIRValueLike, ...]: ...
    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _emit_variant_destroy_for_ptr(
        self,
        variant_ptr: ContainerIRValueLike,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> None: ...
    def _block_is_terminated(self, block: object | None = None) -> bool: ...
    def _ret_void(self) -> object: ...


class ContainerRuntimeVariantLifecycleMixin:
    """生成 variant-family lifecycle callback 与 byte fallback。"""

    def _dtor_wrapper_for_variant(
        self: _VariantDestructorWrapperHost,
        variant_type: HirVariantType | HirUnionType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRFunctionLike:
        """返回按 active tag 析构 variant 成员的 runtime callback。"""

        original_members = tuple(variant_type.members)
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)
        wrapper_name = (
            f"__cy_dtor_variant{abi_suffix}_{self._hash_type_key(variant_type)}"
        )
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._void, [i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        raw = self._function_args(wrapper)[0]
        raw.name = "raw"
        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        variant_ptr = self._bitcast(
            raw, self._ptr_to(llvm_variant_type), name="variant"
        )
        self._emit_variant_destroy_for_ptr(
            variant_ptr,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        if not self._block_is_terminated():
            _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

    def _load_variant_tag(
        self: ContainerRuntimeHost,
        variant_ptr: object,
        name: str,
    ) -> ContainerIRValueLike:
        """读取 variant ABI storage 的 active tag。"""

        tag_ptr = self._gep(
            variant_ptr,
            [self._const_i32(0), self._const_i32(0)],
            name=f"{name}_ptr",
        )
        return self._load(tag_ptr, name=name)

    def _variant_member_i8_ptr(
        self: ContainerRuntimeHost,
        variant_ptr: object,
        member_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike:
        """返回指定 variant member storage 的 ``i8*`` callback 视图。"""

        data_ptr = self._gep(
            variant_ptr,
            [self._const_i32(0), self._const_i32(1)],
            name=f"{name}_data",
        )
        member_ptr = self._bitcast(
            data_ptr,
            self._ptr_to(
                self._llvm_type_for_callable_storage_abi(
                    member_type, callable_storage_abi
                )
            ),
            name=f"{name}_typed",
        )
        return self._bitcast(member_ptr, self._ptr_to(self._int8), name=f"{name}_i8")

    def _emit_hash_from_i8_ptr(
        self: ContainerRuntimeHost,
        raw_ptr: object,
        hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike:
        """通过 callback 或稳定 byte fallback 计算成员 hash。"""

        hash_fn, _ = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        if not self._is_null_constant(hash_fn):
            return self._call(hash_fn, [raw_ptr], name=name)
        if (
            isinstance(hir_type, HirPrimitiveType)
            and hir_type.kind == PrimitiveKind.STR
        ):
            str_ptr = self._bitcast(
                raw_ptr, self._ptr_to(self._str_type), name=f"{name}_str"
            )
            str_value = self._load(str_ptr, name=f"{name}_str_value")
            data = self._extract_value(str_value, 0, name=f"{name}_str_ptr")
            length = self._extract_value(str_value, 1, name=f"{name}_str_len")
            return self._emit_fnv_hash_bytes(data, length, name)
        storage_type = self._llvm_type_for_callable_storage_abi(
            hir_type, callable_storage_abi
        )
        return self._emit_fnv_hash_bytes(
            raw_ptr,
            self._const_i64(self._abi_sizeof(storage_type)),
            name,
        )

    def _emit_eq_from_i8_ptr(
        self: ContainerRuntimeHost,
        left_raw: object,
        right_raw: object,
        hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike:
        """通过 callback 或稳定 byte fallback 比较两个成员。"""

        _, eq_fn = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        if not self._is_null_constant(eq_fn):
            return self._call(eq_fn, [left_raw, right_raw], name=name)
        if (
            isinstance(hir_type, HirPrimitiveType)
            and hir_type.kind == PrimitiveKind.STR
        ):
            left_ptr = self._bitcast(
                left_raw, self._ptr_to(self._str_type), name=f"{name}_left_str"
            )
            right_ptr = self._bitcast(
                right_raw, self._ptr_to(self._str_type), name=f"{name}_right_str"
            )
            left = self._load(left_ptr, name=f"{name}_left_value")
            right = self._load(right_ptr, name=f"{name}_right_value")
            eq = self._emit_str_equal(left, right, f"{name}_str_eq")
            return self._zext(eq, self._int64, name=f"{name}_i64")
        storage_type = self._llvm_type_for_callable_storage_abi(
            hir_type, callable_storage_abi
        )
        return self._emit_bytes_equal(
            left_raw,
            right_raw,
            self._const_i64(self._abi_sizeof(storage_type)),
            name,
        )

    def _emit_fnv_hash_bytes(
        self: ContainerRuntimeHost,
        data: object,
        length: object,
        name: str,
    ) -> ContainerIRValueLike:
        """生成对固定 ABI storage 执行 FNV-1a 的控制流。"""

        func = self._current_function()
        start_block = self._current_block()
        loop_block = self._append_basic_block(func, f"{name}_hash_loop")
        body_block = self._append_basic_block(func, f"{name}_hash_body")
        done_block = self._append_basic_block(func, f"{name}_hash_done")
        _ = self._branch(loop_block)

        self._position_at_end(loop_block)
        idx = self._phi(self._int64, name=f"{name}_idx")
        acc = self._phi(self._int64, name=f"{name}_acc")
        idx.add_incoming(self._const_i64(0), start_block)
        acc.add_incoming(self._const_i64(1469598103934665603), start_block)
        done = self._icmp_signed(">=", idx, length, name=f"{name}_hash_done_cmp")
        _ = self._cbranch(done, done_block, body_block)

        self._position_at_end(body_block)
        byte_ptr = self._gep(data, [idx], name=f"{name}_byte_ptr")
        byte = self._load(byte_ptr, name=f"{name}_byte")
        byte64 = self._zext(byte, self._int64, name=f"{name}_byte64")
        mixed = self._xor(acc, byte64, name=f"{name}_mixed")
        next_acc = self._mul(
            mixed, self._const_i64(1099511628211), name=f"{name}_next_acc"
        )
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        acc.add_incoming(next_acc, body_block)
        _ = self._branch(loop_block)

        self._position_at_end(done_block)
        return acc
