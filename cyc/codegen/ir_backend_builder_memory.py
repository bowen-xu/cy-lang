"""LLVM IR builder memory、aggregate 与 call contract。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendBuilderMemoryProvider"]


@runtime_checkable
class IRBackendBuilderMemoryProvider(Protocol):
    """声明 builder 的 memory、aggregate、selection 与 call 能力。"""

    def builder_alloca(self, builder: object, typ: object, name: str = "") -> object:
        """生成 alloca。"""

        ...

    def builder_load(self, builder: object, pointer: object, name: str = "") -> object:
        """生成 load。"""

        ...

    def builder_store(self, builder: object, value: object, pointer: object) -> object:
        """生成 store。"""

        ...

    def builder_extract_value(
        self, builder: object, aggregate: object, index: int, name: str = ""
    ) -> object:
        """生成 extractvalue。"""

        ...

    def builder_insert_value(
        self,
        builder: object,
        aggregate: object,
        value: object,
        index: int,
        name: str = "",
    ) -> object:
        """生成 insertvalue。"""

        ...

    def builder_select(
        self,
        builder: object,
        condition: object,
        true_value: object,
        false_value: object,
        name: str = "",
    ) -> object:
        """生成 select。"""

        ...

    def builder_phi(self, builder: object, typ: object, name: str = "") -> object:
        """生成 PHI。"""

        ...

    def builder_call(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        name: str = "",
    ) -> object:
        """生成 call。"""

        ...

    def builder_bitcast(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 bitcast。"""

        ...

    def builder_gep(
        self,
        builder: object,
        value: object,
        indices: Sequence[object],
        name: str = "",
    ) -> object:
        """生成 GEP。"""

        ...
