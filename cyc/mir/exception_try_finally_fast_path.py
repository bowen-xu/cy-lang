"""Compose the true recursive closure for try/finally fast-path analysis."""

from cyc.mir.exception_finally_body_analysis import ExceptionFinallyBodyAnalysisMixin
from cyc.mir.exception_finally_cleanup_lowering import (
    ExceptionFinallyCleanupLoweringMixin,
)
from cyc.mir.exception_finally_cleanup_regions import (
    ExceptionFinallyCleanupRegionsMixin,
)
from cyc.mir.exception_finally_loop_analysis import ExceptionFinallyLoopAnalysisMixin
from cyc.mir.exception_finally_nested_analysis import (
    ExceptionFinallyNestedAnalysisMixin,
)
from cyc.mir.exception_finally_return_analysis import (
    ExceptionFinallyReturnAnalysisMixin,
)
from cyc.mir.exception_finally_shape_analysis import ExceptionFinallyShapeAnalysisMixin
from cyc.mir.exception_finally_unwind_analysis import (
    ExceptionFinallyUnwindAnalysisMixin,
)
from cyc.mir.exception_raise_fast_path_primitives import (
    ExceptionRaiseFastPathPrimitivesMixin,
)
from cyc.mir.exception_try_finally_shape_analysis import (
    ExceptionTryFinallyShapeAnalysisMixin,
)
from cyc.mir.exception_try_shape_analysis import ExceptionTryShapeAnalysisMixin
from cyc.mir.exception_zero_cost_call_analysis import ExceptionZeroCostCallAnalysisMixin
from cyc.mir.exception_zero_cost_statement_support import (
    ExceptionZeroCostStatementSupportMixin,
)

__all__: list[str] = ["ExceptionTryFinallyFastPathAnalyzer"]


class ExceptionTryFinallyFastPathAnalyzer(
    ExceptionTryShapeAnalysisMixin,
    ExceptionTryFinallyShapeAnalysisMixin,
    ExceptionRaiseFastPathPrimitivesMixin,
    ExceptionZeroCostStatementSupportMixin,
    ExceptionFinallyUnwindAnalysisMixin,
    ExceptionFinallyShapeAnalysisMixin,
    ExceptionFinallyReturnAnalysisMixin,
    ExceptionFinallyLoopAnalysisMixin,
    ExceptionFinallyBodyAnalysisMixin,
    ExceptionFinallyNestedAnalysisMixin,
    ExceptionZeroCostCallAnalysisMixin,
    ExceptionFinallyCleanupLoweringMixin,
    ExceptionFinallyCleanupRegionsMixin,
):
    """Resolve mutually recursive try/finally fast-path predicates on a single analyzer."""
