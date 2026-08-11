"""组合 Cy variant value 的 LLVM lowering 能力。"""

from __future__ import annotations

from cyc.codegen.variant_codegen_address_and_copy import (
    VariantCodegenAddressAndCopyMixin,
)
from cyc.codegen.variant_codegen_construction_and_access import (
    VariantCodegenConstructionAndAccessMixin,
)
from cyc.codegen.variant_codegen_destruction import VariantCodegenDestructionMixin
from cyc.codegen.variant_codegen_owned_value_cleanup import (
    VariantCodegenOwnedValueCleanupMixin,
)
from cyc.codegen.variant_codegen_tuple_lifecycle import (
    VariantCodegenTupleLifecycleMixin,
)

__all__: list[str] = ["VariantCodegenMixin"]


class VariantCodegenMixin(
    VariantCodegenConstructionAndAccessMixin,
    VariantCodegenAddressAndCopyMixin,
    VariantCodegenTupleLifecycleMixin,
    VariantCodegenDestructionMixin,
    VariantCodegenOwnedValueCleanupMixin,
):
    """组合 variant 构造、访问、复制与生命周期管理能力。"""
