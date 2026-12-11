"""Compose public responsibility modules for set container codegen."""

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


# Host composing the facade is provided by the composition root.
class SetContainerCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    SetContainerInstructionDispatchMixin,
    SetContainerMetadataAndTypesMixin,
    SetContainerRetainAndCopyMixin,
    _SetContainerHostBase,
):
    """Compose set instruction, metadata/type, and retain/copy responsibilities."""
