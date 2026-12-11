"""Compose builtin container runtime callback and storage layout capabilities."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.container_runtime_class_callbacks import (
    ContainerRuntimeClassCallbacksMixin,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.codegen.container_runtime_storage_and_metadata import (
    ContainerRuntimeStorageAndMetadataMixin,
)
from cyc.codegen.container_runtime_variant_equality import (
    ContainerRuntimeVariantEqualityMixin,
)
from cyc.codegen.container_runtime_variant_hash import ContainerRuntimeVariantHashMixin
from cyc.codegen.container_runtime_variant_lifecycle import (
    ContainerRuntimeVariantLifecycleMixin,
)

if TYPE_CHECKING:
    class _ContainerRuntimeHostBase:
        pass
else:
    _ContainerRuntimeHostBase = ContainerRuntimeHost

__all__: list[str] = ["ContainerRuntimeUtilsMixin"]


# Host composing the facade is provided by the composition root.
class ContainerRuntimeUtilsMixin(  # pyright: ignore[reportImplicitAbstractClass]
    ContainerRuntimeStorageAndMetadataMixin,
    ContainerRuntimeVariantHashMixin,
    ContainerRuntimeVariantEqualityMixin,
    ContainerRuntimeVariantLifecycleMixin,
    ContainerRuntimeClassCallbacksMixin,
    _ContainerRuntimeHostBase,
):
    """Compose container storage layout, variant callback, and class callback capabilities."""
