"""Native IR provider 的 functions_and_globals capability 分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.native_ir_provider import (
    _NativeIRCatchClause,
    ctypes,
)

class _NativeIrProviderFunctionsAndGlobals01:
    """封装 functions_and_globals 相关的 native provider 适配。"""

    def catch_clause(self, value):
        return _NativeIRCatchClause(value)

    def function(self, module, function_type, name: str):
        function = self._call_handle(
            self._native.lljit_cy_ir_function_create,
            ctypes.c_void_p(module.ptr),
            ctypes.c_void_p(function_type.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Function", "Value"),
        )
        self._global_handles[(module.ptr, name)] = function
        return function

    def function_args(self, function):
        count = self._take_u64_result(self._native.lljit_cy_ir_function_arg_count(ctypes.c_void_p(function.ptr)))
        return tuple(
            self._call_handle(
                self._native.lljit_cy_ir_function_arg,
                ctypes.c_void_p(function.ptr),
                index,
                kind="value",
                class_names=("Argument", "Value"),
            )
            for index in range(count)
        )

    def function_arg_types(self, function):
        count = self._take_u64_result(self._native.lljit_cy_ir_function_arg_count(ctypes.c_void_p(function.ptr)))
        return tuple(
            self._call_handle(
                self._native.lljit_cy_ir_function_arg_type,
                ctypes.c_void_p(function.ptr),
                index,
                kind="type",
                class_names=None,
            )
            for index in range(count)
        )

    def function_return_type(self, function):
        return self._call_handle(
            self._native.lljit_cy_ir_function_return_type,
            ctypes.c_void_p(function.ptr),
            kind="type",
            class_names=None,
        )

    def function_set_personality(self, function, personality) -> bool:
        self._call_status(
            self._native.lljit_cy_ir_function_set_personality,
            ctypes.c_void_p(function.ptr),
            ctypes.c_void_p(personality.ptr),
        )
        return True

    def function_add_attribute(self, function, attribute: str) -> None:
        self._call_status(
            self._native.lljit_cy_ir_function_add_attribute,
            ctypes.c_void_p(function.ptr),
            str(attribute).encode("utf-8"),
        )

    def global_variable(self, module, typ, name: str):
        global_value = self._call_handle(
            self._native.lljit_cy_ir_global_variable_create,
            ctypes.c_void_p(module.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("GlobalVariable", "Value"),
        )
        self._global_handles[(module.ptr, name)] = global_value
        return global_value

    def set_linkage(self, value, linkage: str) -> None:
        self._call_status(
            self._native.lljit_cy_ir_value_set_linkage,
            ctypes.c_void_p(value.ptr),
            str(linkage).encode("utf-8"),
        )

    def set_global_constant(self, global_value, is_constant: bool) -> None:
        self._call_status(
            self._native.lljit_cy_ir_global_set_constant,
            ctypes.c_void_p(global_value.ptr),
            1 if is_constant else 0,
        )

    def set_initializer(self, global_value, initializer) -> None:
        self._call_status(
            self._native.lljit_cy_ir_global_set_initializer,
            ctypes.c_void_p(global_value.ptr),
            ctypes.c_void_p(initializer.ptr),
        )
