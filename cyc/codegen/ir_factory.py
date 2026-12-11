"""Compose LLVM IR factory capabilities used by Python codegen."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from cyc.codegen.ir_factory_builder import (
    LLVMIRBuilderFactoryMixin as _LLVMIRBuilderFactoryImplementation,
)
from cyc.codegen.ir_factory_builder_numeric import (
    LLVMIRNumericBuilderFactoryMixin as _LLVMIRNumericBuilderFactoryImplementation,
)
from cyc.codegen.ir_factory_constants import (
    LLVMIRConstantFactoryMixin as _LLVMIRConstantFactoryImplementation,
)
from cyc.codegen.ir_factory_eh import (
    LLVMIREHFactoryMixin as _LLVMIREHFactoryImplementation,
)
from cyc.codegen.ir_factory_modules import (
    LLVMIRModuleFactoryMixin as _LLVMIRModuleFactoryImplementation,
)
from cyc.codegen.ir_factory_types import (
    LLVMIRTypeFactoryMixin as _LLVMIRTypeFactoryImplementation,
)

__all__: list[str] = [
    "IR_FACTORY_METHOD_MIGRATION_GROUPS",
    "IR_FACTORY_METHOD_MIGRATION_TARGETS",
    "LLVMIRBuilderFactoryMixin",
    "LLVMIRConstantFactoryMixin",
    "LLVMIREHFactoryMixin",
    "LLVMIRFactoryMixin",
    "LLVMIRModuleFactoryMixin",
    "LLVMIRTypeFactoryMixin",
]


IR_FACTORY_METHOD_MIGRATION_TARGETS: Mapping[str, str] = MappingProxyType(
    {
        "_array_type": "llvm::ArrayType::get(element_type, count)",
        "_append_basic_block": "llvm::BasicBlock::Create(context, name, function)",
        "_alloca": "llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)",
        "_load": "llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)",
        "_store": "llvm::IRBuilder<>::CreateStore(value, ptr)",
        "_position_at_end": "llvm::IRBuilder<>::SetInsertPoint(block)",
        "_extract_value": "llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)",
        "_insert_value": "llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
        "_select": "llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
        "_phi": "llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)",
        "_call": "llvm::IRBuilder<>::CreateCall(callee, args, name)",
        "_add": "llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)",
        "_sub": "llvm::IRBuilder<>::CreateSub(lhs, rhs, name)",
        "_mul": "llvm::IRBuilder<>::CreateMul(lhs, rhs, name)",
        "_sdiv": "llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)",
        "_udiv": "llvm::IRBuilder<>::CreateUDiv(lhs, rhs, name)",
        "_srem": "llvm::IRBuilder<>::CreateSRem(lhs, rhs, name)",
        "_urem": "llvm::IRBuilder<>::CreateURem(lhs, rhs, name)",
        "_fadd": "llvm::IRBuilder<>::CreateFAdd(lhs, rhs, name)",
        "_fsub": "llvm::IRBuilder<>::CreateFSub(lhs, rhs, name)",
        "_fmul": "llvm::IRBuilder<>::CreateFMul(lhs, rhs, name)",
        "_fdiv": "llvm::IRBuilder<>::CreateFDiv(lhs, rhs, name)",
        "_and_": "llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)",
        "_or_": "llvm::IRBuilder<>::CreateOr(lhs, rhs, name)",
        "_xor": "llvm::IRBuilder<>::CreateXor(lhs, rhs, name)",
        "_shl": "llvm::IRBuilder<>::CreateShl(lhs, rhs, name)",
        "_lshr": "llvm::IRBuilder<>::CreateLShr(lhs, rhs, name)",
        "_ashr": "llvm::IRBuilder<>::CreateAShr(lhs, rhs, name)",
        "_not_": "llvm::IRBuilder<>::CreateNot(value, name)",
        "_icmp_signed": "llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
        "_icmp_unsigned": "llvm::IRBuilder<>::CreateICmp(unsigned_predicate, lhs, rhs, name)",
        "_fcmp_ordered": "llvm::IRBuilder<>::CreateFCmp(ordered_predicate, lhs, rhs, name)",
        "_inttoptr": "llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)",
        "_ptrtoint": "llvm::IRBuilder<>::CreatePtrToInt(value, target_type, name)",
        "_zext": "llvm::IRBuilder<>::CreateZExt(value, target_type, name)",
        "_sext": "llvm::IRBuilder<>::CreateSExt(value, target_type, name)",
        "_trunc": "llvm::IRBuilder<>::CreateTrunc(value, target_type, name)",
        "_sitofp": "llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)",
        "_uitofp": "llvm::IRBuilder<>::CreateUIToFP(value, target_type, name)",
        "_fptrunc": "llvm::IRBuilder<>::CreateFPTrunc(value, target_type, name)",
        "_fpext": "llvm::IRBuilder<>::CreateFPExt(value, target_type, name)",
        "_bitcast_value": "llvm::ConstantExpr::getBitCast(value, target_type)",
        "_catch_clause": "llvm::IRBuilder<> landingpad catch clause construction",
        "_const": "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / llvm::ConstantAggregate",
        "_create_function": "llvm::Function::Create(function_type, linkage, name, module)",
        "_create_function_from_type": (
            "llvm::Function::Create(function_type, linkage, name, module)"
        ),
        "_create_module": "std::make_unique<llvm::Module>(name, context)",
        "_double_type": "llvm::Type::getDoubleTy(context)",
        "_float_type": "llvm::Type::getFloatTy(context)",
        "_fn_ptr_type": "llvm::PointerType::get(function_type, address_space)",
        "_fn_type": "llvm::FunctionType::get(return_type, arg_types, is_var_arg)",
        "_function_type_arg_types": "llvm::FunctionType::params() iteration",
        "_function_type_return_type": "llvm::FunctionType::getReturnType()",
        "_function_add_attribute": "llvm::Function::addFnAttr(attribute)",
        "_function_set_personality": "llvm::Function::setPersonalityFn(personality_function)",
        "_function_args": "llvm::Function::args() iteration",
        "_function_arg_types": "llvm::Function::getFunctionType()->params() iteration",
        "_function_return_type": "llvm::Function::getFunctionType()->getReturnType()",
        "_gep_value": "llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)",
        "_find_global": "llvm::Module::getNamedValue(name)",
        "_get_global": "llvm::Module::getNamedValue(name) with required-symbol error handling",
        "_global_variable": (
            "new llvm::GlobalVariable(module, type, is_constant, linkage, initializer, name)"
        ),
        "_current_block": "llvm::IRBuilder<>::GetInsertBlock()",
        "_current_function": "llvm::IRBuilder<>::GetInsertBlock()->getParent()",
        "_block_is_empty": "llvm::BasicBlock::empty()",
        "_block_is_terminated": "llvm::BasicBlock::getTerminator() != nullptr",
        "_block_name": "llvm::BasicBlock::getName()",
        "_branch": "llvm::IRBuilder<>::CreateBr(target_block)",
        "_cbranch": "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
        "_ret": "llvm::IRBuilder<>::CreateRet(value)",
        "_ret_void": "llvm::IRBuilder<>::CreateRetVoid()",
        "_unreachable": "llvm::IRBuilder<>::CreateUnreachable()",
        "_invoke": (
            "llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)"
        ),
        "_landingpad": "llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
        "_resume": "llvm::IRBuilder<>::CreateResume(value)",
        "_switch": "llvm::IRBuilder<>::CreateSwitch(value, default_block)",
        "_bitcast": "llvm::IRBuilder<>::CreateBitCast(value, target_type, name)",
        "_gep": "llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)",
        "_get_ir_backend": (
            "C++ producer dependency injection boundary / context-owned "
            "LLVM IR construction backend"
        ),
        "_int_type": "llvm::IntegerType::get(context, bits)",
        "_ir_builder_at": "llvm::IRBuilder<> builder(block)",
        "_is_backend_instance": "llvm::isa<> / llvm::dyn_cast<> checks at C++ lowering boundaries",
        "_module_ir": "llvm::Module::print(raw_string_ostream)",
        "_ptr_to": "llvm::PointerType::get(pointee_or_context, address_space)",
        "_set_global_constant": "llvm::GlobalVariable::setConstant(is_constant)",
        "_set_initializer": "llvm::GlobalVariable::setInitializer(initializer)",
        "_set_linkage": "llvm::GlobalValue::setLinkage(linkage)",
        "_set_module_triple": "llvm::Module::setTargetTriple(triple)",
        "_struct_type": "llvm::StructType::get(context, element_types)",
        "_void_type": "llvm::Type::getVoidTy(context)",
    }
)


IR_FACTORY_METHOD_MIGRATION_GROUPS: Mapping[str, str] = MappingProxyType(
    {
        "_array_type": "type",
        "_append_basic_block": "builder",
        "_alloca": "builder",
        "_load": "builder",
        "_store": "builder",
        "_position_at_end": "builder",
        "_extract_value": "builder",
        "_insert_value": "builder",
        "_select": "builder",
        "_phi": "builder",
        "_call": "builder",
        "_add": "builder",
        "_sub": "builder",
        "_mul": "builder",
        "_sdiv": "builder",
        "_udiv": "builder",
        "_srem": "builder",
        "_urem": "builder",
        "_fadd": "builder",
        "_fsub": "builder",
        "_fmul": "builder",
        "_fdiv": "builder",
        "_and_": "builder",
        "_or_": "builder",
        "_xor": "builder",
        "_shl": "builder",
        "_lshr": "builder",
        "_ashr": "builder",
        "_not_": "builder",
        "_icmp_signed": "builder",
        "_icmp_unsigned": "builder",
        "_fcmp_ordered": "builder",
        "_inttoptr": "builder",
        "_ptrtoint": "builder",
        "_zext": "builder",
        "_sext": "builder",
        "_trunc": "builder",
        "_sitofp": "builder",
        "_uitofp": "builder",
        "_fptrunc": "builder",
        "_fpext": "builder",
        "_bitcast_value": "constant",
        "_catch_clause": "eh",
        "_const": "constant",
        "_create_function": "module_function",
        "_create_function_from_type": "module_function",
        "_create_module": "module_function",
        "_double_type": "type",
        "_float_type": "type",
        "_fn_ptr_type": "type",
        "_fn_type": "type",
        "_function_type_arg_types": "type",
        "_function_type_return_type": "type",
        "_function_add_attribute": "module_function",
        "_function_set_personality": "module_function",
        "_function_args": "module_function",
        "_function_arg_types": "module_function",
        "_function_return_type": "module_function",
        "_gep_value": "constant",
        "_find_global": "module_function",
        "_get_global": "module_function",
        "_global_variable": "module_function",
        "_current_block": "builder",
        "_current_function": "builder",
        "_block_is_empty": "builder",
        "_block_is_terminated": "builder",
        "_block_name": "builder",
        "_branch": "builder",
        "_cbranch": "builder",
        "_ret": "builder",
        "_ret_void": "builder",
        "_unreachable": "builder",
        "_invoke": "builder",
        "_landingpad": "builder",
        "_resume": "builder",
        "_switch": "builder",
        "_bitcast": "builder",
        "_gep": "builder",
        "_get_ir_backend": "provider",
        "_int_type": "type",
        "_ir_builder_at": "builder",
        "_is_backend_instance": "type",
        "_module_ir": "module_function",
        "_ptr_to": "type",
        "_set_global_constant": "module_function",
        "_set_initializer": "module_function",
        "_set_linkage": "module_function",
        "_set_module_triple": "module_function",
        "_struct_type": "type",
        "_void_type": "type",
    }
)


class LLVMIRTypeFactoryMixin(_LLVMIRTypeFactoryImplementation):
    """Provide LLVM type and backend provider construction capabilities."""


class LLVMIRModuleFactoryMixin(_LLVMIRModuleFactoryImplementation):
    """Provide module, function, and global construction capabilities."""


class LLVMIRBuilderFactoryMixin(
    _LLVMIRBuilderFactoryImplementation,
    _LLVMIRNumericBuilderFactoryImplementation,
):
    """Provide insertion-point-relative LLVM instruction construction capabilities."""


class LLVMIRConstantFactoryMixin(_LLVMIRConstantFactoryImplementation):
    """Provide LLVM constant construction capabilities."""


class LLVMIREHFactoryMixin(_LLVMIREHFactoryImplementation):
    """Provide LLVM EH clause construction capabilities."""


class LLVMIRFactoryMixin(
    LLVMIRTypeFactoryMixin,
    LLVMIRModuleFactoryMixin,
    LLVMIRBuilderFactoryMixin,
    LLVMIRConstantFactoryMixin,
    LLVMIREHFactoryMixin,
):
    """Compose the LLVM producer factory surface required by codegen."""
