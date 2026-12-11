"""Temporary LLVM IR builder shim for Python codegen.

This module is a compatibility boundary, not a new public IR builder. It keeps
the legacy factory names available without loading the llvmlite-backed provider
until one of those factories is actually called. The final C++ compiler should
use LLVM's native C++ IRBuilder directly.
"""

from __future__ import annotations

from collections.abc import Sequence

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.ir_migration_manifest import (
    IR_BUILDER_LEGACY_EXPORTS,
    IR_BUILDER_MIGRATION_GROUPS,
    IR_BUILDER_MIGRATION_TARGETS,
)

_legacy_provider_cache: IRBackendProvider | None = None

__all__: list[str] = [
    "IR_BUILDER_LEGACY_EXPORTS",
    "IR_BUILDER_MIGRATION_GROUPS",
    "IR_BUILDER_MIGRATION_TARGETS",
    "create_array_type",
    "create_constant",
    "create_double_type",
    "create_float_type",
    "create_function",
    "create_function_type",
    "create_global_variable",
    "create_int_type",
    "create_ir_builder_at",
    "create_literal_struct_type",
    "create_module",
    "create_pointer_type",
    "create_void_type",
]


def __dir__() -> list[str]:
    return sorted(__all__)


def _legacy_provider() -> IRBackendProvider:
    global _legacy_provider_cache
    provider = _legacy_provider_cache
    if provider is None:
        from cyc.codegen.ir_backend_registry import create_default_ir_backend_provider

        provider = create_default_ir_backend_provider()
        _legacy_provider_cache = provider
    return provider


def create_int_type(bits: int) -> object:
    """Create an LLVM integer type with the specified bit width."""

    return _legacy_provider().int_type(bits)


def create_float_type() -> object:
    """Create an LLVM single-precision floating-point type."""

    return _legacy_provider().float_type()


def create_double_type() -> object:
    """Create an LLVM double-precision floating-point type."""

    return _legacy_provider().double_type()


def create_void_type() -> object:
    """Create an LLVM void type."""

    return _legacy_provider().void_type()


def create_pointer_type(typ: object) -> object:
    """Create an LLVM pointer type pointing to the given type."""

    return _legacy_provider().pointer_type(typ)


def create_array_type(element_type: object, count: int) -> object:
    """Create a fixed-length LLVM array type."""

    return _legacy_provider().array_type(element_type, count)


def create_literal_struct_type(element_types: Sequence[object]) -> object:
    """Create an LLVM literal struct type from the given elements."""

    return _legacy_provider().literal_struct_type(element_types)


def create_function_type(
    ret_type: object,
    arg_types: Sequence[object] = (),
) -> object:
    """Create a non-variadic LLVM function type."""

    return _legacy_provider().function_type(ret_type, arg_types)


def create_module(name: str) -> object:
    """Create an LLVM module."""

    return _legacy_provider().module(name)


def create_function(module: object, function_type: object, name: str) -> object:
    """Create an LLVM function in the module."""

    return _legacy_provider().function(module, function_type, name)


def create_global_variable(module: object, typ: object, name: str) -> object:
    """Create an LLVM global variable in the module."""

    return _legacy_provider().global_variable(module, typ, name)


def create_ir_builder_at(block: object) -> object:
    """Create an IR builder positioned at the specified basic block."""

    return _legacy_provider().builder_at(block)


def create_constant(typ: object, value: object) -> object:
    """Create a constant of the given LLVM type."""

    return _legacy_provider().constant(typ, value)
