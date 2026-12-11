"""LLVM IR backend module/function/global contract."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendModuleProvider"]


@runtime_checkable
class IRBackendModuleProvider(Protocol):
    """Declare module, function, global, and symbol metadata capability."""

    def module(self, name: str) -> object:
        """Create a module."""

        ...

    def set_module_triple(self, module: object, triple: str) -> None:
        """Set the module target triple."""

        ...

    def module_ir(self, module: object) -> str:
        """Serialize module IR."""

        ...

    def get_global(self, module: object, name: str) -> object:
        """Return the required global."""

        ...

    def find_global(self, module: object, name: str) -> object | None:
        """Look up an optional global."""

        ...

    def function(self, module: object, function_type: object, name: str) -> object:
        """Create a function."""

        ...

    def global_variable(self, module: object, typ: object, name: str) -> object:
        """Create a global."""

        ...

    def append_basic_block(self, function: object, name: str) -> object:
        """Append a basic block to a function."""

        ...

    def function_args(self, function: object) -> tuple[object, ...]:
        """Return the function arguments."""

        ...

    def function_arg_types(self, function: object) -> tuple[object, ...]:
        """Return the function parameter types."""

        ...

    def function_return_type(self, function: object) -> object:
        """Return the function return type."""

        ...

    def function_set_personality(self, function: object, personality: object) -> bool:
        """Set the function EH personality."""

        ...

    def function_add_attribute(self, function: object, attribute: str) -> None:
        """Add an attribute to a function."""

        ...

    def set_linkage(self, value: object, linkage: str) -> None:
        """Set global value linkage."""

        ...

    def set_global_constant(self, global_value: object, is_constant: bool) -> None:
        """Set the global constant flag."""

        ...

    def set_initializer(self, global_value: object, initializer: object) -> None:
        """Set the global initializer."""

        ...
