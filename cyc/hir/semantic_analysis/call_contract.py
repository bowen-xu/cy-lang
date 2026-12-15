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
