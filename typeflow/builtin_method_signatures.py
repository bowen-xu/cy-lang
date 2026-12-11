"""Builtin method keyword signature analysis."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.engine_constants import STR_PREDICATE_METHODS
from typeflow.types import TypeKey, TypeKind, parse_type

__all__: list[str] = [
    "BuiltinMethodSignatureHost",
    "builtin_method_keyword_signature_for_type",
]


class BuiltinMethodSignatureHost(Protocol):
    """Minimal host capabilities required for querying builtin method signatures."""

    _dict_type_object_has_builtin_method: Callable[..., bool]


def _string_method_signature(name: str) -> tuple[tuple[str, ...], int] | None:
    """Return the keyword signature for a string builtin."""

    if name in {
        "__str__",
        "codepoint_len",
        "grapheme_len",
        "lower",
        "upper",
        "casefold",
        "capitalize",
        "title",
        "swapcase",
        *STR_PREDICATE_METHODS,
    }:
        return (), 0
    if name in {"startswith", "endswith"}:
        return ("prefix" if name == "startswith" else "suffix", "start", "end"), 1
    if name in {"find", "rfind", "index", "rindex", "count"}:
        return ("sub", "start", "end"), 1
    if name == "replace":
        return ("old", "new", "count"), 2
    if name in {"center", "ljust", "rjust"}:
        return ("width", "fillchar"), 1
    if name == "zfill":
        return ("width",), 1
    if name == "expandtabs":
        return ("tabsize",), 0
    if name in {"strip", "lstrip", "rstrip"}:
        return ("chars",), 0
    if name in {"removeprefix", "removesuffix"}:
        return ("prefix" if name == "removeprefix" else "suffix",), 1
    if name in {"split", "rsplit"}:
        return ("sep", "maxsplit"), 0
    if name == "splitlines":
        return ("keepends",), 0
    if name in {"partition", "rpartition"}:
        return ("sep",), 1
    if name == "join":
        return ("iterable",), 1
    if name in {"byte_at", "codepoint_at"}:
        return ("index",), 1
    if name == "byte_slice":
        return ("start", "stop"), 2
    return None


def _sequence_method_signature(
    typ: TypeKey,
    name: str,
) -> tuple[tuple[str, ...], int] | None:
    """Return the keyword signature for a list/tuple/array/range builtin."""

    if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
        if name == "append":
            return ("value",), 1
        if name == "extend":
            return ("iterable",), 1
        if name == "insert":
            return ("index", "value"), 2
        if name == "remove":
            return ("value",), 1
        if name == "pop":
            return ("index",), 0
        if name == "index":
            return ("value", "start", "end"), 1
        if name == "count":
            return ("value",), 1
        if name == "sort":
            return ("key", "reverse"), 0
        if name in {"reverse", "clear"}:
            return (), 0
    if typ.kind in {TypeKind.TUPLE, TypeKind.ARRAY}:
        if name == "index":
            return ("value", "start", "end"), 1
        if name == "count":
            return ("value",), 1
    if typ == parse_type("range") and name in {"index", "count"}:
        return ("value",), 1
    return None


def _mapping_method_signature(
    typ: TypeKey,
    name: str,
) -> tuple[tuple[str, ...], int] | None:
    """Return the keyword signature for a dict builtin."""

    if typ.kind != TypeKind.DICT or len(typ.args) != 2:
        return None
    if name == "get":
        return ("key", "default"), 1
    if name == "update":
        return ("source",), 0
    if name == "pop":
        return ("key", "default"), 1
    if name == "setdefault":
        return ("key", "default"), 1
    if name == "remove":
        return ("key",), 1
    if name in {"popitem", "keys", "values", "items", "clear"}:
        return (), 0
    return None


def _set_method_signature(
    typ: TypeKey,
    name: str,
) -> tuple[tuple[str, ...], int] | None:
    """Return the keyword signature for a set builtin."""

    if typ.kind != TypeKind.SET or not typ.args:
        return None
    if name in {"add", "remove", "discard"}:
        return ("value",), 1
    if name in {
        "update",
        "intersection_update",
        "difference_update",
        "union",
        "intersection",
        "difference",
    }:
        return ("iterable",), 0
    if name in {
        "symmetric_difference_update",
        "symmetric_difference",
        "issubset",
        "issuperset",
        "isdisjoint",
    }:
        return ("iterable",), 1
    if name in {"pop", "clear"}:
        return (), 0
    return None


def builtin_method_keyword_signature_for_type(
    host: BuiltinMethodSignatureHost,
    typ: TypeKey,
    name: str,
) -> tuple[tuple[str, ...], int] | None:
    """Return the builtin keyword signature and required argument count for a single type."""

    dict_type_object_has_builtin_method = (
        # Cross-boundary.
        host._dict_type_object_has_builtin_method  # pyright: ignore[reportPrivateUsage]
    )
    if (
        typ.kind == TypeKind.TYPE_OBJECT
        and typ.args
        and dict_type_object_has_builtin_method(typ.args[0], name)
    ):
        return ("iterable", "value"), 1
    if name == "contains" and (
        typ == parse_type("range")
        or typ == parse_type("str")
        or typ.kind
        in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.TUPLE,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }
    ):
        return ("value",), 1
    if name == "copy" and typ.kind in {
        TypeKind.LIST,
        TypeKind.ILIST,
        TypeKind.DICT,
        TypeKind.SET,
    }:
        return (), 0
    if typ == parse_type("str"):
        return _string_method_signature(name)
    sequence_signature = _sequence_method_signature(typ, name)
    if sequence_signature is not None:
        return sequence_signature
    mapping_signature = _mapping_method_signature(typ, name)
    if mapping_signature is not None:
        return mapping_signature
    set_signature = _set_method_signature(typ, name)
    if set_signature is not None:
        return set_signature
    return None
