"""Implement type, module, and constant construction for the native IR provider."""

from __future__ import annotations

import ctypes
from collections.abc import Sequence
from typing import cast

from cyc.codegen.native_ir_provider_contracts import NativeIRSymbol
from cyc.codegen.native_ir_provider_handles import (
    NativeIRHandle,
    NativeIRProviderNotImplementedError,
    native_ir_pointer,
)
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderTypesModulesConstantsMixin"]


def _pointer_array(values: Sequence[object]) -> object | None:
    """Convert a sequence of handles into a C ABI pointer array."""

    if not values:
        return None
    array_type = ctypes.c_void_p * len(values)
    return array_type(*(native_ir_pointer(value) for value in values))


class NativeIRProviderTypesModulesConstantsMixin(NativeIRProviderHost):
    """Provide native type, module, constant, and constant-expression capabilities."""

    def is_backend_instance(self, value: object, class_name: str) -> bool:
        """Determine whether an opaque object belongs to the specified native IR category."""

        if not isinstance(value, NativeIRHandle):
            return False
        if class_name == "Type":
            return value.kind == "type"
        if class_name == "Value":
            return value.kind == "value"
        return class_name in value.class_names

    def int_type(self, bits: int) -> NativeIRHandle:
        """Create an integer type with the specified bit width."""

        return self.native_call_handle(
            "lljit_cy_ir_int_type",
            ctypes.c_void_p(self._context_address()),
            bits,
            kind="type",
            class_names=("IntType", "Type"),
        )

    def float_type(self) -> NativeIRHandle:
        """Create a single-precision floating-point type."""

        return self._context_type("lljit_cy_ir_float_type", ("FloatType", "Type"))

    def double_type(self) -> NativeIRHandle:
        """Create a double-precision floating-point type."""

        return self._context_type("lljit_cy_ir_double_type", ("DoubleType", "Type"))

    def pointer_type(self, typ: object) -> NativeIRHandle:
        """Create an opaque pointer type preserving Cy pointee metadata."""

        return self.native_call_handle(
            "lljit_cy_ir_pointer_type",
            ctypes.c_void_p(self._context_address()),
            native_ir_pointer(typ),
            kind="type",
            class_names=("PointerType", "Type"),
        )

    def array_type(self, element_type: object, count: int) -> NativeIRHandle:
        """Create a fixed-length array type."""

        return self.native_call_handle(
            "lljit_cy_ir_array_type",
            ctypes.c_void_p(self._context_address()),
            native_ir_pointer(element_type),
            count,
            kind="type",
            class_names=("ArrayType", "Type"),
        )

    def literal_struct_type(
        self,
        element_types: Sequence[object],
    ) -> NativeIRHandle:
        """Create an anonymous literal struct type."""

        elements = tuple(element_types)
        return self.native_call_handle(
            "lljit_cy_ir_literal_struct_type",
            ctypes.c_void_p(self._context_address()),
            _pointer_array(elements),
            len(elements),
            kind="type",
            class_names=("LiteralStructType", "Type"),
        )

    def void_type(self) -> NativeIRHandle:
        """Create a void type."""

        return self._context_type("lljit_cy_ir_void_type", ("VoidType", "Type"))

    def function_type(
        self,
        return_type: object,
        argument_types: Sequence[object] = (),
    ) -> NativeIRHandle:
        """Create a non-variadic function type."""

        arguments = tuple(argument_types)
        return self.native_call_handle(
            "lljit_cy_ir_function_type",
            ctypes.c_void_p(self._context_address()),
            native_ir_pointer(return_type),
            _pointer_array(arguments),
            len(arguments),
            kind="type",
            class_names=("FunctionType", "Type"),
        )

    def function_type_arg_types(
        self,
        function_type: object,
    ) -> tuple[NativeIRHandle, ...]:
        """Return the parameter types of a function type."""

        pointer = native_ir_pointer(function_type)
        count = self.native_call_u64("lljit_cy_ir_function_type_arg_count", pointer)
        return tuple(
            self.native_call_handle(
                "lljit_cy_ir_function_type_arg_type",
                pointer,
                index,
                kind="type",
                class_names=None,
            )
            for index in range(count)
        )

    def function_type_return_type(self, function_type: object) -> NativeIRHandle:
        """Return the return type of a function type."""

        return self.native_call_handle(
            "lljit_cy_ir_function_type_return_type",
            native_ir_pointer(function_type),
            kind="type",
            class_names=None,
        )

    def module(self, name: str) -> NativeIRHandle:
        """Create an LLVM module owned by the current context."""

        return self.native_call_handle(
            "lljit_cy_ir_module_create",
            ctypes.c_void_p(self._context_address()),
            name.encode("utf-8"),
            kind="module",
            class_names=("Module",),
        )

    def set_module_triple(self, module: object, triple: str) -> None:
        """Set the module target triple."""

        self.native_call_status(
            "lljit_cy_ir_module_set_triple",
            native_ir_pointer(module),
            triple.encode("utf-8"),
        )

    def module_ir(self, module: object) -> str:
        """Serialize the module's LLVM IR text."""

        return self.native_call_string(
            "lljit_cy_ir_module_ir", native_ir_pointer(module)
        )

    def get_global(self, module: object, name: str) -> NativeIRHandle:
        """Return a required module global, preserving creation-time metadata."""

        cached = self.cached_global(module, name)
        if cached is not None:
            return cached
        error = ctypes.c_void_p()
        result = self.native_call_raw(
            "lljit_cy_ir_module_get_global",
            native_ir_pointer(module),
            name.encode("utf-8"),
            ctypes.byref(error),
        )
        if error.value:
            raise RuntimeError(self.native_error_message(error))
        value = self.track_native_result(result, kind="value")
        self.remember_global(module, name, value)
        return value

    def find_global(self, module: object, name: str) -> NativeIRHandle | None:
        """Look up an optional module global, preserving creation-time metadata."""

        cached = self.cached_global(module, name)
        if cached is not None:
            return cached
        error = ctypes.c_void_p()
        result = self.native_call_raw(
            "lljit_cy_ir_module_find_global",
            native_ir_pointer(module),
            name.encode("utf-8"),
            ctypes.byref(error),
        )
        if error.value:
            raise RuntimeError(self.native_error_message(error))
        if not result:
            return None
        value = self.track_native_result(result, kind="value")
        self.remember_global(module, name, value)
        return value

    def constant(self, typ: object, value: object) -> NativeIRHandle:
        """Create a scalar, bytes, or aggregate constant by fixed native ABI category."""

        if value is None:
            return self._null_constant(typ)
        if isinstance(value, float):
            return self._float_constant(typ, value)
        if isinstance(value, (bytes, bytearray)):
            payload = bytes(value)
            return self.native_call_handle(
                "lljit_cy_ir_const_bytes",
                ctypes.c_void_p(self._context_address()),
                native_ir_pointer(typ),
                payload,
                len(payload),
                kind="value",
                class_names=("Constant", "Value"),
                constant=payload,
            )
        if isinstance(value, (list, tuple)):
            elements = tuple(cast(Sequence[object], value))
            return self.native_call_handle(
                "lljit_cy_ir_const_aggregate",
                ctypes.c_void_p(self._context_address()),
                native_ir_pointer(typ),
                _pointer_array(elements),
                len(elements),
                kind="value",
                class_names=("Constant", "Value"),
                constant=elements,
            )
        if isinstance(value, int) and value == 0 and self._is_null_constant_type(typ):
            return self._null_constant(typ)
        if isinstance(value, int) and (
            self.is_backend_instance(typ, "FloatType")
            or self.is_backend_instance(typ, "DoubleType")
        ):
            return self._float_constant(typ, float(value))
        if not isinstance(value, int):
            message = (
                "minimal native/C++ producer currently supports integer, floating, "
                + "null, bytes, and aggregate constants only"
            )
            raise NativeIRProviderNotImplementedError(message)
        return self.native_call_handle(
            "lljit_cy_ir_const_int",
            ctypes.c_void_p(self._context_address()),
            native_ir_pointer(typ),
            value,
            kind="value",
            class_names=("Constant", "Value"),
            constant=value,
        )

    def bitcast_value(self, value: object, target_type: object) -> NativeIRHandle:
        """Create a constant bitcast expression."""

        return self.native_call_handle(
            "lljit_cy_ir_const_bitcast",
            native_ir_pointer(value),
            native_ir_pointer(target_type),
            kind="value",
            class_names=("Constant", "Value"),
        )

    def gep_value(
        self,
        value: object,
        indices: Sequence[object],
    ) -> NativeIRHandle:
        """Create a constant GEP expression."""

        index_values = tuple(indices)
        return self.native_call_handle(
            "lljit_cy_ir_const_gep",
            native_ir_pointer(value),
            _pointer_array(index_values),
            len(index_values),
            kind="value",
            class_names=("Constant", "Value"),
        )

    def _context_address(self) -> int:
        # host.pyi exposes no mutable context field; the runtime raw context is a per-instance invariant.
        return self.native_context_address()

    def _context_type(
        self,
        symbol: NativeIRSymbol,
        class_names: tuple[str, ...],
    ) -> NativeIRHandle:
        return self.native_call_handle(
            symbol,
            ctypes.c_void_p(self._context_address()),
            kind="type",
            class_names=class_names,
        )

    def _null_constant(self, typ: object) -> NativeIRHandle:
        return self.native_call_handle(
            "lljit_cy_ir_const_null",
            ctypes.c_void_p(self._context_address()),
            native_ir_pointer(typ),
            kind="value",
            class_names=("Constant", "Value"),
            constant=None,
        )

    def _float_constant(self, typ: object, value: float) -> NativeIRHandle:
        return self.native_call_handle(
            "lljit_cy_ir_const_float",
            ctypes.c_void_p(self._context_address()),
            native_ir_pointer(typ),
            value,
            kind="value",
            class_names=("Constant", "Value"),
            constant=value,
        )

    def _is_null_constant_type(self, typ: object) -> bool:
        return any(
            self.is_backend_instance(typ, class_name)
            for class_name in ("ArrayType", "LiteralStructType", "PointerType")
        )
