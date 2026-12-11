"""Declare static host capabilities for tuple type inference."""

from cyc.hir.nodes import HirTupleType, HirType
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["TupleTypeInferenceHost"]


class TupleTypeInferenceHost(TypeCheckMixinBase):
    """Summarize narrow capability requirements of tuple type helpers on the full TypeInferrer."""

    _type_error_cls: type[Exception]

    def _make_tuple_variant_type(self, typ: HirTupleType) -> HirType: ...
