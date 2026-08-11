"""组合 container cleanup 的 destructor 选择与 lowering 能力。"""

from __future__ import annotations

from cyc.codegen.container_cleanup_container_destructors import (
    ContainerCleanupContainerDestructorsMixin,
)
from cyc.codegen.container_cleanup_destructor_selection import (
    ContainerCleanupDestructorSelectionMixin,
)
from cyc.codegen.container_cleanup_element_destructors import (
    ContainerCleanupElementDestructorsMixin,
)
from cyc.codegen.container_cleanup_free_dispatch import (
    ContainerCleanupFreeDispatchMixin,
)
from cyc.codegen.container_cleanup_iterator_views import (
    ContainerCleanupIteratorViewsMixin,
)
from cyc.codegen.container_cleanup_owned_destructors import (
    ContainerCleanupOwnedDestructorsMixin,
)
from cyc.codegen.container_slice_cleanup import ContainerSliceCleanupCodegenMixin

__all__: list[str] = ["ContainerCleanupCodegenMixin"]


class ContainerCleanupCodegenMixin(
    ContainerCleanupIteratorViewsMixin,
    ContainerCleanupFreeDispatchMixin,
    ContainerCleanupElementDestructorsMixin,
    ContainerCleanupDestructorSelectionMixin,
    ContainerCleanupContainerDestructorsMixin,
    ContainerCleanupOwnedDestructorsMixin,
    ContainerSliceCleanupCodegenMixin,
):
    """组合 iterator、container free、element cleanup 与 owned destructor。"""
