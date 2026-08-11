"""实现 native IR provider 的类型、模块与常量构造职责。"""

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
    """把 handle 序列转换为 C ABI 指针数组。"""

    if not values:
        return None
    array_type = ctypes.c_void_p * len(values)
    return array_type(*(native_ir_pointer(value) for value in values))


class NativeIRProviderTypesModulesConstantsMixin(NativeIRProviderHost):
    """提供 native type、module、constant 与 constant-expression capability。"""

    def is_backend_instance(self, value: object, class_name: str) -> bool:
        """判断 opaque 对象是否属于指定 native IR 类别。"""

        if not isinstance(value, NativeIRHandle):
            return False
        if class_name == "Type":
            return value.kind == "type"
        if class_name == "Value":
            return value.kind == "value"
        return class_name in value.class_names

    def int_type(self, bits: int) -> NativeIRHandle:
        """创建指定位宽的整数类型。"""

        return self.native_call_handle(
            "lljit_cy_ir_int_type",
            ctypes.c_void_p(self._context_address()),
            bits,
            kind="type",
            class_names=("IntType", "Type"),
        )

    def float_type(self) -> NativeIRHandle:
        """创建单精度浮点类型。"""

        return self._context_type("lljit_cy_ir_float_type", ("FloatType", "Type"))

    def double_type(self) -> NativeIRHandle:
        """创建双精度浮点类型。"""

        return self._context_type("lljit_cy_ir_double_type", ("DoubleType", "Type"))

    def pointer_type(self, typ: object) -> NativeIRHandle:
        """创建保留 Cy pointee metadata 的 opaque pointer 类型。"""

        return self.native_call_handle(
            "lljit_cy_ir_pointer_type",
            ctypes.c_void_p(self._context_address()),
            native_ir_pointer(typ),
            kind="type",
            class_names=("PointerType", "Type"),
        )

    def array_type(self, element_type: object, count: int) -> NativeIRHandle:
        """创建固定长度 array 类型。"""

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
        """创建匿名 literal struct 类型。"""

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
        """创建 void 类型。"""

        return self._context_type("lljit_cy_ir_void_type", ("VoidType", "Type"))

    def function_type(
        self,
        return_type: object,
        argument_types: Sequence[object] = (),
    ) -> NativeIRHandle:
        """创建非 variadic function 类型。"""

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
        """返回 function type 的参数类型。"""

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
        """返回 function type 的返回类型。"""

        return self.native_call_handle(
            "lljit_cy_ir_function_type_return_type",
            native_ir_pointer(function_type),
            kind="type",
            class_names=None,
        )

    def module(self, name: str) -> NativeIRHandle:
        """创建由当前 context 拥有的 LLVM module。"""

        return self.native_call_handle(
            "lljit_cy_ir_module_create",
            ctypes.c_void_p(self._context_address()),
            name.encode("utf-8"),
            kind="module",
            class_names=("Module",),
        )

    def set_module_triple(self, module: object, triple: str) -> None:
        """设置 module target triple。"""

        self.native_call_status(
            "lljit_cy_ir_module_set_triple",
            native_ir_pointer(module),
            triple.encode("utf-8"),
        )

    def module_ir(self, module: object) -> str:
        """序列化 module 的 LLVM IR 文本。"""

        return self.native_call_string(
            "lljit_cy_ir_module_ir", native_ir_pointer(module)
        )

    def get_global(self, module: object, name: str) -> NativeIRHandle:
        """返回必需的 module global，并保留创建时 metadata。"""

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
        """查找可选 module global，并保留创建时 metadata。"""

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
        """按固定 native ABI 分类创建 scalar、bytes 或 aggregate constant。"""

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
        """创建 constant bitcast expression。"""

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
        """创建 constant GEP expression。"""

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
        # host.pyi 不暴露可变 context 字段；runtime 提供的 raw context 是同实例不变量。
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
