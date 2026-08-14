"""Tooling-only LLVM IR construction helpers.

Migration and diagnostic tools should not keep the production-facing
``cyc.codegen.ir`` shim alive. These helpers expose the small fixture surface
those tools need directly through llvmlite test/tooling objects.
"""

from __future__ import annotations

import llvmlite.ir as _ir

__all__: list[str] = [
    "create_constant",
    "create_function",
    "create_function_type",
    "create_int_type",
    "create_ir_builder_at",
    "create_pointer_type",
    "create_void_type",
]


def create_int_type(bits: int):
    return _ir.IntType(int(bits))


def create_void_type():
    return _ir.VoidType()


def create_pointer_type(typ):
    return _ir.PointerType(typ)


def create_function_type(ret_type, arg_types=()):
    return _ir.FunctionType(ret_type, list(arg_types))


def create_function(module, function_type, name: str):
    return _ir.Function(module, function_type, name)


def create_ir_builder_at(block):
    return _ir.IRBuilder(block)


def create_constant(typ, value):
    return _ir.Constant(typ, value)
