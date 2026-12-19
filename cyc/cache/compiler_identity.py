"""Fingerprint of the native toolchain behind every build output.

Two things take part in every target key:

- the compiler distribution, fingerprinted by ``cyc.compiler_identity``. The compiler
  core needs that digest for the artifacts it derives from its own files, so it does not
  live here with the driver.
- the native toolchain, fingerprinted here: ``liblljit_native.dylib``, the Cy support
  runtime archive that is linked into every executable, and the system libraries the
  native library loads, such as LLVM and lld. A package manager replaces the last ones
  without touching the native library, so hashing that file alone does not tell one
  version of them from another.
"""

from __future__ import annotations

import hashlib
import os
from typing import Protocol, cast

from cyc.cache.linked_libraries import linked_libraries
from cyc.compilation_inputs import file_sha256

__all__: list[str] = ["native_toolchain_fingerprint", "system_libraries_fingerprint"]


def native_toolchain_fingerprint() -> dict[str, str]:
    """Return the fingerprint of every part of the native toolchain.

    Returns:
        Mapping of toolchain component name to its fingerprint. The native library and
        the Cy support runtime archive are identified by a hexadecimal SHA-256 digest of
        their content, or by a marker when one is absent; the system libraries by what
        ``system_libraries_fingerprint`` returns.

    Raises:
        ModuleNotFoundError: If neither the workspace nor an installed LLJIT is usable.
    """

    # Local import: loading the package opens the native library, which must not
    # happen merely to answer whether an artifact is up to date. The project loader
    # picks the workspace submodule over a stale installed copy.
    from cyc.lljit_loader import load_lljit

    toolchain = cast(_ToolchainPaths, cast(object, load_lljit()))
    native_library = toolchain.native_library_path()
    return {
        "native_library": _component_digest(native_library),
        "support_archive": _component_digest(
            toolchain.cy_support_runtime_archive_path()
        ),
        "system_libraries": system_libraries_fingerprint(native_library),
    }


def system_libraries_fingerprint(native_library: str) -> str:
    """Return a digest of the system libraries ``native_library`` was linked to load.

    A library takes part by its path, size, and modification time rather than by its
    content. LLVM alone is a hundred and seventy megabytes: reading it costs about 85 ms,
    close to two thirds of an up-to-date check, where these three values cost a fraction of
    a millisecond. A package manager installs a new version as a new file, so the three
    change together with the content.

    Args:
        native_library: Path of the loaded native library.

    Returns:
        Hexadecimal SHA-256 digest, of nothing when no library could be listed.
    """

    digest = hashlib.sha256()
    for library in linked_libraries(native_library):
        try:
            status = os.stat(library)
        except OSError:
            # Listed a moment ago and gone now, so nothing identifies it any more.
            continue
        record = f"{library}\0{status.st_size}\0{status.st_mtime_ns}\n"
        digest.update(record.encode("utf-8"))
    return digest.hexdigest()


class _ToolchainPaths(Protocol):
    """Declare the LLJIT path accessors the fingerprint depends on."""

    def native_library_path(self) -> str:
        """Return the path of the loaded native library."""

        ...

    def cy_support_runtime_archive_path(self) -> str | None:
        """Return the path of the Cy support runtime archive, if present."""

        ...


def _component_digest(path: str | None) -> str:
    if path is None:
        return "missing"
    return file_sha256(path) or "unreadable"
