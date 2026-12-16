"""Generate destructor wrappers and storage access helpers for variant-family values."""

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
from cyc.hir.nodes import HirType, HirUnionType, HirVariantType
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["ContainerRuntimeVariantLifecycleMixin"]


class ContainerRuntimeVariantLifecycleMixin(  # pyright: ignore[reportImplicitAbstractClass]  # Host
    ContainerRuntimeHost,
):
    """Generate variant-family destructor wrappers and tag/payload accessors."""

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
