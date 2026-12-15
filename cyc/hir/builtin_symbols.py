"""Shared metadata for names that exist in every Cy module scope."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS

__all__: list[str] = [
    "GLOBAL_BUILTIN_CLASSES",
    "GLOBAL_BUILTIN_FUNCTIONS",
    "GLOBAL_BUILTIN_LITERALS",
    "GLOBAL_BUILTIN_NAMES",
    "GLOBAL_BUILTIN_TYPES",
    "builtin_semantic_type",
]


GLOBAL_BUILTIN_FUNCTIONS = frozenset(
    {
        "print",
        "isinstance",
        "hasattr",
        "len",
        "alloc",
        "realloc",
        "dealloc",
        "sizeof",
        "alignof",
        "type_desc",
        "type_desc_copy_init",
        "type_desc_drop",
        "type_desc_hash",
        "type_desc_eq",
        "ptr_init",
        "ptr_destroy",
        "ptr_memcpy",
        "ptr_memmove",
        "ptr_trap",
        "eh_is_active_unwind",
        "eh_terminate",
    }
)

GLOBAL_BUILTIN_CLASSES = frozenset(
    {
        "range",
        "Protocol",
        *BUILTIN_EXCEPTIONS,
    }
)

GLOBAL_BUILTIN_TYPES = frozenset(
    {
        "type",
        "int8",
        "int16",
        "int32",
        "int64",
        "uint8",
        "uint16",
        "uint32",
        "uint64",
        "float32",
        "float64",
        "bool",
        "str",
        "list",
        "dict",
        "set",
        "tuple",
        "variant",
        "ptr",
        "NoneType",
    }
)

GLOBAL_BUILTIN_LITERALS = frozenset(
    {
        "None",
    }
)

GLOBAL_BUILTIN_NAMES = frozenset(
    {
        *GLOBAL_BUILTIN_FUNCTIONS,
        *GLOBAL_BUILTIN_CLASSES,
        *GLOBAL_BUILTIN_TYPES,
        *GLOBAL_BUILTIN_LITERALS,
    }
)


def builtin_semantic_type(name: str) -> str | None:
    """Return the semantic highlighting category for a global built-in name."""

    if name in GLOBAL_BUILTIN_FUNCTIONS:
        return "function"
    if name in GLOBAL_BUILTIN_CLASSES:
        return "class"
    if name in GLOBAL_BUILTIN_TYPES:
        return "type"
    return None
