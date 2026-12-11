"""Maintain destructor call boundaries for cleanup codegen.

Python-style destruction semantics require every ``__del__`` to catch and report
unhandled exceptions to stderr at its own exit, so no destructor wrapper propagates
exceptions to callers, and dual normal/active_unwind variants and ``cy_terminate``
paths are no longer maintained. This module keeps a unified call interface for
compatibility with existing host contracts.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from typing import TypeVar

from cyc.codegen.container_cleanup_host import ContainerCleanupHost

__all__: list[str] = ["ContainerCleanupUnwindModeMixin"]

_CleanupResult = TypeVar("_CleanupResult")


class ContainerCleanupUnwindModeMixin:
    """Provide a unified cleanup mode interface and direct destructor call helpers."""

    @contextmanager
    def _cleanup_unwind_mode(
        self: ContainerCleanupHost, active: bool
    ) -> Generator[None]:
        """Preserve call-boundary compatibility; all destructors now use a single non-terminating path."""

        _ = active
        previous = self._replace_cleanup_active_unwind(False)
        try:
            yield
        finally:
            _ = self._replace_cleanup_active_unwind(previous)

    def _cleanup_variant_suffix(self: ContainerCleanupHost) -> str:
        """Return the destructor wrapper name suffix (always empty under single non-terminating semantics)."""

        return ""

    def _active_cleanup_variant(
        self: ContainerCleanupHost,
        factory: Callable[[], _CleanupResult],
    ) -> _CleanupResult:
        """Return the single destructor wrapper without generating duplicate active-unwind variants."""

        return factory()

    def _call_cleanup(
        self: ContainerCleanupHost,
        function: object,
        args: Iterable[object],
    ) -> None:
        """Invoke a non-propagating sub-destructor with a plain call."""

        _ = self._call(function, args)
