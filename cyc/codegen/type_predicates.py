"""Shared LLVM type predicate helpers for Python codegen mixins."""

from __future__ import annotations

class LLVMTypePredicateMixin:
    """Centralize backend type-class checks behind Cy-owned predicates."""

    def _is_void_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is the current backend void type."""

        if self._is_backend_instance(llvm_type, "VoidType"):
            return True
        if self._is_backend_instance(llvm_type, "Type"):
            return False
        return isinstance(llvm_type, type(self._void))

    def _is_int_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is an integer type."""

        return self._is_backend_instance(llvm_type, "IntType")

    def _is_float32_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is a 32-bit floating-point type."""

        return self._is_backend_instance(llvm_type, "FloatType")

    def _is_float64_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is a 64-bit floating-point type."""

        return self._is_backend_instance(llvm_type, "DoubleType")

    def _is_float_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is any supported floating-point type."""

        return self._is_float32_type(llvm_type) or self._is_float64_type(llvm_type)

    def _is_function_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is a callable function signature."""

        return self._is_backend_instance(llvm_type, "FunctionType")

    def _is_literal_struct_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is a literal struct."""

        return self._is_backend_instance(llvm_type, "LiteralStructType")

    def _is_array_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is an array."""

        return self._is_backend_instance(llvm_type, "ArrayType")

    def _is_pointer_type(self, llvm_type) -> bool:
        """Return whether a generated LLVM type is a pointer."""

        return self._is_backend_instance(llvm_type, "PointerType")

    def _is_llvm_type(self, value) -> bool:
        """Return whether an object is a generated LLVM type descriptor."""

        return self._is_backend_instance(value, "Type")

    def _is_llvm_value(self, value) -> bool:
        """Return whether an object is a generated LLVM value."""

        return self._is_backend_instance(value, "Value")

    def _is_constant_value(self, value) -> bool:
        """Return whether an object is a generated LLVM constant."""

        return self._is_backend_instance(value, "Constant")

    def _is_alloca_value(self, value) -> bool:
        """Return whether a generated LLVM value is an alloca instruction."""

        return self._is_backend_instance(value, "AllocaInstr")

    def _is_function_value(self, value) -> bool:
        """Return whether a generated LLVM value is a function symbol."""

        return self._is_backend_instance(value, "Function")

    def _is_global_variable_value(self, value) -> bool:
        """Return whether a generated LLVM value is a global variable symbol."""

        return self._is_backend_instance(value, "GlobalVariable")
