"""Test-only LLVM IR construction helpers.

Production codegen must not depend on ``cyc.codegen.ir``. These helpers keep
unit-test fixtures readable while exercising the same llvmlite-backed provider
contract used by the transitional Python producer.
"""

from __future__ import annotations

from cyc.codegen.llvmlite_ir_provider import LLVMLiteIRBackendProvider


_PROVIDER = LLVMLiteIRBackendProvider()


def create_int_type(bits: int):
    return _PROVIDER.int_type(bits)


def create_float_type():
    return _PROVIDER.float_type()


def create_double_type():
    return _PROVIDER.double_type()


def create_void_type():
    return _PROVIDER.void_type()


def create_pointer_type(typ):
    return _PROVIDER.pointer_type(typ)


def create_array_type(element_type, count: int):
    return _PROVIDER.array_type(element_type, count)


def create_literal_struct_type(element_types):
    return _PROVIDER.literal_struct_type(element_types)


def create_function_type(ret_type, arg_types=()):
    return _PROVIDER.function_type(ret_type, arg_types)


def create_module(name: str):
    return _PROVIDER.module(name)


def create_function(module, function_type, name: str):
    return _PROVIDER.function(module, function_type, name)


def create_global_variable(module, typ, name: str):
    return _PROVIDER.global_variable(module, typ, name)


def create_ir_builder_at(block):
    return _PROVIDER.builder_at(block)


def create_constant(typ, value):
    return _PROVIDER.constant(typ, value)
