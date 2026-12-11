"""Lowering-time validation for unresolved TypeFlow facts."""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.domain import AbstractValue, BindingFact, TypeEnv
from typeflow.types import TypeKey, TypeKind, parse_type

__all__: list[str] = ["ValidationIssue", "validate_lowering_ready"]


@dataclass(frozen=True)
class ValidationIssue:
    """Domain object or collaborator representing TypeFlow ValidationIssue."""

    subject: str
    message: str
    origin: str | None = None


def validate_lowering_ready(
    env: TypeEnv,
    return_value: AbstractValue,
    *,
    return_env: TypeEnv | None = None,
    return_site_contexts: dict[int, tuple[AbstractValue, TypeEnv]] | None = None,
    escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]] | None = None,
) -> tuple[ValidationIssue, ...]:
    """Provide the TypeFlow validate_lowering_ready operation."""
    issues: list[ValidationIssue] = []
    if escape_site_contexts:
        for subject, value, escape_env in escape_site_contexts.values():
            _validate_value(subject, value, issues, escape_boundary=True)
            _validate_deallocated_region_value(
                subject,
                value,
                escape_env,
                issues,
                visited_objects=frozenset(),
                visited_values=frozenset(),
            )
            _validate_escaped_value_children(
                subject,
                value,
                escape_env,
                issues,
                visited_objects=frozenset(),
                visited_values=frozenset(),
            )
    if env.reachable:
        for name, binding in sorted(env.bindings.items()):
            _validate_binding(name, binding, issues)
            if binding.initialized and not binding.deleted and not binding.moved:
                _validate_deallocated_region_value(
                    name,
                    binding.value,
                    env,
                    issues,
                    visited_objects=frozenset(),
                    visited_values=frozenset(),
                )
        for (object_id, field_name), value in sorted(env.field_facts.items()):
            _validate_value(f"field {object_id}.{field_name}", value, issues)
            _validate_deallocated_region_value(
                f"field {object_id}.{field_name}",
                value,
                env,
                issues,
                visited_objects=frozenset(),
                visited_values=frozenset(),
            )
    if not return_value.type_set.is_bottom:
        return_context = return_env or env
        _validate_value("return", return_value, issues, escape_boundary=True)
        if return_site_contexts:
            for site_value, site_env in return_site_contexts.values():
                _validate_deallocated_region_value(
                    "return",
                    site_value,
                    site_env,
                    issues,
                    visited_objects=frozenset(),
                    visited_values=frozenset(),
                )
                _validate_escaped_value_children(
                    "return",
                    site_value,
                    site_env,
                    issues,
                    visited_objects=frozenset(),
                    visited_values=frozenset(),
                )
        else:
            _validate_deallocated_region_value(
                "return",
                return_value,
                return_context,
                issues,
                visited_objects=frozenset(),
                visited_values=frozenset(),
            )
            _validate_escaped_value_children(
                "return",
                return_value,
                return_context,
                issues,
                visited_objects=frozenset(),
                visited_values=frozenset(),
            )
    return tuple(issues)


def _validate_binding(
    name: str, binding: BindingFact, issues: list[ValidationIssue]
) -> None:
    if not binding.initialized:
        issues.append(ValidationIssue(name, "binding is not definitely initialized"))
        return
    if binding.escaped_local_ref_targets:
        targets = ", ".join(sorted(binding.escaped_local_ref_targets))
        issues.append(
            _issue(
                name,
                f"value may outlive local reference/capture target(s): {targets}",
                binding.value,
            )
        )
    if binding.deleted:
        issues.append(ValidationIssue(name, "binding is deleted"))
        return
    if binding.moved:
        issues.append(ValidationIssue(name, "binding has been moved"))
        return
    _validate_value(name, binding.value, issues)


def _validate_value(
    subject: str,
    value: AbstractValue,
    issues: list[ValidationIssue],
    *,
    escape_boundary: bool = False,
) -> None:
    if escape_boundary and value.local_ref_targets:
        targets = ", ".join(sorted(value.local_ref_targets))
        issues.append(
            _issue(
                subject,
                f"value may outlive local reference/capture target(s): {targets}",
                value,
            )
        )
    if value.type_set.is_top:
        issues.append(_issue(subject, "type is unresolved top/unknown", value))
        return
    if _type_set_contains_unknown(value):
        issues.append(_issue(subject, "type contains unresolved unknown member", value))
    if value.storage_type in {None, "unknown"}:
        issues.append(_issue(subject, "storage type is unresolved", value))
        return
    if value.storage_type is not None:
        try:
            storage = parse_type(value.storage_type)
        except ValueError as exc:
            issues.append(
                _issue(subject, f"storage type is not parseable: {exc}", value)
            )
            return
        if _type_key_contains_unknown(storage):
            issues.append(
                _issue(
                    subject, "storage type contains unresolved unknown member", value
                )
            )


def _validate_escaped_value_children(
    subject: str,
    value: AbstractValue,
    env: TypeEnv,
    issues: list[ValidationIssue],
    *,
    visited_objects: frozenset[str],
    visited_values: frozenset[int],
) -> None:
    if not env.reachable:
        return
    value_id = id(value)
    if value_id in visited_values:
        return
    next_values = frozenset((*visited_values, value_id))
    for child_path, child_value in env.static_child_values(value):
        child_subject = f"{subject}{child_path}"
        _validate_value(child_subject, child_value, issues, escape_boundary=True)
        _validate_escaped_value_children(
            child_subject,
            child_value,
            env,
            issues,
            visited_objects=visited_objects,
            visited_values=next_values,
        )
    _validate_escaped_object_fields(
        subject,
        value,
        env,
        issues,
        visited_objects=visited_objects,
        visited_values=next_values,
    )


def _validate_escaped_object_fields(
    subject: str,
    value: AbstractValue,
    env: TypeEnv,
    issues: list[ValidationIssue],
    *,
    visited_objects: frozenset[str],
    visited_values: frozenset[int],
) -> None:
    if not env.reachable:
        return
    for object_id, suffix in _object_field_roots(value, env):
        if object_id in visited_objects:
            continue
        next_objects = frozenset((*visited_objects, object_id))
        for (field_object_id, field_name), field_value in sorted(
            env.possible_field_facts().items()
        ):
            if field_object_id != object_id:
                continue
            field_subject = f"{subject}{suffix}.{field_name}"
            _validate_value(field_subject, field_value, issues, escape_boundary=True)
            _validate_escaped_value_children(
                field_subject,
                field_value,
                env,
                issues,
                visited_objects=next_objects,
                visited_values=visited_values,
            )


def _validate_deallocated_region_value(
    subject: str,
    value: AbstractValue,
    env: TypeEnv,
    issues: list[ValidationIssue],
    *,
    visited_objects: frozenset[str],
    visited_values: frozenset[int],
) -> None:
    if not env.reachable:
        return
    value_object_ids = value.object_ids | value.contained_object_ids
    deleted_ids = value_object_ids & env.deleted_object_ids
    if deleted_ids:
        regions = ", ".join(sorted(deleted_ids))
        issues.append(
            _issue(
                subject,
                f"value references deallocated allocation region(s): {regions}",
                value,
            )
        )
    maybe_deleted_ids = (
        value_object_ids & env.maybe_deleted_object_ids
    ) - env.deleted_object_ids
    if maybe_deleted_ids:
        regions = ", ".join(sorted(maybe_deleted_ids))
        issues.append(
            _issue(
                subject,
                f"value may reference deallocated allocation region(s): {regions}",
                value,
            )
        )
    value_id = id(value)
    if value_id in visited_values:
        return
    next_values = frozenset((*visited_values, value_id))
    for child_path, child_value in env.static_child_values(value):
        _validate_deallocated_region_value(
            f"{subject}{child_path}",
            child_value,
            env,
            issues,
            visited_objects=visited_objects,
            visited_values=next_values,
        )
    _validate_deallocated_region_object_fields(
        subject,
        value,
        env,
        issues,
        visited_objects=visited_objects,
        visited_values=next_values,
    )


def _validate_deallocated_region_object_fields(
    subject: str,
    value: AbstractValue,
    env: TypeEnv,
    issues: list[ValidationIssue],
    *,
    visited_objects: frozenset[str],
    visited_values: frozenset[int],
) -> None:
    if not env.reachable:
        return
    for object_id, suffix in _object_field_roots(value, env):
        if object_id in visited_objects:
            continue
        next_objects = frozenset((*visited_objects, object_id))
        for (field_object_id, field_name), field_value in sorted(
            env.possible_field_facts().items()
        ):
            if field_object_id != object_id:
                continue
            _validate_deallocated_region_value(
                f"{subject}{suffix}.{field_name}",
                field_value,
                env,
                issues,
                visited_objects=next_objects,
                visited_values=visited_values,
            )


def _object_field_roots(
    value: AbstractValue, env: TypeEnv
) -> tuple[tuple[str, str], ...]:
    roots = [(object_id, "") for object_id in sorted(value.object_ids)]
    if env.static_child_values(value):
        return tuple(roots)
    roots.extend(
        (object_id, "[*]")
        for object_id in sorted(value.contained_object_ids - value.object_ids)
    )
    return tuple(roots)


def _issue(subject: str, message: str, value: AbstractValue) -> ValidationIssue:
    origin = value.origins[0].label() if value.origins else None
    return ValidationIssue(subject, message, origin)


def _type_set_contains_unknown(value: AbstractValue) -> bool:
    if value.type_set.is_top or value.type_set.is_bottom:
        return False
    return any(_type_key_contains_unknown(member) for member in value.type_set.members)


def _type_key_contains_unknown(typ: TypeKey) -> bool:
    return typ.kind == TypeKind.UNKNOWN or any(
        _type_key_contains_unknown(arg) for arg in typ.args
    )
