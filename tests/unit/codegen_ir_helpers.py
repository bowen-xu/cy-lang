"""Test-only LLVM IR construction helpers.

Production codegen must not depend on ``cyc.codegen.ir``. These helpers keep
unit-test fixtures readable without keeping a production llvmlite-backed
provider alive.
"""

from __future__ import annotations

import llvmlite.ir as _ir


def create_int_type(bits: int):
    return _ir.IntType(int(bits))


def create_float_type():
    return _ir.FloatType()


def create_double_type():
    return _ir.DoubleType()


def create_void_type():
    return _ir.VoidType()


def create_pointer_type(typ):
    return _ir.PointerType(typ)


def create_array_type(element_type, count: int):
    return _ir.ArrayType(element_type, int(count))


def create_literal_struct_type(element_types):
    return _ir.LiteralStructType(list(element_types))


def create_function_type(ret_type, arg_types=()):
    return _ir.FunctionType(ret_type, list(arg_types))


def create_module(name: str):
    return _ir.Module(name=name)


def create_function(module, function_type, name: str):
    return _ir.Function(module, function_type, name)


def create_global_variable(module, typ, name: str):
    return _ir.GlobalVariable(module, typ, name=name)


def create_ir_builder_at(block):
    return _ir.IRBuilder(block)


def create_constant(typ, value):
    return _ir.Constant(typ, value)
