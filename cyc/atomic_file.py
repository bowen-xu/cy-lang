"""Write a file so that its readers never see it half written.

Build stamps, run images, front-end artifacts, and `.cylib` archives are read by other
processes while a compiler may be replacing them. Each is written to a temporary file
beside its target and renamed over it.
"""

from __future__ import annotations

import os
import tempfile
from typing import Final

__all__: list[str] = ["write_bytes_atomically"]

# Hidden, and unlike any suffix the caches read, so that a file a dying process leaves
# behind is never taken for an entry.
_TEMPORARY_PREFIX: Final[str] = ".cy-tmp-"


def write_bytes_atomically(path: str, payload: bytes) -> None:
    """Replace the content of ``path`` with ``payload``, or leave the file as it was.

    A reader sees either the previous content or the new one. A process that stops before
    the rename leaves the previous content and a temporary file beside it.

    Args:
        path: File to write; directories on the way are created.
        payload: What the file holds afterwards.
    """

    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=_TEMPORARY_PREFIX, dir=directory)
    try:
        with os.fdopen(handle, "wb") as stream:
            _ = stream.write(payload)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
