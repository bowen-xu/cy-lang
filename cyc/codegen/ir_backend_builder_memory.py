"""LLVM IR builder memory, aggregate, and call contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendBuilderMemoryProvider"]


@runtime_checkable
class IRBackendBuilderMemoryProvider(Protocol):
    """Declare builder memory, aggregate, selection, and call capabilities."""

    def builder_alloca(self, builder: object, typ: object, name: str = "") -> object:
        """Emit an alloca instruction."""

        ...

    def builder_load(self, builder: object, pointer: object, name: str = "") -> object:
        """Emit a load instruction."""

        ...

    def builder_store(self, builder: object, value: object, pointer: object) -> object:
        """Emit a store instruction."""

        ...

    def builder_extract_value(
        self, builder: object, aggregate: object, index: int, name: str = ""
    ) -> object:
        """Emit an extractvalue instruction."""

        ...

    def builder_insert_value(
        self,
        builder: object,
        aggregate: object,
        value: object,
        index: int,
        name: str = "",
    ) -> object:
        """Emit an insertvalue instruction."""

        ...

    def builder_select(
        self,
        builder: object,
        condition: object,
        true_value: object,
        false_value: object,
        name: str = "",
    ) -> object:
        """Emit a select instruction."""

        ...

    def builder_phi(self, builder: object, typ: object, name: str = "") -> object:
        """Emit a PHI node."""

        ...

    def builder_call(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        name: str = "",
    ) -> object:
        """Emit a call instruction."""

        ...

    def builder_bitcast(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """Emit a bitcast instruction."""

        ...

    def builder_gep(
        self,
        builder: object,
        value: object,
        indices: Sequence[object],
        name: str = "",
    ) -> object:
        """Emit a GEP instruction."""

        ...
