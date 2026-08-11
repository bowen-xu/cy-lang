"""MIR lowering helpers for the current built-in exception model."""

from __future__ import annotations

from contextlib import contextmanager

from collections.abc import Iterator

from dataclasses import dataclass

from enum import Enum

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_class_matches, exception_matches

from cyc.hir.class_layout import direct_nominal_base_names

from cyc.hir.decorators import decorators_mark_const_method

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirArrayConsExpr,
    HirArrayType,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDel,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFuncType,
    HirFunction,
    HirIf,
    HirIListType,
    HirIsinstance,
    HirLiteral,
    HirDictLiteral,
    HirDictType,
    HirListLiteral,
    HirListType,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirNonlocal,
    HirPass,
    HirGlobal,
    HirPrimitiveType,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTry,
    HirType,
    HirTypeExpr,
    HirTypeAlias,
    HirTupleLiteral,
    HirTupleType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVrefType,
    HirWhile,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)

from cyc.hir.type_normalization import is_variant_family_type

from cyc.hir.traversal import direct_hir_children

from cyc.mir.callable_tracking import CallableTrackingMixin

from cyc.mir.exception_abi import (
    ExceptionBindingSlotsRegistry,
    ExceptionObjectSlots,
    ExceptionLoweringMode,
    builtin_exception_type_id,
    exception_record_field,
    exception_record_value_type,
    exception_object_slots,
    exception_object_value_type,
    exception_object_value_field,
    exception_object_values,
)

from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEHRegion,
    MirEndCatchInstr,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
    build_try_catch_layout,
)

from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode

from cyc.mir.scalar_slots import ScalarSlotLoweringMixin

from cyc.mir.exception_context import ExceptionAbiContextMixin

from cyc.mir.exception_state_ops import ExplicitExceptionOpsMixin

_ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP = "__cy_dynamic_payload_cleanup__"

_ZERO_COST_RECORD_ONLY_BINDING_FIELDS = frozenset({"message", "type_id"})

class _ExceptBindingUseKind(Enum):
    UNUSED = "unused"
    ZERO_COST_RECORD_VIEW = "zero_cost_record_view"
    PAYLOAD_FIELD = "payload_field"
    DYNAMIC_PAYLOAD = "dynamic_payload"

@dataclass(slots=True)
class _TryCallableContext:
    """到达目标 try 前，一条控制流路径上已证明的 callable storage 状态。"""

    clean_callable_names: set[str]
    clean_callable_list_names: set[str]
    clean_callable_dict_names: set[str]
    clean_callable_set_names: set[str]
    clean_callable_tuple_names: set[str]
    clean_callable_array_names: set[str]
    clean_callable_list_iterator_names: set[str]
    clean_callable_set_iterator_names: set[str]
    clean_callable_tuple_iterator_names: set[str]
    clean_callable_array_iterator_names: set[str]
    clean_callable_dict_view_iterator_names: set[str]
    legacy_callable_boundary_names: set[str]

    @classmethod
    def from_normalized_context(
        cls,
        clean_context: dict[str, set[str]],
        legacy_callable_boundary_names: set[str] | None,
    ) -> "_TryCallableContext":
        """从统一 normalize helper 的结果建立可变路径状态。"""

        values = {
            field_name: clean_context[field_name]
            for field_name in cls.__slots__
            if field_name != "legacy_callable_boundary_names"
        }
        values["legacy_callable_boundary_names"] = set(
            () if legacy_callable_boundary_names is None else legacy_callable_boundary_names
        )
        return cls(**values)

    def copy(self) -> "_TryCallableContext":
        """复制路径状态，防止分支内证明泄漏到兄弟路径。"""

        return _TryCallableContext(
            **{
                field_name: set(getattr(self, field_name))
                for field_name in self.__slots__
            }
        )

    def as_support_kwargs(self) -> dict[str, set[str]]:
        """复制为现有 zero-cost support 判定 API 接受的关键字参数。"""

        return {
            field_name: set(getattr(self, field_name))
            for field_name in self.__slots__
        }

    def as_mutable_support_kwargs(self) -> dict[str, set[str]]:
        """以原集合传递路径状态，供递归校验原地推进当前分支。"""

        return {
            field_name: getattr(self, field_name)
            for field_name in self.__slots__
        }

    def retain_common_proofs(self, paths: list["_TryCallableContext"]) -> None:
        """仅保留所有后继路径都成立的 callable storage 证明。"""

        for field_name in self.__slots__:
            values = getattr(self, field_name)
            values.intersection_update(*(getattr(path, field_name) for path in paths))

    def as_zero_cost_support_context(self) -> dict[str, set[str]]:
        """适配旧 support helper 的短键名，同时保持集合引用可原地更新。"""

        return {
            "callable": self.clean_callable_names,
            "callable_list": self.clean_callable_list_names,
            "callable_dict": self.clean_callable_dict_names,
            "callable_set": self.clean_callable_set_names,
            "callable_tuple": self.clean_callable_tuple_names,
            "callable_array": self.clean_callable_array_names,
            "callable_list_iterator": self.clean_callable_list_iterator_names,
            "callable_set_iterator": self.clean_callable_set_iterator_names,
            "callable_tuple_iterator": self.clean_callable_tuple_iterator_names,
            "callable_array_iterator": self.clean_callable_array_iterator_names,
            "callable_dict_view_iterator": self.clean_callable_dict_view_iterator_names,
            "legacy_callable_boundary": self.legacy_callable_boundary_names,
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }

from ._exception_lowering_raise_construction_01 import _ExceptionLoweringRaiseConstruction01
from ._exception_lowering_raise_construction_02 import _ExceptionLoweringRaiseConstruction02
from ._exception_lowering_raise_construction_03 import _ExceptionLoweringRaiseConstruction03
from ._exception_lowering_raise_construction_04 import _ExceptionLoweringRaiseConstruction04
from ._exception_lowering_raise_construction_05 import _ExceptionLoweringRaiseConstruction05
from ._exception_lowering_constructor_cleanup_01 import _ExceptionLoweringConstructorCleanup01
from ._exception_lowering_effect_summary_01 import _ExceptionLoweringEffectSummary01
from ._exception_lowering_unwind_analysis_02 import _ExceptionLoweringUnwindAnalysis02
from ._exception_lowering_unwind_analysis_03 import _ExceptionLoweringUnwindAnalysis03
from ._exception_lowering_unwind_analysis_04 import _ExceptionLoweringUnwindAnalysis04
from ._exception_lowering_unwind_analysis_05 import _ExceptionLoweringUnwindAnalysis05
from ._exception_lowering_unwind_analysis_06 import _ExceptionLoweringUnwindAnalysis06
from ._exception_lowering_unwind_analysis_07 import _ExceptionLoweringUnwindAnalysis07
from ._exception_lowering_unwind_analysis_08 import _ExceptionLoweringUnwindAnalysis08
from ._exception_lowering_unwind_analysis_09 import _ExceptionLoweringUnwindAnalysis09
from ._exception_lowering_unwind_analysis_10 import _ExceptionLoweringUnwindAnalysis10
from ._exception_lowering_unwind_analysis_11 import _ExceptionLoweringUnwindAnalysis11
from ._exception_lowering_try_fast_path_01 import _ExceptionLoweringTryFastPath01
from ._exception_lowering_try_fast_path_02 import _ExceptionLoweringTryFastPath02
from ._exception_lowering_try_fast_path_03 import _ExceptionLoweringTryFastPath03
from ._exception_lowering_try_fast_path_04 import _ExceptionLoweringTryFastPath04
from ._exception_lowering_try_fast_path_05 import _ExceptionLoweringTryFastPath05
from ._exception_lowering_try_fast_path_06 import _ExceptionLoweringTryFastPath06
from ._exception_lowering_try_fast_path_07 import _ExceptionLoweringTryFastPath07
from ._exception_lowering_catch_binding_analysis_01 import _ExceptionLoweringCatchBindingAnalysis01
from ._exception_lowering_catch_binding_analysis_02 import _ExceptionLoweringCatchBindingAnalysis02
from ._exception_lowering_catch_binding_analysis_03 import _ExceptionLoweringCatchBindingAnalysis03
from ._exception_lowering_catch_binding_analysis_04 import _ExceptionLoweringCatchBindingAnalysis04
from ._exception_lowering_catch_binding_analysis_05 import _ExceptionLoweringCatchBindingAnalysis05
from ._exception_lowering_catch_binding_analysis_06 import _ExceptionLoweringCatchBindingAnalysis06
from ._exception_lowering_catch_binding_analysis_07 import _ExceptionLoweringCatchBindingAnalysis07
from ._exception_lowering_catch_binding_analysis_08 import _ExceptionLoweringCatchBindingAnalysis08
from ._exception_lowering_catch_binding_analysis_09 import _ExceptionLoweringCatchBindingAnalysis09
from ._exception_lowering_payload_borrow_safety_01 import _ExceptionLoweringPayloadBorrowSafety01
from ._exception_lowering_payload_borrow_safety_02 import _ExceptionLoweringPayloadBorrowSafety02
from ._exception_lowering_payload_borrow_safety_03 import _ExceptionLoweringPayloadBorrowSafety03
from ._exception_lowering_payload_borrow_safety_04 import _ExceptionLoweringPayloadBorrowSafety04
from ._exception_lowering_payload_borrow_safety_05 import _ExceptionLoweringPayloadBorrowSafety05
from ._exception_lowering_finally_fast_path_01 import _ExceptionLoweringFinallyFastPath01
from ._exception_lowering_finally_fast_path_02 import _ExceptionLoweringFinallyFastPath02
from ._exception_lowering_finally_fast_path_03 import _ExceptionLoweringFinallyFastPath03
from ._exception_lowering_finally_fast_path_04 import _ExceptionLoweringFinallyFastPath04
from ._exception_lowering_finally_fast_path_05 import _ExceptionLoweringFinallyFastPath05
from ._exception_lowering_finally_fast_path_06 import _ExceptionLoweringFinallyFastPath06
from ._exception_lowering_finally_fast_path_07 import _ExceptionLoweringFinallyFastPath07
from ._exception_lowering_finally_fast_path_08 import _ExceptionLoweringFinallyFastPath08
from ._exception_lowering_finally_fast_path_09 import _ExceptionLoweringFinallyFastPath09
from ._exception_lowering_zero_cost_lowering_01 import _ExceptionLoweringZeroCostLowering01
from ._exception_lowering_zero_cost_lowering_02 import _ExceptionLoweringZeroCostLowering02
from ._exception_lowering_zero_cost_lowering_03 import _ExceptionLoweringZeroCostLowering03
from ._exception_lowering_zero_cost_lowering_04 import _ExceptionLoweringZeroCostLowering04
from ._exception_lowering_zero_cost_lowering_05 import _ExceptionLoweringZeroCostLowering05
from ._exception_lowering_zero_cost_lowering_06 import _ExceptionLoweringZeroCostLowering06

__all__: list[str] = ["ExceptionLoweringMixin"]


class ExceptionLoweringMixin(
    _ExceptionLoweringRaiseConstruction01,
    _ExceptionLoweringRaiseConstruction02,
    _ExceptionLoweringRaiseConstruction03,
    _ExceptionLoweringRaiseConstruction04,
    _ExceptionLoweringRaiseConstruction05,
    _ExceptionLoweringConstructorCleanup01,
    _ExceptionLoweringEffectSummary01,
    _ExceptionLoweringUnwindAnalysis02,
    _ExceptionLoweringUnwindAnalysis03,
    _ExceptionLoweringUnwindAnalysis04,
    _ExceptionLoweringUnwindAnalysis05,
    _ExceptionLoweringUnwindAnalysis06,
    _ExceptionLoweringUnwindAnalysis07,
    _ExceptionLoweringUnwindAnalysis08,
    _ExceptionLoweringUnwindAnalysis09,
    _ExceptionLoweringUnwindAnalysis10,
    _ExceptionLoweringUnwindAnalysis11,
    _ExceptionLoweringTryFastPath01,
    _ExceptionLoweringTryFastPath02,
    _ExceptionLoweringTryFastPath03,
    _ExceptionLoweringTryFastPath04,
    _ExceptionLoweringTryFastPath05,
    _ExceptionLoweringTryFastPath06,
    _ExceptionLoweringTryFastPath07,
    _ExceptionLoweringCatchBindingAnalysis01,
    _ExceptionLoweringCatchBindingAnalysis02,
    _ExceptionLoweringCatchBindingAnalysis03,
    _ExceptionLoweringCatchBindingAnalysis04,
    _ExceptionLoweringCatchBindingAnalysis05,
    _ExceptionLoweringCatchBindingAnalysis06,
    _ExceptionLoweringCatchBindingAnalysis07,
    _ExceptionLoweringCatchBindingAnalysis08,
    _ExceptionLoweringCatchBindingAnalysis09,
    _ExceptionLoweringPayloadBorrowSafety01,
    _ExceptionLoweringPayloadBorrowSafety02,
    _ExceptionLoweringPayloadBorrowSafety03,
    _ExceptionLoweringPayloadBorrowSafety04,
    _ExceptionLoweringPayloadBorrowSafety05,
    _ExceptionLoweringFinallyFastPath01,
    _ExceptionLoweringFinallyFastPath02,
    _ExceptionLoweringFinallyFastPath03,
    _ExceptionLoweringFinallyFastPath04,
    _ExceptionLoweringFinallyFastPath05,
    _ExceptionLoweringFinallyFastPath06,
    _ExceptionLoweringFinallyFastPath07,
    _ExceptionLoweringFinallyFastPath08,
    _ExceptionLoweringFinallyFastPath09,
    _ExceptionLoweringZeroCostLowering01,
    _ExceptionLoweringZeroCostLowering02,
    _ExceptionLoweringZeroCostLowering03,
    _ExceptionLoweringZeroCostLowering04,
    _ExceptionLoweringZeroCostLowering05,
    _ExceptionLoweringZeroCostLowering06,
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
