"""Implement context, resource, and C ABI invocation lifecycle for the native IR provider."""

from __future__ import annotations

import ctypes
from collections.abc import Mapping
from typing import cast

from cyc.codegen.native_ir_provider_contracts import (
    NATIVE_IR_SYMBOLS,
    NativeIRClassNames,
    NativeIRKind,
    NativeIRProbeReport,
    NativeIRSymbol,
    NativeU64Result,
)
from cyc.codegen.native_ir_provider_handles import (
    UNKNOWN_CONSTANT_VALUE,
    NativeIRHandle,
    NativeIRHandleOwner,
    NativeIRMetadataUnavailableError,
    native_ir_pointer,
    require_native_ir_handle,
)
from cyc.codegen.native_ir_provider_probe import native_ir_builder_probe_report
from cyc.lljit_loader import LLJITNativeBindings, load_lljit_native_bindings

__all__: list[str] = ["NativeIRProviderRuntimeMixin"]


_DESTROY_SYMBOLS: Mapping[NativeIRKind, NativeIRSymbol] = {
    "type": "lljit_cy_ir_type_destroy",
    "value": "lljit_cy_ir_value_destroy",
    "module": "lljit_cy_ir_module_destroy",
    "block": "lljit_cy_ir_block_destroy",
    "builder": "lljit_cy_ir_builder_destroy",
    "debug_builder": "lljit_cy_ir_debug_builder_destroy",
    "di_scope": "lljit_cy_ir_di_scope_destroy",
    "di_type": "lljit_cy_ir_di_type_destroy",
}


def _pointer_address(result: object) -> int:
    """Narrow a ctypes pointer or integer result to a stable address."""

    if isinstance(result, ctypes.c_void_p):
        return 0 if result.value is None else result.value
    if isinstance(result, int):
        return result
    if result is None:
        return 0
    raise TypeError(
        f"native IR C ABI returned an invalid pointer: {type(result).__name__}"
    )


class NativeIRProviderRuntimeMixin:
    """Own a single native LLVM context and all of its opaque handles."""

    _bindings: LLJITNativeBindings
    _probe_report: NativeIRProbeReport
    _context: int
    _closed: bool
    _handles: list[NativeIRHandle]
    _global_handles: dict[tuple[int, str], NativeIRHandle]

    def __init__(
        self,
        *,
        probe_report: Mapping[str, object] | None = None,
    ) -> None:
        """Create the provider-exclusive native context and resource registry."""

        self._bindings = load_lljit_native_bindings(NATIVE_IR_SYMBOLS)
        self._probe_report = (
            cast(NativeIRProbeReport, cast(object, dict(probe_report)))
            if probe_report is not None
            else native_ir_builder_probe_report()
        )
        self._closed = True
        self._handles = []
        self._global_handles = {}
        self._context = _pointer_address(
            self.native_call_raw("lljit_cy_ir_context_create")
        )
        if not self._context:
            raise RuntimeError("failed to create native Cy IR context")
        self._closed = False

    def cache_key(self) -> str:
        """Return the stable compilation cache identifier for the native producer."""

        return "native-ir-provider"

    def probe_report(self) -> NativeIRProbeReport:
        """Return the probe snapshot bound when this provider was created."""

        return self._probe_report.copy()

    def close(self) -> None:
        """Release handles in reverse creation order and finally destroy its sole context."""

        if self._closed:
            return
        for handle in reversed(self._handles):
            _ = self._bindings.function(_DESTROY_SYMBOLS[handle.kind])(
                ctypes.c_void_p(handle.ptr)
            )
        self._handles.clear()
        self._global_handles.clear()
        _ = self._bindings.function("lljit_cy_ir_context_destroy")(
            ctypes.c_void_p(self._context)
        )
        self._closed = True

    def __del__(self) -> None:  # pragma: no cover - Best-effort fallback during interpreter shutdown only.
        """Best-effort release of the native context if explicit close was omitted."""

        try:
            self.close()
        except (AttributeError, OSError, RuntimeError):
            return

    def native_call_handle(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
        kind: NativeIRKind,
        class_names: NativeIRClassNames | None = (),
        supports_add_incoming: bool = False,
        supports_add_clause: bool = False,
        supports_add_case: bool = False,
        constant: object = UNKNOWN_CONSTANT_VALUE,
    ) -> NativeIRHandle:
        """Invoke a handle-returning C ABI function and register its provider ownership."""

        self._require_open()
        error = ctypes.c_void_p()
        result = self._bindings.function(symbol)(*arguments, ctypes.byref(error))
        address = _pointer_address(result)
        if not address:
            raise RuntimeError(self._bindings.take_error_message(error))
        resolved_class_names = class_names
        if resolved_class_names is None:
            resolved_class_names = (
                self._type_class_names(address)
                if kind == "type"
                else self._value_class_names(address)
            )
        handle = NativeIRHandle(
            address,
            kind,
            resolved_class_names,
            owner=cast(NativeIRHandleOwner, cast(object, self)),
            supports_add_incoming=supports_add_incoming,
            supports_add_clause=supports_add_clause,
            supports_add_case=supports_add_case,
            constant=constant,
        )
        self._handles.append(handle)
        return handle

    def native_call_status(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> None:
        """Invoke a status-returning C ABI function and uniformly consume any native error."""

        self._require_open()
        error = ctypes.c_void_p()
        result = self._bindings.function(symbol)(*arguments, ctypes.byref(error))
        if not bool(result):
            raise RuntimeError(self._bindings.take_error_message(error))

    def native_call_u64(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> int:
        """Invoke a C ABI function returning an owned uint64 result struct."""

        result = cast(NativeU64Result, self.native_call_raw(symbol, *arguments))
        if not result.ok:
            raise RuntimeError(self._bindings.take_error_message(result.error))
        return int(result.value)

    def native_call_predicate(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> bool:
        """Invoke a native predicate that requires no error out parameter."""

        return bool(self.native_call_raw(symbol, *arguments))

    def native_call_string(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> str:
        """Invoke a C ABI function returning an owned string result."""

        return self._bindings.take_string_result(
            self.native_call_raw(symbol, *arguments)
        )

    def native_call_raw(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> object:
        """Invoke a fixed allowlisted C ABI function that does not follow the handle/status pattern."""

        return self._bindings.function(symbol)(*arguments)

    def native_error_message(self, error: object) -> str:
        """Read and destroy a native error handle."""

        return self._bindings.take_error_message(error)

    def native_context_address(self) -> int:
        """Return the still-valid context address owned exclusively by this provider."""

        self._require_open()
        return self._context

    def track_native_result(
        self,
        result: object,
        *,
        kind: NativeIRKind,
        class_names: NativeIRClassNames | None = None,
    ) -> NativeIRHandle:
        """Register a raw pointer result without error-out as an owned handle."""

        address = _pointer_address(result)
        if not address:
            raise RuntimeError(f"native Cy IR {kind} creation returned null")
        resolved_class_names = class_names
        if resolved_class_names is None:
            resolved_class_names = (
                self._type_class_names(address)
                if kind == "type"
                else self._value_class_names(address)
            )
        return self._track_address(address, kind, resolved_class_names)

    def cached_global(self, module: object, name: str) -> NativeIRHandle | None:
        """Return the registered handle for module/name preserving Cy metadata."""

        return self._global_handles.get((require_native_ir_handle(module).ptr, name))

    def remember_global(
        self,
        module: object,
        name: str,
        value: NativeIRHandle,
    ) -> None:
        """Register a metadata-preserving handle for module/name."""

        self._global_handles[(require_native_ir_handle(module).ptr, name)] = value

    def value_name(self, value: NativeIRHandle) -> str:
        """Return the native value name."""

        return self.native_call_string(
            "lljit_cy_ir_value_name", native_ir_pointer(value)
        )

    def set_value_name(self, value: NativeIRHandle, name: str) -> None:
        """Update the native value name."""

        self.native_call_status(
            "lljit_cy_ir_value_set_name",
            native_ir_pointer(value),
            name.encode("utf-8"),
        )

    def function_is_declaration(self, value: NativeIRHandle) -> bool:
        """Return whether the native function is a declaration only."""

        return self.native_call_predicate(
            "lljit_cy_ir_function_is_declaration",
            native_ir_pointer(value),
        )

    def value_type(self, value: NativeIRHandle) -> NativeIRHandle:
        """Query and track the type handle of a native value."""

        return self.native_call_handle(
            "lljit_cy_ir_value_type",
            native_ir_pointer(value),
            kind="type",
            class_names=None,
        )

    def type_int_width(self, typ: NativeIRHandle) -> int:
        """Return the bit width of a native integer type."""

        return self.native_call_u64(
            "lljit_cy_ir_type_int_width",
            native_ir_pointer(typ),
        )

    def type_pointee_type(self, typ: NativeIRHandle) -> NativeIRHandle:
        """Return the Cy pointee metadata carried by the pointer."""

        self._require_open()
        error = ctypes.c_void_p()
        result = self._bindings.function("lljit_cy_ir_type_pointee_type")(
            native_ir_pointer(typ),
            ctypes.byref(error),
        )
        address = _pointer_address(result)
        if not address:
            # When both provider and handle are valid, an empty result only means the opaque pointer carries no metadata.
            _ = self._bindings.take_error_message(error)
            raise NativeIRMetadataUnavailableError("pointee")
        return self._track_address(address, "type", self._type_class_names(address))

    def type_elements(self, typ: NativeIRHandle) -> tuple[NativeIRHandle, ...]:
        """Return the element metadata of an array or literal struct."""

        pointer = native_ir_pointer(typ)
        if not (
            self.native_call_predicate("lljit_cy_ir_type_is_array", pointer)
            or self.native_call_predicate("lljit_cy_ir_type_is_literal_struct", pointer)
        ):
            raise NativeIRMetadataUnavailableError("elements")
        count = self.native_call_u64("lljit_cy_ir_type_element_count", pointer)
        return tuple(
            self.native_call_handle(
                "lljit_cy_ir_type_element_type",
                pointer,
                index,
                kind="type",
                class_names=None,
            )
            for index in range(count)
        )

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("native Cy IR provider is closed")

    def _track_address(
        self,
        address: int,
        kind: NativeIRKind,
        class_names: NativeIRClassNames,
    ) -> NativeIRHandle:
        self._require_open()
        handle = NativeIRHandle(
            address,
            kind,
            class_names,
            owner=cast(NativeIRHandleOwner, cast(object, self)),
        )
        self._handles.append(handle)
        return handle

    def _value_class_names(self, address: int) -> NativeIRClassNames:
        pointer = ctypes.c_void_p(address)
        if self.native_call_predicate("lljit_cy_ir_value_is_function", pointer):
            return ("Function", "Value")
        if self.native_call_predicate(
            "lljit_cy_ir_value_is_global_variable",
            pointer,
        ):
            return ("GlobalVariable", "Value")
        return ("Value",)

    def _type_class_names(self, address: int) -> NativeIRClassNames:
        pointer = ctypes.c_void_p(address)
        names: list[str] = []
        predicates: tuple[tuple[NativeIRSymbol, str], ...] = (
            ("lljit_cy_ir_type_is_void", "VoidType"),
            ("lljit_cy_ir_type_is_int", "IntType"),
            ("lljit_cy_ir_type_is_float", "FloatType"),
            ("lljit_cy_ir_type_is_double", "DoubleType"),
            ("lljit_cy_ir_type_is_pointer", "PointerType"),
            ("lljit_cy_ir_type_is_array", "ArrayType"),
            ("lljit_cy_ir_type_is_literal_struct", "LiteralStructType"),
            ("lljit_cy_ir_type_is_function", "FunctionType"),
        )
        for symbol, class_name in predicates:
            if self.native_call_predicate(symbol, pointer):
                names.append(class_name)
        names.append("Type")
        return tuple(names)
