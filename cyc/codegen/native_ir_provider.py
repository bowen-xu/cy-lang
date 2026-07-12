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


class _NativeIRMetadataUnavailableError(LookupError):
    """Native handle 有效，但请求的可选类型 metadata 不存在。"""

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
        except _NativeIRMetadataUnavailableError as exc:
            raise AttributeError(
                "native Cy IR type does not carry pointee metadata"
            ) from exc

    @property
    def elements(self):
        if self.owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        try:
            return self.owner._type_elements(self)
        except _NativeIRMetadataUnavailableError as exc:
            raise AttributeError("native Cy IR type does not have elements") from exc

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

from ._native_ir_provider_lifecycle_and_handles_01 import _NativeIrProviderLifecycleAndHandles01
from ._native_ir_provider_types_modules_constants_01 import _NativeIrProviderTypesModulesConstants01
from ._native_ir_provider_functions_and_globals_01 import _NativeIrProviderFunctionsAndGlobals01
from ._native_ir_provider_control_flow_01 import _NativeIrProviderControlFlow01
from ._native_ir_provider_memory_and_aggregates_01 import _NativeIrProviderMemoryAndAggregates01
from ._native_ir_provider_arithmetic_and_casts_01 import _NativeIrProviderArithmeticAndCasts01
from ._native_ir_provider_calls_eh_and_fallback_01 import _NativeIrProviderCallsEhAndFallback01

__all__: list[str] = [
    "NativeIRProviderNotImplementedError",
    "NativeIRProviderSkeleton",
    "create_default_ir_backend_provider",
    "native_ir_builder_probe_report",
    "native_ir_provider_capabilities",
]


class NativeIRProviderSkeleton(
    _NativeIrProviderLifecycleAndHandles01,
    _NativeIrProviderTypesModulesConstants01,
    _NativeIrProviderFunctionsAndGlobals01,
    _NativeIrProviderControlFlow01,
    _NativeIrProviderMemoryAndAggregates01,
    _NativeIrProviderArithmeticAndCasts01,
    _NativeIrProviderCallsEhAndFallback01,
    IRBackendProvider,
):
    """组合 native IR handle、类型、builder、call 与 EH capability。"""

def create_default_ir_backend_provider() -> NativeIRProviderSkeleton:
    """Return the native provider skeleton used by the registry cutover point."""

    return NativeIRProviderSkeleton()

def native_ir_provider_capabilities() -> dict[str, object]:
    """Return the current native producer capability report."""

    # 在 capability 边界获取 probe，既避免 provider 分片缓存过期结果，也让
    # 调用方可以稳定替换 probe 以验证 available / failure 两条路径。
    provider = NativeIRProviderSkeleton(probe_report=native_ir_builder_probe_report())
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
