"""Container runtime utils 的 class_callbacks 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_utils import (
    HirCrefType,
    HirUnresolvedType,
    lookup_method_overloads,
)
from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.type_identity import semantic_types_equal


class _ContainerRuntimeClassCallbacks:
    """封装 container runtime 的 class_callbacks 协作能力。"""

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
        if not semantic_types_equal(declared, inferred):
            raise CandidateMismatch(f"Cannot assign {inferred} to {declared}")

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
