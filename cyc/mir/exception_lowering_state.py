"""拥有 raise 与 zero-cost cleanup lowering 的运行时状态。"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import HirType, HirVarDecl
from cyc.mir.cleanup_contract import CleanupEntry, CleanupRangeContext
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.eh import (
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirEHRegion,
)
from cyc.mir.exception_abi import ExceptionBindingSlotsRegistry
from cyc.mir.exception_lowering_contract import (
    ExceptionLoweringStateSlots,
    ExceptionTryTransferFrame,
)
from cyc.mir.function_contract import MirFunctionContextState
from cyc.mir.ir import MirBasicBlock
from cyc.mir.lower_contract import FinallyFrame

__all__: list[str] = ["ExceptionLoweringStateMixin"]


class ExceptionLoweringStateMixin:
    """集中拥有一次 lowerer 生命周期内的异常控制流状态。"""

    if TYPE_CHECKING:

        @property
        def _function_context(self) -> MirFunctionContextState: ...

        @_function_context.setter
        def _function_context(self, value: MirFunctionContextState) -> None:
            _ = value

        @property
        def _current_block(self) -> MirBasicBlock: ...

        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None:
            _ = value

        @property
        def _zero_cost_eh_region_stack(self) -> list[MirEHRegion]: ...

        @_zero_cost_eh_region_stack.setter
        def _zero_cost_eh_region_stack(self, value: list[MirEHRegion]) -> None:
            _ = value

    @property
    def _cleanup_vars(self) -> list[CleanupEntry]:
        """返回当前函数 cleanup ownership 的共享列表。"""

        return self._function_context.cleanup_entries

    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None:
        self._function_context.cleanup_entries = value

    @property
    def _scope_stack(self) -> list[int]:
        """返回当前函数 cleanup scope 的共享栈。"""

        return self._function_context.scope_stack

    @_scope_stack.setter
    def _scope_stack(self, value: list[int]) -> None:
        self._function_context.scope_stack = value

    def __init__(self) -> None:
        # 组合根会在委托 MRO 前安装 context；独立 EH probe 也需要最小 context。
        self._function_context = MirFunctionContextState.create()
        self._current_block = cast(MirBasicBlock, cast(object, None))
        self._cleanup_vars = []
        self._scope_stack = []
        self._active_cleanup_range_context: CleanupRangeContext | None = None
        self._constructor_initialized_fields_stack: list[set[str]] = []
        self._constructor_cleanup_context_stack: list[ConstructorCleanupContext] = []
        self._zero_cost_eh_region_stack = []
        self._finally_stack: list[FinallyFrame] = []
        self._emitting_zero_cost_cleanup_landing: bool = False
        self._reset_exception_lowering_state()

    def _init_exception_lowering_state(self) -> None:
        """初始化一次 lowerer 生命周期内的异常状态。"""

        self._reset_exception_lowering_state()

    def activate_mir_block(self, block: MirBasicBlock) -> None:
        """把后续异常 lowering 输出切换到指定 basic block。"""

        self._current_block = block

    def replace_cleanup_entries(self, entries: list[CleanupEntry]) -> None:
        """原子替换当前函数的 cleanup ownership 列表。"""

        self._cleanup_vars = entries

    def replace_zero_cost_catch_cleanup_stack(
        self,
        replacement: list[MirCatchCleanupLayout],
    ) -> list[MirCatchCleanupLayout]:
        """替换 active catch cleanup 栈并返回旧栈。"""

        previous = self._zero_cost_catch_cleanup_stack
        self._zero_cost_catch_cleanup_stack = replacement
        return previous

    def set_catch_body_consumption_suppressed(self, suppressed: bool) -> None:
        """设置 catch body consumption 的临时抑制状态。"""

        self._suppress_zero_cost_catch_body_consumption = suppressed

    def set_zero_cost_cleanup_landing(self, active: bool) -> bool:
        """切换 cleanup landing 状态并返回旧值。"""

        previous = self._emitting_zero_cost_cleanup_landing
        self._emitting_zero_cost_cleanup_landing = active
        return previous

    def _reset_exception_lowering_state(self) -> None:
        self._exception_binding_slots: ExceptionBindingSlotsRegistry = (
            ExceptionBindingSlotsRegistry()
        )
        self._exc_state: ExceptionLoweringStateSlots | None = None
        self._try_stack: list[ExceptionTryTransferFrame] = []
        self._except_exception_type_stack: list[MirCatchLandingSequence] = []
        self._except_exception_payload_class_stack: list[str | None] = []
        self._except_exception_decl_stack: list[HirVarDecl | None] = []
        self._except_binding_resolved_types: dict[int, HirType] = {}
        self._except_record_view_alias_stack: list[set[str]] = []
        self._finally_pending_exception_stack: list[
            ExceptionLoweringStateSlots | None
        ] = []
        self._zero_cost_finally_pending_exception_stack: list[
            MirCatchLandingSequence | None
        ] = []
        self._zero_cost_eh_region_stack = []
        self._finally_stack = []
        self._scope_stack = []
        self._active_cleanup_range_context = None
        self._constructor_initialized_fields_stack = []
        self._constructor_cleanup_context_stack = []
        self._zero_cost_catch_sequence_stack: list[MirCatchLandingSequence] = []
        self._zero_cost_catch_cleanup_stack: list[MirCatchCleanupLayout] = []
        self._zero_cost_try_transferred_class_cleanup_stack: list[set[str]] = []
        self._suppress_zero_cost_catch_body_consumption: bool = False
        self._zero_cost_builtin_throw_helpers: dict[
            tuple[str, tuple[str, str | None]],
            str,
        ] = {}

    def _active_except_binding_resolved_type(
        self,
        declaration: HirVarDecl,
    ) -> HirType | None:
        """返回 catch 绑定的 MIR-owned 类型事实，不写回 HIR。"""

        return self._except_binding_resolved_types.get(
            id(declaration), declaration.resolved_type
        )
