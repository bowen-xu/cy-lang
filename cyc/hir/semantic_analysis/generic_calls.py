"""组合泛型调用推断与编译期特化能力。"""

from __future__ import annotations

from cyc.hir.semantic_analysis._generic_call_inference_generic_substitution_01 import (
    GenericSubstitutionMixin,
)
from cyc.hir.semantic_analysis._generic_call_inference_generic_substitution_02 import (
    GenericTypeSubstitutionMixin,
)
from cyc.hir.semantic_analysis._generic_call_inference_parameter_specialization_01 import (
    ParameterSpecializationMixin,
)
from cyc.hir.semantic_analysis._generic_call_inference_variadic_rewrite_01 import (
    VariadicSpecializationMixin,
)
from cyc.hir.semantic_analysis._generic_call_inference_variadic_rewrite_02 import (
    KeywordArgumentRewriteMixin,
)
from cyc.hir.semantic_analysis._generic_call_inference_variadic_rewrite_03 import (
    VariadicNameRewriteMixin,
)
from cyc.hir.semantic_analysis._generic_call_inference_variadic_rewrite_04 import (
    UnionParameterSpecializationMixin,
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
