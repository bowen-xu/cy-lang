"""Filesystem boundary of the build driver.

Layout under the compiler cache root (``CY_CACHE_DIR``)::

    targets/build/<stamp-id>.json            one stamp per ``cy build`` target
    targets/run/<stamp-id>.json              one stamp per ``cy run`` target
    targets/run/<stamp-id>.ll                the linked IR image a ``cy run`` target runs
    targets/dependency/<stamp-id>.json       one stamp per dependency source
    targets/dependency/<stamp-id>.o          the object emitted for that source
    targets/dependency/<stamp-id>.interface.ll  the interface ABI IR linked beside it

Only this module reads or writes stamps and the artifacts beside them. It verifies what
a stamp records against the filesystem; deciding what to do with the answer belongs to
``cyc.cache.build_target`` and ``cyc.cache.dependency_target``.
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from cyc.cache.target_stamp import (
    BUILD_KIND,
    DEPENDENCY_KIND,
    RUN_KIND,
    STAMP_SCHEMA,
    ArtifactDigest,
    BuildStamp,
    StampFormatError,
    TargetIdentity,
    changed_key_factors,
    decode_stamp,
    encode_stamp,
)
from cyc.cache_root import cy_cache_root
from cyc.compilation_inputs import (
    CompilationInputs,
    ImportResolution,
    file_sha256,
    source_text_sha256,
)

__all__: list[str] = [
    "DEFAULT_PRUNE_DAYS",
    "KNOWN_CACHE_DIRECTORIES",
    "CacheDirectoryStatus",
    "CacheStatus",
    "Freshness",
    "PruneReport",
    "TargetStore",
]

_TARGETS_DIR: Final[str] = "targets"
_RUN_IMAGE_SUFFIX: Final[str] = ".ll"
_OBJECT_SUFFIX: Final[str] = ".o"
_INTERFACE_SUFFIX: Final[str] = ".interface.ll"
# A dependency object is emitted under this suffix and moved into place once complete.
_PARTIAL_SUFFIX: Final[str] = ".partial"
_STAMP_KINDS: Final[tuple[str, ...]] = (BUILD_KIND, RUN_KIND, DEPENDENCY_KIND)
_STAMP_SUFFIX: Final[str] = ".json"
# The trim marker's modification time records when the cache was last trimmed.
_TRIM_MARKER: Final[str] = ".last-trim"
_TRIM_INTERVAL_SECONDS: Final[int] = 86_400
DEFAULT_PRUNE_DAYS: Final[int] = 30
# Caches whose entries are named by content and belong to no stamp. Nothing records why
# an entry was written, so pruning goes by its modification time, which every use
# refreshes (``cyc.cache_root.mark_cache_entry_used``).
_CONTENT_KEYED_DIRECTORIES: Final[tuple[str, ...]] = (
    "cylib-templates",
    "cylib-objects",
    "cyd",
    "dependency-objects",
)
# Directories the compiler creates under the cache root. Maintenance commands only ever
# touch these, so a misconfigured ``CY_CACHE_DIR`` cannot make them delete anything else.
KNOWN_CACHE_DIRECTORIES: Final[tuple[str, ...]] = (
    *_CONTENT_KEYED_DIRECTORIES,
    "hir-artifacts",
    _TARGETS_DIR,
)
_SECONDS_PER_DAY: Final[int] = 86_400


@dataclass(frozen=True, slots=True)
class Freshness:
    """Outcome of comparing a target's stamp with the current filesystem state.

    Attributes:
        is_fresh: Whether the recorded artifacts still correspond to the current inputs.
        reason: Why the target is stale; empty when it is fresh.
    """

    is_fresh: bool
    reason: str


@dataclass(frozen=True, slots=True)
class CacheDirectoryStatus:
    """Size of one directory below the cache root."""

    name: str
    file_count: int
    byte_size: int


@dataclass(frozen=True, slots=True)
class CacheStatus:
    """Overview of the compiler cache root."""

    root: str
    directories: tuple[CacheDirectoryStatus, ...]


@dataclass(frozen=True, slots=True)
class PruneReport:
    """What a prune run removed.

    Attributes:
        removed_stamps: Stamps of targets and dependency sources that are gone.
        removed_directories: Entries of the content-keyed caches that were not used for
            the prune age.
        freed_bytes: Size of everything that was removed.
    """

    removed_stamps: int
    removed_directories: int
    freed_bytes: int

    @property
    def removed_dependency_directories(self) -> int:
        """Return ``removed_directories``; kept for callers of the earlier name."""

        return self.removed_directories


class TargetStore:
    """Own build stamps and cached run images beneath ``CY_CACHE_DIR/targets``."""

    def __init__(self, root: str | None = None) -> None:
        """Locate the store.

        Args:
            root: Directory holding ``build/`` and ``run/``; defaults to
                ``<cache root>/targets``.
        """

        self._root: str = (
            root if root is not None else os.path.join(cy_cache_root(), _TARGETS_DIR)
        )

    @property
    def root(self) -> str:
        """Return the directory holding the store's ``build/`` and ``run/`` subdirectories."""

        return self._root

    @property
    def cache_root(self) -> str:
        """Return the compiler cache root the store lives in."""

        return os.path.dirname(self._root)

    def load_stamp(self, identity: TargetIdentity) -> BuildStamp | None:
        """Return the stamp recorded for a target, or ``None`` when there is no usable one."""

        stamp_path = self._stamp_path(identity)
        try:
            with open(stamp_path, "rb") as handle:
                data = handle.read()
        except OSError:
            return None
        try:
            return decode_stamp(data)
        except StampFormatError:
            return None

    def check(
        self, identity: TargetIdentity, *, key: str, key_factors: Mapping[str, str]
    ) -> Freshness:
        """Decide whether a target's recorded artifacts are still current.

        Checks run from cheapest to most expensive so that a missing artifact never
        pays for re-resolving imports.

        Args:
            identity: Target to check.
            key: Digest of the current non-content factors.
            key_factors: The factors behind ``key``, used to explain a mismatch.

        Returns:
            The freshness verdict and, when stale, the first reason found.
        """

        stamp = self.load_stamp(identity)
        if stamp is None:
            return Freshness(False, "no build stamp")
        if stamp.identity != identity:
            return Freshness(False, "build stamp belongs to another target")
        if stamp.schema != STAMP_SCHEMA:
            return Freshness(
                False, f"build stamp schema {stamp.schema} is not {STAMP_SCHEMA}"
            )
        if stamp.key != key:
            changed = changed_key_factors(stamp.key_factors, key_factors)
            detail = f": {', '.join(changed)}" if changed else ""
            return Freshness(False, f"build options changed{detail}")
        changed_file = _first_changed_file(stamp.inputs)
        if changed_file is not None:
            return Freshness(False, f"input changed: {changed_file}")
        changed_artifact = _first_changed_artifact(stamp.artifacts)
        if changed_artifact is not None:
            return Freshness(False, f"artifact changed: {changed_artifact}")
        changed_import = _first_changed_import(stamp.inputs.imports)
        if changed_import is not None:
            return Freshness(False, f"import resolution changed: {changed_import}")
        return Freshness(True, "")

    def write_stamp(self, stamp: BuildStamp) -> None:
        """Write a stamp atomically; readers see either the previous stamp or this one."""

        _write_atomically(self._stamp_path(stamp.identity), encode_stamp(stamp))

    def run_image_path(self, identity: TargetIdentity) -> str:
        """Return where a ``cy run`` target's linked IR image is stored."""

        return os.path.join(
            self._kind_dir(RUN_KIND), identity.stamp_id() + _RUN_IMAGE_SUFFIX
        )

    def write_run_image(self, identity: TargetIdentity, image: str) -> str:
        """Store a ``cy run`` target's linked IR and return its path."""

        image_path = self.run_image_path(identity)
        _write_atomically(image_path, image.encode("utf-8"))
        return image_path

    def dependency_artifact_paths(self, identity: TargetIdentity) -> tuple[str, str]:
        """Return where a dependency target's object and its interface sidecar are stored."""

        base = os.path.join(self._kind_dir(DEPENDENCY_KIND), identity.stamp_id())
        return base + _OBJECT_SUFFIX, base + _INTERFACE_SUFFIX

    def read_run_image(self, stamp: BuildStamp) -> str | None:
        """Return the linked IR image a ``cy run`` stamp points at, if it is readable."""

        return _read_artifact_text(stamp, _RUN_IMAGE_SUFFIX)

    def read_dependency_interface_ir(self, stamp: BuildStamp) -> str | None:
        """Return the interface ABI IR stored beside a dependency's object, if readable."""

        return _read_artifact_text(stamp, _INTERFACE_SUFFIX)

    def status(self) -> CacheStatus:
        """Summarize the known directories below the cache root."""

        directories: list[CacheDirectoryStatus] = []
        for name in KNOWN_CACHE_DIRECTORIES:
            path = os.path.join(self.cache_root, name)
            if not os.path.isdir(path):
                continue
            file_count, byte_size = _measure_tree(path)
            directories.append(
                CacheDirectoryStatus(
                    name=name, file_count=file_count, byte_size=byte_size
                )
            )
        return CacheStatus(root=self.cache_root, directories=tuple(directories))

    def prune(self, *, days: int = DEFAULT_PRUNE_DAYS) -> PruneReport:
        """Drop stamps whose targets are gone and cache entries unused for ``days``.

        A dependency stamp is dropped the same way a build stamp is: when its source or
        both of its artifacts are gone. The entries of a content-keyed cache belong to
        no stamp, so they are dropped by their modification time, which every use
        refreshes (``cyc.cache_root.mark_cache_entry_used``). The same age removes a
        dependency object that a killed build left half written. A stored run image or
        dependency object goes by the same age when no stamp refers to it, which is what
        a build leaves behind when it stops between writing the object and its stamp.

        Args:
            days: Age, in days, after which an unused entry is removed.

        Returns:
            What was removed.
        """

        removed_stamps = 0
        freed_bytes = 0
        for kind in _STAMP_KINDS:
            for stamp_path in _json_files(self._kind_dir(kind)):
                stamp = _decode_file(stamp_path)
                if stamp is not None and _is_live_target(stamp):
                    continue
                removed_stamps += 1
                freed_bytes += _remove_file(stamp_path)
                if stamp is None:
                    continue
                for artifact in stamp.artifacts:
                    if artifact.path.startswith(self._root + os.sep):
                        freed_bytes += _remove_file(artifact.path)
        cutoff = time.time() - days * _SECONDS_PER_DAY
        # A target stores its cached artifacts before its stamp, so a build that is killed
        # in between, or whose stamp is refused, leaves artifacts that nothing refers to.
        freed_bytes += _remove_unstamped_artifacts(
            self._kind_dir(RUN_KIND), (_RUN_IMAGE_SUFFIX,), cutoff
        )
        freed_bytes += _remove_unstamped_artifacts(
            self._kind_dir(DEPENDENCY_KIND), (_OBJECT_SUFFIX, _INTERFACE_SUFFIX), cutoff
        )
        removed_directories = 0
        for name in _names(self._kind_dir(DEPENDENCY_KIND)):
            if not name.endswith(_PARTIAL_SUFFIX):
                continue
            partial = os.path.join(self._kind_dir(DEPENDENCY_KIND), name)
            if _older_than(partial, cutoff):
                freed_bytes += _remove_file(partial)
        removed_directories = 0
        for cache in _CONTENT_KEYED_DIRECTORIES:
            removed, freed = _prune_entries(
                os.path.join(self.cache_root, cache), cutoff
            )
            removed_directories += removed
            freed_bytes += freed
        return PruneReport(
            removed_stamps=removed_stamps,
            removed_directories=removed_directories,
            freed_bytes=freed_bytes,
        )

    def trim_if_due(self, *, days: int = DEFAULT_PRUNE_DAYS) -> PruneReport | None:
        """Prune the cache at most once per day.

        Builds in temporary directories, such as test suites or editor scratch
        projects, leave stamps behind. Trimming when a stamp is written keeps the
        store bounded without asking anything of the user.

        Args:
            days: Age, in days, after which an unused cache entry is removed.

        Returns:
            What was removed, or ``None`` when the last trim is recent enough.

        Raises:
            OSError: If the trim marker cannot be written after trimming.
        """

        try:
            last_trim = os.path.getmtime(os.path.join(self._root, _TRIM_MARKER))
        except OSError:
            last_trim = 0.0
        if time.time() - last_trim < _TRIM_INTERVAL_SECONDS:
            return None
        report = self.prune(days=days)
        _write_atomically(os.path.join(self._root, _TRIM_MARKER), b"")
        return report

    def clear(self) -> tuple[str, ...]:
        """Remove every known cache directory below the cache root.

        Returns:
            Names of the directories that existed and were removed.
        """

        removed: list[str] = []
        for name in KNOWN_CACHE_DIRECTORIES:
            path = os.path.join(self.cache_root, name)
            if not os.path.isdir(path):
                continue
            shutil.rmtree(path, ignore_errors=True)
            removed.append(name)
        return tuple(removed)

    def _stamp_path(self, identity: TargetIdentity) -> str:
        return os.path.join(
            self._kind_dir(identity.kind), identity.stamp_id() + _STAMP_SUFFIX
        )

    def _kind_dir(self, kind: str) -> str:
        return os.path.join(self._root, kind)


def _write_atomically(path: str, payload: bytes) -> None:
    # Local import: the atomic writer lives in the `.cylib` package, whose import chain
    # is far heavier than reading a stamp and is not needed on freshness checks.
    from cyc.cylib.archive import write_bytes_atomically

    write_bytes_atomically(path, payload)


def _first_changed_file(inputs: CompilationInputs) -> str | None:
    for path, digest in inputs.files.items():
        current = (
            source_text_sha256(path) if digest.is_source_text else file_sha256(path)
        )
        if current != digest.sha256:
            return path
    return None


def _first_changed_artifact(artifacts: Sequence[ArtifactDigest]) -> str | None:
    for artifact in artifacts:
        if file_sha256(artifact.path) != artifact.sha256:
            return artifact.path
    return None


def _first_changed_import(imports: Sequence[ImportResolution]) -> str | None:
    if not imports:
        return None
    # Local import: resolving imports needs the whole frontend import chain, which a
    # target without imports should never pay for on a freshness check.
    from cyc.hir.module_load_errors import ModuleLoadError
    from cyc.hir.modules import find_module

    for resolution in imports:
        try:
            resolved = find_module(resolution.module, list(resolution.search_paths))
        except (ModuleLoadError, OSError):
            return resolution.module
        if resolved is None or os.path.abspath(resolved) != resolution.resolved_path:
            return resolution.module
    return None


def _json_files(directory: str) -> list[str]:
    return [path for path in _paths(directory) if path.endswith(_STAMP_SUFFIX)]


def _decode_file(path: str) -> BuildStamp | None:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    try:
        return decode_stamp(data)
    except StampFormatError:
        return None


def _read_artifact_text(stamp: BuildStamp, suffix: str) -> str | None:
    for artifact in stamp.artifacts:
        if not artifact.path.endswith(suffix):
            continue
        try:
            with open(artifact.path, encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return None
    return None


def _is_live_target(stamp: BuildStamp) -> bool:
    """Return whether a stamp still describes files that exist."""

    if not os.path.exists(stamp.identity.entry_path):
        return False
    return any(os.path.exists(artifact.path) for artifact in stamp.artifacts)


def _remove_file(path: str) -> int:
    try:
        size = os.path.getsize(path)
    except OSError:
        return 0
    try:
        os.unlink(path)
    except OSError:
        return 0
    return size


def _subdirectories(directory: str) -> list[str]:
    return [path for path in _paths(directory) if os.path.isdir(path)]


def _paths(directory: str) -> list[str]:
    return [os.path.join(directory, name) for name in _names(directory)]


def _names(directory: str) -> list[str]:
    try:
        return sorted(os.listdir(directory))
    except OSError:
        return []


def _older_than(path: str, cutoff: float) -> bool:
    try:
        return os.path.getmtime(path) < cutoff
    except OSError:
        return False


def _prune_entries(directory: str, cutoff: float) -> tuple[int, int]:
    """Remove the entries of a content-keyed cache that were not used since ``cutoff``.

    Returns:
        How many entries were removed and how many bytes they held.
    """

    removed = 0
    freed_bytes = 0
    for entry in _subdirectories(directory):
        if not _older_than(entry, cutoff):
            continue
        byte_size = _measure_tree(entry)[1]
        # A build that began using the entry while it was measured refreshed its time.
        if _older_than(entry, cutoff):
            shutil.rmtree(entry, ignore_errors=True)
            if not os.path.lexists(entry):
                removed += 1
                freed_bytes += byte_size
    return removed, freed_bytes


def _remove_unstamped_artifacts(
    directory: str, suffixes: tuple[str, ...], cutoff: float
) -> int:
    """Remove cached artifacts that no stamp refers to and that are older than ``cutoff``.

    Returns:
        Bytes freed.
    """

    stamped = {
        os.path.basename(path)[: -len(_STAMP_SUFFIX)] for path in _json_files(directory)
    }
    freed_bytes = 0
    for path in _paths(directory):
        name = os.path.basename(path)
        if not any(
            name.endswith(suffix) and name[: -len(suffix)] not in stamped
            for suffix in suffixes
        ):
            continue
        if _older_than(path, cutoff):
            freed_bytes += _remove_file(path)
    return freed_bytes


def _measure_tree(root: str) -> tuple[int, int]:
    file_count = 0
    byte_size = 0
    for directory, _subdirectories, filenames in os.walk(root):
        for filename in filenames:
            try:
                byte_size += os.path.getsize(os.path.join(directory, filename))
            except OSError:
                continue
            file_count += 1
    return file_count, byte_size
