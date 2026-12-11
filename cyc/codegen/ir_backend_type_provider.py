"""LLVM IR backend type construction contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendTypeProvider"]


@runtime_checkable
class IRBackendTypeProvider(Protocol):
    """Declare type construction and type-shape query capabilities for a producer."""

    def is_backend_instance(self, value: object, class_name: str) -> bool:
        """Check whether an opaque handle belongs to the specified backend category."""

        ...

    def int_type(self, bits: int) -> object:
        """Create an integer type."""

        ...

    def float_type(self) -> object:
        """Create a single-precision floating-point type."""

        ...

    def double_type(self) -> object:
        """Create a double-precision floating-point type."""

        ...

    def void_type(self) -> object:
        """Create a void type."""

        ...

    def pointer_type(self, typ: object) -> object:
        """Create an opaque pointer type."""

        ...

    def array_type(self, element_type: object, count: int) -> object:
        """Create a fixed-length array type."""

        ...

    def literal_struct_type(self, element_types: Sequence[object]) -> object:
        """Create a literal struct type."""

        ...

    def function_type(
        self,
        return_type: object,
        argument_types: Sequence[object] = (),
    ) -> object:
        """Create a non-variadic function type."""

        ...

    def function_type_arg_types(self, function_type: object) -> tuple[object, ...]:
        """Return the parameter types of a function type."""

        ...

    def function_type_return_type(self, function_type: object) -> object:
        """Return the return type of a function type."""

        ...
