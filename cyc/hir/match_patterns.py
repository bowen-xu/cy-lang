"""Provide shape and rest-index queries for tuple match patterns."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from cyc.hir.nodes import HirMatchCase, HirTupleType, HirType

__all__: list[str] = [
    "tuple_pattern_fixed_element_indexes",
    "tuple_pattern_matches_arity",
    "tuple_pattern_matching_tuple_members",
    "tuple_pattern_min_arity",
    "tuple_pattern_rest_index",
    "tuple_pattern_rest_type",
]


def tuple_pattern_rest_index(case: HirMatchCase) -> int | None:
    """Return the index of the unique rest element in a tuple pattern."""

    result = None
    for index, element in enumerate(case.pattern_elements):
        if element.is_rest:
            if result is not None:
                raise ValueError("tuple match pattern can contain only one rest element")
            result = index
    return result


def tuple_pattern_min_arity(case: HirMatchCase) -> int:
    """Return the minimum tuple length matched by a tuple pattern."""

    count = len(case.pattern_elements)
    return count - 1 if tuple_pattern_rest_index(case) is not None else count


def tuple_pattern_matches_arity(case: HirMatchCase, arity: int) -> bool:
    """Return whether a tuple pattern can match the given length."""

    rest_index = tuple_pattern_rest_index(case)
    if rest_index is None:
        return arity == len(case.pattern_elements)
    return arity >= tuple_pattern_min_arity(case)


def tuple_pattern_rest_type(
    case: HirMatchCase,
    tuple_type: HirTupleType,
) -> HirTupleType | None:
    """Return the tuple type captured by the rest element in a tuple pattern."""

    rest_index = tuple_pattern_rest_index(case)
    if rest_index is None:
        return None
    suffix_count = len(case.pattern_elements) - rest_index - 1
    end = len(tuple_type.elements) - suffix_count
    return HirTupleType(elements=list(tuple_type.elements[rest_index:end]))


def tuple_pattern_fixed_element_indexes(
    case: HirMatchCase,
    tuple_type: HirTupleType,
) -> list[tuple[int, HirMatchCase]]:
    """Map a non-rest pattern element to its concrete tuple element index."""

    rest_index = tuple_pattern_rest_index(case)
    result: list[tuple[int, HirMatchCase]] = []
    if rest_index is None:
        return list(enumerate(case.pattern_elements))

    suffix_count = len(case.pattern_elements) - rest_index - 1
    suffix_start = len(tuple_type.elements) - suffix_count
    for pattern_index, element in enumerate(case.pattern_elements):
        if pattern_index == rest_index:
            continue
        tuple_index = (
            pattern_index
            if pattern_index < rest_index
            else suffix_start + (pattern_index - rest_index - 1)
        )
        result.append((tuple_index, element))
    return result


def tuple_pattern_matching_tuple_members(
    case: HirMatchCase,
    members: Sequence[HirType],
    resolve_type: Callable[[HirType], HirType],
) -> list[HirTupleType]:
    """Return the tuple member types whose length can match the tuple pattern."""

    matches: list[HirTupleType] = []
    for member in members:
        member_type = resolve_type(member)
        if isinstance(member_type, HirTupleType) and tuple_pattern_matches_arity(
            case,
            len(member_type.elements),
        ):
            matches.append(member_type)
    return matches
