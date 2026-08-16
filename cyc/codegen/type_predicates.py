"""Shared LLVM type predicate helpers for Python codegen mixins."""

from __future__ import annotations

from typing import Protocol, TypeGuard, cast, runtime_checkable

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.type_predicates_host import LLVMTypePredicateHost

__all__: list[str] = ["LLVMTypePredicateMixin"]


@runtime_checkable
class _IRIntegerTypeLike(Protocol):
    """声明整数类型比较所需属性。"""

    width: int


@runtime_checkable
class _IRLiteralStructTypeLike(Protocol):
    """声明 literal struct 比较所需属性。"""

    elements: tuple[object, ...]


@runtime_checkable
class _IRArrayTypeLike(Protocol):
    """声明 array 类型比较所需属性。"""

    count: int
    element: object


@runtime_checkable
class _IRPointerTypeLike(Protocol):
    """声明 pointer metadata 可用时的 pointee 属性。"""

    pointee: object


def _optional_pointer_pointee(typ: object) -> object | None:
    """读取可选 pointee metadata；opaque pointer 缺失时返回 None。"""

    try:
        return cast(_IRPointerTypeLike, typ).pointee
    except AttributeError:
        return None


class LLVMTypePredicateMixin:
    """Centralize backend type-class checks behind Cy-owned predicates."""

    def _is_void_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is the current backend void type."""

        if self._is_backend_instance(typ, "VoidType"):
            return True
        if self._is_backend_instance(typ, "Type"):
            return False
        return isinstance(typ, type(self._void))

    def _is_int_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is an integer type."""

        return self._is_backend_instance(typ, "IntType")

    def _is_float32_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is a 32-bit floating-point type."""

        return self._is_backend_instance(typ, "FloatType")

    def _is_float64_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is a 64-bit floating-point type."""

        return self._is_backend_instance(typ, "DoubleType")

    def _is_float_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is any supported floating-point type."""

        return self._is_float32_type(typ) or self._is_float64_type(typ)

    def _is_function_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is a callable function signature."""

        return self._is_backend_instance(typ, "FunctionType")

    def _is_literal_struct_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is a literal struct."""

        return self._is_backend_instance(typ, "LiteralStructType")

    def _is_array_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is an array."""

        return self._is_backend_instance(typ, "ArrayType")

    def _is_pointer_type(self: LLVMTypePredicateHost, typ: object) -> bool:
        """Return whether a generated LLVM type is a pointer."""

        return self._is_backend_instance(typ, "PointerType")

    def _is_llvm_type(self: LLVMTypePredicateHost, value: object) -> bool:
        """Return whether an object is a generated LLVM type descriptor."""

        return self._is_backend_instance(value, "Type")

    def _llvm_types_equivalent(
        self: LLVMTypePredicateHost, left: object, right: object
    ) -> bool:
        """按 LLVM 类型结构比较，避免依赖 backend 的调试字符串。"""

        if left == right:
            return True
        if self._is_int_type(left) and self._is_int_type(right):
            if not isinstance(left, _IRIntegerTypeLike) or not isinstance(
                right, _IRIntegerTypeLike
            ):
                raise TypeError("integer IR type is missing width metadata")
            return left.width == right.width
        if self._is_float32_type(left) and self._is_float32_type(right):
            return True
        if self._is_float64_type(left) and self._is_float64_type(right):
            return True
        if self._is_void_type(left) and self._is_void_type(right):
            return True
        if self._is_literal_struct_type(left) and self._is_literal_struct_type(right):
            if not isinstance(left, _IRLiteralStructTypeLike) or not isinstance(
                right, _IRLiteralStructTypeLike
            ):
                raise TypeError("literal struct IR type is missing element metadata")
            left_elements = tuple(left.elements)
            right_elements = tuple(right.elements)
            return len(left_elements) == len(right_elements) and all(
                self._llvm_types_equivalent(left_item, right_item)
                for left_item, right_item in zip(left_elements, right_elements)
            )
        if self._is_array_type(left) and self._is_array_type(right):
            if not isinstance(left, _IRArrayTypeLike) or not isinstance(
                right, _IRArrayTypeLike
            ):
                raise TypeError("array IR type is missing layout metadata")
            return left.count == right.count and self._llvm_types_equivalent(
                left.element,
                right.element,
            )
        # Native pointer-to-function handles expose both PointerType and
        # FunctionType capability names；先按 pointer metadata 比较，不能把 pointer
        # 本身传给 function_type_arg_types。
        if self._is_pointer_type(left) and self._is_pointer_type(right):
            left_pointee = _optional_pointer_pointee(left)
            right_pointee = _optional_pointer_pointee(right)
            if left_pointee is None or right_pointee is None:
                return True
            return self._llvm_types_equivalent(left_pointee, right_pointee)
        if self._is_function_type(left) and self._is_function_type(right):
            left_args = tuple(self._function_type_arg_types(left))
            right_args = tuple(self._function_type_arg_types(right))
            return (
                len(left_args) == len(right_args)
                and all(
                    self._llvm_types_equivalent(left_arg, right_arg)
                    for left_arg, right_arg in zip(left_args, right_args)
                )
                and self._llvm_types_equivalent(
                    self._function_type_return_type(left),
                    self._function_type_return_type(right),
                )
            )
        return False

    def _is_llvm_value(
        self: LLVMTypePredicateHost, value: object
    ) -> TypeGuard[ContainerIRValueLike]:
        """Return whether an object is a generated LLVM value."""

        return self._is_backend_instance(value, "Value")

    def _is_constant_value(self: LLVMTypePredicateHost, value: object) -> bool:
        """Return whether an object is a generated LLVM constant."""

        return self._is_backend_instance(value, "Constant")

    def _is_alloca_value(self: LLVMTypePredicateHost, value: object) -> bool:
        """Return whether a generated LLVM value is an alloca instruction."""

        return self._is_backend_instance(value, "AllocaInstr")

    def _is_function_value(
        self: LLVMTypePredicateHost, value: object | None
    ) -> TypeGuard[ContainerIRFunctionLike]:
        """Return whether a generated LLVM value is a function symbol."""

        return self._is_backend_instance(value, "Function")

    def _is_global_variable_value(
        self: LLVMTypePredicateHost, value: object
    ) -> TypeGuard[ContainerIRValueLike]:
        """Return whether a generated LLVM value is a global variable symbol."""

        return self._is_backend_instance(value, "GlobalVariable")
