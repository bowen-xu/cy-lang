"""A dependency source emitted as an object for linking.

``cy build --dependency-source`` compiles every dependency source once more, as a module
of its own, and emits it as an object. The stamp of the program records what that compile
read, but the object was written by then, so an unchanged dependency source was compiled
and emitted again on every build. ``DependencyTarget`` gives each dependency source what
``BuildTarget`` gives a program: a stamp of what its compile read and of the object and
the interface sidecar it produced, so that a later build links them without compiling
again.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from cyc.cache.build_target import BuildTarget
from cyc.cache.target_stamp import DEPENDENCY_KIND, TargetIdentity
from cyc.cache.target_store import TargetStore
from cyc.compilation_inputs import CompilationInputs

__all__: list[str] = ["DependencyArtifacts", "DependencyTarget"]


@dataclass(frozen=True, slots=True)
class DependencyArtifacts:
    """What a dependency target produced, as far as linking needs it.

    Attributes:
        object_path: The native object.
        interface_abi_ir: The interface ABI IR stored beside it.
        inputs: Every file the compile read and how each import resolved. The target
            being built records them as its own inputs, so that its stamp goes stale
            when a dependency source changes.
    """

    object_path: str
    interface_abi_ir: str
    inputs: CompilationInputs


class DependencyTarget:
    """Track the object emitted for one dependency source across builds.

    Usage per build: call ``reuse`` first; on a miss, compile while the compiler records
    into ``inputs``, write the object and its interface sidecar to ``artifact_paths``,
    then call ``record``.
    """

    def __init__(
        self,
        *,
        source_path: str,
        key_factors: Mapping[str, str],
        store: TargetStore | None = None,
    ) -> None:
        """Describe the object emitted for a dependency source.

        Args:
            source_path: Dependency source; with the working directory it decides where
                the stamp lives.
            key_factors: Everything besides file content that changes the object, such as
                the optimization level, the compiler distribution, and the toolchain.
            store: Where stamps are kept; defaults to the shared compiler cache.
        """

        self._store: TargetStore = store if store is not None else TargetStore()
        self._identity: TargetIdentity = TargetIdentity(
            kind=DEPENDENCY_KIND,
            entry_path=os.path.abspath(source_path),
            output_path="",
            working_directory=os.getcwd(),
        )
        self._target: BuildTarget = BuildTarget(
            identity=self._identity,
            key_factors={"kind": DEPENDENCY_KIND, **key_factors},
            store=self._store,
        )

    @property
    def inputs(self) -> CompilationInputs:
        """Return the report the dependency compile records into."""

        return self._target.inputs

    @property
    def artifact_paths(self) -> tuple[str, str]:
        """Return where the object and its interface sidecar are stored."""

        return self._store.dependency_artifact_paths(self._identity)

    def reuse(self) -> DependencyArtifacts | None:
        """Return the stored object and interface IR while they are still current."""

        if not self._target.check().is_fresh:
            return None
        stamp = self._store.load_stamp(self._identity)
        if stamp is None:
            return None
        object_path, _ = self.artifact_paths
        if not any(artifact.path == object_path for artifact in stamp.artifacts):
            return None
        interface_abi_ir = self._store.read_dependency_interface_ir(stamp)
        if interface_abi_ir is None:
            return None
        return DependencyArtifacts(
            object_path=object_path,
            interface_abi_ir=interface_abi_ir,
            inputs=stamp.inputs,
        )

    def record(self) -> bool:
        """Write the stamp for the object and sidecar in place.

        Returns:
            Whether a stamp was written; see ``BuildTarget.record`` for when one is not.
        """

        return self._target.record(self.artifact_paths)
