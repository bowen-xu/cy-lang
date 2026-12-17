"""Fingerprints of everything that changes build outputs without appearing in a source file.

Two things take part in every target key:

- the compiler distribution: compiler sources, the TypeFlow bridge, the Python side of
  the LLJIT binding, the standard library and builtins, and the C++ support runtime
  sources, together with the interpreter running them;
- the native toolchain: ``liblljit_native.dylib`` and the Cy support runtime archive
  that is linked into every executable.

The system LLVM and lld dylibs that the native library links against are not
fingerprinted. After upgrading them, run ``cy build --force-build`` or ``cy cache clear``
to drop artifacts produced by the previous toolchain.
"""

from __future__ import annotations

import hashlib
import os
import platform
import sys
from functools import cache
from typing import Final, Protocol, cast

from cyc.compilation_inputs import file_sha256

__all__: list[str] = ["distribution_fingerprint", "native_toolchain_fingerprint"]

_PROJECT_ROOT: Final[str] = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

# Everything the compiler ships with. A change to any tracked file can change build
# outputs, so unlike user sources these files are not tracked per target.
_DISTRIBUTION_TREES: Final[tuple[str, ...]] = (
    "cyc",
    "typeflow",
    "stdlib",
    "builtins",
    "support",
    os.path.join("lljit", "src", "lljit"),
)
_DISTRIBUTION_SUFFIXES: Final[frozenset[str]] = frozenset(
    {".py", ".cy", ".cylib", ".cyi", ".cpp", ".hpp", ".h", ".ll"}
)
# Directories that never contribute to a build output.
_SKIPPED_DIRECTORIES: Final[frozenset[str]] = frozenset(
    {"__pycache__", "tests", "test"}
)


@cache
def distribution_fingerprint(project_root: str = _PROJECT_ROOT) -> str:
    """Return a digest of the compiler distribution and the interpreter running it.

    The digest is memoized for the lifetime of the process: a compiler does not modify
    its own distribution while running.

    Args:
        project_root: Repository root the distribution trees live under.

    Returns:
        Hexadecimal SHA-256 digest.
    """

    python_version = (
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    digest = hashlib.sha256()
    digest.update(f"{python_version}:{sys.platform}:{platform.machine()}".encode())
    for tree in _DISTRIBUTION_TREES:
        for relative_path, file_digest in _tree_digests(
            os.path.join(project_root, tree)
        ):
            digest.update(relative_path.encode("utf-8"))
            digest.update(b"\0")
            digest.update(file_digest)
    return digest.hexdigest()


def native_toolchain_fingerprint() -> dict[str, str]:
    """Return digests of the native library and the Cy support runtime archive.

    Returns:
        Mapping of toolchain component name to its hexadecimal SHA-256 digest, or a
        marker when a component is absent.

    Raises:
        ModuleNotFoundError: If neither the workspace nor an installed LLJIT is usable.
    """

    # Local import: loading the package opens the native library, which must not
    # happen merely to answer whether an artifact is up to date. The project loader
    # picks the workspace submodule over a stale installed copy.
    from cyc.lljit_loader import load_lljit

    toolchain = cast(_ToolchainPaths, cast(object, load_lljit()))
    return {
        "native_library": _component_digest(toolchain.native_library_path()),
        "support_archive": _component_digest(
            toolchain.cy_support_runtime_archive_path()
        ),
    }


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


def _tree_digests(root: str) -> list[tuple[str, bytes]]:
    """Return ``(relative path, SHA-256)`` of every tracked file under ``root``.

    A file that cannot be read is skipped: a build needing it would fail outright,
    and skipping keeps the fingerprint usable for every other target.
    """

    entries: list[tuple[str, bytes]] = []
    for directory, subdirectories, filenames in os.walk(root):
        subdirectories[:] = sorted(
            name for name in subdirectories if name not in _SKIPPED_DIRECTORIES
        )
        for filename in sorted(filenames):
            if os.path.splitext(filename)[1] not in _DISTRIBUTION_SUFFIXES:
                continue
            path = os.path.join(directory, filename)
            try:
                with open(path, "rb") as handle:
                    payload = handle.read()
            except OSError:
                continue
            relative_path = os.path.relpath(path, root)
            entries.append((relative_path, hashlib.sha256(payload).digest()))
    return entries
