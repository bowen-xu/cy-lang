"""Compose MIR lowering responsibilities for construction expressions."""

from __future__ import annotations

from abc import ABC

from cyc.mir.constructor_expression_callable_abi_collections import (
    ConstructorCallableAbiCollectionMixin,
)
from cyc.mir.constructor_expression_callable_abi_tuples import (
    ConstructorCallableAbiTupleMixin,
)
from cyc.mir.constructor_expression_container_literals import (
    ConstructorContainerLiteralMixin,
)
from cyc.mir.constructor_expression_container_metadata_candidates import (
    ConstructorContainerMetadataCandidateMixin,
)
from cyc.mir.constructor_expression_container_metadata_consensus import (
    ConstructorContainerMetadataConsensusMixin,
)
from cyc.mir.constructor_expression_reference_addresses import (
    ConstructorReferenceAddressMixin,
)
from cyc.mir.constructor_expression_set_array_literals import (
    ConstructorSetArrayLiteralMixin,
)
from cyc.mir.constructor_expression_tuple_literals import ConstructorTupleLiteralMixin
from cyc.mir.constructor_expression_variant_references import (
    ConstructorVariantReferenceMixin,
)

__all__: list[str] = ["ConstructorExpressionLoweringMixin"]


class ConstructorExpressionLoweringMixin(
    ConstructorContainerLiteralMixin,
    ConstructorContainerMetadataCandidateMixin,
    ConstructorContainerMetadataConsensusMixin,
    ConstructorTupleLiteralMixin,
    ConstructorSetArrayLiteralMixin,
    ConstructorVariantReferenceMixin,
    ConstructorCallableAbiTupleMixin,
    ConstructorCallableAbiCollectionMixin,
    ConstructorReferenceAddressMixin,
    ABC,
):
    """Compose metadata construction responsibilities for containers, variants, references, VRefs, and callables."""
