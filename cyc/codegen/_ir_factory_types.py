"""提供 LLVM IR 类型构造所需的 backend provider 适配。"""

from __future__ import annotations

from collections.abc import Iterable

from cyc.codegen._ir_factory_provider import IRFactoryProviderMixin

__all__: list[str] = ["LLVMIRTypeFactoryMixin"]


class LLVMIRTypeFactoryMixin(IRFactoryProviderMixin):
    """通过注入的 provider 构造并识别 LLVM 类型和值。"""

    def _is_backend_instance(self, value: object, class_name: str) -> bool:
        return self._get_ir_backend().is_backend_instance(value, class_name)

    def _int_type(self, bits: int) -> object:
        return self._get_ir_backend().int_type(bits)

    def _float_type(self) -> object:
        return self._get_ir_backend().float_type()

    def _double_type(self) -> object:
        return self._get_ir_backend().double_type()

    def _void_type(self) -> object:
        return self._get_ir_backend().void_type()

    def _ptr_to(self, typ: object) -> object:
        return self._get_ir_backend().pointer_type(typ)

    def _array_type(self, element_type: object, count: int) -> object:
        return self._get_ir_backend().array_type(element_type, count)

    def _struct_type(self, element_types: Iterable[object]) -> object:
        return self._get_ir_backend().literal_struct_type(element_types)

    def _fn_type(
        self,
        ret_type: object,
        arg_types: Iterable[object] = (),
    ) -> object:
        return self._get_ir_backend().function_type(ret_type, arg_types)

    def _fn_ptr_type(
        self,
        ret_type: object,
        arg_types: Iterable[object] = (),
    ) -> object:
        return self._ptr_to(self._fn_type(ret_type, arg_types))

    def _function_type_arg_types(self, function_type: object) -> tuple[object, ...]:
        return self._get_ir_backend().function_type_arg_types(function_type)

    def _function_type_return_type(self, function_type: object) -> object:
        return self._get_ir_backend().function_type_return_type(function_type)
