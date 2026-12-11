"""Data structures, constants, and pure functions shared across TypeFlow engine mixins."""

from __future__ import annotations

from dataclasses import dataclass, field

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_result_join import (
    join_escape_site_contexts,
    join_return_site_envs,
    join_return_site_values,
)
from typeflow.functions import (
    EffectSet,
)
from typeflow.validation import ValidationIssue, validate_lowering_ready


class TypeFlowError(Exception):
    """Report a TypeFlow result or lowering contract failure."""


@dataclass
class TypeFlowResult:
    """Store the final abstract state and diagnostics for one function analysis."""

    env: TypeEnv
    return_value: AbstractValue = field(default_factory=AbstractValue.bottom)
    diagnostics: list[str] = field(default_factory=list)
    return_env: TypeEnv | None = None
    return_site_values: dict[int, AbstractValue] = field(default_factory=dict)
    return_site_envs: dict[int, TypeEnv] = field(default_factory=dict)
    escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]] = field(
        default_factory=dict
    )

    @property
    def return_type(self) -> str | None:
        """Return the inferred storage type, or ``None`` for bottom."""

        if self.return_value.type_set.is_bottom:
            return None
        return self.return_value.type_set.to_storage_type()

    def lowering_issues(self) -> tuple[ValidationIssue, ...]:
        """Return validation issues that would block MIR lowering."""

        return_site_contexts = {
            key: (value, self.return_site_envs[key])
            for key, value in self.return_site_values.items()
            if key in self.return_site_envs
        }
        return validate_lowering_ready(
            self.env,
            self.return_value,
            return_env=self.return_env,
            return_site_contexts=return_site_contexts,
            escape_site_contexts=self.escape_site_contexts,
        )

    def validate_for_lowering(self) -> None:
        """Raise when this result is not safe to pass to MIR lowering."""

        issues = self.lowering_issues()
        if issues:
            details = "; ".join(f"{issue.subject}: {issue.message}" for issue in issues)
            raise TypeFlowError(f"typeflow result is not ready for lowering: {details}")


@dataclass
class BlockResult:
    """Store normal, return, effect, and escape facts for one CFG block."""

    env: TypeEnv
    returns: AbstractValue = field(default_factory=AbstractValue.bottom)
    effect_env: TypeEnv = field(default_factory=TypeEnv.unreachable)
    return_sites: dict[int, AbstractValue] = field(default_factory=dict)
    return_site_envs: dict[int, TypeEnv] = field(default_factory=dict)
    escape_sites: dict[int, tuple[str, AbstractValue, TypeEnv]] = field(
        default_factory=dict
    )

    def join(self, other: BlockResult, *, max_members: int) -> BlockResult:
        """Join block facts while preserving per-site abstract contexts."""

        return BlockResult(
            env=self.env.join(other.env, max_members=max_members),
            returns=self.returns.join(other.returns, max_members=max_members),
            effect_env=self.effect_env.join(other.effect_env, max_members=max_members),
            return_sites=join_return_site_values(
                self.return_sites,
                other.return_sites,
                max_members=max_members,
            ),
            return_site_envs=join_return_site_envs(
                self.return_site_envs,
                other.return_site_envs,
                max_members=max_members,
            ),
            escape_sites=join_escape_site_contexts(
                self.escape_sites,
                other.escape_sites,
                max_members=max_members,
            ),
        )


@dataclass
class EffectContext:
    """Track parameter effects and deletion facts during summary analysis."""

    param_indices: dict[str, int]
    effects: EffectSet = field(default_factory=EffectSet.empty)
    param_field_deletes: frozenset[tuple[int, tuple[str, ...]]] = frozenset()
    param_index_deletes: frozenset[tuple[int, object]] = frozenset()
    param_field_index_deletes: frozenset[tuple[int, tuple[str, ...], object]] = (
        frozenset()
    )
    param_index_field_deletes: frozenset[tuple[int, object, tuple[str, ...]]] = (
        frozenset()
    )
    param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ] = frozenset()

    def record_mutation(self, name: str) -> None:
        """Record that a named parameter may be mutated."""

        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params | {index},
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_escape(self, name: str) -> None:
        """Record that a named parameter may escape."""

        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params | {index},
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_consume(self, name: str) -> None:
        """Record that a named parameter may be consumed."""

        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params | {index},
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_delete(self, name: str) -> None:
        """Record that a named parameter may be deleted."""

        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params | {index},
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_field_delete(self, name: str, field_path: tuple[str, ...]) -> None:
        """Record deletion of a parameter field path."""

        index = self.param_indices.get(name)
        if index is not None:
            self.param_field_deletes = self.param_field_deletes | {(index, field_path)}

    def record_index_delete(self, name: str, index_value: object) -> None:
        """Record deletion of a parameter index slot."""

        index = self.param_indices.get(name)
        if index is not None:
            self.param_index_deletes = self.param_index_deletes | {(index, index_value)}

    def record_field_index_delete(
        self, name: str, field_path: tuple[str, ...], index_value: object
    ) -> None:
        """Record deletion of an indexed field path on a parameter."""

        index = self.param_indices.get(name)
        if index is not None:
            self.param_field_index_deletes = self.param_field_index_deletes | {
                (index, field_path, index_value)
            }

    def record_index_field_delete(
        self, name: str, index_value: object, field_path: tuple[str, ...]
    ) -> None:
        """Record deletion of a field below a parameter index slot."""

        index = self.param_indices.get(name)
        if index is not None:
            self.param_index_field_deletes = self.param_index_field_deletes | {
                (index, index_value, field_path)
            }

    def record_field_index_field_delete(
        self,
        name: str,
        container_path: tuple[str, ...],
        index_value: object,
        field_path: tuple[str, ...],
    ) -> None:
        """Record deletion below a parameter container and index path."""

        index = self.param_indices.get(name)
        if index is not None:
            self.param_field_index_field_deletes = (
                self.param_field_index_field_deletes
                | {(index, container_path, index_value, field_path)}
            )

    def record_stop_iteration(self) -> None:
        """Record that analysis may raise ``StopIteration``."""

        self.effects = EffectSet(
            mutates_params=self.effects.mutates_params,
            escapes_params=self.effects.escapes_params,
            consumes_params=self.effects.consumes_params,
            deletes_params=self.effects.deletes_params,
            raises_stop_iteration=True,
        )


__all__: list[str] = [
    "BlockResult",
    "EffectContext",
    "TypeFlowError",
    "TypeFlowResult",
]
