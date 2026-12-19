"""Per-target coordinator of the build driver.

``BuildTarget`` is the object the CLI talks to. It owns the input report the compiler
fills in during a build, asks the store whether the previous artifacts are still
current, and records new artifacts once a build succeeds.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence

from cyc.cache.target_stamp import (
    STAMP_SCHEMA,
    ArtifactDigest,
    BuildStamp,
    TargetIdentity,
    compute_target_key,
)
from cyc.cache.target_store import Freshness, TargetStore
from cyc.compilation_inputs import CompilationInputs, file_sha256

__all__: list[str] = ["BuildTarget"]


class BuildTarget:
    """Track one ``cy build`` or ``cy run`` target across builds.

    Usage per build: call ``check`` first; on a miss, build while the compiler records
    into ``inputs``, then call ``record`` with the files the build produced.
    """

    def __init__(
        self,
        *,
        identity: TargetIdentity,
        key_factors: Mapping[str, str],
        explicit_inputs: Sequence[str] = (),
        store: TargetStore | None = None,
    ) -> None:
        """Describe a target.

        Args:
            identity: Which target this is; decides where its stamp lives.
            key_factors: Every non-content factor of the build (options, compiler,
                toolchain, working directory).
            explicit_inputs: Input files named on the command line; they are hashed
                here because no compiler stage reports them.
            store: Where stamps are kept; defaults to the shared compiler cache.
        """

        self._store: TargetStore = store if store is not None else TargetStore()
        self._identity: TargetIdentity = identity
        self._key_factors: dict[str, str] = dict(key_factors)
        self._key: str = compute_target_key(self._key_factors)
        self.inputs: CompilationInputs = CompilationInputs()
        for path in explicit_inputs:
            self._record_explicit_input(path)

    def check(self) -> Freshness:
        """Return whether the artifacts recorded for this target are still current."""

        return self._store.check(
            self._identity, key=self._key, key_factors=self._key_factors
        )

    def record(self, artifacts: Sequence[str]) -> bool:
        """Write the stamp for a successful build.

        Nothing is recorded when the input report is incomplete, empty, or an artifact
        is not readable; the next build then simply rebuilds.

        Args:
            artifacts: Files the build produced, including sidecars.

        Returns:
            Whether a stamp was written.
        """

        # Every real build reads at least its entry file, so an empty report means the
        # compiler was never asked to record and nothing verifies the artifacts against.
        if not self.inputs.is_complete or not self.inputs.files:
            return False
        digests: list[ArtifactDigest] = []
        for path in artifacts:
            digest = file_sha256(path)
            if digest is None:
                return False
            digests.append(ArtifactDigest(path=os.path.abspath(path), sha256=digest))
        self._store.write_stamp(
            BuildStamp(
                schema=STAMP_SCHEMA,
                identity=self._identity,
                key=self._key,
                key_factors=dict(self._key_factors),
                inputs=self.inputs,
                artifacts=tuple(digests),
            )
        )
        return True

    def save_run_image(self, image: str) -> str:
        """Store the linked IR a ``cy run`` target executes and return its path."""

        return self._store.write_run_image(self._identity, image)

    def trim_cache(self) -> None:
        """Prune stale entries of the shared cache when a daily trim is due."""

        _ = self._store.trim_if_due()

    def current_stamp(self) -> BuildStamp | None:
        """Return the stamp of the target while what it records is still current.

        Returns:
            The stamp, or ``None`` when the target has none that is current.
        """

        if not self.check().is_fresh:
            return None
        return self._store.load_stamp(self._identity)

    def cached_run_image(self) -> str | None:
        """Return the linked IR image of a still-current ``cy run`` target, if readable."""

        stamp = self.current_stamp()
        if stamp is None:
            return None
        return self._store.read_run_image(stamp)

    def stored_run_image(self, stamp: BuildStamp) -> str | None:
        """Return the linked IR image ``stamp`` records, if it is readable."""

        return self._store.read_run_image(stamp)

    def _record_explicit_input(self, path: str) -> None:
        digest = file_sha256(path)
        if digest is None:
            self.inputs.mark_incomplete(f"explicit input is unreadable: {path}")
            return
        self.inputs.record_file(path, digest)
