"""Native/C++ producer provider boundary for the future Cy codegen backend.

This module intentionally does not expose a Python clone of LLVM IRBuilder.
It is a transitional provider object that makes the native-producer cutover
point concrete while the full C++ compiler/provider implementation is still
being built.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass, field

from cyc.codegen.ir_backend_provider import IR_BACKEND_PROVIDER_MIGRATION_TARGETS, IRBackendProvider
from cyc.lljit_loader import load_lljit


_IMPLEMENTED_METHODS = frozenset({
    "append_basic_block",
    "array_type",
    "bitcast_value",
    "builder_add",
    "builder_alloca",
    "builder_and_",
    "builder_at",
    "builder_bitcast",
    "block_is_empty",
    "block_is_terminated",
    "block_name",
    "builder_branch",
    "builder_call",
    "builder_conditional_branch",
    "builder_current_block",
    "builder_current_function",
    "builder_extract_value",
    "builder_fadd",
    "builder_fcmp_ordered",
    "builder_fdiv",
    "builder_fmul",
    "builder_fpext",
    "builder_fptrunc",
    "builder_fsub",
    "builder_gep",
    "builder_ashr",
    "builder_icmp_signed",
    "builder_icmp_unsigned",
    "builder_insert_value",
    "builder_inttoptr",
    "builder_invoke",
    "builder_landingpad",
    "builder_load",
    "builder_lshr",
    "builder_mul",
    "builder_not_",
    "builder_or_",
    "builder_ptrtoint",
    "builder_return",
    "builder_return_void",
    "builder_resume",
    "builder_phi",
    "builder_position_at_end",
    "builder_select",
    "builder_sext",
    "builder_sdiv",
    "builder_shl",
    "builder_sitofp",
    "builder_srem",
    "builder_store",
    "builder_sub",
    "builder_switch",
    "builder_trunc",
    "builder_udiv",
    "builder_uitofp",
    "builder_unreachable",
    "builder_urem",
    "builder_xor",
    "builder_zext",
    "cache_key",
    "catch_clause",
    "constant",
    "double_type",
    "find_global",
    "float_type",
    "function",
    "function_arg_types",
    "function_args",
    "function_return_type",
    "function_add_attribute",
    "function_set_personality",
    "function_type",
    "function_type_arg_types",
    "function_type_return_type",
    "gep_value",
    "get_global",
    "global_variable",
    "int_type",
    "is_backend_instance",
    "literal_struct_type",
    "module",
    "module_ir",
    "pointer_type",
    "set_global_constant",
    "set_initializer",
    "set_linkage",
    "set_module_triple",
    "void_type",
})


_UNKNOWN_CONSTANT_VALUE = object()


class NativeIRProviderNotImplementedError(NotImplementedError):
    """Raised when the native provider skeleton receives an unimplemented call."""


@dataclass(frozen=True)
class _NativeIRCatchClause:
    value: object


@dataclass(eq=False)
class _NativeIRHandle:
    ptr: int
    kind: str
    class_names: tuple[str, ...] = ()
    owner: object | None = field(default=None, repr=False, compare=False)
    supports_add_incoming: bool = False
    supports_add_clause: bool = False
    supports_add_case: bool = False
    constant: object = field(default=_UNKNOWN_CONSTANT_VALUE, repr=False, compare=False)

    def __eq__(self, other) -> bool:
        return isinstance(other, _NativeIRHandle) and self.kind == other.kind and self.ptr == other.ptr

    def __hash__(self) -> int:
        return hash((self.kind, self.ptr))

    @property
    def name(self) -> str:
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        return self.owner._value_name(self)

    @name.setter
    def name(self, value: str) -> None:
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        self.owner._value_set_name(self, value)

    @property
    def is_declaration(self) -> bool:
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        return self.owner._function_is_declaration(self)

    @property
    def type(self):
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        return self.owner._value_type(self)

    @property
    def width(self) -> int:
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        return self.owner._type_int_width(self)

    @property
    def pointee(self):
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        try:
            return self.owner._type_pointee_type(self)
        except RuntimeError as exc:
            if "does not carry pointee metadata" in str(exc):
                raise AttributeError("native Cy IR type does not carry pointee metadata") from exc
            raise

    @property
    def elements(self):
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        try:
            return self.owner._type_elements(self)
        except RuntimeError as exc:
            if "does not have elements" in str(exc):
                raise AttributeError("native Cy IR type does not have elements") from exc
            raise

    @property
    def element(self):
        elements = self.elements
        if not elements:
            raise AttributeError("native Cy IR type does not have an element type")
        return elements[0]

    @property
    def count(self) -> int:
        return len(self.elements)

    def _builder_binary(self, method_name: str, lhs, rhs, *, name: str = ""):
        if self.owner is None:
            raise AttributeError("native Cy IR builder handle is detached from its provider")
        return getattr(self.owner, method_name)(self, lhs, rhs, name=name)

    def add_incoming(self, value, block) -> None:
        if not self.supports_add_incoming or self.owner is None:
            raise AttributeError("native Cy IR handle does not support add_incoming")
        self.owner._phi_add_incoming(self, value, block)

    def add_clause(self, clause) -> None:
        if not self.supports_add_clause or self.owner is None:
            raise AttributeError("native Cy IR handle does not support add_clause")
        self.owner._landingpad_add_clause(self, clause)

    def add_case(self, value, block) -> None:
        if not self.supports_add_case or self.owner is None:
            raise AttributeError("native Cy IR handle does not support add_case")
        self.owner._switch_add_case(self, value, block)


_BUILDER_BINARY_METHODS = {
    "add": "builder_add",
    "sub": "builder_sub",
    "mul": "builder_mul",
    "fadd": "builder_fadd",
    "fsub": "builder_fsub",
    "fmul": "builder_fmul",
    "fdiv": "builder_fdiv",
    "sdiv": "builder_sdiv",
    "udiv": "builder_udiv",
    "srem": "builder_srem",
    "urem": "builder_urem",
    "and_": "builder_and_",
    "or_": "builder_or_",
    "xor": "builder_xor",
    "shl": "builder_shl",
    "lshr": "builder_lshr",
    "ashr": "builder_ashr",
}


def _make_builder_binary_method(provider_method_name: str):
    def method(self, lhs, rhs, *, name: str = ""):
        return self._builder_binary(provider_method_name, lhs, rhs, name=name)

    return method


for _method_name, _provider_method_name in _BUILDER_BINARY_METHODS.items():
    setattr(_NativeIRHandle, _method_name, _make_builder_binary_method(_provider_method_name))


def _builder_not(self, value, *, name: str = ""):
    if self.owner is None:
        raise AttributeError("native Cy IR builder handle is detached from its provider")
    return self.owner.builder_not_(self, value, name=name)


setattr(_NativeIRHandle, "not_", _builder_not)


def native_ir_builder_probe_report() -> dict[str, object]:
    """Return a small native LLVM C++ IRBuilder capability report."""

    try:
        lljit = load_lljit()
        probe_ir = lljit.cy_ir_builder_probe()
    except Exception as exc:  # pragma: no cover - exact native loader failure is platform-dependent.
        return {
            "available": False,
            "ok": False,
            "message": f"{type(exc).__name__}: {exc}",
        }
    return {
        "available": True,
        "ok": "define i64 @main()" in probe_ir and "ret i64 42" in probe_ir,
        "message": "native C++ LLVM IRBuilder probe succeeded",
        "module_ir_bytes": len(probe_ir.encode("utf-8")),
    }


class NativeIRProviderSkeleton(IRBackendProvider):
    """Incremental native producer provider backed by C++ LLVM handles."""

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
        self._handles: list[_NativeIRHandle] = []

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
        constant: object = _UNKNOWN_CONSTANT_VALUE,
    ):
        self._require_open()
        value = ptr.value if isinstance(ptr, ctypes.c_void_p) else int(ptr)
        if not value:
            raise RuntimeError(f"native Cy IR {kind} creation returned null without an error")
        handle = _NativeIRHandle(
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
        constant: object = _UNKNOWN_CONSTANT_VALUE,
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
            raise RuntimeError(self._take_error_message(error))
        return self._track(ptr, "type", self._type_class_names(ptr))

    def _type_elements(self, typ):
        count = self._take_u64_result(
            self._native.lljit_cy_ir_type_element_count(ctypes.c_void_p(typ.ptr))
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

    def is_backend_instance(self, value, class_name: str) -> bool:
        if not isinstance(value, _NativeIRHandle):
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
        self._require_open()
        error = self._error_out()
        ptr = self._native.lljit_cy_ir_module_get_global(
            ctypes.c_void_p(module.ptr),
            str(name).encode("utf-8"),
            ctypes.byref(error),
        )
        if error:
            raise RuntimeError(self._take_error_message(error))
        return self._track(ptr, "value", self._value_class_names(ptr))

    def find_global(self, module, name: str):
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
        return self._track(ptr, "value", self._value_class_names(ptr))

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

    def catch_clause(self, value):
        return _NativeIRCatchClause(value)

    def function(self, module, function_type, name: str):
        return self._call_handle(
            self._native.lljit_cy_ir_function_create,
            ctypes.c_void_p(module.ptr),
            ctypes.c_void_p(function_type.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Function", "Value"),
        )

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

    def function_set_personality(self, function, personality) -> None:
        self._call_status(
            self._native.lljit_cy_ir_function_set_personality,
            ctypes.c_void_p(function.ptr),
            ctypes.c_void_p(personality.ptr),
        )

    def function_add_attribute(self, function, attribute: str) -> None:
        self._call_status(
            self._native.lljit_cy_ir_function_add_attribute,
            ctypes.c_void_p(function.ptr),
            str(attribute).encode("utf-8"),
        )

    def global_variable(self, module, typ, name: str):
        return self._call_handle(
            self._native.lljit_cy_ir_global_variable_create,
            ctypes.c_void_p(module.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("GlobalVariable", "Value"),
        )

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

    def append_basic_block(self, function, name: str):
        return self._call_handle(
            self._native.lljit_cy_ir_append_basic_block,
            ctypes.c_void_p(function.ptr),
            str(name).encode("utf-8"),
            kind="block",
            class_names=("BasicBlock",),
        )

    def block_is_terminated(self, block) -> bool:
        return bool(self._take_u64_result(self._native.lljit_cy_ir_block_is_terminated(ctypes.c_void_p(block.ptr))))

    def block_is_empty(self, block) -> bool:
        return bool(self._take_u64_result(self._native.lljit_cy_ir_block_is_empty(ctypes.c_void_p(block.ptr))))

    def block_name(self, block) -> str:
        self._require_open()
        return self._take_string_result(self._native.lljit_cy_ir_block_name(ctypes.c_void_p(block.ptr)))

    def builder_at(self, block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_at,
            ctypes.c_void_p(block.ptr),
            kind="builder",
            class_names=("IRBuilder",),
        )

    def builder_position_at_end(self, builder, block) -> None:
        self._call_status(
            self._native.lljit_cy_ir_builder_position_at_end,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(block.ptr),
        )

    def builder_current_block(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_current_block,
            ctypes.c_void_p(builder.ptr),
            kind="block",
            class_names=("BasicBlock",),
        )

    def builder_current_function(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_current_function,
            ctypes.c_void_p(builder.ptr),
            kind="value",
            class_names=("Function", "Value"),
        )

    def builder_return(self, builder, value):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_return,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_return_void(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_return_void,
            ctypes.c_void_p(builder.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_unreachable(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_unreachable,
            ctypes.c_void_p(builder.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_branch(self, builder, target_block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_branch,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(target_block.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_conditional_branch(self, builder, condition, true_block, false_block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_conditional_branch,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(condition.ptr),
            ctypes.c_void_p(true_block.ptr),
            ctypes.c_void_p(false_block.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_switch(self, builder, value, default_block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_switch,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(default_block.ptr),
            kind="value",
            class_names=("SwitchInst", "Instruction", "Value"),
            supports_add_case=True,
        )

    def builder_alloca(self, builder, typ, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_alloca,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_load(self, builder, ptr, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_load,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(ptr.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_store(self, builder, value, ptr):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_store,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(ptr.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_bitcast(self, builder, value, target_type, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_bitcast,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(target_type.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_gep(self, builder, value, indices, name: str = ""):
        index_values = tuple(indices)
        array = None
        if index_values:
            array_type = ctypes.c_void_p * len(index_values)
            array = array_type(*(ctypes.c_void_p(index.ptr) for index in index_values))
        return self._call_handle(
            self._native.lljit_cy_ir_builder_gep,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            array,
            len(index_values),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_extract_value(self, builder, aggregate, index, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_extract_value,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(aggregate.ptr),
            int(index),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_insert_value(self, builder, aggregate, value, index, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_insert_value,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(aggregate.ptr),
            ctypes.c_void_p(value.ptr),
            int(index),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def _builder_binary(self, native_function, builder, lhs, rhs, name: str = ""):
        return self._call_handle(
            native_function,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_add(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_add, builder, lhs, rhs, name)

    def builder_sub(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_sub, builder, lhs, rhs, name)

    def builder_mul(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_mul, builder, lhs, rhs, name)

    def builder_fadd(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fadd, builder, lhs, rhs, name)

    def builder_fsub(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fsub, builder, lhs, rhs, name)

    def builder_fmul(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fmul, builder, lhs, rhs, name)

    def builder_fdiv(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_fdiv, builder, lhs, rhs, name)

    def builder_sdiv(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_sdiv, builder, lhs, rhs, name)

    def builder_udiv(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_udiv, builder, lhs, rhs, name)

    def builder_srem(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_srem, builder, lhs, rhs, name)

    def builder_urem(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_urem, builder, lhs, rhs, name)

    def builder_and_(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_and, builder, lhs, rhs, name)

    def builder_or_(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_or, builder, lhs, rhs, name)

    def builder_xor(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_xor, builder, lhs, rhs, name)

    def builder_shl(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_shl, builder, lhs, rhs, name)

    def builder_lshr(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_lshr, builder, lhs, rhs, name)

    def builder_ashr(self, builder, lhs, rhs, name: str = ""):
        return self._builder_binary(self._native.lljit_cy_ir_builder_ashr, builder, lhs, rhs, name)

    def builder_not_(self, builder, value, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_not,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_icmp_signed(self, builder, op: str, lhs, rhs, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_icmp_signed,
            ctypes.c_void_p(builder.ptr),
            str(op).encode("utf-8"),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_icmp_unsigned(self, builder, op: str, lhs, rhs, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_icmp_unsigned,
            ctypes.c_void_p(builder.ptr),
            str(op).encode("utf-8"),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_fcmp_ordered(self, builder, op: str, lhs, rhs, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_fcmp_ordered,
            ctypes.c_void_p(builder.ptr),
            str(op).encode("utf-8"),
            ctypes.c_void_p(lhs.ptr),
            ctypes.c_void_p(rhs.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def _builder_cast(self, native_function, builder, value, target_type, name: str = ""):
        return self._call_handle(
            native_function,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(target_type.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_inttoptr(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_inttoptr, builder, value, target_type, name)

    def builder_ptrtoint(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_ptrtoint, builder, value, target_type, name)

    def builder_zext(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_zext, builder, value, target_type, name)

    def builder_sext(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_sext, builder, value, target_type, name)

    def builder_trunc(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_trunc, builder, value, target_type, name)

    def builder_sitofp(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_sitofp, builder, value, target_type, name)

    def builder_uitofp(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_uitofp, builder, value, target_type, name)

    def builder_fptrunc(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_fptrunc, builder, value, target_type, name)

    def builder_fpext(self, builder, value, target_type, name: str = ""):
        return self._builder_cast(self._native.lljit_cy_ir_builder_fpext, builder, value, target_type, name)

    def builder_select(self, builder, condition, true_value, false_value, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_select,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(condition.ptr),
            ctypes.c_void_p(true_value.ptr),
            ctypes.c_void_p(false_value.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_phi(self, builder, typ, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_phi,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("PHINode", "Instruction", "Value"),
            supports_add_incoming=True,
        )

    def _phi_add_incoming(self, phi, value, block) -> None:
        self._call_status(
            self._native.lljit_cy_ir_phi_add_incoming,
            ctypes.c_void_p(phi.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(block.ptr),
        )

    def _landingpad_add_clause(self, landingpad, clause) -> None:
        if not isinstance(clause, _NativeIRCatchClause):
            raise TypeError("native landingpad.add_clause expects a native catch_clause value")
        self._call_status(
            self._native.lljit_cy_ir_landingpad_add_catch_clause,
            ctypes.c_void_p(landingpad.ptr),
            ctypes.c_void_p(clause.value.ptr),
        )

    def _switch_add_case(self, switch, value, block) -> None:
        self._call_status(
            self._native.lljit_cy_ir_switch_add_case,
            ctypes.c_void_p(switch.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(block.ptr),
        )

    def builder_call(self, builder, function, args, name: str = ""):
        arg_values = tuple(args)
        array = None
        if arg_values:
            array_type = ctypes.c_void_p * len(arg_values)
            array = array_type(*(ctypes.c_void_p(arg.ptr) for arg in arg_values))
        return self._call_handle(
            self._native.lljit_cy_ir_builder_call,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(function.ptr),
            array,
            len(arg_values),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_invoke(self, builder, function, args, normal_block, unwind_block, name: str = ""):
        arg_values = tuple(args)
        array = None
        if arg_values:
            array_type = ctypes.c_void_p * len(arg_values)
            array = array_type(*(ctypes.c_void_p(arg.ptr) for arg in arg_values))
        return self._call_handle(
            self._native.lljit_cy_ir_builder_invoke,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(function.ptr),
            array,
            len(arg_values),
            ctypes.c_void_p(normal_block.ptr),
            ctypes.c_void_p(unwind_block.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_landingpad(self, builder, typ, name: str = "", cleanup: bool = False):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_landingpad,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            1 if cleanup else 0,
            kind="value",
            class_names=("LandingPadInst", "Instruction", "Value"),
            supports_add_clause=True,
        )

    def builder_resume(self, builder, value):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_resume,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def __getattribute__(self, name: str):
        if name in IR_BACKEND_PROVIDER_MIGRATION_TARGETS and name not in _IMPLEMENTED_METHODS:
            return object.__getattribute__(self, "_unimplemented_method")(name)
        return object.__getattribute__(self, name)

    def _unimplemented_method(self, name: str):
        if name not in IR_BACKEND_PROVIDER_MIGRATION_TARGETS:
            raise AttributeError(name)

        def _unimplemented(*_args, **_kwargs):
            target = IR_BACKEND_PROVIDER_MIGRATION_TARGETS[name]
            raise NativeIRProviderNotImplementedError(
                f"native/C++ producer method {name!r} is not implemented yet; "
                f"planned LLVM C++ target: {target}"
            )

        return _unimplemented


def create_default_ir_backend_provider() -> NativeIRProviderSkeleton:
    """Return the native provider skeleton used by the registry cutover point."""

    return NativeIRProviderSkeleton()


def native_ir_provider_capabilities() -> dict[str, object]:
    """Return the current native producer capability report."""

    provider = NativeIRProviderSkeleton()
    try:
        probe_report = provider.probe_report()
        missing_methods = sorted(set(IR_BACKEND_PROVIDER_MIGRATION_TARGETS) - set(_IMPLEMENTED_METHODS))
        available = bool(probe_report.get("available") and probe_report.get("ok") and not missing_methods)
        if available:
            message = "native/C++ producer provider implements the current Python provider contract"
        elif missing_methods:
            message = "native/C++ producer provider skeleton is available; IR construction methods are incomplete"
        else:
            message = "native/C++ producer provider skeleton is available but probe failed"
    finally:
        provider.close()
    return {
        "available": available,
        "backend": "native",
        "cache_key": provider.cache_key(),
        "native_replacement": available,
        "native_cpp_ir_builder_probe": probe_report,
        "missing": ["native_ir_provider_methods"] if missing_methods else [],
        "implemented_method_count": len(_IMPLEMENTED_METHODS),
        "contract_method_count": len(IR_BACKEND_PROVIDER_MIGRATION_TARGETS),
        "message": message,
    }
