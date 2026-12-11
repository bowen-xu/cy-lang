"""Composed entry point for attribute-style call lowering."""

from __future__ import annotations

from cyc.mir.attribute_call_arguments import (
    AttributeCallArgumentsAndReceiverLoweringMixin,
)
from cyc.mir.attribute_call_collections import (
    AttributeCallCollectionAndClassLoweringMixin,
)
from cyc.mir.attribute_call_dispatch import (
    AttributeCallDispatchAndStaticLoweringMixin,
)
from cyc.mir.attribute_call_vref_primitive import (
    AttributeCallVrefAndPrimitiveLoweringMixin,
)

__all__: list[str] = ["AttributeCallLoweringMixin"]


class AttributeCallLoweringMixin(
    AttributeCallDispatchAndStaticLoweringMixin,
    AttributeCallVrefAndPrimitiveLoweringMixin,
    AttributeCallCollectionAndClassLoweringMixin,
    AttributeCallArgumentsAndReceiverLoweringMixin,
):
    """Facade for attribute calls that composes only the four responsibility fragments."""
