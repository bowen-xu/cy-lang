"""EngineBindings 职责的第 11 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_model import (
    TypeEnv,
)


class _EngineBindingsPart11:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

    def _lambda_contained_object_ids(self, captures: frozenset[str], env: TypeEnv) -> frozenset[str]:
        object_ids: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                continue
            object_ids.update(env.value_contained_object_ids(binding.value))
        return frozenset(object_ids)
