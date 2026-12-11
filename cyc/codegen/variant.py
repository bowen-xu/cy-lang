"""Compose LLVM lowering capabilities for Cy variant values."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.variant_codegen_address_and_copy import (
    VariantCodegenAddressAndCopyMixin,
)
from cyc.codegen.variant_codegen_construction_and_access import (
    VariantCodegenConstructionAndAccessMixin,
)
from cyc.codegen.variant_codegen_destruction import VariantCodegenDestructionMixin
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.codegen.variant_codegen_owned_value_cleanup import (
    VariantCodegenOwnedValueCleanupMixin,
)
from cyc.codegen.variant_codegen_tuple_lifecycle import (
    VariantCodegenTupleLifecycleMixin,
)

if TYPE_CHECKING:
    class _VariantCodegenHostBase:
        pass
else:
    _VariantCodegenHostBase = VariantCodegenHost

__all__: list[str] = ["VariantCodegenMixin"]


# The host for the composed facade is provided by the composition root.
class VariantCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    VariantCodegenConstructionAndAccessMixin,
    VariantCodegenAddressAndCopyMixin,
    VariantCodegenTupleLifecycleMixin,
    VariantCodegenDestructionMixin,
    VariantCodegenOwnedValueCleanupMixin,
    _VariantCodegenHostBase,
):
    """Compose variant construction, access, copying, and lifecycle management capabilities."""
