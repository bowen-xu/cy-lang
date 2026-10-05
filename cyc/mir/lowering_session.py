"""MIR lowering composition root 的统一状态容器。"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.mir.exception_lowering_state import MirExceptionLoweringState
from cyc.mir.function_contract import (
    MirCallableStorageState,
    MirFunctionContextState,
    MirLoopState,
    MirLoweringAnalysisState,
)
from cyc.mir.lowering_module_session import MirLoweringModuleSession

__all__: list[str] = ["MirLoweringSession"]


@dataclass(slots=True)
class MirLoweringSession:
    """统一拥有一个 MIR lowering 实例的模块与函数状态。"""

    module: MirLoweringModuleSession
    function: MirFunctionContextState
    analysis: MirLoweringAnalysisState
    callable_storage: MirCallableStorageState
    loop: MirLoopState
    exception: MirExceptionLoweringState
    externalize_imported_dependencies: bool

    @classmethod
    def create(cls) -> MirLoweringSession:
        """创建一个空的 MIR lowering session。"""

        return cls(
            module=MirLoweringModuleSession.create(),
            function=MirFunctionContextState.create(),
            analysis=MirLoweringAnalysisState.create(),
            callable_storage=MirCallableStorageState.create(),
            loop=MirLoopState.create(),
            exception=MirExceptionLoweringState(),
            externalize_imported_dependencies=False,
        )

    def reset(self) -> None:
        """清空当前 session 的所有模块、函数和 feature 状态。"""

        self.module = MirLoweringModuleSession.create()
        self.function = MirFunctionContextState.create()
        self.analysis = MirLoweringAnalysisState.create()
        self.callable_storage = MirCallableStorageState.create()
        self.loop = MirLoopState.create()
        self.exception = MirExceptionLoweringState()
        self.externalize_imported_dependencies = False
