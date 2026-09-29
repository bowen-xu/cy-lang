"""TypeFlow function-candidate inference responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["FunctionCandidates"]

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    SummaryStatus,
)


class _FunctionCandidatesHost(Protocol):
    """function candidate 求解所需的最小 summary/session 协作契约。"""

    current_module: str | None
    _summaries: dict[FunctionKey, FunctionSummary]
    _active_summaries: set[FunctionKey]
    _seeded_summary_keys: set[FunctionKey]

    def _specialize_function(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionDef: ...

    def _record_generic_specialization(
        self,
        function: FunctionDef,
        specialized: FunctionDef,
        args: list[AbstractValue],
        *,
        owner_name: str | None = None,
    ) -> None: ...

    def _function_key(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionKey: ...

    def _materialize_summary_return_for_call(
        self,
        summary: FunctionSummary,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
        fallback_value: AbstractValue | None = None,
    ) -> AbstractValue: ...

    def _solve_function_summary(
        self,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue: ...

    def _module_init_summary_base_env(
        self, function: FunctionDef, env: TypeEnv | None
    ) -> TypeEnv | None: ...


class FunctionCandidates:
    """推导 overload/function candidate 的返回值和环境。"""

    def _infer_function_candidate(
        self: _FunctionCandidatesHost,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        original = function
        function = self._specialize_function(  # pyright: ignore[reportPrivateUsage]
            function, args
        )
        self._record_generic_specialization(  # pyright: ignore[reportPrivateUsage]
            original, function, args
        )
        key = self._function_key(  # pyright: ignore[reportPrivateUsage]
            function, args
        )
        summary = self._summaries.get(key)  # pyright: ignore[reportPrivateUsage]
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary  # pyright: ignore[reportPrivateUsage]
        if key in self._active_summaries:  # pyright: ignore[reportPrivateUsage]
            return self._materialize_summary_return_for_call(  # pyright: ignore[reportPrivateUsage]
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:  # pyright: ignore[reportPrivateUsage]
            return self._materialize_summary_return_for_call(  # pyright: ignore[reportPrivateUsage]
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(  # pyright: ignore[reportPrivateUsage]
            function,
            key,
            args,
            base_env=self._module_init_summary_base_env(  # pyright: ignore[reportPrivateUsage]
                function, env
            ),
        )
        return self._materialize_summary_return_for_call(  # pyright: ignore[reportPrivateUsage]
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )
