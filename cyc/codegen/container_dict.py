"""组合 dict container codegen 的公开职责模块。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.dict_container_host import DictContainerHost
from cyc.codegen.dict_container_instruction_dispatch import (
    DictContainerInstructionDispatchMixin,
)
from cyc.codegen.dict_container_metadata_and_types import (
    DictContainerMetadataAndTypesMixin,
)
from cyc.codegen.dict_container_retain_and_copy import (
    DictContainerRetainAndCopyMixin,
)
from cyc.codegen.dict_container_runtime_operations import (
    DictContainerRuntimeOperationsMixin,
)

if TYPE_CHECKING:
    class _DictContainerHostBase:
        pass
else:
    _DictContainerHostBase = DictContainerHost

__all__: list[str] = ["DictContainerCodegenMixin"]


# 组合 facade 的 host 由 composition root 提供。
class DictContainerCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    DictContainerInstructionDispatchMixin,
    DictContainerMetadataAndTypesMixin,
    DictContainerRetainAndCopyMixin,
    DictContainerRuntimeOperationsMixin,
    _DictContainerHostBase,
):
    """组合 dict instruction、metadata/type、retain/copy 与 runtime 写入。"""
