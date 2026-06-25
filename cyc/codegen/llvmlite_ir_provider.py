"""llvmlite-backed implementation of the transitional IR backend provider."""

from __future__ import annotations

from cyc.codegen import ir as ll
from cyc.codegen.ir_backend_provider import IRBackendProvider


class LLVMLiteIRBackendProvider(IRBackendProvider):
    """Provider object behind the transitional Python IR factory boundary.

    The current provider delegates to ``cyc.codegen.ir``. A future C++ producer
    can replace this object at the factory boundary without changing the
    feature-family codegen mixins.
    """

    def __init__(self, shim=ll):
        self._shim = shim
        self._backend_classes = shim.backend_classes()

    def is_backend_instance(self, value, class_name: str) -> bool:
        return isinstance(value, self._backend_classes[class_name])

    def int_type(self, bits: int):
        return self._shim.create_int_type(bits)

    def float_type(self):
        return self._shim.create_float_type()

    def double_type(self):
        return self._shim.create_double_type()

    def void_type(self):
        return self._shim.create_void_type()

    def pointer_type(self, typ):
        return self._shim.create_pointer_type(typ)

    def array_type(self, element_type, count: int):
        return self._shim.create_array_type(element_type, count)

    def literal_struct_type(self, element_types):
        return self._shim.create_literal_struct_type(element_types)

    def function_type(self, ret_type, arg_types=()):
        return self._shim.create_function_type(ret_type, arg_types)

    def module(self, name: str):
        return self._shim.create_module(name)

    def function(self, module, function_type, name: str):
        return self._shim.create_function(module, function_type, name)

    def global_variable(self, module, typ, name: str):
        return self._shim.create_global_variable(module, typ, name)

    def builder_at(self, block):
        return self._shim.create_ir_builder_at(block)

    def constant(self, typ, value):
        return self._shim.create_constant(typ, value)

    def catch_clause(self, value):
        return self._shim.create_catch_clause(value)


def create_default_ir_backend_provider() -> IRBackendProvider:
    """Return the current Python-codegen IR backend provider."""

    return LLVMLiteIRBackendProvider()
