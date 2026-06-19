"""Shared LLVM helpers for builtin container runtime calls."""

from __future__ import annotations

import re

import llvmlite.ir as ll

from cyc.hir.nodes import HirCrefType, HirFuncType, HirPrimitiveType, HirTupleType, HirUnresolvedType, HirVariantType, PrimitiveKind
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads
from cyc.hir.type_normalization import normalize_variant_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.exception_abi import exception_state_slot


class ContainerRuntimeUtilsMixin:
    """Shared utilities used by list/dict/set runtime codegen."""

    def _emit_temp_ptr(self, value: ll.Value, target_type: ll.Type, name: str) -> ll.Value:
        if hasattr(value.type, "pointee") and str(value.type.pointee) == str(target_type):
            value = self._builder.load(value, name=name + "_value")
        if value.type != target_type:
            value = self._coerce_value_to_type(value, target_type)
        slot = self._builder.alloca(target_type, name=name + "_tmp")
        self._builder.store(value, slot)
        return self._builder.bitcast(slot, ll.PointerType(self._int8), name=name)

    def _coerce_index_to_i64(self, value: ll.Value) -> ll.Value:
        if isinstance(value.type, ll.IntType) and value.type.width != self._int64.width:
            return self._coerce_value_to_type(value, self._int64)
        return value

    def _bool_from_i64(self, value: ll.Value, name: str) -> ll.Value:
        return self._builder.icmp_unsigned("!=", value, ll.Constant(self._int64, 0), name=name.strip("%") + "_bool")

    def _hash_key_kind(self, hir_type) -> int:
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            return 1
        return 0

    def _hash_callbacks_for_type(self, hir_type) -> tuple[ll.Value, ll.Value]:
        hash_fn_type = ll.PointerType(ll.FunctionType(self._int64, [ll.PointerType(self._int8)]))
        eq_fn_type = ll.PointerType(ll.FunctionType(self._int64, [ll.PointerType(self._int8), ll.PointerType(self._int8)]))
        if isinstance(hir_type, HirVariantType):
            return self._hash_wrapper_for_variant(hir_type), self._eq_wrapper_for_variant(hir_type)
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return ll.Constant(hash_fn_type, None), ll.Constant(eq_fn_type, None)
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
    ) -> tuple[ll.Value, ll.Value, ll.Value]:
        hash_fn, eq_fn = self._hash_callbacks_for_type(hir_type)
        dtor_fn_type = ll.PointerType(ll.FunctionType(self._void, [ll.PointerType(self._int8)]))
        if callable_storage_abi is not None:
            dtor = self._cleanup_fn_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                callable_abi=callable_abi,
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
            return hash_fn, eq_fn, self._callable_dtor_for_type(hir_type, clean=callable_abi == "clean")
        if isinstance(hir_type, HirVariantType):
            if self._variant_member_type_needs_cleanup(hir_type):
                return hash_fn, eq_fn, self._dtor_wrapper_for_variant(hir_type)
            return hash_fn, eq_fn, ll.Constant(dtor_fn_type, None)
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return hash_fn, eq_fn, ll.Constant(dtor_fn_type, None)
        dtor = self._class_destructor_function(cls_name)
        if dtor is None:
            return hash_fn, eq_fn, ll.Constant(dtor_fn_type, None)
        return hash_fn, eq_fn, self._dtor_wrapper_for_class(cls_name, dtor)

    def _hashable_class_name(self, hir_type) -> str | None:
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return hir_type.name
        return None

    def _hash_type_key(self, hir_type) -> str:
        text = repr(hir_type)
        text = re.sub(r"[^0-9A-Za-z_]+", "_", text)
        text = text.strip("_")
        if text.startswith("variant_"):
            text = text[len("variant_"):]
        return text or "value"

    def _hash_wrapper_for_variant(self, variant_type: HirVariantType) -> ll.Value:
        variant_type = normalize_variant_type(variant_type, lambda typ: typ)
        wrapper_name = f"__cy_hash_variant_{self._hash_type_key(variant_type)}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._int64, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        raw = wrapper.args[0]
        raw.name = "value"
        variant_ptr = self._builder.bitcast(raw, ll.PointerType(self._llvm_type(variant_type)), name="variant")
        tag = self._load_variant_tag(variant_ptr, "variant_hash_tag")
        end_block = wrapper.append_basic_block("variant_hash_done")
        incoming = []
        current_block = self._builder.block

        for index, member_type in enumerate(variant_type.members):
            case_block = wrapper.append_basic_block(f"variant_hash_case_{index}")
            next_block = wrapper.append_basic_block(f"variant_hash_next_{index}") if index + 1 < len(variant_type.members) else None
            self._builder.position_at_end(current_block)
            is_member = self._builder.icmp_signed("==", tag, ll.Constant(self._int64, index), name=f"variant_hash_is_{index}")
            self._builder.cbranch(is_member, case_block, next_block or case_block)

            self._builder.position_at_end(case_block)
            member_ptr = self._variant_member_i8_ptr(variant_ptr, member_type, f"variant_hash_member_{index}")
            member_hash = self._emit_hash_from_i8_ptr(member_ptr, member_type, f"variant_hash_{index}")
            with_tag = self._builder.xor(member_hash, ll.Constant(self._int64, (index + 1) * 1099511628211), name=f"variant_hash_tagged_{index}")
            self._builder.branch(end_block)
            incoming.append((with_tag, self._builder.block))
            if next_block is not None:
                current_block = next_block

        self._builder.position_at_end(end_block)
        result = self._builder.phi(self._int64, name="variant_hash")
        for value, source_block in incoming:
            result.add_incoming(value, source_block)
        self._builder.ret(result)
        self._builder = saved_builder
        return wrapper

    def _eq_wrapper_for_variant(self, variant_type: HirVariantType) -> ll.Value:
        variant_type = normalize_variant_type(variant_type, lambda typ: typ)
        wrapper_name = f"__cy_eq_variant_{self._hash_type_key(variant_type)}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._int64, [i8_ptr, i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        left_raw, right_raw = wrapper.args
        left_raw.name = "left"
        right_raw.name = "right"
        left = self._builder.bitcast(left_raw, ll.PointerType(self._llvm_type(variant_type)), name="left_variant")
        right = self._builder.bitcast(right_raw, ll.PointerType(self._llvm_type(variant_type)), name="right_variant")
        left_tag = self._load_variant_tag(left, "variant_eq_left_tag")
        right_tag = self._load_variant_tag(right, "variant_eq_right_tag")
        same_tag = self._builder.icmp_signed("==", left_tag, right_tag, name="variant_eq_same_tag")
        dispatch_block = wrapper.append_basic_block("variant_eq_dispatch")
        false_block = wrapper.append_basic_block("variant_eq_false")
        end_block = wrapper.append_basic_block("variant_eq_done")
        self._builder.cbranch(same_tag, dispatch_block, false_block)

        self._builder.position_at_end(false_block)
        self._builder.branch(end_block)
        incoming = [(ll.Constant(self._int64, 0), self._builder.block)]

        current_block = dispatch_block
        for index, member_type in enumerate(variant_type.members):
            case_block = wrapper.append_basic_block(f"variant_eq_case_{index}")
            next_block = wrapper.append_basic_block(f"variant_eq_next_{index}") if index + 1 < len(variant_type.members) else None
            self._builder.position_at_end(current_block)
            is_member = self._builder.icmp_signed("==", left_tag, ll.Constant(self._int64, index), name=f"variant_eq_is_{index}")
            self._builder.cbranch(is_member, case_block, next_block or case_block)

            self._builder.position_at_end(case_block)
            left_member = self._variant_member_i8_ptr(left, member_type, f"variant_eq_left_{index}")
            right_member = self._variant_member_i8_ptr(right, member_type, f"variant_eq_right_{index}")
            member_eq = self._emit_eq_from_i8_ptr(left_member, right_member, member_type, f"variant_eq_{index}")
            self._builder.branch(end_block)
            incoming.append((member_eq, self._builder.block))
            if next_block is not None:
                current_block = next_block

        self._builder.position_at_end(end_block)
        result = self._builder.phi(self._int64, name="variant_eq")
        for value, source_block in incoming:
            result.add_incoming(value, source_block)
        self._builder.ret(result)
        self._builder = saved_builder
        return wrapper

    def _dtor_wrapper_for_variant(
        self,
        variant_type: HirVariantType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
    ) -> ll.Value:
        variant_type = normalize_variant_type(variant_type, lambda typ: typ)
        abi_suffix = "_clean" if member_callable_storage_abis is not None else ""
        wrapper_name = f"__cy_dtor_variant{abi_suffix}_{self._hash_type_key(variant_type)}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._void, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        raw = wrapper.args[0]
        raw.name = "raw"
        variant_ptr = self._builder.bitcast(raw, ll.PointerType(self._llvm_type(variant_type)), name="variant")
        self._emit_variant_destroy_for_ptr(
            variant_ptr,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        if not self._builder.block.is_terminated:
            self._builder.ret_void()
        self._builder = saved_builder
        return wrapper

    def _load_variant_tag(self, variant_ptr: ll.Value, name: str) -> ll.Value:
        tag_ptr = self._builder.gep(
            variant_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 0)],
            name=f"{name}_ptr",
        )
        return self._builder.load(tag_ptr, name=name)

    def _variant_member_i8_ptr(self, variant_ptr: ll.Value, member_type, name: str) -> ll.Value:
        data_ptr = self._builder.gep(
            variant_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name=f"{name}_data",
        )
        member_ptr = self._builder.bitcast(
            data_ptr,
            ll.PointerType(self._llvm_type(member_type)),
            name=f"{name}_typed",
        )
        return self._builder.bitcast(member_ptr, ll.PointerType(self._int8), name=f"{name}_i8")

    def _emit_hash_from_i8_ptr(self, raw_ptr: ll.Value, hir_type, name: str) -> ll.Value:
        hash_fn, _ = self._hash_callbacks_for_type(hir_type)
        if not isinstance(hash_fn, ll.Constant) or hash_fn.constant is not None:
            return self._builder.call(hash_fn, [raw_ptr], name=name)
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            str_ptr = self._builder.bitcast(raw_ptr, ll.PointerType(self._str_type), name=f"{name}_str")
            str_value = self._builder.load(str_ptr, name=f"{name}_str_value")
            data = self._builder.extract_value(str_value, 0, name=f"{name}_str_ptr")
            length = self._builder.extract_value(str_value, 1, name=f"{name}_str_len")
            return self._emit_fnv_hash_bytes(data, length, name)
        return self._emit_fnv_hash_bytes(raw_ptr, ll.Constant(self._int64, self._abi_sizeof(self._llvm_type(hir_type))), name)

    def _emit_eq_from_i8_ptr(self, left_raw: ll.Value, right_raw: ll.Value, hir_type, name: str) -> ll.Value:
        _, eq_fn = self._hash_callbacks_for_type(hir_type)
        if not isinstance(eq_fn, ll.Constant) or eq_fn.constant is not None:
            return self._builder.call(eq_fn, [left_raw, right_raw], name=name)
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            left_ptr = self._builder.bitcast(left_raw, ll.PointerType(self._str_type), name=f"{name}_left_str")
            right_ptr = self._builder.bitcast(right_raw, ll.PointerType(self._str_type), name=f"{name}_right_str")
            left = self._builder.load(left_ptr, name=f"{name}_left_value")
            right = self._builder.load(right_ptr, name=f"{name}_right_value")
            eq = self._emit_str_equal(left, right, f"{name}_str_eq")
            return self._builder.zext(eq, self._int64, name=f"{name}_i64")
        return self._emit_bytes_equal(left_raw, right_raw, ll.Constant(self._int64, self._abi_sizeof(self._llvm_type(hir_type))), name)

    def _emit_fnv_hash_bytes(self, data: ll.Value, length: ll.Value, name: str) -> ll.Value:
        func = self._builder.function
        start_block = self._builder.block
        loop_block = func.append_basic_block(f"{name}_hash_loop")
        body_block = func.append_basic_block(f"{name}_hash_body")
        done_block = func.append_basic_block(f"{name}_hash_done")
        self._builder.branch(loop_block)

        self._builder.position_at_end(loop_block)
        idx = self._builder.phi(self._int64, name=f"{name}_idx")
        acc = self._builder.phi(self._int64, name=f"{name}_acc")
        idx.add_incoming(ll.Constant(self._int64, 0), start_block)
        acc.add_incoming(ll.Constant(self._int64, 1469598103934665603), start_block)
        done = self._builder.icmp_signed(">=", idx, length, name=f"{name}_hash_done_cmp")
        self._builder.cbranch(done, done_block, body_block)

        self._builder.position_at_end(body_block)
        byte_ptr = self._builder.gep(data, [idx], name=f"{name}_byte_ptr")
        byte = self._builder.load(byte_ptr, name=f"{name}_byte")
        byte64 = self._builder.zext(byte, self._int64, name=f"{name}_byte64")
        mixed = self._builder.xor(acc, byte64, name=f"{name}_mixed")
        next_acc = self._builder.mul(mixed, ll.Constant(self._int64, 1099511628211), name=f"{name}_next_acc")
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        acc.add_incoming(next_acc, body_block)
        self._builder.branch(loop_block)

        self._builder.position_at_end(done_block)
        return acc

    def _emit_bytes_equal(self, left: ll.Value, right: ll.Value, length: ll.Value, name: str) -> ll.Value:
        func = self._builder.function
        start_block = self._builder.block
        loop_block = func.append_basic_block(f"{name}_eq_loop")
        body_block = func.append_basic_block(f"{name}_eq_body")
        mismatch_block = func.append_basic_block(f"{name}_eq_mismatch")
        equal_block = func.append_basic_block(f"{name}_eq_equal")
        done_block = func.append_basic_block(f"{name}_eq_done")
        self._builder.branch(loop_block)

        self._builder.position_at_end(loop_block)
        idx = self._builder.phi(self._int64, name=f"{name}_idx")
        idx.add_incoming(ll.Constant(self._int64, 0), start_block)
        done = self._builder.icmp_signed(">=", idx, length, name=f"{name}_eq_done_cmp")
        self._builder.cbranch(done, equal_block, body_block)

        self._builder.position_at_end(body_block)
        left_byte = self._builder.load(self._builder.gep(left, [idx], name=f"{name}_left_byte_ptr"), name=f"{name}_left_byte")
        right_byte = self._builder.load(self._builder.gep(right, [idx], name=f"{name}_right_byte_ptr"), name=f"{name}_right_byte")
        same = self._builder.icmp_unsigned("==", left_byte, right_byte, name=f"{name}_byte_eq")
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        self._builder.cbranch(same, loop_block, mismatch_block)

        self._builder.position_at_end(mismatch_block)
        self._builder.branch(done_block)
        mismatch_incoming = self._builder.block

        self._builder.position_at_end(equal_block)
        self._builder.branch(done_block)
        equal_incoming = self._builder.block

        self._builder.position_at_end(done_block)
        result = self._builder.phi(self._int64, name=name)
        result.add_incoming(ll.Constant(self._int64, 0), mismatch_incoming)
        result.add_incoming(ll.Constant(self._int64, 1), equal_incoming)
        return result

    def _hash_wrapper_for_class(self, cls_name: str) -> ll.Value:
        wrapper_name = f"__cy_hash_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._int64, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        method = self._hash_method_for_class(cls_name)
        real_fn = self._func_cache[self._class_method_symbol(cls_name, method)]
        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        obj = wrapper.args[0]
        obj.name = "obj"
        typed_obj = self._builder.bitcast(obj, real_fn.function_type.args[0], name="typed_obj")
        args, exc_flag = self._hash_callback_args(real_fn, [typed_obj])
        result = self._builder.call(real_fn, args)
        self._trap_if_hash_callback_raised(exc_flag, "hash")
        self._builder.ret(self._coerce_value_to_type(result, self._int64))
        self._builder = saved_builder
        return wrapper

    def _eq_wrapper_for_class(self, cls_name: str) -> ll.Value:
        wrapper_name = f"__cy_eq_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._int64, [i8_ptr, i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        method = self._eq_method_for_class(cls_name)
        real_fn = self._func_cache[self._class_method_symbol(cls_name, method)]
        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        left = wrapper.args[0]
        right = wrapper.args[1]
        left.name = "left"
        right.name = "right"
        typed_left = self._builder.bitcast(left, real_fn.function_type.args[0], name="left_typed")
        typed_right = self._builder.bitcast(right, real_fn.function_type.args[1], name="right_typed")
        args, exc_flag = self._hash_callback_args(real_fn, [typed_left, typed_right])
        result = self._builder.call(real_fn, args)
        self._trap_if_hash_callback_raised(exc_flag, "eq")
        self._builder.ret(self._coerce_value_to_type(result, self._int64))
        self._builder = saved_builder
        return wrapper

    def _dtor_wrapper_for_class(self, cls_name: str, dtor: ll.Function) -> ll.Value:
        wrapper_name = f"__cy_dtor_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing

        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(self._void, [i8_ptr])
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        obj = wrapper.args[0]
        obj.name = "obj"
        typed_obj = self._builder.bitcast(obj, dtor.function_type.args[0], name="typed_obj")
        self._builder.call(dtor, [typed_obj])
        self._builder.ret_void()
        self._builder = saved_builder
        return wrapper

    def _hash_callback_args(self, real_fn: ll.Function, value_args: list[ll.Value]) -> tuple[list[ll.Value], ll.Value | None]:
        args = list(value_args)
        remaining = len(real_fn.function_type.args) - len(args)
        if remaining == 0:
            return args, None
        if remaining != 1:
            raise TypeError(f"Hash callback target {real_fn.name} has unsupported ABI")
        state_type = real_fn.function_type.args[-1].pointee
        exc_state, slots = self._alloc_local_exception_state("hash_cb_exc_state", state_type=state_type)
        args.append(exc_state)
        flag_slot = exception_state_slot(slots, "flag")
        if flag_slot is None:
            raise KeyError("explicit exception flag slot is missing")
        return args, flag_slot

    def _trap_if_hash_callback_raised(self, exc_flag: ll.Value | None, name: str) -> None:
        if exc_flag is None:
            return
        flag = self._builder.load(exc_flag, name=f"{name}_cb_exc_value")
        has_exception = self._builder.icmp_unsigned("!=", flag, ll.Constant(self._int64, 0), name=f"{name}_cb_has_exc")
        ok_block = self._builder.function.append_basic_block(f"{name}_cb_ok")
        trap_block = self._builder.function.append_basic_block(f"{name}_cb_trap")
        self._builder.cbranch(has_exception, trap_block, ok_block)
        self._builder.position_at_end(trap_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()
        self._builder.position_at_end(ok_block)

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
