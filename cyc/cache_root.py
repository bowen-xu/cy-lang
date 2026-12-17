"""Single definition of the compiler cache root shared by every cache user."""

from __future__ import annotations

import os
from typing import Final

__all__: list[str] = ["CACHE_ROOT_ENV", "cy_cache_root"]

CACHE_ROOT_ENV: Final[str] = "CY_CACHE_DIR"
_PROJECT_ROOT: Final[str] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_CACHE_ROOT: Final[str] = os.path.join(_PROJECT_ROOT, ".cache", "cy")


def cy_cache_root() -> str:
    """Return the compiler cache root: ``CY_CACHE_DIR`` or ``<repo>/.cache/cy``.

    The default is anchored to the repository rather than the working directory, so
    every project built by one compiler installation shares a single cache.
    """

    return os.environ.get(CACHE_ROOT_ENV, _DEFAULT_CACHE_ROOT)
