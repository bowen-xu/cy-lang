"""组合 builtin container runtime callback 与 storage layout 能力。"""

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


# 组合 facade 的 host 由 composition root 提供。
class ContainerRuntimeUtilsMixin(  # pyright: ignore[reportImplicitAbstractClass]
    ContainerRuntimeStorageAndMetadataMixin,
    ContainerRuntimeVariantHashMixin,
    ContainerRuntimeVariantEqualityMixin,
    ContainerRuntimeVariantLifecycleMixin,
    ContainerRuntimeClassCallbacksMixin,
    _ContainerRuntimeHostBase,
):
    """组合容器存储布局、variant 回调与 class 回调能力。"""
