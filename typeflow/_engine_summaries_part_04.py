"""EngineSummaries 职责的第 4 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.functions import (
    FunctionDef,
    FunctionSummary,
    SummaryStatus,
)


class _EngineSummariesPart04:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

    def _infer_function_candidate(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        original = function
        function = self._specialize_function(function, args)
        self._record_generic_specialization(original, function, args)
        key = self._function_key(function, args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(
            function,
            key,
            args,
            base_env=self._module_init_summary_base_env(function, env),
        )
        return self._materialize_summary_return_for_call(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )
