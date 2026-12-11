"""Provide backend provider adaptation for LLVM IR type construction."""

from __future__ import annotations

from collections.abc import Iterable

from cyc.codegen.ir_factory_host import IRFactoryCapabilityHost

__all__: list[str] = ["LLVMIRTypeFactoryMixin"]


class LLVMIRTypeFactoryMixin(IRFactoryCapabilityHost):
    """Construct and identify LLVM types and values through the injected provider."""

    def _is_backend_instance(self, value: object, class_name: str) -> bool:
        return self.ir_backend().is_backend_instance(value, class_name)

    def _int_type(self, bits: int) -> object:
        return self.ir_backend().int_type(bits)

    def _float_type(self) -> object:
        return self.ir_backend().float_type()

    def _double_type(self) -> object:
        return self.ir_backend().double_type()

    def _void_type(self) -> object:
        return self.ir_backend().void_type()

    def _ptr_to(self, typ: object) -> object:
        return self.ir_backend().pointer_type(typ)

    def _array_type(self, elem_type: object, count: int) -> object:
        return self.ir_backend().array_type(elem_type, count)

    def _struct_type(self, elements: Iterable[object]) -> object:
        return self.ir_backend().literal_struct_type(tuple(elements))

    def _fn_type(
        self,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> object:
        return self.ir_backend().function_type(return_type, tuple(argument_types))

    def _fn_ptr_type(
        self,
        ret_type: object,
        arg_types: Iterable[object] = (),
    ) -> object:
        return self._ptr_to(self._fn_type(ret_type, arg_types))

    def _function_type_arg_types(self, function_type: object) -> tuple[object, ...]:
        return self.ir_backend().function_type_arg_types(function_type)

    def _function_type_return_type(self, function_type: object) -> object:
        return self.ir_backend().function_type_return_type(function_type)
