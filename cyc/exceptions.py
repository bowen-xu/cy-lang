"""Built-in exception metadata shared by semantic analysis and MIR lowering."""

from __future__ import annotations


BUILTIN_EXCEPTIONS = frozenset({
    "BaseException",
    "Exception",
    "TypeError",
    "ValueError",
    "RuntimeError",
    "StopIteration",
})

_EXCEPTION_BASES: dict[str, str | None] = {
    "BaseException": None,
    "Exception": "BaseException",
    "TypeError": "Exception",
    "ValueError": "Exception",
    "RuntimeError": "Exception",
    "StopIteration": "BaseException",
}


def is_builtin_exception(name: str) -> bool:
    return name in BUILTIN_EXCEPTIONS


def exception_matches(raised: str, caught: str) -> bool:
    """Return whether ``except caught`` handles a value raised as ``raised``."""
    current: str | None = raised
    while current is not None:
        if current == caught:
            return True
        current = _EXCEPTION_BASES.get(current)
    return False
