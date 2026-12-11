"""Generate equality callbacks for variant-family container keys."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.codegen.variant_codegen_contracts import (
    normalize_variant_member_callable_storage_abis,
)
from cyc.hir.nodes import HirUnionType, HirVariantType
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["ContainerRuntimeVariantEqualityMixin"]


class ContainerRuntimeVariantEqualityMixin:
    """Generate equality callbacks for variant-family container keys."""

    def _eq_wrapper_for_variant(
        self: ContainerRuntimeHost,
        variant_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike:
        """Return a runtime callback that compares tags first and then dispatches member equality."""

        original_members = tuple(variant_type.members)
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = variant_member_callable_storage_abis(
            callable_storage_abi
        )
        member_callable_storage_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)
        wrapper_name = (
            f"__cy_eq_variant{abi_suffix}_{self._hash_type_key(variant_type)}"
        )
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._int64, [i8_ptr, i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        left_raw, right_raw = self._function_args(wrapper)
        left_raw.name = "left"
        right_raw.name = "right"
        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        left = self._bitcast(
            left_raw, self._ptr_to(llvm_variant_type), name="left_variant"
        )
        right = self._bitcast(
            right_raw, self._ptr_to(llvm_variant_type), name="right_variant"
        )
        left_tag = self._load_variant_tag(left, "variant_eq_left_tag")
        right_tag = self._load_variant_tag(right, "variant_eq_right_tag")
        same_tag = self._icmp_signed(
            "==", left_tag, right_tag, name="variant_eq_same_tag"
        )
        dispatch_block = self._append_basic_block(wrapper, "variant_eq_dispatch")
        false_block = self._append_basic_block(wrapper, "variant_eq_false")
        end_block = self._append_basic_block(wrapper, "variant_eq_done")
        _ = self._cbranch(same_tag, dispatch_block, false_block)

        self._position_at_end(false_block)
        _ = self._branch(end_block)
        incoming: list[tuple[ContainerIRValueLike, object]] = [
            (self._const_i64(0), self._current_block())
        ]

        current_block = dispatch_block
        for index, member_type in enumerate(variant_type.members):
            case_block = self._append_basic_block(wrapper, f"variant_eq_case_{index}")
            next_block = (
                self._append_basic_block(wrapper, f"variant_eq_next_{index}")
                if index + 1 < len(variant_type.members)
                else None
            )
            self._position_at_end(current_block)
            is_member = self._icmp_signed(
                "==",
                left_tag,
                self._const_i64(index),
                name=f"variant_eq_is_{index}",
            )
            _ = self._cbranch(is_member, case_block, next_block or case_block)

            self._position_at_end(case_block)
            member_storage_abi = variant_member_callable_storage_abi(
                member_callable_storage_abis,
                index,
            )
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
            _ = self._branch(end_block)
            incoming.append((member_eq, self._current_block()))
            if next_block is not None:
                current_block = next_block

        self._position_at_end(end_block)
        result = self._phi(self._int64, name="variant_eq")
        for value, source_block in incoming:
            result.add_incoming(value, source_block)
        _ = self._ret(result)
        self._set_codegen_builder(saved_builder)
        return wrapper
