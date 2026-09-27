"""Legacy in-process JIT cleanup state.

The LLJIT migration removed the llvmlite/MCJIT execution backend from the Cy
hot path. This module remains only as a narrow cleanup shim for stale test or
development state that still asks ``cyc.support.reset_jit_state()`` to release
retained engine-like objects.
"""

from __future__ import annotations

from contextlib import suppress

__all__: list[str] = ["JIT_ENGINES", "reset_jit_state"]

JIT_ENGINES = []


def reset_jit_state(*, shutdown_llvm: bool = False) -> None:
    """Release retained legacy engine-like objects without touching LLVM global state."""
    while JIT_ENGINES:
        engine = JIT_ENGINES.pop()
        try:
            closed = engine.closed
        except AttributeError:
            closed = False
        if not closed:
            with suppress(Exception):
                engine.close()
