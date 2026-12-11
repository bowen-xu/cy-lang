"""Provide LLVM module, function, and global construction adapters."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.ir_factory_host import IRFactoryCapabilityHost

__all__: list[str] = ["LLVMIRModuleFactoryMixin"]


class LLVMIRModuleFactoryMixin(IRFactoryCapabilityHost):
    """Construct and update module-level LLVM objects used by Python codegen."""

    def _create_module(self, name: str) -> object:
        return self.ir_backend().module(name)

    def _set_module_triple(self, triple: str, module: object | None = None) -> None:
        self.ir_backend().set_module_triple(
            self._llvm_module if module is None else module,
            triple,
        )

    def _module_ir(self, module: object | None = None) -> str:
        return self.ir_backend().module_ir(
            self._llvm_module if module is None else module
        )

    def _get_global(
        self,
        name: str,
        module: object | None = None,
    ) -> ContainerIRFunctionLike:
        return cast(
            ContainerIRFunctionLike,
            self.ir_backend().get_global(
                self._llvm_module if module is None else module,
                name,
            ),
        )

    def _find_global(
        self, name: str, module: object | None = None
    ) -> ContainerIRValueLike | None:
        value = self.ir_backend().find_global(
            self._llvm_module if module is None else module, name
        )
        return None if value is None else cast(ContainerIRValueLike, value)

    def _create_function(
        self,
        name: str,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> ContainerIRFunctionLike:
        backend = self.ir_backend()
        return cast(
            ContainerIRFunctionLike,
            backend.function(
                self._llvm_module,
                backend.function_type(return_type, tuple(argument_types)),
                name,
            ),
        )

    def _create_function_from_type(
        self, name: str, function_type: object
    ) -> ContainerIRFunctionLike:
        return cast(
            ContainerIRFunctionLike,
            self.ir_backend().function(self._llvm_module, function_type, name),
        )

    def _global_variable(self, name: str, typ: object) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().global_variable(self._llvm_module, typ, name),
        )

    def _append_basic_block(self, function: object, name: str) -> object:
        return self.ir_backend().append_basic_block(function, name)

    def _function_args(self, function: object) -> tuple[ContainerIRValueLike, ...]:
        return cast(
            tuple[ContainerIRValueLike, ...],
            self.ir_backend().function_args(function),
        )

    def _function_arg_types(self, function: object) -> tuple[object, ...]:
        return self.ir_backend().function_arg_types(function)

    def _function_return_type(self, function: object) -> object:
        return self.ir_backend().function_return_type(function)

    def _function_set_personality(self, function: object, personality: object) -> bool:
        return self.ir_backend().function_set_personality(function, personality)

    def _function_add_attribute(self, function: object, attribute: str) -> None:
        self.ir_backend().function_add_attribute(function, attribute)

    def _set_linkage(self, value: object, linkage: str) -> None:
        self.ir_backend().set_linkage(value, linkage)

    def _set_global_constant(self, global_value: object, is_constant: bool) -> None:
        self.ir_backend().set_global_constant(global_value, is_constant)

    def _set_initializer(self, global_value: object, initializer: object) -> None:
        self.ir_backend().set_initializer(global_value, initializer)
