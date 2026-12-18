"""Content digest of the compiler's own sources.

Files that ship with the compiler change build outputs without appearing in any source
file a user wrote. They are not tracked per target or per input. Instead one digest covers
the whole distribution, and every cache key that a compiler change must invalidate
includes it:

- the target key of the build driver (``cyc.cache``);
- the keys of artifacts the compiler derives from its own files, such as the compiled
  standard prelude.

The native toolchain that produces build outputs is fingerprinted separately, by
``cyc.cache.compiler_identity``.
"""

from __future__ import annotations

import hashlib
import os
import platform
import sys
from functools import cache
from typing import Final

__all__: list[str] = ["distribution_fingerprint"]

_PROJECT_ROOT: Final[str] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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
