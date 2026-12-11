"""Merge return sites and escape sites in TypeFlow control-flow results."""

from __future__ import annotations

from typeflow.domain import AbstractValue, TypeEnv

__all__: list[str] = [
    "join_escape_site_contexts",
    "join_return_site_envs",
    "join_return_site_values",
]


def join_return_site_values(
    left: dict[int, AbstractValue],
    right: dict[int, AbstractValue],
    *,
    max_members: int,
) -> dict[int, AbstractValue]:
    """Merge return values by control-flow location."""

    result = dict(left)
    for key, value in right.items():
        result[key] = result.get(key, AbstractValue.bottom()).join(
            value,
            max_members=max_members,
        )
    return result


def join_return_site_envs(
    left: dict[int, TypeEnv],
    right: dict[int, TypeEnv],
    *,
    max_members: int,
) -> dict[int, TypeEnv]:
    """Merge return environments by control-flow location."""

    result = dict(left)
    for key, env in right.items():
        result[key] = result.get(key, TypeEnv.unreachable()).join(
            env,
            max_members=max_members,
        )
    return result


def join_escape_site_contexts(
    left: dict[int, tuple[str, AbstractValue, TypeEnv]],
    right: dict[int, tuple[str, AbstractValue, TypeEnv]],
    *,
    max_members: int,
) -> dict[int, tuple[str, AbstractValue, TypeEnv]]:
    """Merge escaped values and their environments by control-flow location."""

    result = dict(left)
    for key, (subject, value, env) in right.items():
        if key not in result:
            result[key] = (subject, value, env)
            continue
        existing_subject, existing_value, existing_env = result[key]
        result[key] = (
            existing_subject,
            existing_value.join(value, max_members=max_members),
            existing_env.join(env, max_members=max_members),
        )
    return result
