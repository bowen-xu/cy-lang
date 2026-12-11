"""Exception hierarchy metadata and pure functions shared by semantic analysis and MIR lowering."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import TypeVar

__all__: list[str] = [
    "BUILTIN_EXCEPTIONS",
    "exception_class_matches",
    "exception_matches",
    "is_builtin_exception",
]

_ClassT = TypeVar("_ClassT")

BUILTIN_EXCEPTIONS: frozenset[str] = frozenset({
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
    """Determine whether a name belongs to the Cy built-in exception set."""
    return name in BUILTIN_EXCEPTIONS


def exception_matches(raised: str, caught: str) -> bool:
    """Determine whether `except caught` can catch the built-in exception `raised`."""
    current: str | None = raised
    while current is not None:
        if current == caught:
            return True
        current = _EXCEPTION_BASES.get(current)
    return False


def exception_class_matches(
    raised_class: str,
    caught: str,
    classes: Mapping[str, _ClassT],
    direct_base_names: Callable[[_ClassT], Iterable[str]],
) -> bool:
    """Determine whether a user exception class inherits from a built-in exception caught by `caught`.

    Args:
        raised_class: Name of the user exception class.
        caught: Built-in exception name used by the except clause or boundary check.
        classes: Table of user classes visible in the current compilation context.
        direct_base_names: Pure function that reads direct nominal base class names from a user class object.

    Returns:
        Whether the first built-in exception reached along the user class inheritance chain
        matches `caught`. Cyclic or missing user class nodes are safely ignored.
    """
    seen: set[str] = set()
    stack = [raised_class]
    while stack:
        class_name = stack.pop()
        if class_name in seen:
            continue
        seen.add(class_name)
        current_class = classes.get(class_name)
        if current_class is None:
            continue
        for base_name in direct_base_names(current_class):
            if base_name in BUILTIN_EXCEPTIONS:
                return exception_matches(base_name, caught)
            stack.append(base_name)
    return False
