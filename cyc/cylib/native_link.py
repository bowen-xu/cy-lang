"""Native helpers for producing shared-library `.cylib` and `.cyd` images.

The in-process LLD driver keeps global state between invocations, so a second
link inside the same interpreter fails to resolve system re-exports such as
``_Unwind_Resume``. Library packaging may need several links per process (a
dynamic `.cylib`, `.cyd` extensions, the final executable), therefore every
shared-library link performed here runs in a fresh interpreter.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from typing import Final, Protocol, cast

from cyc.cylib.errors import CylibBuildError
from cyc.cylib.native_image import cymeta_section_ir

__all__: list[str] = ["emit_cymeta_object", "link_shared_library_isolated", "native_target_triple"]

_PROJECT_ROOT: Final[str] = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)


class _TripleProvider(Protocol):
    """LLJIT capability used to query the host target triple."""

    def default_triple(self) -> str:
        """Return the host LLVM target triple."""

        ...


def native_target_triple() -> str:
    """Return the LLVM target triple used for native artifact emission."""

    # Local import: LLJIT loads native code lazily.
    from cyc.lljit_loader import load_lljit

    return cast(_TripleProvider, cast(object, load_lljit())).default_triple()


def emit_cymeta_object(payload: bytes, output_path: str, *, symbol: str) -> str:
    """Emit a native object containing only the cymeta section.

    Args:
        payload: Encoded cymeta container.
        output_path: Destination object path.
        symbol: Unique global symbol for the embedded payload.

    Returns:
        Absolute path of the written object.
    """

    # Local import: the compiler imports `cyc.cylib.loader`;
    # deferring it keeps module import order acyclic.
    from cyc.support import emit_object

    absolute = os.path.abspath(output_path)
    ir = cymeta_section_ir(payload, symbol=symbol, target_triple=native_target_triple())
    emit_object(ir, absolute, opt_level=0)
    return absolute


def link_shared_library_isolated(object_paths: Sequence[str], output_path: str) -> str:
    """Link objects into a shared library in a fresh interpreter.

    Args:
        object_paths: Objects to link; the first one is the primary input.
        output_path: Destination image path (any extension; the absolute path
            becomes the install name so executables can locate it).

    Returns:
        Absolute path of the linked image.

    Raises:
        CylibBuildError: If the child linker process fails.
    """

    if not object_paths:
        raise CylibBuildError("shared-library link requires at least one object")
    absolute = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(absolute) or ".", exist_ok=True)
    environment = dict(os.environ)
    python_path = [
        _PROJECT_ROOT,
        *filter(None, environment.get("PYTHONPATH", "").split(os.pathsep)),
    ]
    environment["PYTHONPATH"] = os.pathsep.join(python_path)
    command = [
        sys.executable,
        "-m",
        "cyc.cylib.native_link",
        absolute,
        *(os.path.abspath(path) for path in object_paths),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False, env=environment)
    if result.returncode != 0:
        raise CylibBuildError(f"shared-library link of {absolute} failed: {result.stderr.strip()}")
    return absolute


def _main(arguments: list[str]) -> int:
    """Child-process entry: ``native_link <output> <object> [<object>...]``."""

    if len(arguments) < 2:
        print("usage: python -m cyc.cylib.native_link OUTPUT OBJECT...", file=sys.stderr)
        return 2
    # Local import: child process only.
    from cyc.support import link_shared_library

    output, primary, *extra = arguments
    try:
        link_shared_library(primary, output, extra_objects=extra)
    except (OSError, RuntimeError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
