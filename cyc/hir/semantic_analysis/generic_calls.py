"""Compose generic call inference and compile-time specialization capabilities."""

from __future__ import annotations

from cyc.hir.semantic_analysis.generic_keyword_argument_rewrite import (
    KeywordArgumentRewriteMixin,
)
from cyc.hir.semantic_analysis.generic_parameter_specialization import (
    ParameterSpecializationMixin,
)
from cyc.hir.semantic_analysis.generic_substitution import (
    GenericSubstitutionMixin,
)
from cyc.hir.semantic_analysis.generic_type_substitution import (
    GenericTypeSubstitutionMixin,
)
from cyc.hir.semantic_analysis.generic_union_parameter_specialization import (
    UnionParameterSpecializationMixin,
)
from cyc.hir.semantic_analysis.generic_variadic_body_rewrite import (
    VariadicBodyRewriteMixin,
)
from cyc.hir.semantic_analysis.generic_variadic_specialization import (
    VariadicSpecializationMixin,
)

__all__: list[str] = ["GenericCallInferenceMixin"]


class GenericCallInferenceMixin(
    ParameterSpecializationMixin,
    VariadicSpecializationMixin,
    KeywordArgumentRewriteMixin,
    VariadicBodyRewriteMixin,
    UnionParameterSpecializationMixin,
    GenericSubstitutionMixin,
    GenericTypeSubstitutionMixin,
):
    """Compose parameter specialization, variadic rewriting, and generic type substitution responsibilities."""
