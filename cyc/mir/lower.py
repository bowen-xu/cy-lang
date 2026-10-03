"""HIR → MIR lowering.

Transforms fully-resolved HIR into MIR (CFG + three-address code).
For the minimal subset, handles:
- Function definitions (entry/exit blocks)
- Integer/float literals
- Binary operations
- Return statements
- Variable declarations

Reading guide: this class is a dispatcher assembled from feature mixins. Start
with ``cyc.mir.ir`` for the data model, then read ``_lower_stmt`` here to learn
which mixin owns each language feature. Lowering should consume resolved HIR
metadata rather than redo name/type/overload decisions.
"""

from abc import ABC
from typing import cast, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import (
    HirFunction,
)
from cyc.mir.array_membership import ArrayMembershipLoweringMixin
from cyc.mir.assignments import AssignmentLoweringMixin
from cyc.mir.class_assign import ClassAssignLoweringMixin
from cyc.mir.cleanup import CleanupLoweringMixin
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.constructors import ConstructorCallLoweringMixin
from cyc.mir.contains_calls import ContainsCallLoweringMixin
from cyc.mir.control_flow import ControlFlowLoweringMixin
from cyc.mir.dict_view_membership import DictViewMembershipLoweringMixin
from cyc.mir.dict_views import DictViewLoweringMixin
from cyc.mir.exceptions import ExceptionLoweringMixin
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.expression_calls import CallExpressionLoweringMixin
from cyc.mir.expression_constructors import ConstructorExpressionLoweringMixin
from cyc.mir.expressions import ExpressionLoweringMixin
from cyc.mir.function_contract import (
    FunctionCaptureParameterModes,
    FunctionExecutionState,
    MirCallableStorageState,
    MirFunctionContextState,
    MirLoopState,
    MirLoweringAnalysisState,
)
from cyc.mir.function_params import FunctionParamLoweringMixin
from cyc.mir.functions import FunctionLoweringMixin
from cyc.mir.globals import GlobalVariableLoweringMixin
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirVar,
)
from cyc.mir.lifetimes import LifetimeLoweringMixin
from cyc.mir.list_membership import ListMembershipLoweringMixin
from cyc.mir.loops import LoopLoweringMixin
from cyc.mir.lower_aggregate_returns import AggregateReturnLoweringMixin
from cyc.mir.lower_container_returns import ContainerReturnLoweringMixin
from cyc.mir.lower_return_dispatch import ReturnDispatchLoweringMixin
from cyc.mir.lower_statement_finally import StatementFinallyLoweringMixin
from cyc.mir.lowering_capabilities import validate_mir_lowering_capabilities
from cyc.mir.lowering_module_session import MirLoweringModuleSession
from cyc.mir.lowering_session import MirLoweringSession
from cyc.mir.lowering_session_facade import MirLoweringSessionFacade
from cyc.mir.lvalues import LvalueLoweringMixin
from cyc.mir.membership import MembershipExpressionLoweringMixin
from cyc.mir.reflection import ReflectionLoweringMixin
from cyc.mir.sequence_membership import SequenceMembershipLoweringMixin
from cyc.mir.tuple_membership import TupleMembershipLoweringMixin
from cyc.mir.tuples import TupleLoweringMixin
from cyc.mir.type_helpers import MirTypeHelperMixin
from cyc.mir.variables import VariableLoweringMixin
from cyc.mir.variants import VariantLoweringMixin

__all__: list[str] = ["MirLowerer"]


class MirLowerer(
    StatementFinallyLoweringMixin,
    ReturnDispatchLoweringMixin,
    ContainerReturnLoweringMixin,
    AggregateReturnLoweringMixin,
    MirLoweringSessionFacade,
    ArrayMembershipLoweringMixin,
    AssignmentLoweringMixin,
    ClassAssignLoweringMixin,
    CleanupLoweringMixin,
    ContainsCallLoweringMixin,
    ControlFlowLoweringMixin,
    ConstructorCallLoweringMixin,
    DictViewMembershipLoweringMixin,
    DictViewLoweringMixin,
    ExceptionLoweringMixin,
    CallExpressionLoweringMixin,
    ConstructorExpressionLoweringMixin,
    ExpressionHelperMixin,
    ExpressionLoweringMixin,
    FunctionParamLoweringMixin,
    FunctionLoweringMixin,
    GlobalVariableLoweringMixin,
    ListMembershipLoweringMixin,
    MembershipExpressionLoweringMixin,
    LifetimeLoweringMixin,
    LoopLoweringMixin,
    LvalueLoweringMixin,
    ReflectionLoweringMixin,
    SequenceMembershipLoweringMixin,
    TupleMembershipLoweringMixin,
    TupleLoweringMixin,
    VariableLoweringMixin,
    VariantLoweringMixin,
    MirTypeHelperMixin,
    ABC,
):
    """Lower HIR to MIR.

    The large inheritance list is intentional: each mixin owns one feature
    family, while this class owns shared state such as current block, scopes,
    cleanup stacks, exception context, and match narrowing maps.
    """

    _session: MirLoweringSession
    _saved_internal_module_state_value: FunctionExecutionState | None

    @property
    @override
    def _module_session(self) -> MirLoweringModuleSession:
        """返回当前 lowering session 的模块状态。"""

        return self._session.module

    @_module_session.setter
    def _module_session(self, value: MirLoweringModuleSession) -> None:
        self._session.module = value

    @property
    @override
    def _function_context(self) -> MirFunctionContextState:
        """返回当前 lowering session 的函数状态。"""

        return self._session.function

    @_function_context.setter
    def _function_context(self, value: MirFunctionContextState) -> None:
        self._session.function = value

    @property
    @override
    def _analysis_state(self) -> MirLoweringAnalysisState:
        """返回当前 lowering session 的分析状态。"""

        return self._session.analysis

    @_analysis_state.setter
    def _analysis_state(self, value: MirLoweringAnalysisState) -> None:
        self._session.analysis = value

    @property
    @override
    def _callable_storage_state(self) -> MirCallableStorageState:
        """返回当前 lowering session 的 callable-storage 状态。"""

        return self._session.callable_storage

    @_callable_storage_state.setter
    def _callable_storage_state(self, value: MirCallableStorageState) -> None:
        self._session.callable_storage = value

    @property
    @override
    def _loop_state(self) -> MirLoopState:
        """返回当前 lowering session 的循环状态。"""

        return self._session.loop

    @_loop_state.setter
    def _loop_state(self, value: MirLoopState) -> None:
        self._session.loop = value

    @property
    @override
    def _saved_internal_module_state(self) -> FunctionExecutionState | None:
        return self._saved_internal_module_state_value

    @_saved_internal_module_state.setter
    def _saved_internal_module_state(
        self, value: FunctionExecutionState | None
    ) -> None:
        self._saved_internal_module_state_value = value

    def __init__(self, *, externalize_imported_dependencies: bool = False) -> None:
        # Exception state mixins initialize the zero-cost region stack during
        # ``super().__init__``; install its backing session before that call so
        # the delegated property remains valid throughout MRO construction.
        self._session = MirLoweringSession.create()
        super().__init__()
        # Step 1：先校验 ownership/ABI/unwind 能力，避免缺失 mixin 时静默选择不安全默认值。
        validate_mir_lowering_capabilities(self)
        # 保持 session owner identity；初始化阶段由 EH mixin 写入的临时 state
        # 在能力校验后统一清空，但不再替换 composition root 持有的 session 对象。
        self._session.reset()
        self._externalize_imported_dependencies: bool = externalize_imported_dependencies
        # 函数/block/变量由 function context 统一拥有；feature fragment 只消费
        # 已进入 lowering 后的非空视图，快照仍显式保留这个生命周期边界。
        # 模块级声明、nested function 与 ABI 索引由 ``_module_session`` 持有。
        self._saved_internal_module_state_value = None
        self._saved_internal_module_state = None
        # HIR 已完成语义解析后 effect 不再变化；按 function identity 缓存根查询，
        # 避免 eligibility 与各 lowering consumer 重复遍历同一调用图。

    @property
    @override
    def _by_ref_capture_names(self) -> set[str]:
        return self._function_context.by_ref_capture_names

    @_by_ref_capture_names.setter
    def _by_ref_capture_names(self, value: set[str]) -> None:
        self._function_context.by_ref_capture_names = value

    @property
    @override
    def _capture_parameter_modes(self) -> FunctionCaptureParameterModes:
        return self._function_context.capture_parameter_modes

    @_capture_parameter_modes.setter
    def _capture_parameter_modes(self, value: FunctionCaptureParameterModes) -> None:
        self._function_context.capture_parameter_modes = value

    @property
    @override
    def _current_function_origin_module(self) -> str | None:
        return self._function_context.current_origin_module

    @_current_function_origin_module.setter
    def _current_function_origin_module(self, value: str | None) -> None:
        self._function_context.current_origin_module = value

    @property
    @override
    def _current_hir_func(self) -> HirFunction | None:
        return self._function_context.current_hir_function

    @_current_hir_func.setter
    def _current_hir_func(self, value: HirFunction | None) -> None:
        self._function_context.current_hir_function = value

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]:
        return self._function_context.match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(
        self, value: list[dict[str, MirVar | None]]
    ) -> None:
        self._function_context.match_narrowing_stack = value

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        return self._function_context.grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._function_context.grounding = value

    @property
    @override
    def _current_func(self) -> MirFunction:
        return cast(MirFunction, self._function_context.current_function)

    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None:
        self._function_context.current_function = value

    @property
    @override
    def _current_block(self) -> MirBasicBlock:
        """返回当前函数 block 的受控非空视图。"""

        return cast(MirBasicBlock, self._function_context.current_block)

    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None:
        self._function_context.current_block = value

    @property
    @override
    def _var_map(self) -> dict[str, MirVar]:
        """返回当前函数变量表的受控视图。"""

        return self._function_context.variables

    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None:
        self._function_context.variables = value

    @property
    @override
    def _cleanup_vars(self) -> list[CleanupEntry]:
        """返回当前函数 cleanup ownership 的受控视图。"""

        return self._function_context.cleanup_entries

    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None:
        self._function_context.cleanup_entries = value
