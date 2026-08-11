"""组合泛型调用推断与编译期特化能力。"""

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
from cyc.hir.semantic_analysis.generic_variadic_name_rewrite import (
    VariadicNameRewriteMixin,
)
from cyc.hir.semantic_analysis.generic_variadic_specialization import (
    VariadicSpecializationMixin,
)

__all__: list[str] = ["GenericCallInferenceMixin"]


class GenericCallInferenceMixin(
    ParameterSpecializationMixin,
    VariadicSpecializationMixin,
    KeywordArgumentRewriteMixin,
    VariadicNameRewriteMixin,
    UnionParameterSpecializationMixin,
    GenericSubstitutionMixin,
    GenericTypeSubstitutionMixin,
):
    """组合参数特化、variadic 重写与泛型类型替换职责。"""
