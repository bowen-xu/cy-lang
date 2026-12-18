"""Disk cache for front-end results that every process derives from compiler-owned inputs.

The standard prelude and the builtin declarations are compiled from files that ship with
the compiler, so a cold process would recompute what the previous process computed and
then threw away. This module keeps such results under ``CY_CACHE_DIR/hir-artifacts``.

An entry's file name carries everything that can change its content:

- ``kind``: which artifact, so two artifacts can never be confused;
- a digest of the artifact's ``input_key``: what the artifact was derived from and every
  location its content points at, such as the fingerprint of a ``.cylib`` archive and the
  path of the ``.cyi`` beside it;
- the compiler distribution fingerprint (``cyc.compiler_identity``) and a format version.
  An entry is a pickled object graph whose shape follows the compiler sources. A
  hand-maintained list of "relevant" sources is not enough to invalidate it: any module can
  add a field that an old entry then lacks.

An entry that is missing, unreadable, or has an unexpected shape is a miss. That is safe
only because an entry is a pure function of its key; an incomplete key would turn the same
fallback into a stale hit.

Writing replaces the entry a previous compiler distribution left for the same input. Beyond
that, at most ``_MAX_ENTRIES_PER_KIND`` entries of a kind are kept: every compiler edit and
every temporary copy of ``stdlib/std.cylib`` adds one, and nobody asks for them again.

``CY_BUILD_CACHE=0`` turns the cache off, so that a build problem can be traced without
deleting the cache first.
"""

from __future__ import annotations

import os
import pickle
import re
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from typing import Final, cast

from cyc.cache_root import build_cache_enabled, cy_cache_root
from cyc.compiler_identity import distribution_fingerprint
from cyc.cylib.archive import write_bytes_atomically

__all__: list[str] = [
    "UNUSABLE_ARTIFACT_ERRORS",
    "load_hir_artifact",
    "store_hir_artifact",
]

_ARTIFACT_DIR: Final[str] = "hir-artifacts"
# Bump when the payload of an artifact changes in a way the compiler fingerprint does not
# already capture, such as wrapping a value that used to be stored bare.
_FORMAT: Final[int] = 1
_SUFFIX: Final[str] = ".pkl"
_KEY_SEPARATOR: Final[str] = "\x00"
_MAX_ENTRIES_PER_KIND: Final[int] = 4
# A cache entry is derived data in a user-owned directory. Anything that makes it unusable,
# from a missing file over a truncated write to a class that no longer exists, is a miss.
UNUSABLE_ARTIFACT_ERRORS: Final[tuple[type[Exception], ...]] = (
    OSError,
    EOFError,
    pickle.PickleError,
    AttributeError,
    ImportError,
    IndexError,
    TypeError,
    ValueError,
)
_ENTRY_NAME: Final[re.Pattern[str]] = re.compile(
    r"^(?P<kind>.+)-(?P<input>[0-9a-f]{64})-(?P<format>[0-9]+)-(?P<distribution>[0-9a-f]{64})$"
)


@dataclass(frozen=True, slots=True)
class _StoredEntry:
    """One stored entry of an artifact kind, as its file name and modification time say."""

    name: str
    input_digest: str
    modified_at: float


def load_hir_artifact(kind: str, input_key: Sequence[str]) -> object | None:
    """Return the stored artifact, or ``None`` when there is no usable entry.

    Args:
        kind: Name of the artifact, shared by the writer of the same artifact.
        input_key: Everything the artifact was derived from, except the compiler
            distribution itself, including the locations its content points at.

    Returns:
        The stored value. Callers validate its shape before using it; an entry written by
        another format version never reaches them because it has another file name.
    """

    if not build_cache_enabled():
        return None
    path = _artifact_path(kind, input_key)
    try:
        with open(path, "rb") as handle:
            artifact = cast(object, pickle.load(handle))
    except UNUSABLE_ARTIFACT_ERRORS:
        return None
    _ = _mark_used(path)
    return artifact


def store_hir_artifact(kind: str, input_key: Sequence[str], artifact: object) -> None:
    """Write an artifact atomically and drop the entries it makes useless.

    A cache that cannot be written only costs the next process a recomputation, so
    failures are not raised.

    Args:
        kind: Name of the artifact.
        input_key: Everything the artifact was derived from, as passed to
            ``load_hir_artifact``.
        artifact: Value to store. It must be picklable.
    """

    if not build_cache_enabled():
        return
    path = _artifact_path(kind, input_key)
    try:
        payload = pickle.dumps(artifact, protocol=pickle.HIGHEST_PROTOCOL)
        write_bytes_atomically(path, payload)
    except UNUSABLE_ARTIFACT_ERRORS:
        return
    directory = os.path.dirname(path)
    input_digest = _digest(input_key)
    # Entries of another input are still live for the compiler distribution and the
    # archive that wrote them, so only their number is bounded.
    other_inputs: list[_StoredEntry] = []
    for entry in _stored_entries(kind, directory):
        if os.path.join(directory, entry.name) == path:
            continue
        if entry.input_digest == input_digest:
            _ = _unlink(os.path.join(directory, entry.name))
        else:
            other_inputs.append(entry)
    # ``_stored_entries`` returns the oldest entry first, and the entry just written counts
    # towards the limit.
    overflow = len(other_inputs) + 1 - _MAX_ENTRIES_PER_KIND
    for entry in other_inputs[: max(overflow, 0)]:
        _ = _unlink(os.path.join(directory, entry.name))


def _artifact_path(kind: str, input_key: Sequence[str]) -> str:
    name = f"{kind}-{_digest(input_key)}-{_FORMAT}-{distribution_fingerprint()}"
    return os.path.join(cy_cache_root(), _ARTIFACT_DIR, name + _SUFFIX)


def _digest(input_key: Sequence[str]) -> str:
    return sha256(_KEY_SEPARATOR.join(input_key).encode("utf-8")).hexdigest()


def _stored_entries(kind: str, directory: str) -> list[_StoredEntry]:
    """Return the entries stored for an artifact kind, oldest first."""

    try:
        names = os.listdir(directory)
    except OSError:
        return []
    entries: list[_StoredEntry] = []
    for name in names:
        if not name.endswith(_SUFFIX):
            continue
        match = _ENTRY_NAME.match(name[: -len(_SUFFIX)])
        if match is None or match.group("kind") != kind:
            continue
        try:
            modified_at = os.path.getmtime(os.path.join(directory, name))
        except OSError:
            continue
        entries.append(_StoredEntry(name, match.group("input"), modified_at))
    return sorted(entries, key=_modified_at)


def _modified_at(entry: _StoredEntry) -> float:
    return entry.modified_at


def _mark_used(path: str) -> bool:
    """Stamp an entry as the most recently used one and return whether it was stamped.

    The modification time decides which entry is dropped first. A cache root that cannot
    be written only loses an accurate record of what is in use.
    """

    try:
        os.utime(path, None)
    except OSError:
        return False
    return True


def _unlink(path: str) -> bool:
    """Remove an entry and return whether it is gone.

    A cache root that cannot be written keeps the entry. That costs disk space only: an
    entry is read only for the inputs in its name.
    """

    try:
        os.unlink(path)
    except OSError:
        return not os.path.exists(path)
    return True
