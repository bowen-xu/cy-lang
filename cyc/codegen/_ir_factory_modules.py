"""LLVMIRModuleFactoryMixin 的 producer capability 实现。"""

from __future__ import annotations

__all__: list[str] = []

class LLVMIRModuleFactoryMixin:
    """Construct module-level LLVM objects during Python codegen."""

    def _create_module(self, name: str):
        return self._get_ir_backend().module(name)

    def _set_module_triple(self, triple: str, module=None) -> None:
        self._get_ir_backend().set_module_triple(self._llvm_module if module is None else module, triple)

    def _module_ir(self, module=None) -> str:
        return self._get_ir_backend().module_ir(self._llvm_module if module is None else module)

    def _get_global(self, name: str, module=None):
        return self._get_ir_backend().get_global(self._llvm_module if module is None else module, name)

    def _find_global(self, name: str, module=None):
        return self._get_ir_backend().find_global(self._llvm_module if module is None else module, name)

    def _create_function(self, name: str, ret_type, arg_types=()):
        return self._get_ir_backend().function(self._llvm_module, self._fn_type(ret_type, arg_types), name)

    def _create_function_from_type(self, name: str, fn_type):
        return self._get_ir_backend().function(self._llvm_module, fn_type, name)

    def _global_variable(self, name: str, typ):
        return self._get_ir_backend().global_variable(self._llvm_module, typ, name)

    def _append_basic_block(self, function, name: str):
        return self._get_ir_backend().append_basic_block(function, name)

    def _function_args(self, function):
        return self._get_ir_backend().function_args(function)

    def _function_arg_types(self, function):
        return self._get_ir_backend().function_arg_types(function)

    def _function_return_type(self, function):
        return self._get_ir_backend().function_return_type(function)

    def _function_set_personality(self, function, personality) -> bool:
        setter = getattr(self._get_ir_backend(), "function_set_personality", None)
        if setter is None:
            return False
        setter(function, personality)
        return True

    def _function_add_attribute(self, function, attribute: str) -> None:
        self._get_ir_backend().function_add_attribute(function, attribute)

    def _set_linkage(self, value, linkage: str) -> None:
        self._get_ir_backend().set_linkage(value, linkage)

    def _set_global_constant(self, global_value, is_constant: bool) -> None:
        self._get_ir_backend().set_global_constant(global_value, is_constant)

    def _set_initializer(self, global_value, initializer) -> None:
        self._get_ir_backend().set_initializer(global_value, initializer)
