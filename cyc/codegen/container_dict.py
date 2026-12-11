"""Compose the public responsibility modules for dict container codegen."""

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


# Host for the composed facade, provided by the composition root.
class DictContainerCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    DictContainerInstructionDispatchMixin,
    DictContainerMetadataAndTypesMixin,
    DictContainerRetainAndCopyMixin,
    DictContainerRuntimeOperationsMixin,
    _DictContainerHostBase,
):
    """Compose dict instructions, metadata/types, retain/copy, and runtime writes."""
