"""组合 set container codegen 的公开职责模块。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.set_container_host import SetContainerHost
from cyc.codegen.set_container_instruction_dispatch import (
    SetContainerInstructionDispatchMixin,
)
from cyc.codegen.set_container_metadata_and_types import (
    SetContainerMetadataAndTypesMixin,
)
from cyc.codegen.set_container_retain_and_copy import SetContainerRetainAndCopyMixin

if TYPE_CHECKING:
    class _SetContainerHostBase:
        pass
else:
    _SetContainerHostBase = SetContainerHost

__all__: list[str] = ["SetContainerCodegenMixin"]


# 组合 facade 的 host 由 composition root 提供。
class SetContainerCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    SetContainerInstructionDispatchMixin,
    SetContainerMetadataAndTypesMixin,
    SetContainerRetainAndCopyMixin,
    _SetContainerHostBase,
):
    """组合 set instruction、metadata/type 与 retain/copy 职责。"""
