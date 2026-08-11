"""调用表达式推导的稳定常量契约。"""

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
    "dealloc",
}
