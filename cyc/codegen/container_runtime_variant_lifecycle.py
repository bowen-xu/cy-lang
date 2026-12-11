"""Generate lifecycle callbacks and byte fallbacks for variant-family container keys."""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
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


class ContainerRuntimeVariantLifecycleMixin(  # pyright: ignore[reportImplicitAbstractClass]  # Host
    ContainerRuntimeHost,
):
    """Generate variant-family lifecycle callbacks and byte fallbacks."""

    @override
    def _dtor_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRFunctionLike:
        """Return a runtime callback that destroys a variant member by active tag."""

        original_members = tuple(variant_type.members)
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        wrapper_name = (
            f"__cy_dtor_variant{abi_suffix}_{self._hash_type_key(variant_type)}"
            + cleanup_host._cleanup_variant_suffix()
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

    @override
    def _load_variant_tag(
        self,
        variant_ptr: object,
        name: str,
    ) -> ContainerIRValueLike:
        """Read the active tag from variant ABI storage."""

        tag_ptr = self._gep(
            variant_ptr,
            [self._const_i32(0), self._const_i32(0)],
            name=f"{name}_ptr",
        )
        return self._load(tag_ptr, name=name)

    @override
    def _variant_member_i8_ptr(
        self,
        variant_ptr: object,
        member_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike:
        """Return the ``i8*`` callback view of the specified variant member storage."""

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

    @override
    def _emit_hash_from_i8_ptr(
        self,
        raw_ptr: object,
        hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike:
        """Compute member hash via callback or stable byte fallback."""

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

    @override
    def _emit_eq_from_i8_ptr(
        self,
        left_raw: object,
        right_raw: object,
        hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike:
        """Compare two members via callback or stable byte fallback."""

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

    @override
    def _emit_fnv_hash_bytes(
        self,
        data: object,
        length: object,
        name: str,
    ) -> ContainerIRValueLike:
        """Emit control flow to compute FNV-1a over fixed ABI storage."""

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
