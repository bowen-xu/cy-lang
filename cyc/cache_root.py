"""Where the compiler keeps its caches, when an entry counts as in use, and the switch
that turns them off."""

from __future__ import annotations

import os
import time
from typing import Final

__all__: list[str] = [
    "BUILD_CACHE_ENV",
    "CACHE_ROOT_ENV",
    "build_cache_enabled",
    "cy_cache_root",
    "mark_cache_entry_used",
]

CACHE_ROOT_ENV: Final[str] = "CY_CACHE_DIR"
BUILD_CACHE_ENV: Final[str] = "CY_BUILD_CACHE"
_PROJECT_ROOT: Final[str] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_CACHE_ROOT: Final[str] = os.path.join(_PROJECT_ROOT, ".cache", "cy")
# An entry stamped this recently keeps its stamp when it is used again.
_USE_STAMP_INTERVAL_SECONDS: Final[int] = 86_400


def cy_cache_root() -> str:
    """Return the compiler cache root: ``CY_CACHE_DIR`` or ``<repo>/.cache/cy``.

    The default is anchored to the repository rather than the working directory, so
    every project built by one compiler installation shares a single cache.
    """

    return os.environ.get(CACHE_ROOT_ENV, _DEFAULT_CACHE_ROOT)


def mark_cache_entry_used(path: str) -> bool:
    """Stamp a cache entry as recently used and return whether it was stamped.

    Pruning drops the entries of a content-keyed cache by their modification time. An
    entry that was stamped within the last day is left alone, so that using one costs
    a read of its modification time and not a write. A cache root that cannot be
    written only loses an accurate record of what is in use.

    Args:
        path: File or directory that holds the entry.

    Returns:
        Whether the modification time was updated.
    """

    try:
        if time.time() - os.path.getmtime(path) < _USE_STAMP_INTERVAL_SECONDS:
            return False
        os.utime(path, None)
    except OSError:
        return False
    return True


def build_cache_enabled() -> bool:
    """Return whether the caches may store and reuse results.

    ``CY_BUILD_CACHE=0`` turns them off for a shell session, which is the quickest way to
    rule a cache out when diagnosing a build problem.
    """

    return os.environ.get(BUILD_CACHE_ENV, "1") != "0"
