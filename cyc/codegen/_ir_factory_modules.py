"""提供 LLVM module、function 与 global 构造适配。"""

from __future__ import annotations

from collections.abc import Iterable

from cyc.codegen._ir_factory_provider import IRFactoryProviderMixin

__all__: list[str] = ["LLVMIRModuleFactoryMixin"]


class LLVMIRModuleFactoryMixin(IRFactoryProviderMixin):
    """构造并更新 Python codegen 使用的 module 级 LLVM 对象。"""

    _llvm_module: object | None = None

    def _create_module(self, name: str) -> object:
        return self._get_ir_backend().module(name)

    def _set_module_triple(self, triple: str, module: object | None = None) -> None:
        self._get_ir_backend().set_module_triple(
            self._llvm_module if module is None else module,
            triple,
        )

    def _module_ir(self, module: object | None = None) -> str:
        return self._get_ir_backend().module_ir(self._llvm_module if module is None else module)

    def _get_global(self, name: str, module: object | None = None) -> object:
        return self._get_ir_backend().get_global(
            self._llvm_module if module is None else module,
            name,
        )

    def _find_global(self, name: str, module: object | None = None) -> object | None:
        return self._get_ir_backend().find_global(
            self._llvm_module if module is None else module,
            name,
        )

    def _create_function(
        self,
        name: str,
        ret_type: object,
        arg_types: Iterable[object] = (),
    ) -> object:
        return self._get_ir_backend().function(
            self._llvm_module,
            self._fn_type(ret_type, arg_types),
            name,
        )

    def _create_function_from_type(self, name: str, fn_type: object) -> object:
        return self._get_ir_backend().function(self._llvm_module, fn_type, name)

    def _global_variable(self, name: str, typ: object) -> object:
        return self._get_ir_backend().global_variable(self._llvm_module, typ, name)

    def _append_basic_block(self, function: object, name: str) -> object:
        return self._get_ir_backend().append_basic_block(function, name)

    def _function_args(self, function: object) -> tuple[object, ...]:
        return self._get_ir_backend().function_args(function)

    def _function_arg_types(self, function: object) -> tuple[object, ...]:
        return self._get_ir_backend().function_arg_types(function)

    def _function_return_type(self, function: object) -> object:
        return self._get_ir_backend().function_return_type(function)

    def _function_set_personality(self, function: object, personality: object) -> bool:
        return self._get_ir_backend().function_set_personality(function, personality)

    def _function_add_attribute(self, function: object, attribute: str) -> None:
        self._get_ir_backend().function_add_attribute(function, attribute)

    def _set_linkage(self, value: object, linkage: str) -> None:
        self._get_ir_backend().set_linkage(value, linkage)

    def _set_global_constant(self, global_value: object, is_constant: bool) -> None:
        self._get_ir_backend().set_global_constant(global_value, is_constant)

    def _set_initializer(self, global_value: object, initializer: object) -> None:
        self._get_ir_backend().set_initializer(global_value, initializer)
