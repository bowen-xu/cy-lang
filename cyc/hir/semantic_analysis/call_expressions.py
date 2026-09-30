"""组合 HIR 调用表达式推导职责。"""

from cyc.hir.semantic_analysis.call_argument_dispatch import CallArgumentDispatchMixin
from cyc.hir.semantic_analysis.call_closed_interface import ClosedInterfaceCallMixin
from cyc.hir.semantic_analysis.call_constructors import CallConstructorResolutionMixin
from cyc.hir.semantic_analysis.call_contract import BUILTIN_CALL_NAMES
from cyc.hir.semantic_analysis.call_destructor_expressions import (
    CallDestructorExpressionMixin,
)
from cyc.hir.semantic_analysis.call_destructor_policy import CallDestructorPolicyMixin
from cyc.hir.semantic_analysis.call_destructor_raises import CallDestructorRaiseMixin
from cyc.hir.semantic_analysis.call_destructor_receivers import (
    CallDestructorReceiverMixin,
)
from cyc.hir.semantic_analysis.call_destructor_statements import (
    CallDestructorStatementMixin,
)
from cyc.hir.semantic_analysis.call_destructor_unwind import CallDestructorUnwindMixin
from cyc.hir.semantic_analysis.call_dispatch import CallDispatchMixin
from cyc.hir.semantic_analysis.call_generic_classes import (
    CallGenericClassResolutionMixin,
)
from cyc.hir.semantic_analysis.call_interface_dispatch import CallInterfaceDispatchMixin
from cyc.hir.semantic_analysis.call_method_resolution import CallMethodResolutionMixin
from cyc.hir.semantic_analysis.call_target_resolution import CallTargetResolutionMixin

__all__: list[str] = ["BUILTIN_CALL_NAMES", "CallExpressionInferenceMixin"]


class CallExpressionInferenceMixin(
    CallDispatchMixin,
    CallArgumentDispatchMixin,
    ClosedInterfaceCallMixin,
    CallMethodResolutionMixin,
    CallInterfaceDispatchMixin,
    CallTargetResolutionMixin,
    CallConstructorResolutionMixin,
    CallGenericClassResolutionMixin,
    CallDestructorPolicyMixin,
    CallDestructorStatementMixin,
    CallDestructorRaiseMixin,
    CallDestructorExpressionMixin,
    CallDestructorReceiverMixin,
    CallDestructorUnwindMixin,
):
    """组合调用分派、方法、构造、泛型与析构边界推导职责。"""
