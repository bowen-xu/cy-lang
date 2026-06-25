"""Tooling-only LLVM IR construction helpers.

Migration and diagnostic tools should not keep the production-facing
``cyc.codegen.ir`` shim alive. These helpers expose the small fixture surface
those tools need through the transitional provider contract.
"""

from __future__ import annotations

from cyc.codegen.llvmlite_ir_provider import LLVMLiteIRBackendProvider


_PROVIDER = LLVMLiteIRBackendProvider()


def create_int_type(bits: int):
    return _PROVIDER.int_type(bits)


def create_void_type():
    return _PROVIDER.void_type()


def create_pointer_type(typ):
    return _PROVIDER.pointer_type(typ)


def create_function_type(ret_type, arg_types=()):
    return _PROVIDER.function_type(ret_type, arg_types)


def create_function(module, function_type, name: str):
    return _PROVIDER.function(module, function_type, name)


def create_ir_builder_at(block):
    return _PROVIDER.builder_at(block)


def create_constant(typ, value):
    return _PROVIDER.constant(typ, value)
