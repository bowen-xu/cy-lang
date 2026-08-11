"""Native IR provider 的 lifecycle_and_handles capability 分片 1。"""

from __future__ import annotations

import ctypes

from cyc.codegen._native_ir_provider_core import (
    NativeIRHandle,
    NativeIRMetadataUnavailableError,
    UNKNOWN_CONSTANT_VALUE,
    native_ir_builder_probe_report,
)
from cyc.lljit_loader import load_lljit

__all__: list[str] = []


class _NativeIrProviderLifecycleAndHandles01:
    """封装 lifecycle_and_handles 相关的 native provider 适配。"""

    def __init__(self, *, probe_report: dict[str, object] | None = None):
        lljit = load_lljit()
        from lljit._loader import native, take_error_message, take_string_result

        self._native = native()
        self._take_error_message = take_error_message
        self._take_string_result = take_string_result
        self._probe_report = dict(probe_report) if probe_report is not None else native_ir_builder_probe_report()
        self._context = self._native.lljit_cy_ir_context_create()
        if not self._context:
            raise RuntimeError("failed to create native Cy IR context")
        self._closed = False
        self._handles: list[NativeIRHandle] = []
        # 同一 module 内按名字复用创建时的 handle，保留 opaque pointer 的
        # return/param/aggregate metadata；C API 的纯 name lookup 只能恢复 LLVM Value。
        self._global_handles: dict[tuple[int, str], NativeIRHandle] = {}

    def cache_key(self) -> str:
        return "native-ir-provider"

    def probe_report(self) -> dict[str, object]:
        return dict(self._probe_report)

    def close(self) -> None:
        if self._closed:
            return
        destroyers = {
            "type": self._native.lljit_cy_ir_type_destroy,
            "value": self._native.lljit_cy_ir_value_destroy,
            "module": self._native.lljit_cy_ir_module_destroy,
            "block": self._native.lljit_cy_ir_block_destroy,
            "builder": self._native.lljit_cy_ir_builder_destroy,
        }
        for handle in reversed(self._handles):
            destroyers[handle.kind](ctypes.c_void_p(handle.ptr))
        self._handles.clear()
        self._global_handles.clear()
        self._native.lljit_cy_ir_context_destroy(ctypes.c_void_p(self._context))
        self._closed = True

    def __del__(self):  # pragma: no cover - best-effort cleanup at interpreter shutdown.
        try:
            self.close()
        except Exception:
            pass

    def _error_out(self):
        return ctypes.c_void_p()

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("native Cy IR provider is closed")

    def _track(
        self,
        ptr,
        kind: str,
        class_names=(),
        supports_add_incoming: bool = False,
        supports_add_clause: bool = False,
        supports_add_case: bool = False,
        constant: object = UNKNOWN_CONSTANT_VALUE,
    ):
        self._require_open()
        value = ptr.value if isinstance(ptr, ctypes.c_void_p) else int(ptr)
        if not value:
            raise RuntimeError(f"native Cy IR {kind} creation returned null without an error")
        handle = NativeIRHandle(
            value,
            kind,
            tuple(class_names),
            owner=self,
            supports_add_incoming=supports_add_incoming,
            supports_add_clause=supports_add_clause,
            supports_add_case=supports_add_case,
            constant=constant,
        )
        self._handles.append(handle)
        return handle

    def _call_handle(
        self,
        function,
        *args,
        kind: str,
        class_names=(),
        supports_add_incoming: bool = False,
        supports_add_clause: bool = False,
        supports_add_case: bool = False,
        constant: object = UNKNOWN_CONSTANT_VALUE,
    ):
        self._require_open()
        error = self._error_out()
        ptr = function(*args, ctypes.byref(error))
        if not ptr:
            raise RuntimeError(self._take_error_message(error))
        if class_names is None:
            class_names = self._type_class_names(ptr) if kind == "type" else self._value_class_names(ptr)
        return self._track(
            ptr,
            kind,
            class_names,
            supports_add_incoming=supports_add_incoming,
            supports_add_clause=supports_add_clause,
            supports_add_case=supports_add_case,
            constant=constant,
        )

    def _value_class_names(self, ptr) -> tuple[str, ...]:
        value = ptr.value if isinstance(ptr, ctypes.c_void_p) else int(ptr)
        if not value:
            return ("Value",)
        native_ptr = ctypes.c_void_p(value)
        if self._native.lljit_cy_ir_value_is_function(native_ptr):
            return ("Function", "Value")
        if self._native.lljit_cy_ir_value_is_global_variable(native_ptr):
            return ("GlobalVariable", "Value")
        return ("Value",)

    def _type_class_names(self, ptr) -> tuple[str, ...]:
        value = ptr.value if isinstance(ptr, ctypes.c_void_p) else int(ptr)
        if not value:
            return ("Type",)
        native_ptr = ctypes.c_void_p(value)
        names = []
        if self._native.lljit_cy_ir_type_is_void(native_ptr):
            names.append("VoidType")
        if self._native.lljit_cy_ir_type_is_int(native_ptr):
            names.append("IntType")
        if self._native.lljit_cy_ir_type_is_float(native_ptr):
            names.append("FloatType")
        if self._native.lljit_cy_ir_type_is_double(native_ptr):
            names.append("DoubleType")
        if self._native.lljit_cy_ir_type_is_pointer(native_ptr):
            names.append("PointerType")
        if self._native.lljit_cy_ir_type_is_array(native_ptr):
            names.append("ArrayType")
        if self._native.lljit_cy_ir_type_is_literal_struct(native_ptr):
            names.append("LiteralStructType")
        if self._native.lljit_cy_ir_type_is_function(native_ptr):
            names.append("FunctionType")
        names.append("Type")
        return tuple(names)

    def _value_type(self, value):
        self._require_open()
        error = self._error_out()
        ptr = self._native.lljit_cy_ir_value_type(
            ctypes.c_void_p(value.ptr),
            ctypes.byref(error),
        )
        if not ptr:
            raise RuntimeError(self._take_error_message(error))
        return self._track(ptr, "type", self._type_class_names(ptr))

    def _value_name(self, value) -> str:
        return self._take_string_result(self._native.lljit_cy_ir_value_name(ctypes.c_void_p(value.ptr)))

    def _value_set_name(self, value, name: str) -> None:
        self._call_status(
            self._native.lljit_cy_ir_value_set_name,
            ctypes.c_void_p(value.ptr),
            str(name).encode("utf-8"),
        )

    def _function_is_declaration(self, value) -> bool:
        return bool(self._native.lljit_cy_ir_function_is_declaration(ctypes.c_void_p(value.ptr)))

    def _type_int_width(self, typ) -> int:
        return self._take_u64_result(self._native.lljit_cy_ir_type_int_width(ctypes.c_void_p(typ.ptr)))

    def _type_pointee_type(self, typ):
        self._require_open()
        error = self._error_out()
        ptr = self._native.lljit_cy_ir_type_pointee_type(
            ctypes.c_void_p(typ.ptr),
            ctypes.byref(error),
        )
        if not ptr:
            # provider 生命周期保证 context 与 tracked handle 均有效；该操作在
            # 此前置条件下返回空值，只表示 opaque pointer 没有 Cy pointee metadata。
            self._take_error_message(error)
            raise NativeIRMetadataUnavailableError("pointee")
        return self._track(ptr, "type", self._type_class_names(ptr))

    def _type_elements(self, typ):
        native_ptr = ctypes.c_void_p(typ.ptr)
        if not (
            self._native.lljit_cy_ir_type_is_array(native_ptr)
            or self._native.lljit_cy_ir_type_is_literal_struct(native_ptr)
        ):
            raise NativeIRMetadataUnavailableError("elements")
        count = self._take_u64_result(
            self._native.lljit_cy_ir_type_element_count(native_ptr)
        )
        return tuple(
            self._call_handle(
                self._native.lljit_cy_ir_type_element_type,
                ctypes.c_void_p(typ.ptr),
                index,
                kind="type",
                class_names=None,
            )
            for index in range(count)
        )

    def _call_status(self, function, *args) -> None:
        self._require_open()
        error = self._error_out()
        ok = function(*args, ctypes.byref(error))
        if not ok:
            raise RuntimeError(self._take_error_message(error))

    def _take_u64_result(self, result) -> int:
        if not result.ok:
            raise RuntimeError(self._take_error_message(result.error))
        return int(result.value)
