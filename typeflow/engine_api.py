"""TypeFlow 对外分析入口的窄协作契约。"""

from __future__ import annotations

__all__ = ["TypeFlowEngineAPI", "TypeFlowEngineFactory"]

from collections.abc import Iterable
from typing import Protocol

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import TypeEnv
from typeflow.engine_model import TypeFlowResult
from typeflow.functions import FunctionDef, ModuleDef, ModuleSummary
from typeflow.model import Stmt
from typeflow.policy import TypeFlowPolicy


class TypeFlowEngineAPI(Protocol):
    """公开 TypeFlow 分析、摘要和缓存入口。"""

    def analyze_module(
        self,
        module_name: str,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """分析一个模块并返回 TypeFlow 结果。"""

        ...

    def analyze_cfg(
        self,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """分析一组语句并返回 TypeFlow 结果。"""

        ...

    def module_summary(self, module_name: str) -> ModuleSummary:
        """读取模块摘要。"""

        ...

    def seed_module_summary(self, summary: ModuleSummary) -> None:
        """向引擎注入已缓存的模块摘要。"""

        ...


class TypeFlowEngineFactory(Protocol):
    """构造满足公开 TypeFlow API 的引擎实例。"""

    def __call__(
        self,
        *,
        functions: Iterable[FunctionDef] = (),
        modules: Iterable[ModuleDef] = (),
        classes: Iterable[ClassDef] = (),
        interfaces: Iterable[InterfaceDef] = (),
        type_aliases: dict[str, str] | None = None,
        policy: TypeFlowPolicy | None = None,
        max_summary_iterations: int = 32,
    ) -> TypeFlowEngineAPI: ...
