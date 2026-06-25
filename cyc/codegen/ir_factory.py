"""Central LLVM IR factory boundary for Python codegen."""

from __future__ import annotations

from types import MappingProxyType

from cyc.codegen.ir_backend_provider import IRBackendProvider


IR_FACTORY_METHOD_MIGRATION_TARGETS = MappingProxyType({
    "_array_type": "llvm::ArrayType::get(element_type, count)",
    "_catch_clause": "llvm::IRBuilder<> landingpad catch clause construction",
    "_const": "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / llvm::ConstantAggregate",
    "_create_function": "llvm::Function::Create(function_type, linkage, name, module)",
    "_create_function_from_type": "llvm::Function::Create(function_type, linkage, name, module)",
    "_create_module": "std::make_unique<llvm::Module>(name, context)",
    "_double_type": "llvm::Type::getDoubleTy(context)",
    "_float_type": "llvm::Type::getFloatTy(context)",
    "_fn_ptr_type": "llvm::PointerType::get(function_type, address_space)",
    "_fn_type": "llvm::FunctionType::get(return_type, arg_types, is_var_arg)",
    "_global_variable": "new llvm::GlobalVariable(module, type, is_constant, linkage, initializer, name)",
    "_get_ir_backend": "C++ producer dependency injection boundary / context-owned LLVM IR construction backend",
    "_int_type": "llvm::IntegerType::get(context, bits)",
    "_ir_builder_at": "llvm::IRBuilder<> builder(block)",
    "_is_backend_instance": "llvm::isa<> / llvm::dyn_cast<> checks at C++ lowering boundaries",
    "_ptr_to": "llvm::PointerType::get(pointee_or_context, address_space)",
    "_struct_type": "llvm::StructType::get(context, element_types)",
    "_void_type": "llvm::Type::getVoidTy(context)",
})


IR_FACTORY_METHOD_MIGRATION_GROUPS = MappingProxyType({
    "_array_type": "type",
    "_catch_clause": "eh",
    "_const": "constant",
    "_create_function": "module_function",
    "_create_function_from_type": "module_function",
    "_create_module": "module_function",
    "_double_type": "type",
    "_float_type": "type",
    "_fn_ptr_type": "type",
    "_fn_type": "type",
    "_global_variable": "module_function",
    "_get_ir_backend": "provider",
    "_int_type": "type",
    "_ir_builder_at": "builder",
    "_is_backend_instance": "type",
    "_ptr_to": "type",
    "_struct_type": "type",
    "_void_type": "type",
})


class LLVMIRTypeFactoryMixin:
    """Construct and identify LLVM type/value objects during Python codegen."""

    _ir_backend: IRBackendProvider | None = None

    def _get_ir_backend(self) -> IRBackendProvider:
        backend = self._ir_backend
        if backend is None:
            # Keep the llvmlite-backed provider as a default while avoiding an
            # import-time dependency on the transitional shim. Explicit provider
            # injection can therefore bypass llvmlite entirely.
            from cyc.codegen.llvmlite_ir_provider import create_default_ir_backend_provider

            backend = create_default_ir_backend_provider()
            self._ir_backend = backend
        return backend

    def _is_backend_instance(self, value, class_name: str) -> bool:
        return self._get_ir_backend().is_backend_instance(value, class_name)

    def _int_type(self, bits: int):
        return self._get_ir_backend().int_type(bits)

    def _float_type(self):
        return self._get_ir_backend().float_type()

    def _double_type(self):
        return self._get_ir_backend().double_type()

    def _void_type(self):
        return self._get_ir_backend().void_type()

    def _ptr_to(self, typ):
        return self._get_ir_backend().pointer_type(typ)

    def _array_type(self, element_type, count: int):
        return self._get_ir_backend().array_type(element_type, count)

    def _struct_type(self, element_types):
        return self._get_ir_backend().literal_struct_type(element_types)

    def _fn_type(self, ret_type, arg_types=()):
        return self._get_ir_backend().function_type(ret_type, arg_types)

    def _fn_ptr_type(self, ret_type, arg_types=()):
        return self._ptr_to(self._fn_type(ret_type, arg_types))


class LLVMIRModuleFactoryMixin:
    """Construct module-level LLVM objects during Python codegen."""

    def _create_module(self, name: str):
        return self._get_ir_backend().module(name)

    def _create_function(self, name: str, ret_type, arg_types=()):
        return self._get_ir_backend().function(self._llvm_module, self._fn_type(ret_type, arg_types), name)

    def _create_function_from_type(self, name: str, fn_type):
        return self._get_ir_backend().function(self._llvm_module, fn_type, name)

    def _global_variable(self, name: str, typ):
        return self._get_ir_backend().global_variable(self._llvm_module, typ, name)


class LLVMIRBuilderFactoryMixin:
    """Construct instruction builders at explicit insertion points."""

    def _ir_builder_at(self, block):
        return self._get_ir_backend().builder_at(block)


class LLVMIRConstantFactoryMixin:
    """Construct LLVM constants at the producer boundary."""

    def _const(self, typ, value):
        return self._get_ir_backend().constant(typ, value)


class LLVMIREHFactoryMixin:
    """Construct EH-specific LLVM IR objects at the producer boundary."""

    def _catch_clause(self, value):
        return self._get_ir_backend().catch_clause(value)


class LLVMIRFactoryMixin(
    LLVMIRTypeFactoryMixin,
    LLVMIRModuleFactoryMixin,
    LLVMIRBuilderFactoryMixin,
    LLVMIRConstantFactoryMixin,
    LLVMIREHFactoryMixin,
):
    """Compose the transitional llvmlite-backed factory surface for codegen."""
