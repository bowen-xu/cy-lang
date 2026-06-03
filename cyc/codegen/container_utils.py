"""Shared LLVM helpers for builtin container runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirCrefType, HirFuncType, HirPrimitiveType, HirUnresolvedType, PrimitiveKind
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads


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
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return ll.Constant(hash_fn_type, None), ll.Constant(eq_fn_type, None)
        return self._hash_wrapper_for_class(cls_name), self._eq_wrapper_for_class(cls_name)

    def _hash_lifecycle_callbacks_for_type(self, hir_type) -> tuple[ll.Value, ll.Value, ll.Value]:
        hash_fn, eq_fn = self._hash_callbacks_for_type(hir_type)
        dtor_fn_type = ll.PointerType(ll.FunctionType(self._void, [ll.PointerType(self._int8)]))
        if isinstance(hir_type, HirFuncType):
            return hash_fn, eq_fn, self._callable_dtor_for_type(hir_type)
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return hash_fn, eq_fn, ll.Constant(dtor_fn_type, None)
        dtor = self._func_cache.get(f"{cls_name}____del__")
        if dtor is None:
            return hash_fn, eq_fn, ll.Constant(dtor_fn_type, None)
        return hash_fn, eq_fn, self._dtor_wrapper_for_class(cls_name, dtor)

    def _hashable_class_name(self, hir_type) -> str | None:
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return hir_type.name
        return None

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
        exc_state = self._builder.alloca(state_type, name="hash_cb_exc_state")
        zero = ll.Constant(self._int32, 0)
        exc_flag = self._builder.gep(exc_state, [zero, ll.Constant(self._int32, 0)], name="hash_cb_exc_flag")
        exc_type = self._builder.gep(exc_state, [zero, ll.Constant(self._int32, 1)], name="hash_cb_exc_type")
        exc_message = self._builder.gep(exc_state, [zero, ll.Constant(self._int32, 2)], name="hash_cb_exc_message")
        exc_payload = self._builder.gep(exc_state, [zero, ll.Constant(self._int32, 3)], name="hash_cb_exc_payload")
        self._builder.store(ll.Constant(self._int64, 0), exc_flag)
        self._builder.store(ll.Constant(self._int64, 0), exc_type)
        self._builder.store(ll.Constant(self._str_type, None), exc_message)
        self._builder.store(ll.Constant(ll.PointerType(self._int8), None), exc_payload)
        args.append(exc_state)
        return args, exc_flag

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
        if method.name.startswith(f"{cls_name}__"):
            return method.name
        return f"{cls_name}__{method.name}"
