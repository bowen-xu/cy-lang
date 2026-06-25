"""Temporary LLVM IR builder shim for Python codegen.

This module is a compatibility boundary, not a new public IR builder. It keeps
the legacy factory names available without loading the llvmlite-backed provider
until one of those factories is actually called. The final C++ compiler should
use LLVM's native C++ IRBuilder directly.
"""

from __future__ import annotations

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.ir_migration_manifest import (
    IR_BUILDER_LEGACY_EXPORTS,
    IR_BUILDER_MIGRATION_GROUPS,
    IR_BUILDER_MIGRATION_TARGETS,
)


_LEGACY_PROVIDER: IRBackendProvider | None = None

__all__ = list(IR_BUILDER_LEGACY_EXPORTS)


def __dir__() -> list[str]:
    return sorted(__all__)


def _legacy_provider() -> IRBackendProvider:
    global _LEGACY_PROVIDER
    provider = _LEGACY_PROVIDER
    if provider is None:
        from cyc.codegen.ir_backend_registry import create_default_ir_backend_provider

        provider = create_default_ir_backend_provider()
        _LEGACY_PROVIDER = provider
    return provider


def create_int_type(bits: int):
    return _legacy_provider().int_type(bits)


def create_float_type():
    return _legacy_provider().float_type()


def create_double_type():
    return _legacy_provider().double_type()


def create_void_type():
    return _legacy_provider().void_type()


def create_pointer_type(typ):
    return _legacy_provider().pointer_type(typ)


def create_array_type(element_type, count: int):
    return _legacy_provider().array_type(element_type, count)


def create_literal_struct_type(element_types):
    return _legacy_provider().literal_struct_type(element_types)


def create_function_type(ret_type, arg_types=()):
    return _legacy_provider().function_type(ret_type, arg_types)


def create_module(name: str):
    return _legacy_provider().module(name)


def create_function(module, function_type, name: str):
    return _legacy_provider().function(module, function_type, name)


def create_global_variable(module, typ, name: str):
    return _legacy_provider().global_variable(module, typ, name)


def create_ir_builder_at(block):
    return _legacy_provider().builder_at(block)


def create_constant(typ, value):
    return _legacy_provider().constant(typ, value)
