"""Emit hash, equality, and destructor callbacks for container class keys."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast, override

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    resolve_class_callback_overload,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.hir.call_resolution import lookup_method_overloads
from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.nodes import HirCrefType, HirFunction, HirType, HirUnresolvedType
from cyc.hir.symbol_identity import function_abi_symbol_name, function_owner_symbol_name
from cyc.hir.type_identity import semantic_types_equal

__all__: list[str] = ["ContainerRuntimeClassCallbacksMixin"]


class ContainerRuntimeClassCallbacksMixin(  # pyright: ignore[reportImplicitAbstractClass]  # host
    ContainerRuntimeHost,
):
    """Emit hash, equality, and destructor callbacks for class keys."""

    @override
    def _emit_bytes_equal(
        self,
        left: object,
        right: object,
        length: object,
        name: str,
    ) -> ContainerIRValueLike:
        """Compare two fixed-size ABI storage regions byte by byte."""

        func = self._current_function()
        start_block = self._current_block()
        loop_block = self._append_basic_block(func, f"{name}_eq_loop")
        body_block = self._append_basic_block(func, f"{name}_eq_body")
        mismatch_block = self._append_basic_block(func, f"{name}_eq_mismatch")
        equal_block = self._append_basic_block(func, f"{name}_eq_equal")
        done_block = self._append_basic_block(func, f"{name}_eq_done")
        _ = self._branch(loop_block)

        self._position_at_end(loop_block)
        idx = self._phi(self._int64, name=f"{name}_idx")
        idx.add_incoming(self._const_i64(0), start_block)
        done = self._icmp_signed(">=", idx, length, name=f"{name}_eq_done_cmp")
        _ = self._cbranch(done, equal_block, body_block)

        self._position_at_end(body_block)
        left_byte_ptr = self._gep(left, [idx], name=f"{name}_left_byte_ptr")
        right_byte_ptr = self._gep(right, [idx], name=f"{name}_right_byte_ptr")
        left_byte = self._load(left_byte_ptr, name=f"{name}_left_byte")
        right_byte = self._load(right_byte_ptr, name=f"{name}_right_byte")
        same = self._icmp_unsigned("==", left_byte, right_byte, name=f"{name}_byte_eq")
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        _ = self._cbranch(same, loop_block, mismatch_block)

        self._position_at_end(mismatch_block)
        _ = self._branch(done_block)
        mismatch_incoming = self._current_block()

        self._position_at_end(equal_block)
        _ = self._branch(done_block)
        equal_incoming = self._current_block()

        self._position_at_end(done_block)
        result = self._phi(self._int64, name=name)
        result.add_incoming(self._const_i64(0), mismatch_incoming)
        result.add_incoming(self._const_i64(1), equal_incoming)
        return result

    @override
    def _hash_wrapper_for_class(
        self, cls_name: str
    ) -> ContainerIRFunctionLike:
        """Return the runtime callback wrapper that invokes class ``__hash__``."""

        wrapper_name = f"__cy_hash_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._int64, [i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        method = self._hash_method_for_class(cls_name)
        real_fn = cast(
            ContainerIRFunctionLike,
            self._func_cache[self._class_method_symbol(cls_name, method)],
        )
        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        obj = self._function_args(wrapper)[0]
        obj.name = "obj"
        typed_obj = self._bitcast(
            obj, self._function_arg_types(real_fn)[0], name="typed_obj"
        )
        args = self._hash_callback_args(real_fn, [typed_obj])
        result = self._call(real_fn, args)
        _ = self._ret(self._coerce_value_to_type(result, self._int64))
        self._set_codegen_builder(saved_builder)
        return wrapper

    @override
    def _eq_wrapper_for_class(
        self, cls_name: str
    ) -> ContainerIRFunctionLike:
        """Return the runtime callback wrapper that invokes class ``__eq__``."""

        wrapper_name = f"__cy_eq_{cls_name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(self._int64, [i8_ptr, i8_ptr])
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        method = self._eq_method_for_class(cls_name)
        real_fn = cast(
            ContainerIRFunctionLike,
            self._func_cache[self._class_method_symbol(cls_name, method)],
        )
        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        left = self._function_args(wrapper)[0]
        right = self._function_args(wrapper)[1]
        left.name = "left"
        right.name = "right"
        typed_left = self._bitcast(
            left, self._function_arg_types(real_fn)[0], name="left_typed"
        )
        typed_right = self._bitcast(
            right, self._function_arg_types(real_fn)[1], name="right_typed"
        )
        args = self._hash_callback_args(real_fn, [typed_left, typed_right])
        result = self._call(real_fn, args)
        _ = self._ret(self._coerce_value_to_type(result, self._int64))
        self._set_codegen_builder(saved_builder)
        return wrapper

    @override
    def _dtor_wrapper_for_class(
        self,
        cls_name: str,
        dtor: ContainerIRFunctionLike,
    ) -> ContainerIRFunctionLike:
        """Return the runtime callback wrapper that invokes the class destructor."""

        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        wrapper_name = f"__cy_dtor_{cls_name}{cleanup_host._cleanup_variant_suffix()}"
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
        obj = self._function_args(wrapper)[0]
        obj.name = "obj"
        typed_obj = self._bitcast(
            obj, self._function_arg_types(dtor)[0], name="typed_obj"
        )
        _ = self._call(dtor, [typed_obj])
        _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

    @override
    def _hash_callback_args(
        self,
        real_fn: ContainerIRFunctionLike,
        value_args: Iterable[ContainerIRValueLike],
    ) -> list[ContainerIRValueLike]:
        """Verify that the callback target uses the hidden-state-free zero-cost ABI."""

        args = list(value_args)
        remaining = len(self._function_arg_types(real_fn)) - len(args)
        if remaining == 0:
            return args
        raise TypeError(
            f"Hash callback target {real_fn.name} uses legacy explicit "
            + "exception-state ABI; hash/equality callbacks must be lowered with "
            + "clean zero-cost ABI"
        )

    @override
    def _hash_method_for_class(
        self, cls_name: str
    ) -> HirFunction:
        """Resolve the ``__hash__`` overload required for a class key."""

        cls = self._hir_class_map.get(cls_name)
        overloads = lookup_method_overloads(cls, "__hash__", self._hir_class_map)
        if overloads is None:
            raise TypeError(
                f"Class {cls_name} cannot be used as a hash key without __hash__"
            )
        method = resolve_class_callback_overload(
            overloads,
            [],
            self._codegen_types_equal,
        )
        if method is None:
            raise TypeError(
                f"Class {cls_name} cannot be used as a hash key without __hash__(self)"
            )
        return method

    @override
    def _eq_method_for_class(self, cls_name: str) -> HirFunction:
        """Resolve the ``__eq__`` overload required for a class key."""

        cls = self._hir_class_map.get(cls_name)
        overloads = lookup_method_overloads(cls, "__eq__", self._hir_class_map)
        if overloads is None:
            raise TypeError(
                f"Class {cls_name} cannot be used as a hash key without __eq__"
            )
        key_type = HirUnresolvedType(cls_name)
        method = resolve_class_callback_overload(
            overloads,
            [HirCrefType(inner=key_type)],
            self._codegen_types_equal,
        )
        if method is None:
            raise TypeError(
                f"Class {cls_name} cannot be used as a hash key without "
                + f"__eq__(self, other: cref[{cls_name}])"
            )
        return method

    @override
    def _codegen_types_equal(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Verify that callback overload parameters use semantically equivalent types."""

        if not semantic_types_equal(declared, inferred):
            raise CandidateMismatch(f"Cannot assign {inferred} to {declared}")

    @override
    def _class_method_symbol(
        self, cls_name: str, method: HirFunction
    ) -> str:
        """Return the class method ABI symbol linkable in the current module."""

        origin_module = method.provenance.origin_module_name
        base_name = function_owner_symbol_name(
            method,
            fallback_owner_name=cls_name,
        )
        external_name = function_abi_symbol_name(
            method,
            fallback_owner_name=cls_name,
            origin_module=origin_module,
            current_module=self._module_name,
            externalize_imported=True,
        )
        if external_name != base_name:
            if self._func_cache.get(external_name) is not None:
                return external_name
            if self._func_cache.get(base_name) is not None:
                return base_name
            return external_name
        return base_name

    @override
    def _class_destructor_symbol(
        self, cls_name: str
    ) -> str | None:
        """Return the current-module ABI symbol for the class destructor."""

        cls = self._hir_class_map.get(cls_name)
        if cls is None:
            legacy_name = f"{cls_name}____del__"
            return (
                legacy_name if self._func_cache.get(legacy_name) is not None else None
            )
        for member in cls.members:
            if isinstance(member, HirFunction) and (
                member.name == "__del__" or member.source_name == "__del__"
            ):
                return self._class_method_symbol(cls_name, member)
        return None

    @override
    def _class_destructor_function(
        self,
        cls_name: str,
    ) -> ContainerIRFunctionLike | None:
        """Return the class destructor function, or ``None`` if no destructor exists."""

        symbol = self._class_destructor_symbol(cls_name)
        if symbol is None:
            return None
        return cast(ContainerIRFunctionLike | None, self._func_cache.get(symbol))
