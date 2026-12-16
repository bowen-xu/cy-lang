"""Combine destructor selection and lowering capabilities for owned value cleanup."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.class_value_copy import ClassValueCopyCodegenMixin
from cyc.codegen.container_cleanup_destructor_selection import (
    ContainerCleanupDestructorSelectionMixin,
)
from cyc.codegen.container_cleanup_element_destructors import (
    ContainerCleanupElementDestructorsMixin,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_cleanup_owned_destructors import (
    ContainerCleanupOwnedDestructorsMixin,
)
from cyc.codegen.container_cleanup_unwind_mode import (
    ContainerCleanupUnwindModeMixin,
)
from cyc.codegen.dynamic_cleanup_codegen import DynamicCleanupCodegenMixin

if TYPE_CHECKING:
    class _ContainerCleanupHostBase:
        pass
else:
    _ContainerCleanupHostBase = ContainerCleanupHost

__all__: list[str] = ["ContainerCleanupCodegenMixin"]


# LLVMCodeGen provides concrete ContainerCleanupHost capabilities at the composition root.
class ContainerCleanupCodegenMixin(
    ContainerCleanupElementDestructorsMixin,
    ContainerCleanupDestructorSelectionMixin,
    ContainerCleanupOwnedDestructorsMixin,
    _ContainerCleanupHostBase,
    ClassValueCopyCodegenMixin,
    DynamicCleanupCodegenMixin,
    ContainerCleanupUnwindModeMixin,
):
    """Combine element cleanup, destructor selection, class copy, and dynamic cleanup helpers."""
