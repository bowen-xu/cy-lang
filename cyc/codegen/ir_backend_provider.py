"""Provider contract for LLVM IR object construction during Python codegen."""

from __future__ import annotations

from types import MappingProxyType
from typing import Protocol, runtime_checkable


@runtime_checkable
class IRBackendProvider(Protocol):
    """Provider contract for the transitional Python IR factory boundary."""

    def is_backend_instance(self, value, class_name: str) -> bool: ...

    def int_type(self, bits: int): ...

    def float_type(self): ...

    def double_type(self): ...

    def void_type(self): ...

    def pointer_type(self, typ): ...

    def array_type(self, element_type, count: int): ...

    def literal_struct_type(self, element_types): ...

    def function_type(self, ret_type, arg_types=()): ...

    def module(self, name: str): ...

    def function(self, module, function_type, name: str): ...

    def global_variable(self, module, typ, name: str): ...

    def builder_at(self, block): ...

    def constant(self, typ, value): ...

    def catch_clause(self, value): ...


IR_BACKEND_PROVIDER_MIGRATION_TARGETS = MappingProxyType({
    "array_type": "llvm::ArrayType::get(element_type, count)",
    "builder_at": "llvm::IRBuilder<> builder(block)",
    "catch_clause": "llvm::IRBuilder<> landingpad catch clause construction",
    "constant": "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / llvm::ConstantAggregate",
    "double_type": "llvm::Type::getDoubleTy(context)",
    "float_type": "llvm::Type::getFloatTy(context)",
    "function": "llvm::Function::Create(function_type, linkage, name, module)",
    "function_type": "llvm::FunctionType::get(return_type, arg_types, is_var_arg)",
    "global_variable": "new llvm::GlobalVariable(module, type, is_constant, linkage, initializer, name)",
    "int_type": "llvm::IntegerType::get(context, bits)",
    "is_backend_instance": "llvm::isa<> / llvm::dyn_cast<> checks at C++ lowering boundaries",
    "literal_struct_type": "llvm::StructType::get(context, element_types)",
    "module": "std::make_unique<llvm::Module>(name, context)",
    "pointer_type": "llvm::PointerType::get(pointee_or_context, address_space)",
    "void_type": "llvm::Type::getVoidTy(context)",
})


IR_BACKEND_PROVIDER_MIGRATION_GROUPS = MappingProxyType({
    "array_type": "type",
    "builder_at": "builder",
    "catch_clause": "eh",
    "constant": "constant",
    "double_type": "type",
    "float_type": "type",
    "function": "module_function",
    "function_type": "type",
    "global_variable": "module_function",
    "int_type": "type",
    "is_backend_instance": "type",
    "literal_struct_type": "type",
    "module": "module_function",
    "pointer_type": "type",
    "void_type": "type",
})
