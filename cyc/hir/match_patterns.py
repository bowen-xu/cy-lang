"""Helpers for match pattern shape and tuple rest indexing."""

from __future__ import annotations

from cyc.hir.nodes import HirTupleType


def tuple_pattern_rest_index(case) -> int | None:
    """Return the index of the single tuple rest element, if present."""
    result = None
    for index, element in enumerate(getattr(case, "pattern_elements", [])):
        if getattr(element, "is_rest", False):
            if result is not None:
                raise ValueError("tuple match pattern can contain only one rest element")
            result = index
    return result


def tuple_pattern_min_arity(case) -> int:
    count = len(getattr(case, "pattern_elements", []))
    return count - 1 if tuple_pattern_rest_index(case) is not None else count


def tuple_pattern_matches_arity(case, arity: int) -> bool:
    rest_index = tuple_pattern_rest_index(case)
    if rest_index is None:
        return arity == len(getattr(case, "pattern_elements", []))
    return arity >= tuple_pattern_min_arity(case)


def tuple_pattern_rest_type(case, tuple_type: HirTupleType) -> HirTupleType | None:
    rest_index = tuple_pattern_rest_index(case)
    if rest_index is None:
        return None
    suffix_count = len(case.pattern_elements) - rest_index - 1
    end = len(tuple_type.elements) - suffix_count
    return HirTupleType(elements=list(tuple_type.elements[rest_index:end]))


def tuple_pattern_fixed_element_indexes(case, tuple_type: HirTupleType) -> list[tuple[int, object]]:
    """Map non-rest pattern elements to their concrete tuple element indexes."""
    rest_index = tuple_pattern_rest_index(case)
    result: list[tuple[int, object]] = []
    if rest_index is None:
        return list(enumerate(case.pattern_elements))

    suffix_count = len(case.pattern_elements) - rest_index - 1
    suffix_start = len(tuple_type.elements) - suffix_count
    for pattern_index, element in enumerate(case.pattern_elements):
        if pattern_index == rest_index:
            continue
        tuple_index = pattern_index if pattern_index < rest_index else suffix_start + (pattern_index - rest_index - 1)
        result.append((tuple_index, element))
    return result


def tuple_pattern_matching_tuple_members(case, members, resolve_type) -> list[HirTupleType]:
    """Return tuple members whose arity can match this tuple pattern."""
    matches: list[HirTupleType] = []
    for member in members:
        member_type = resolve_type(member)
        if isinstance(member_type, HirTupleType) and tuple_pattern_matches_arity(case, len(member_type.elements)):
            matches.append(member_type)
    return matches
