"""Stable constant contracts for call expression inference."""

from cyc.hir.type_identity import CanonicalTypeKey

__all__: list[str] = ["BUILTIN_CALL_NAMES", "GenericClassInstanceKey"]

type GenericClassInstanceKey = tuple[
    str,
    tuple[tuple[str, CanonicalTypeKey], ...],
]

BUILTIN_CALL_NAMES: set[str] = {
    "range",
    "len",
    "enumerate",
    "iter",
    "alloc",
    "realloc",
    "dealloc",
    "sizeof",
    "alignof",
    "ptr_init",
    "ptr_destroy",
}
