"""LLVMIRTypeFactoryMixin 的 producer capability 实现。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.ir_factory import IRBackendProvider

class LLVMIRTypeFactoryMixin:
    """Construct and identify LLVM type/value objects during Python codegen."""

    _ir_backend: IRBackendProvider | None = None

    def _get_ir_backend(self) -> IRBackendProvider:
        backend = self._ir_backend
        if backend is None:
            # Keep the concrete default provider decision outside the factory.
            # Explicit provider injection can bypass llvmlite entirely, and the
            # eventual native/C++ producer cutover only needs to update the
            # registry.
            from cyc.codegen.ir_backend_registry import create_default_ir_backend_provider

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

    def _function_type_arg_types(self, function_type):
        return self._get_ir_backend().function_type_arg_types(function_type)

    def _function_type_return_type(self, function_type):
        return self._get_ir_backend().function_type_return_type(function_type)
