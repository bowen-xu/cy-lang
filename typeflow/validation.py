"""Lowering-time validation for unresolved TypeFlow facts."""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.domain import AbstractValue, BindingFact, TypeEnv
from typeflow.types import TypeKey, TypeKind, parse_type


@dataclass(frozen=True)
class ValidationIssue:
    subject: str
    message: str
    origin: str | None = None


def validate_lowering_ready(env: TypeEnv, return_value: AbstractValue) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    if env.reachable:
        for name, binding in sorted(env.bindings.items()):
            _validate_binding(name, binding, issues)
        for (object_id, field_name), value in sorted(env.field_facts.items()):
            _validate_value(f"field {object_id}.{field_name}", value, issues)
    if not return_value.type_set.is_bottom:
        _validate_value("return", return_value, issues, escape_boundary=True)
    return tuple(issues)


def _validate_binding(name: str, binding: BindingFact, issues: list[ValidationIssue]) -> None:
    if not binding.initialized:
        issues.append(ValidationIssue(name, "binding is not definitely initialized"))
        return
    if binding.escaped_local_ref_targets:
        targets = ", ".join(sorted(binding.escaped_local_ref_targets))
        issues.append(_issue(name, f"value may outlive local reference/capture target(s): {targets}", binding.value))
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
        issues.append(_issue(subject, f"value may outlive local reference/capture target(s): {targets}", value))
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
            issues.append(_issue(subject, f"storage type is not parseable: {exc}", value))
            return
        if _type_key_contains_unknown(storage):
            issues.append(_issue(subject, "storage type contains unresolved unknown member", value))


def _issue(subject: str, message: str, value: AbstractValue) -> ValidationIssue:
    origin = value.origins[0].label() if value.origins else None
    return ValidationIssue(subject, message, origin)


def _type_set_contains_unknown(value: AbstractValue) -> bool:
    if value.type_set.is_top or value.type_set.is_bottom:
        return False
    return any(_type_key_contains_unknown(member) for member in value.type_set.members)


def _type_key_contains_unknown(typ: TypeKey) -> bool:
    return typ.kind == TypeKind.UNKNOWN or any(_type_key_contains_unknown(arg) for arg in typ.args)
