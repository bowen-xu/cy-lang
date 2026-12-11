"""TypeFlow widening and policy enforcement responsibilities."""

from __future__ import annotations

from typing import Protocol, cast

__all__ = ["WideningPolicy"]

from dataclasses import replace

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
)
from typeflow.engine_constants import WIDENED_ALLOC_GENERATION
from typeflow.engine_helpers import (
    is_variant_candidate,
)
from typeflow.engine_model import (
    TypeFlowError,
    TypeFlowResult,
)
from typeflow.policy import TypeFlowPolicy, VariantPolicy
from typeflow.types import (
    TypeKey,
    parse_type,
)


class _WideningPolicyHost(Protocol):
    """Minimal host state contract required for widening/policy checks."""

    max_variant_members: int
    policy: TypeFlowPolicy
    diagnostics: list[str]

    def _widen_bound_for_binding(self, binding: BindingFact) -> TypeKey | None: ...

    def _handle_variant_policy(self, policy: VariantPolicy, message: str) -> None: ...

    def _append_diagnostic_once(self, message: str) -> None: ...


class WideningPolicy:
    """Execute environment widening, diagnostics, and lowering policy."""

    def _widen_env(self: _WideningPolicyHost, env: TypeEnv) -> TypeEnv:
        widen_bound_for_binding = (
            # Private widening collaborator exposed via Protocol.
            self._widen_bound_for_binding  # pyright: ignore[reportPrivateUsage]
        )
        widened = env
        for site_key, generation in env.allocation_generations.items():
            if 0 < generation < WIDENED_ALLOC_GENERATION:
                widened = widened.with_allocation_generation(
                    site_key, WIDENED_ALLOC_GENERATION
                )
        for name, binding in env.bindings.items():
            if binding.version:
                widened = widened.with_binding(replace(binding, version=0))
                binding = replace(binding, version=0)
            if binding.value.type_set.is_top:
                continue
            if len(binding.value.type_set.members) > self.max_variant_members:
                bound = widen_bound_for_binding(binding)
                value = replace(
                    AbstractValue.unknown(origin=f"widen {name}", bound=bound),
                    storage_type=binding.storage_type or "unknown",
                )
                widened = widened.assign(
                    name,
                    value,
                    declared_type=binding.declared_type,
                    storage_type=binding.storage_type or "unknown",
                    initialized=binding.initialized,
                )
        return widened

    def _widening_changes_user_visible_env(
        self, before: TypeEnv, after: TypeEnv
    ) -> bool:
        return self._env_without_binding_versions(
            before
        ) != self._env_without_binding_versions(after)

    def _env_without_binding_versions(self, env: TypeEnv) -> TypeEnv:
        if not env.reachable:
            return env
        bindings = {
            name: replace(binding, version=0) if binding.version else binding
            for name, binding in env.bindings.items()
        }
        return replace(env, bindings=bindings)

    def _widen_bound_for_binding(self, binding: BindingFact) -> TypeKey | None:
        storage_type = binding.declared_type or binding.storage_type
        if storage_type in {None, "unknown", "never"}:
            return None
        try:
            return parse_type(cast(str, storage_type))
        except ValueError:
            return None

    def _apply_policy(self: _WideningPolicyHost, result: TypeFlowResult) -> None:
        handle_variant_policy = (
            # Private variant collaborator exposed via Protocol.
            self._handle_variant_policy  # pyright: ignore[reportPrivateUsage]
        )
        for name, binding in sorted(result.env.bindings.items()):
            if binding.declared_type is not None:
                continue
            if not is_variant_candidate(binding.value):
                continue
            handle_variant_policy(
                self.policy.implicit_local_variant,
                (
                    f"implicit local variant inferred for '{name}': "
                    f"{binding.value.type_set.to_storage_type()}"
                ),
            )
        if is_variant_candidate(result.return_value):
            handle_variant_policy(
                self.policy.implicit_return_variant,
                (
                    "implicit return variant inferred: "
                    f"{result.return_value.type_set.to_storage_type()}"
                ),
            )

    def _handle_variant_policy(
        self: _WideningPolicyHost, policy: VariantPolicy, message: str
    ) -> None:
        append_diagnostic_once = (
            # Private diagnostic collaborator exposed via Protocol.
            self._append_diagnostic_once  # pyright: ignore[reportPrivateUsage]
        )
        if policy == VariantPolicy.ALLOW:
            return
        if policy == VariantPolicy.SUGGEST:
            append_diagnostic_once(
                f"{message}; add an explicit variant annotation to materialize it"
            )
            return
        if policy == VariantPolicy.REJECT:
            raise TypeFlowError(f"{message}; explicit variant annotation required")

    def _append_diagnostic_once(self: _WideningPolicyHost, message: str) -> None:
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _apply_lowering_validation(
        self: _WideningPolicyHost, result: TypeFlowResult
    ) -> None:
        issues = result.lowering_issues()
        if not issues:
            return
        messages = [f"{issue.subject}: {issue.message}" for issue in issues]
        if self.policy.validate_lowering_ready:
            raise TypeFlowError(
                "typeflow result is not ready for lowering: " + "; ".join(messages)
            )
        self.diagnostics.extend(
            f"lowering validation: {message}" for message in messages
        )
