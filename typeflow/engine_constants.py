"""Shared immutable markers for TypeFlow engine feature implementations."""

from __future__ import annotations

from typeflow.types import parse_type

__all__: list[str] = [
    "BOOL_PRIMITIVE",
    "DICT_DYNAMIC_KEY_MARKER",
    "DICT_DYNAMIC_REMOVE_KEY_MARKER",
    "DYNAMIC_KWARGS_NAME",
    "DYNAMIC_SLICE_BOUND",
    "FLOAT_PRIMITIVES",
    "INTEGER_LIKE_PRIMITIVES",
    "INTEGER_PRIMITIVES",
    "MIN_MAX_DEFAULT_MARKER",
    "MIN_MAX_KEY_MARKER",
    "NOT_CREF_PARAM",
    "PRINT_END_MARKER",
    "PRINT_SEP_MARKER",
    "SET_MAYBE_PRESENT_ORIGIN",
    "STATIC_SEARCH_MISSING",
    "STR_PREDICATE_METHODS",
    "WIDENED_ALLOC_GENERATION",
    "ZIP_STRICT_MARKER",
]

NOT_CREF_PARAM = object()
DYNAMIC_SLICE_BOUND = object()
STATIC_SEARCH_MISSING = object()
MIN_MAX_KEY_MARKER = object()
MIN_MAX_DEFAULT_MARKER = object()
ZIP_STRICT_MARKER = object()
PRINT_SEP_MARKER = object()
PRINT_END_MARKER = object()
SET_MAYBE_PRESENT_ORIGIN = "set maybe-present dynamic member"
DICT_DYNAMIC_KEY_MARKER = "typeflow_dynamic_dict_key"
DICT_DYNAMIC_REMOVE_KEY_MARKER = "typeflow_dynamic_dict_remove_key"
WIDENED_ALLOC_GENERATION = 1_000_000_000
INTEGER_PRIMITIVES = frozenset(
    parse_type(name)
    for name in (
        "int8",
        "int16",
        "int32",
        "int64",
        "uint8",
        "uint16",
        "uint32",
        "uint64",
    )
)
BOOL_PRIMITIVE = parse_type("bool")
INTEGER_LIKE_PRIMITIVES = frozenset((*INTEGER_PRIMITIVES, BOOL_PRIMITIVE))
FLOAT_PRIMITIVES = frozenset(parse_type(name) for name in ("float32", "float64"))
DYNAMIC_KWARGS_NAME = "**dynamic"
STR_PREDICATE_METHODS = frozenset(
    (
        "isascii",
        "isalnum",
        "isalpha",
        "isdecimal",
        "isdigit",
        "isnumeric",
        "isspace",
        "islower",
        "isupper",
        "isidentifier",
        "isprintable",
        "istitle",
    )
)
