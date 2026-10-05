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
        specialize_function = (
            # 私有 specialization 协作者通过 Protocol 暴露。
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        record_generic_specialization = (
            # 私有 specialization 协作者通过 Protocol 暴露。
            self._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
        )
        function_key = (
            # 私有 key 协作者通过 Protocol 暴露。
            self._function_key  # pyright: ignore[reportPrivateUsage]
        )
        # 私有 summary cache 通过 Protocol 暴露。
        summaries = self._summaries  # pyright: ignore[reportPrivateUsage]
        # 私有递归状态通过 Protocol 暴露。
        active_summaries = self._active_summaries  # pyright: ignore[reportPrivateUsage]
        # 私有 seeded 状态通过 Protocol 暴露。
        seeded_summary_keys = self._seeded_summary_keys  # pyright: ignore[reportPrivateUsage]
        materialize_summary_return = (
            # 私有 materializer 通过 Protocol 暴露。
            self._materialize_summary_return_for_call  # pyright: ignore[reportPrivateUsage]
        )
        solve_function_summary = (
            # 私有 solver 通过 Protocol 暴露。
            self._solve_function_summary  # pyright: ignore[reportPrivateUsage]
        )
        module_init_summary_base_env = (
            # 私有 module env 协作者通过 Protocol 暴露。
            self._module_init_summary_base_env  # pyright: ignore[reportPrivateUsage]
        )
        original = function
        function = specialize_function(function, args)
        record_generic_specialization(original, function, args)
        key = function_key(function, args)
        summary = summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            summaries[key] = summary
        if key in active_summaries:
            return materialize_summary_return(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return materialize_summary_return(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = solve_function_summary(
            function,
            key,
            args,
            base_env=module_init_summary_base_env(function, env),
        )
        return materialize_summary_return(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )
