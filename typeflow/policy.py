"""Configuration policy for the independent TypeFlow engine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__: list[str] = ["TypeFlowPolicy", "VariantPolicy"]


class VariantPolicy(str, Enum):
    """Represent the VariantPolicy domain object or collaborator role in TypeFlow."""

    ALLOW = "allow"
    SUGGEST = "suggest"
    REJECT = "reject"


@dataclass(frozen=True)
class TypeFlowPolicy:
    """Represent the TypeFlowPolicy domain object or collaborator role in TypeFlow."""

    implicit_local_variant: VariantPolicy = VariantPolicy.ALLOW
    implicit_return_variant: VariantPolicy = VariantPolicy.ALLOW
    implicit_field_variant: VariantPolicy = VariantPolicy.REJECT
    implicit_global_variant: VariantPolicy = VariantPolicy.REJECT
    max_variant_members: int = 8
    max_loop_iterations: int = 32
    max_union_combinations: int = 64
    max_generic_specializations: int = 64
    unknown_external_calls: str = "strict"
    validate_lowering_ready: bool = False

    @classmethod
    def research(cls) -> TypeFlowPolicy:
        """Provide the research operation for TypeFlow."""
        return cls(
            implicit_local_variant=VariantPolicy.ALLOW,
            implicit_return_variant=VariantPolicy.ALLOW,
        )

    @classmethod
    def cy_strict(cls) -> TypeFlowPolicy:
        """Provide the cy_strict operation for TypeFlow."""
        return cls(
            implicit_local_variant=VariantPolicy.REJECT,
            implicit_return_variant=VariantPolicy.REJECT,
        )
