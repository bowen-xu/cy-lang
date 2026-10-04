"""声明 class value assignment inference 的静态宿主能力。"""

from typing import override

from cyc.hir.nodes import HirClass, HirFunction, HirType
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["ClassAssignInferenceHost"]


class ClassAssignInferenceHost(CallExpressionInferenceMixinBase):
    """汇总 class assignment 对完整 TypeInferrer 的窄能力需求。"""

    @property
    @override
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...

    def _class_for_assign_target(self, typ: HirType | None) -> HirClass | None: ...
    def _resolve_class_value_param_assign(self, func: HirFunction) -> None: ...
