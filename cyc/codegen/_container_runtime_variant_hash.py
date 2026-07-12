"""Container runtime utils 的 variant_hash 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_utils import (
    CallableStorageAbi,
    HirUnionType,
    HirVariantType,
    normalize_variant_family_type,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
)


class _ContainerRuntimeVariantHash:
    """封装 container runtime 的 variant_hash 协作能力。"""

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
