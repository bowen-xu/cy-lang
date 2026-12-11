"""TypeFlow callable capture ownership responsibilities."""

from __future__ import annotations

__all__ = ["CallableCaptures"]

from typeflow.domain import TypeEnv


class CallableCaptures:
    """Compute contained-object ownership facts for callable-captured values."""

    def _lambda_contained_object_ids(
        self, captures: frozenset[str], env: TypeEnv
    ) -> frozenset[str]:
        object_ids: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if (
                binding is None
                or not binding.initialized
                or binding.deleted
                or binding.moved
            ):
                continue
            object_ids.update(env.value_contained_object_ids(binding.value))
        return frozenset(object_ids)
