"""Build driver: target-level freshness for ``cy build`` and ``cy run``.

The compiler core reports the inputs a compilation consumes
(``cyc.compilation_inputs``); this package turns that report into policy. It decides
whether a target's artifacts are still current, where build stamps and cached run
images live, and how the cache is pruned. Front ends such as the debug adapter only
invoke ``cy build`` and never make that decision themselves.

Modules:

- ``compiler_identity``: digest of the native toolchain (the compiler distribution
  itself is digested by ``cyc.compiler_identity``).
- ``target_stamp``: the versioned stamp document and the target key.
- ``target_store``: filesystem access, freshness verification, and maintenance.
- ``build_target``: the per-target coordinator used by the CLI.
"""

from cyc.cache.build_target import BuildTarget
from cyc.cache.target_store import (
    CacheStatus,
    Freshness,
    PruneReport,
    TargetStore,
)

__all__: list[str] = [
    "BuildTarget",
    "CacheStatus",
    "Freshness",
    "PruneReport",
    "TargetStore",
]
