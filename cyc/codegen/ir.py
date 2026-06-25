"""Temporary LLVM IR builder shim for Python codegen.

This module is the only producer-side place that should import
``llvmlite.ir`` while the compiler is still Python-based. It is intentionally a
compatibility boundary, not a new public IR builder. The final C++ compiler
should use LLVM's native C++ IRBuilder directly.
"""

from __future__ import annotations

from types import MappingProxyType

import llvmlite.ir as _llvmlite_ir


_AllocaInstr = _llvmlite_ir.AllocaInstr
ArrayType = _llvmlite_ir.ArrayType
_CatchClause = _llvmlite_ir.CatchClause
Constant = _llvmlite_ir.Constant
DoubleType = _llvmlite_ir.DoubleType
FloatType = _llvmlite_ir.FloatType
Function = _llvmlite_ir.Function
FunctionType = _llvmlite_ir.FunctionType
GlobalVariable = _llvmlite_ir.GlobalVariable
IRBuilder = _llvmlite_ir.IRBuilder
IntType = _llvmlite_ir.IntType
LiteralStructType = _llvmlite_ir.LiteralStructType
Module = _llvmlite_ir.Module
PointerType = _llvmlite_ir.PointerType
_Type = _llvmlite_ir.Type
_Value = _llvmlite_ir.Value
VoidType = _llvmlite_ir.VoidType

_BACKEND_CLASSES = MappingProxyType({
    "AllocaInstr": _AllocaInstr,
    "ArrayType": ArrayType,
    "Constant": Constant,
    "DoubleType": DoubleType,
    "FloatType": FloatType,
    "Function": Function,
    "FunctionType": FunctionType,
    "GlobalVariable": GlobalVariable,
    "IntType": IntType,
    "LiteralStructType": LiteralStructType,
    "PointerType": PointerType,
    "Type": _Type,
    "Value": _Value,
})


__all__ = [
    "ArrayType",
    "Constant",
    "DoubleType",
    "FloatType",
    "Function",
    "FunctionType",
    "GlobalVariable",
    "IRBuilder",
    "IntType",
    "LiteralStructType",
    "Module",
    "PointerType",
    "VoidType",
    "backend_classes",
    "create_array_type",
    "create_catch_clause",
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


IR_BUILDER_MIGRATION_TARGETS = MappingProxyType({
    "ArrayType": "llvm::ArrayType",
    "Constant": "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / llvm::ConstantAggregate",
    "DoubleType": "llvm::Type::getDoubleTy(context)",
    "FloatType": "llvm::Type::getFloatTy(context)",
    "Function": "llvm::Function",
    "FunctionType": "llvm::FunctionType",
    "GlobalVariable": "llvm::GlobalVariable",
    "IRBuilder": "llvm::IRBuilder<>",
    "IntType": "llvm::IntegerType::get(context, bits)",
    "LiteralStructType": "llvm::StructType",
    "Module": "llvm::Module",
    "PointerType": "llvm::PointerType",
    "VoidType": "llvm::Type::getVoidTy(context)",
    "backend_classes": "centralized llvm::isa<> / llvm::dyn_cast<> class dispatch table",
    "create_array_type": "llvm::ArrayType::get(element_type, count)",
    "create_catch_clause": "llvm::IRBuilder<> landingpad catch clause construction",
    "create_constant": "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / llvm::ConstantAggregate",
    "create_double_type": "llvm::Type::getDoubleTy(context)",
    "create_float_type": "llvm::Type::getFloatTy(context)",
    "create_function": "llvm::Function::Create(function_type, linkage, name, module)",
    "create_function_type": "llvm::FunctionType::get(return_type, arg_types, is_var_arg)",
    "create_global_variable": "new llvm::GlobalVariable(module, type, is_constant, linkage, initializer, name)",
    "create_int_type": "llvm::IntegerType::get(context, bits)",
    "create_ir_builder_at": "llvm::IRBuilder<> builder(block)",
    "create_literal_struct_type": "llvm::StructType::get(context, element_types)",
    "create_module": "std::make_unique<llvm::Module>(name, context)",
    "create_pointer_type": "llvm::PointerType::get(pointee_or_context, address_space)",
    "create_void_type": "llvm::Type::getVoidTy(context)",
})


IR_BUILDER_MIGRATION_GROUPS = MappingProxyType({
    "ArrayType": "type",
    "Constant": "constant",
    "DoubleType": "type",
    "FloatType": "type",
    "Function": "module_function",
    "FunctionType": "type",
    "GlobalVariable": "module_function",
    "IRBuilder": "builder",
    "IntType": "type",
    "LiteralStructType": "type",
    "Module": "module_function",
    "PointerType": "type",
    "VoidType": "type",
    "backend_classes": "type",
    "create_array_type": "type",
    "create_catch_clause": "eh",
    "create_constant": "constant",
    "create_double_type": "type",
    "create_float_type": "type",
    "create_function": "module_function",
    "create_function_type": "type",
    "create_global_variable": "module_function",
    "create_int_type": "type",
    "create_ir_builder_at": "builder",
    "create_literal_struct_type": "type",
    "create_module": "module_function",
    "create_pointer_type": "type",
    "create_void_type": "type",
})


def __dir__() -> list[str]:
    return sorted(__all__)


def backend_classes():
    """Return the raw backend classes used by transitional type predicates."""

    return _BACKEND_CLASSES


def create_int_type(bits: int):
    return IntType(int(bits))


def create_float_type():
    return FloatType()


def create_double_type():
    return DoubleType()


def create_void_type():
    return VoidType()


def create_pointer_type(typ):
    return PointerType(typ)


def create_array_type(element_type, count: int):
    return ArrayType(element_type, int(count))


def create_literal_struct_type(element_types):
    return LiteralStructType(list(element_types))


def create_function_type(ret_type, arg_types=()):
    return FunctionType(ret_type, list(arg_types))


def create_module(name: str):
    return Module(name=name)


def create_function(module, function_type, name: str):
    return Function(module, function_type, name)


def create_global_variable(module, typ, name: str):
    return GlobalVariable(module, typ, name=name)


def create_ir_builder_at(block):
    return IRBuilder(block)


def create_constant(typ, value):
    return Constant(typ, value)


def create_catch_clause(value):
    return _CatchClause(value)
