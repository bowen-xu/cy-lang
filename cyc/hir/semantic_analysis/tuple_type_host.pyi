"""声明 tuple type inference 的静态宿主能力。"""

from cyc.hir.nodes import HirTupleType, HirType
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["TupleTypeInferenceHost"]


class TupleTypeInferenceHost(TypeCheckMixinBase):
    """汇总 tuple type helper 对完整 TypeInferrer 的窄能力需求。"""

    _type_error_cls: type[Exception]

    def _make_tuple_variant_type(self, typ: HirTupleType) -> HirType: ...
