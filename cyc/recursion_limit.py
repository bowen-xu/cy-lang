"""Interpreter recursion headroom for compiling deeply nested programs.

Name resolution, type inference, MIR lowering, and code generation walk expressions and
inferred function bodies recursively, so the depth of their recursion follows the shape
of the program: about 34 interpreter frames per function of a call chain, and about 2
per term of a sum. CPython's default limit of 1000 frames is reached by a chain of 29
functions or a sum of about 480 terms, which are valid programs.

A call between Python functions costs a small heap frame and no C stack, so a higher
limit costs nothing until a program needs it. CPython 3.14 guards the C stack on its
own, with a ``RecursionError`` that does not depend on this limit, so recursion that
passes through C code still ends in an exception instead of a crash.
"""

from __future__ import annotations

import sys
from typing import Final

__all__: list[str] = ["ensure_recursion_headroom"]

# Enough for a call chain of about 2,900 functions. A recursion that runs away because
# of a compiler bug ends after the same number of frames, and still raises
# ``RecursionError``.
_RECURSION_LIMIT: Final[int] = 100_000


def ensure_recursion_headroom() -> None:
    """Raise the interpreter's recursion limit when it is below what compilation needs.

    The entry points that start a recursive walk call this: ``build_hir()``,
    ``load_semantic_hir()``, and ``compile_file()``. Nothing lowers the limit again.

    A limit the process chose above that is left alone.
    """

    if sys.getrecursionlimit() < _RECURSION_LIMIT:
        sys.setrecursionlimit(_RECURSION_LIMIT)
