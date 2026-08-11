"""Native IR provider 的 types_modules_constants capability 分片 1。"""

from __future__ import annotations

import ctypes

from cyc.codegen._native_ir_provider_core import (
    NativeIRHandle,
    NativeIRProviderNotImplementedError,
)

__all__: list[str] = []


class _NativeIrProviderTypesModulesConstants01:
    """封装 types_modules_constants 相关的 native provider 适配。"""

    def is_backend_instance(self, value, class_name: str) -> bool:
        if not isinstance(value, NativeIRHandle):
            return False
        if class_name == "Type":
            return value.kind == "type"
        if class_name == "Value":
            return value.kind == "value"
        return class_name in value.class_names

    def int_type(self, bits: int):
        return self._call_handle(
            self._native.lljit_cy_ir_int_type,
            ctypes.c_void_p(self._context),
            int(bits),
            kind="type",
            class_names=("IntType", "Type"),
        )

    def float_type(self):
        return self._call_handle(
            self._native.lljit_cy_ir_float_type,
            ctypes.c_void_p(self._context),
            kind="type",
            class_names=("FloatType", "Type"),
        )

    def double_type(self):
        return self._call_handle(
            self._native.lljit_cy_ir_double_type,
            ctypes.c_void_p(self._context),
            kind="type",
            class_names=("DoubleType", "Type"),
        )

    def pointer_type(self, typ):
        return self._call_handle(
            self._native.lljit_cy_ir_pointer_type,
            ctypes.c_void_p(self._context),
            ctypes.c_void_p(typ.ptr),
            kind="type",
            class_names=("PointerType", "Type"),
        )

    def array_type(self, element_type, count: int):
        return self._call_handle(
            self._native.lljit_cy_ir_array_type,
            ctypes.c_void_p(self._context),
            ctypes.c_void_p(element_type.ptr),
            int(count),
            kind="type",
            class_names=("ArrayType", "Type"),
        )

    def literal_struct_type(self, element_types):
        elements = tuple(element_types)
        array = None
        if elements:
            array_type = ctypes.c_void_p * len(elements)
            array = array_type(*(ctypes.c_void_p(element.ptr) for element in elements))
        return self._call_handle(
            self._native.lljit_cy_ir_literal_struct_type,
            ctypes.c_void_p(self._context),
            array,
            len(elements),
            kind="type",
            class_names=("LiteralStructType", "Type"),
        )

    def void_type(self):
        return self._call_handle(
            self._native.lljit_cy_ir_void_type,
            ctypes.c_void_p(self._context),
            kind="type",
            class_names=("VoidType", "Type"),
        )

    def function_type(self, ret_type, arg_types=()):
        args = tuple(arg_types)
        array = None
        if args:
            array_type = ctypes.c_void_p * len(args)
            array = array_type(*(ctypes.c_void_p(arg.ptr) for arg in args))
        return self._call_handle(
            self._native.lljit_cy_ir_function_type,
            ctypes.c_void_p(self._context),
            ctypes.c_void_p(ret_type.ptr),
            array,
            len(args),
            kind="type",
            class_names=("FunctionType", "Type"),
        )

    def function_type_arg_types(self, function_type):
        count = self._take_u64_result(
            self._native.lljit_cy_ir_function_type_arg_count(ctypes.c_void_p(function_type.ptr))
        )
        return tuple(
            self._call_handle(
                self._native.lljit_cy_ir_function_type_arg_type,
                ctypes.c_void_p(function_type.ptr),
                index,
                kind="type",
                class_names=None,
            )
            for index in range(count)
        )

    def function_type_return_type(self, function_type):
        return self._call_handle(
            self._native.lljit_cy_ir_function_type_return_type,
            ctypes.c_void_p(function_type.ptr),
            kind="type",
            class_names=None,
        )

    def module(self, name: str):
        return self._call_handle(
            self._native.lljit_cy_ir_module_create,
            ctypes.c_void_p(self._context),
            str(name).encode("utf-8"),
            kind="module",
            class_names=("Module",),
        )

    def set_module_triple(self, module, triple: str) -> None:
        self._call_status(
            self._native.lljit_cy_ir_module_set_triple,
            ctypes.c_void_p(module.ptr),
            str(triple).encode("utf-8"),
        )

    def module_ir(self, module) -> str:
        self._require_open()
        return self._take_string_result(self._native.lljit_cy_ir_module_ir(ctypes.c_void_p(module.ptr)))

    def get_global(self, module, name: str):
        cached = self._global_handles.get((module.ptr, name))
        if cached is not None:
            return cached
        self._require_open()
        error = self._error_out()
        ptr = self._native.lljit_cy_ir_module_get_global(
            ctypes.c_void_p(module.ptr),
            str(name).encode("utf-8"),
            ctypes.byref(error),
        )
        if error:
            raise RuntimeError(self._take_error_message(error))
        value = self._track(ptr, "value", self._value_class_names(ptr))
        self._global_handles[(module.ptr, name)] = value
        return value

    def find_global(self, module, name: str):
        cached = self._global_handles.get((module.ptr, name))
        if cached is not None:
            return cached
        self._require_open()
        error = self._error_out()
        ptr = self._native.lljit_cy_ir_module_find_global(
            ctypes.c_void_p(module.ptr),
            str(name).encode("utf-8"),
            ctypes.byref(error),
        )
        if error:
            raise RuntimeError(self._take_error_message(error))
        if not ptr:
            return None
        value = self._track(ptr, "value", self._value_class_names(ptr))
        self._global_handles[(module.ptr, name)] = value
        return value

    def constant(self, typ, value):
        if value is None:
            return self._call_handle(
                self._native.lljit_cy_ir_const_null,
                ctypes.c_void_p(self._context),
                ctypes.c_void_p(typ.ptr),
                kind="value",
                class_names=("Constant", "Value"),
                constant=None,
            )
        if isinstance(value, float):
            return self._call_handle(
                self._native.lljit_cy_ir_const_float,
                ctypes.c_void_p(self._context),
                ctypes.c_void_p(typ.ptr),
                float(value),
                kind="value",
                class_names=("Constant", "Value"),
                constant=value,
            )
        if isinstance(value, (bytes, bytearray)):
            payload = bytes(value)
            return self._call_handle(
                self._native.lljit_cy_ir_const_bytes,
                ctypes.c_void_p(self._context),
                ctypes.c_void_p(typ.ptr),
                payload,
                len(payload),
                kind="value",
                class_names=("Constant", "Value"),
                constant=payload,
            )
        if isinstance(value, (list, tuple)):
            elements = tuple(value)
            array = None
            if elements:
                array_type = ctypes.c_void_p * len(elements)
                array = array_type(*(ctypes.c_void_p(element.ptr) for element in elements))
            return self._call_handle(
                self._native.lljit_cy_ir_const_aggregate,
                ctypes.c_void_p(self._context),
                ctypes.c_void_p(typ.ptr),
                array,
                len(elements),
                kind="value",
                class_names=("Constant", "Value"),
                constant=elements,
            )
        if isinstance(value, int) and value == 0 and (
            self.is_backend_instance(typ, "ArrayType")
            or self.is_backend_instance(typ, "LiteralStructType")
            or self.is_backend_instance(typ, "PointerType")
        ):
            return self._call_handle(
                self._native.lljit_cy_ir_const_null,
                ctypes.c_void_p(self._context),
                ctypes.c_void_p(typ.ptr),
                kind="value",
                class_names=("Constant", "Value"),
                constant=None,
            )
        if isinstance(value, int) and (
            self.is_backend_instance(typ, "FloatType")
            or self.is_backend_instance(typ, "DoubleType")
        ):
            return self._call_handle(
                self._native.lljit_cy_ir_const_float,
                ctypes.c_void_p(self._context),
                ctypes.c_void_p(typ.ptr),
                float(value),
                kind="value",
                class_names=("Constant", "Value"),
                constant=float(value),
            )
        if not isinstance(value, int):
            raise NativeIRProviderNotImplementedError(
                "minimal native/C++ producer currently supports integer, floating, null, bytes, and aggregate constants only"
            )
        return self._call_handle(
            self._native.lljit_cy_ir_const_int,
            ctypes.c_void_p(self._context),
            ctypes.c_void_p(typ.ptr),
            int(value),
            kind="value",
            class_names=("Constant", "Value"),
            constant=int(value),
        )

    def bitcast_value(self, value, target_type):
        return self._call_handle(
            self._native.lljit_cy_ir_const_bitcast,
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(target_type.ptr),
            kind="value",
            class_names=("Constant", "Value"),
        )

    def gep_value(self, value, indices):
        index_values = tuple(indices)
        array = None
        if index_values:
            array_type = ctypes.c_void_p * len(index_values)
            array = array_type(*(ctypes.c_void_p(index.ptr) for index in index_values))
        return self._call_handle(
            self._native.lljit_cy_ir_const_gep,
            ctypes.c_void_p(value.ptr),
            array,
            len(index_values),
            kind="value",
            class_names=("Constant", "Value"),
        )
