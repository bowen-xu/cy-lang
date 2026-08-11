"""组合 set container codegen 的公开职责模块。"""

from __future__ import annotations

from cyc.codegen.set_container_instruction_dispatch import (
    SetContainerInstructionDispatchMixin,
)
from cyc.codegen.set_container_metadata_and_types import (
    SetContainerMetadataAndTypesMixin,
)
from cyc.codegen.set_container_retain_and_copy import SetContainerRetainAndCopyMixin

__all__: list[str] = ["SetContainerCodegenMixin"]


class SetContainerCodegenMixin(
    SetContainerInstructionDispatchMixin,
    SetContainerMetadataAndTypesMixin,
    SetContainerRetainAndCopyMixin,
):
    """组合 set instruction、metadata/type 与 retain/copy 职责。"""
