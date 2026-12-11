"""Legacy in-process JIT cleanup state.

The LLJIT migration removed the llvmlite/MCJIT execution backend from the Cy
hot path. This module remains only as a narrow cleanup shim for stale test or
development state that still asks ``cyc.support.reset_jit_state()`` to release
retained engine-like objects.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Protocol, cast

__all__: list[str] = ["JIT_ENGINES", "reset_jit_state"]

class _LegacyEngine(Protocol):
    """Describe an engine-like object retained from legacy test/dev state."""

    closed: bool

    def close(self) -> None:
        """Release resources held by the legacy engine-like object."""

        ...


JIT_ENGINES: list[object] = []


def reset_jit_state(*, shutdown_llvm: bool = False) -> None:
    """Release retained legacy engine-like objects without touching LLVM global state."""
    _ = shutdown_llvm
    while JIT_ENGINES:
        engine = cast(_LegacyEngine, JIT_ENGINES.pop())
        try:
            closed = engine.closed
        except AttributeError:
            closed = False
        if not closed:
            with suppress(Exception):
                engine.close()
