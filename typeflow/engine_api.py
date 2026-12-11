"""Narrow collaboration contract for external TypeFlow analysis entry points."""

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
    """Expose public TypeFlow analysis, summary, and cache entry points."""

    def analyze_module(
        self,
        module_name: str,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """Analyze a module and return the TypeFlow result."""

        ...

    def analyze_cfg(
        self,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """Analyze a sequence of statements and return the TypeFlow result."""

        ...

    def module_summary(self, module_name: str) -> ModuleSummary:
        """Read a module summary."""

        ...

    def seed_module_summary(self, summary: ModuleSummary) -> None:
        """Inject a cached module summary into the engine."""

        ...


class TypeFlowEngineFactory(Protocol):
    """Construct an engine instance satisfying the public TypeFlow API."""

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
