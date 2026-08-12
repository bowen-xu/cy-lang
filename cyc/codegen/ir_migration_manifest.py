"""Source-only migration metadata for the legacy Python IR shim.

This module must stay free of ``llvmlite`` and codegen provider imports. It is
read by audit/status tooling and by the temporary ``cyc.codegen.ir`` facade, but
it is not itself an IR construction API.
"""

from __future__ import annotations

from types import MappingProxyType

__all__: list[str] = [
    "IR_BUILDER_LEGACY_EXPORTS",
    "IR_BUILDER_MIGRATION_GROUPS",
    "IR_BUILDER_MIGRATION_TARGETS",
]


IR_BUILDER_LEGACY_EXPORTS = (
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
)


IR_BUILDER_MIGRATION_TARGETS = MappingProxyType(
    {
        "create_array_type": "llvm::ArrayType::get(element_type, count)",
        "create_constant": (
            "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / "
            "llvm::ConstantAggregate"
        ),
        "create_double_type": "llvm::Type::getDoubleTy(context)",
        "create_float_type": "llvm::Type::getFloatTy(context)",
        "create_function": "llvm::Function::Create(function_type, linkage, name, module)",
        "create_function_type": "llvm::FunctionType::get(return_type, arg_types, is_var_arg)",
        "create_global_variable": (
            "new llvm::GlobalVariable(module, type, is_constant, linkage, "
            "initializer, name)"
        ),
        "create_int_type": "llvm::IntegerType::get(context, bits)",
        "create_ir_builder_at": "llvm::IRBuilder<> builder(block)",
        "create_literal_struct_type": "llvm::StructType::get(context, element_types)",
        "create_module": "std::make_unique<llvm::Module>(name, context)",
        "create_pointer_type": "llvm::PointerType::get(pointee_or_context, address_space)",
        "create_void_type": "llvm::Type::getVoidTy(context)",
    }
)


IR_BUILDER_MIGRATION_GROUPS = MappingProxyType(
    {
        "create_array_type": "type",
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
    }
)
