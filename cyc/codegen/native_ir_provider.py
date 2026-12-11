"""Native/C++ LLVM IR producer provider boundary used by Cy codegen.

This module composes only the native producer capabilities Cy currently requires,
without exposing a generic Python LLVM IRBuilder clone. All handles and the LLVM
context are owned by the same provider instance.
"""

from __future__ import annotations

from cyc.codegen.ir_backend_provider import IR_BACKEND_PROVIDER_MIGRATION_TARGETS
from cyc.codegen.native_ir_provider_arithmetic_and_casts import (
    NativeIRProviderArithmeticAndCastsMixin,
)
from cyc.codegen.native_ir_provider_calls_and_eh import (
    NativeIRProviderCallsAndEHMixin,
)
from cyc.codegen.native_ir_provider_control_flow import NativeIRProviderControlFlowMixin
from cyc.codegen.native_ir_provider_debug_info import NativeIRProviderDebugInfoMixin
from cyc.codegen.native_ir_provider_functions_and_globals import (
    NativeIRProviderFunctionsAndGlobalsMixin,
)
from cyc.codegen.native_ir_provider_handles import (
    NativeIRProviderNotImplementedError,
)
from cyc.codegen.native_ir_provider_memory_and_aggregates import (
    NativeIRProviderMemoryAndAggregatesMixin,
)
from cyc.codegen.native_ir_provider_probe import native_ir_builder_probe_report
from cyc.codegen.native_ir_provider_runtime import NativeIRProviderRuntimeMixin
from cyc.codegen.native_ir_provider_types_modules_constants import (
    NativeIRProviderTypesModulesConstantsMixin,
)

__all__: list[str] = [
    "NativeIRProviderNotImplementedError",
    "NativeIRProviderSkeleton",
    "create_default_ir_backend_provider",
    "native_ir_builder_probe_report",
    "native_ir_provider_capabilities",
]

_IMPLEMENTED_METHODS: frozenset[str] = frozenset(
    {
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
        "debug_builder_create",
        "debug_builder_finalize",
        "debug_default_file",
        "debug_file",
        "debug_basic_type",
        "debug_pointer_type",
        "debug_array_type",
        "debug_struct_type",
        "debug_function",
        "builder_set_debug_location",
        "builder_clear_debug_location",
        "debug_declare_local",
    }
)


class NativeIRProviderSkeleton(
    NativeIRProviderRuntimeMixin,
    NativeIRProviderTypesModulesConstantsMixin,
    NativeIRProviderFunctionsAndGlobalsMixin,
    NativeIRProviderControlFlowMixin,
    NativeIRProviderMemoryAndAggregatesMixin,
    NativeIRProviderArithmeticAndCastsMixin,
    NativeIRProviderCallsAndEHMixin,
    NativeIRProviderDebugInfoMixin,
):
    """Compose native IR handle, type, builder, call, EH, and DWARF debug metadata capabilities."""


def create_default_ir_backend_provider() -> NativeIRProviderSkeleton:
    """Create the default native IR provider used by the registry."""

    return NativeIRProviderSkeleton()


def native_ir_provider_capabilities() -> dict[str, object]:
    """Return the capability report for the current native producer."""

    # Fetching the probe at the capability boundary avoids stale cached results across provider slices
    # and lets callers reliably swap the probe to test both available and failure paths.
    provider = NativeIRProviderSkeleton(probe_report=native_ir_builder_probe_report())
    try:
        probe_report = provider.probe_report()
        missing_methods = sorted(
            set(IR_BACKEND_PROVIDER_MIGRATION_TARGETS) - set(_IMPLEMENTED_METHODS)
        )
        available = bool(
            probe_report.get("available")
            and probe_report.get("ok")
            and not missing_methods
        )
        if available:
            message = "native/C++ producer provider implements the current Python provider contract"
        elif missing_methods:
            message = (
                "native/C++ producer provider skeleton is available; "
                "IR construction methods are incomplete"
            )
        else:
            message = (
                "native/C++ producer provider skeleton is available but probe failed"
            )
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
