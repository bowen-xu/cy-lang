"""Shared immutable markers for TypeFlow engine feature implementations."""

from __future__ import annotations

from typeflow.types import parse_type

__all__: list[str] = []

_NOT_CREF_PARAM = object()
_DYNAMIC_SLICE_BOUND = object()
_STATIC_SEARCH_MISSING = object()
_MIN_MAX_KEY_MARKER = object()
_MIN_MAX_DEFAULT_MARKER = object()
_ZIP_STRICT_MARKER = object()
_PRINT_SEP_MARKER = object()
_PRINT_END_MARKER = object()
_SET_MAYBE_PRESENT_ORIGIN = "set maybe-present dynamic member"
_DICT_DYNAMIC_KEY_MARKER = "typeflow_dynamic_dict_key"
_DICT_DYNAMIC_REMOVE_KEY_MARKER = "typeflow_dynamic_dict_remove_key"
_WIDENED_ALLOC_GENERATION = 1_000_000_000
_INTEGER_PRIMITIVES = frozenset(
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
_BOOL_PRIMITIVE = parse_type("bool")
_INTEGER_LIKE_PRIMITIVES = frozenset((*_INTEGER_PRIMITIVES, _BOOL_PRIMITIVE))
_FLOAT_PRIMITIVES = frozenset(parse_type(name) for name in ("float32", "float64"))
_DYNAMIC_KWARGS_NAME = "**dynamic"
_STR_PREDICATE_METHODS = frozenset(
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
