"""Compiler function identity, instantiation kind, and capability metadata."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Protocol

__all__: list[str] = [
    "FunctionCapability",
    "FunctionInstanceKind",
    "FunctionSymbolIdentity",
    "FunctionSymbolOwner",
    "function_abi_symbol_name",
    "function_owner_symbol_name",
    "set_function_owner",
    "set_function_source_name",
]


class FunctionSymbolOwner(Protocol):
    """Minimal function-node contract required by symbol identity helpers."""

    name: str
    source_name: str
    symbol_identity: FunctionSymbolIdentity


class FunctionCapability(Enum):
    """Semantic function capability independent of final symbol spelling."""

    ENTRYPOINT = auto()
    VARIADIC_PRINT = auto()
    BUILTIN = auto()
    INTERFACE_ABI = auto()


class FunctionInstanceKind(Enum):
    """Origin of a function definition or compile-time instantiation."""

    SOURCE = auto()
    OVERLOAD = auto()
    GENERIC = auto()
    VARARGS = auto()
    KWARGS = auto()
    INTERFACE = auto()
    SYNTHETIC = auto()


@dataclass(slots=True)
class FunctionSymbolIdentity:
    """Explicit function identity propagated across HIR/MIR/codegen."""

    source_name: str
    owner_name: str | None = None
    origin_module: str | None = None
    grounding_module: str | None = None
    emitted_name_override: str | None = None
    inline_name_prefix: str | None = None
    abi_name_override: str | None = None
    instance_kind: FunctionInstanceKind = FunctionInstanceKind.SOURCE
    capabilities: set[FunctionCapability] = field(default_factory=set)

    def has(self, capability: FunctionCapability) -> bool:
        """Return whether the function explicitly declares a capability."""

        return capability in self.capabilities

    def add(self, capability: FunctionCapability) -> None:
        """Add a capability during identity construction."""

        self.capabilities.add(capability)


def set_function_source_name(
    function: FunctionSymbolOwner,
    source_name: str,
) -> None:
    """Update both the function's source name and its stable identity."""

    function.source_name = source_name
    function.symbol_identity.source_name = source_name


def set_function_owner(
    function: FunctionSymbolOwner,
    owner_name: str,
    *,
    owner_qualified_name: str | None = None,
) -> None:
    """Register the owner, optionally specifying an already-resolved owner-qualified name."""

    function.symbol_identity.owner_name = owner_name
    function.symbol_identity.emitted_name_override = owner_qualified_name


def function_owner_symbol_name(
    function: FunctionSymbolOwner,
    *,
    fallback_owner_name: str | None = None,
) -> str:
    """Encode a class member symbol from explicit identity without reverse-parsing existing strings."""

    identity = function.symbol_identity
    if identity.emitted_name_override is not None:
        return identity.emitted_name_override
    owner_name = identity.owner_name or fallback_owner_name
    if owner_name is None:
        return function.name
    return f"{owner_name}__{function.name}"


def function_abi_symbol_name(
    function: FunctionSymbolOwner,
    *,
    fallback_owner_name: str | None = None,
    origin_module: str | None = None,
    current_module: str | None = None,
    externalize_imported: bool = False,
) -> str:
    """Encode the function ABI name; the origin prefix is determined solely by provenance."""

    if function.symbol_identity.abi_name_override is not None:
        return function.symbol_identity.abi_name_override
    base_name = function_owner_symbol_name(
        function,
        fallback_owner_name=fallback_owner_name,
    )
    if not externalize_imported and function.symbol_identity.inline_name_prefix:
        return f"{function.symbol_identity.inline_name_prefix}{base_name}"
    if (
        not externalize_imported
        or origin_module is None
        or origin_module == current_module
    ):
        return base_name
    return f"{origin_module}__{base_name}"
