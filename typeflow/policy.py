"""Configuration policy for the independent TypeFlow engine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__: list[str] = ["TypeFlowPolicy", "VariantPolicy"]


class VariantPolicy(str, Enum):
    """表示 TypeFlow 的 VariantPolicy 领域对象或协作职责。"""

    ALLOW = "allow"
    SUGGEST = "suggest"
    REJECT = "reject"


@dataclass(frozen=True)
class TypeFlowPolicy:
    """表示 TypeFlow 的 TypeFlowPolicy 领域对象或协作职责。"""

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
        """提供 TypeFlow 的 research 操作。"""
        return cls(
            implicit_local_variant=VariantPolicy.ALLOW,
            implicit_return_variant=VariantPolicy.ALLOW,
        )

    @classmethod
    def cy_strict(cls) -> TypeFlowPolicy:
        """提供 TypeFlow 的 cy_strict 操作。"""
        return cls(
            implicit_local_variant=VariantPolicy.REJECT,
            implicit_return_variant=VariantPolicy.REJECT,
        )
