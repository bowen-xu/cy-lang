"""Function responsibility shard 1 for fixtures."""

from __future__ import annotations

from typing import TypedDict, cast

__all__ = ["assert_fixture_const", "initial_env", "policy"]


from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.policy import TypeFlowPolicy, VariantPolicy
from typeflow.types import (
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _PolicySpec(TypedDict, total=False):
    implicit_local_variant: VariantPolicy
    implicit_return_variant: VariantPolicy
    implicit_field_variant: VariantPolicy
    implicit_global_variant: VariantPolicy
    max_variant_members: int
    max_loop_iterations: int
    max_union_combinations: int
    max_generic_specializations: int
    unknown_external_calls: str
    validate_lowering_ready: bool


def _assert_fixture_const(label: str, value: AbstractValue, expected: object) -> None:
    actual = _fixture_const(value)
    if actual != expected:
        raise AssertionError(f"expected {label} const {expected!r}, got {actual!r}")


def _fixture_const(value: object) -> object:
    if isinstance(value, AbstractValue):
        return _fixture_const(value.const_value)
    if value is UNKNOWN_CONST:
        return "<unknown>"
    if isinstance(value, tuple):
        items = cast(tuple[object, ...], value)
        if (
            len(items) == 3
            and items[0] == "tuple_static"
            and isinstance(items[2], tuple)
        ):
            return [_fixture_const(item) for item in cast(tuple[object, ...], items[2])]
        if (
            (
                len(items) == 2
                or (len(items) == 4 and items[0] in {"list_prefix", "iter_prefix"})
            )
            and items[0] in {"list_prefix", "iter_static", "iter_prefix"}
            and isinstance(items[1], tuple)
        ):
            return [_fixture_const(item) for item in cast(tuple[object, ...], items[1])]
        if len(items) == 3 and items[0] == "dict_view" and isinstance(items[2], tuple):
            return [_fixture_const(item) for item in cast(tuple[object, ...], items[2])]
        return [_fixture_const(item) for item in items]
    return value


def _initial_env(spec: dict[str, str]) -> TypeEnv:
    env = TypeEnv()
    for name, typ in spec.items():
        env = env.assign(
            name, _initial_value_for_storage(typ), declared_type=typ, storage_type=typ
        )
    return env


def _initial_value_for_storage(typ: str) -> AbstractValue:
    storage = parse_type(typ)
    if storage.kind == TypeKind.VARIANT:
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(storage)),
            storage_type=typ,
            origin=f"initial {typ}",
        )
    return AbstractValue.of_type(typ)


def _policy(spec: dict[str, object] | None) -> TypeFlowPolicy | None:
    if spec is None:
        return None
    return TypeFlowPolicy(**cast(_PolicySpec, cast(object, spec)))


assert_fixture_const = _assert_fixture_const
initial_env = _initial_env
policy = _policy
