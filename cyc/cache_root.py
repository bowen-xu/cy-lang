"""Where the compiler keeps its caches, and the switch that turns them off."""

from __future__ import annotations

import os
from typing import Final

__all__: list[str] = [
    "BUILD_CACHE_ENV",
    "CACHE_ROOT_ENV",
    "build_cache_enabled",
    "cy_cache_root",
]

CACHE_ROOT_ENV: Final[str] = "CY_CACHE_DIR"
BUILD_CACHE_ENV: Final[str] = "CY_BUILD_CACHE"
_PROJECT_ROOT: Final[str] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_CACHE_ROOT: Final[str] = os.path.join(_PROJECT_ROOT, ".cache", "cy")


def cy_cache_root() -> str:
    """Return the compiler cache root: ``CY_CACHE_DIR`` or ``<repo>/.cache/cy``.

    The default is anchored to the repository rather than the working directory, so
    every project built by one compiler installation shares a single cache.
    """

    return os.environ.get(CACHE_ROOT_ENV, _DEFAULT_CACHE_ROOT)


def build_cache_enabled() -> bool:
    """Return whether the caches may store and reuse results.

    ``CY_BUILD_CACHE=0`` turns them off for a shell session, which is the quickest way to
    rule a cache out when diagnosing a build problem.
    """

    return os.environ.get(BUILD_CACHE_ENV, "1") != "0"
