"""MIR lowering helpers for the current built-in exception model."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirVarDecl,
)
from cyc.mir.callable_tracking import CallableTrackingMixin
from cyc.mir.exception_abi import (
    ExceptionBindingSlotsRegistry,
    ExceptionObjectSlots,
)
from cyc.mir.exception_body_unwind_analysis import ExceptionBodyUnwindAnalysisMixin
from cyc.mir.exception_catch_binding_analysis import ExceptionCatchBindingAnalysisMixin
from cyc.mir.exception_catch_body_analysis import ExceptionCatchBodyAnalysisMixin
from cyc.mir.exception_catch_payload_cleanup import (
    ExceptionCatchPayloadCleanupMixin,
)
from cyc.mir.exception_catch_payload_fields import (
    ExceptionCatchPayloadFieldAnalysisMixin,
)
from cyc.mir.exception_catch_statement_analysis import (
    ExceptionCatchStatementAnalysisMixin,
)
from cyc.mir.exception_constructor_cleanup import ExceptionConstructorCleanupMixin
from cyc.mir.exception_context import ExceptionAbiContextMixin
from cyc.mir.exception_effect_summary import ExceptionEffectSummaryMixin
from cyc.mir.exception_finally_cleanup_lowering import (
    ExceptionFinallyCleanupLoweringMixin,
)
from cyc.mir.exception_finally_cleanup_regions import (
    ExceptionFinallyCleanupRegionsMixin,
)
from cyc.mir.exception_lowering_state import ExceptionLoweringStateMixin
from cyc.mir.exception_nested_try_unwind_analysis import (
    ExceptionNestedTryUnwindAnalysisMixin,
)
from cyc.mir.exception_payload_borrow_analysis import (
    ExceptionPayloadBorrowAnalysisMixin,
)
from cyc.mir.exception_payload_cleanup import ExceptionPayloadCleanupMixin
from cyc.mir.exception_payload_escape_analysis import (
    ExceptionPayloadEscapeAnalysisMixin,
)
from cyc.mir.exception_payload_type_analysis import ExceptionPayloadTypeAnalysisMixin
from cyc.mir.exception_raise_callable_context import ExceptionRaiseCallableContextMixin
from cyc.mir.exception_raise_constructor_cleanup import (
    ExceptionRaiseConstructorCleanupMixin,
)
from cyc.mir.exception_raise_dispatch import ExceptionRaiseDispatchMixin
from cyc.mir.exception_raise_object_construction import (
    ExceptionRaiseObjectConstructionMixin,
)
from cyc.mir.exception_raise_unwind_analysis import ExceptionRaiseUnwindAnalysisMixin
from cyc.mir.exception_raise_zero_cost_support import (
    ExceptionRaiseZeroCostSupportMixin,
)
from cyc.mir.exception_record_queries import ExceptionRecordQueryMixin
from cyc.mir.exception_reraise_transfer import ExceptionReraiseTransferMixin
from cyc.mir.exception_state_ops import ExplicitExceptionOpsMixin
from cyc.mir.exception_statement_unwind_analysis import (
    ExceptionStatementUnwindAnalysisMixin,
)
from cyc.mir.exception_try_callable_context import ExceptionTryCallableContextMixin
from cyc.mir.exception_try_catch_lowering import ExceptionTryCatchLoweringMixin
from cyc.mir.exception_try_except_unwind_analysis import (
    ExceptionTryExceptUnwindAnalysisMixin,
)
from cyc.mir.exception_try_finally_fast_path import (
    ExceptionTryFinallyFastPathAnalyzer,
)
from cyc.mir.exception_try_finally_unwind_analysis import (
    ExceptionTryFinallyUnwindAnalysisMixin,
)
from cyc.mir.exception_try_orchestration import ExceptionTryOrchestrationMixin
from cyc.mir.exception_unwind_call_analysis import ExceptionUnwindCallAnalysisMixin
from cyc.mir.exception_unwind_callable_dispatch import (
    ExceptionUnwindCallableDispatchMixin,
)
from cyc.mir.exception_unwind_target_analysis import ExceptionUnwindTargetAnalysisMixin
from cyc.mir.exception_unwind_traversal import ExceptionUnwindTraversalMixin
from cyc.mir.scalar_slots import ScalarSlotLoweringMixin

__all__: list[str] = ["ExceptionLoweringMixin"]


class ExceptionLoweringMixin(
    ExceptionLoweringStateMixin,
    ExceptionRaiseDispatchMixin,
    ExceptionRaiseZeroCostSupportMixin,
    ExceptionRaiseCallableContextMixin,
    ExceptionRaiseObjectConstructionMixin,
    ExceptionRaiseConstructorCleanupMixin,
    ExceptionConstructorCleanupMixin,
    ExceptionEffectSummaryMixin,
    ExceptionUnwindTargetAnalysisMixin,
    ExceptionTryExceptUnwindAnalysisMixin,
    ExceptionUnwindTraversalMixin,
    ExceptionNestedTryUnwindAnalysisMixin,
    ExceptionBodyUnwindAnalysisMixin,
    ExceptionStatementUnwindAnalysisMixin,
    ExceptionTryFinallyUnwindAnalysisMixin,
    ExceptionUnwindCallAnalysisMixin,
    ExceptionUnwindCallableDispatchMixin,
    ExceptionRaiseUnwindAnalysisMixin,
    ExceptionTryOrchestrationMixin,
    ExceptionTryCallableContextMixin,
    ExceptionTryFinallyFastPathAnalyzer,
    ExceptionCatchBodyAnalysisMixin,
    ExceptionCatchStatementAnalysisMixin,
    ExceptionRecordQueryMixin,
    ExceptionCatchBindingAnalysisMixin,
    ExceptionCatchPayloadFieldAnalysisMixin,
    ExceptionPayloadBorrowAnalysisMixin,
    ExceptionPayloadTypeAnalysisMixin,
    ExceptionPayloadEscapeAnalysisMixin,
    ExceptionFinallyCleanupLoweringMixin,
    ExceptionFinallyCleanupRegionsMixin,
    ExceptionTryCatchLoweringMixin,
    ExceptionReraiseTransferMixin,
    ExceptionCatchPayloadCleanupMixin,
    ExceptionPayloadCleanupMixin,
    CallableTrackingMixin,
    ExceptionAbiContextMixin,
    ExplicitExceptionOpsMixin,
    ScalarSlotLoweringMixin,
):
    """组合 raise、unwind、catch、finally 与 payload cleanup 职责。"""

    _exception_binding_slots: ExceptionBindingSlotsRegistry

    def _bind_exception_slots(
        self,
        declaration: HirVarDecl,
        slots: ExceptionObjectSlots,
        *,
        payload_class_name: str | None,
    ) -> None:
        """在当前 lowerer 中记录 except 绑定的 MIR slot。"""

        self._exception_binding_slots.bind(
            declaration,
            slots,
            payload_class_name=payload_class_name,
        )

    def _exception_slots_for_binding(
        self,
        declaration: HirVarDecl | None,
    ) -> ExceptionObjectSlots | None:
        """从当前 lowerer 读取 except 绑定的 MIR slot。"""

        return self._exception_binding_slots.get(declaration)
