---
name: ziglang-zig
description: >-
  The Zig compiler (0.15.x) does cross-invocation reuse with a two-level content cache
  (a per-project local .zig-cache and a global user cache), keyed by 128-bit SipHash
  hash-manifests that combine configuration, tool inputs and per-file mtime/size/inode
  snapshots; artifact directories live under o/<digest>, lock manifests under h/, staged
  output under tmp/, and serialized ZIR per source file under z/. True incremental
  compilation exists (-fincremental) but is experimental and in-process; the dominant
  reuse path is the "whole" CacheMode where a manifest hit skips the entire compilation.
  Load this reference when designing or debugging Cy's compile cache or per-module reuse:
  it informs Cy's target-level up-to-date cache, module-level manifest design, cache
  directory layout, locking policy, and the per-file front-end artifact question.
  License is MIT (Expat), so code-level borrowing would be license-compatible, but the
  reviewed decision is architecture study only.
repository: https://github.com/ziglang/zig
license: MIT
reviewed_at: "2026-12-19"
reviewed_ref: 0.15.2 (e4cbd752c8c05f131051f8c873cff7823177d7d3)
review_status: targeted
---

## Why this project matters

Zig solves the same problem Cy is now designing: make the second and subsequent builds fast
without shipping stale artifacts. Its mechanisms are a good prior-art study because they are
small, explicit, and file-system-based: a `Cache` object with hash manifests, strict
advisory-file locking, and an mtime/size/inode shortcut that avoids re-hashing unchanged inputs.
Zig also demonstrates the cost of half-finished incremental compilation: the feature exists
behind `-fincremental`, but the state file it writes is never read back, and the officially
supported reuse story in 0.15 is "hash everything, or reuse the whole artifact directory". For
Cy, which already has a target-level "is this executable up to date" cache and wants
module-level reuse, Zig shows both the proven pattern (per-unit manifests plus content-addressed
output directories) and a cautionary tale (serialization of compiler state without a loader,
mtime-granularity traps, unbounded cache growth).

## Repository snapshot

- Upstream: https://github.com/ziglang/zig ; default branch `master`.
- Reviewed: tag `0.15.2`, commit `e4cbd752c8c05f131051f8c873cff7823177d7d3` ("Release 0.15.2"), detached sparse checkout at
  `docs/references/projects/ziglang-zig` (2% of tracked files materialized: `src/`, `lib/std/zig/`, `lib/std/Build/`, root files). Files outside
  the sparse set (e.g. `lib/compiler/build_runner.zig`) were read lazily with `git show HEAD:<path>` from the same commit.
- Materialized layout seen: `src/` (compiler: `Compilation.zig`, `Zcu.zig`, `Zcu/PerThread.zig`, `main.zig`, `introspect.zig`, `dev.zig`,
  `IncrementalDebugServer.zig`), `lib/std/Build/` (`Cache.zig`, `Cache/Directory.zig`, `Cache/Path.zig`, `Cache/DepTokenizer.zig`, `Step.zig`,
  `Step/Compile.zig`, ...), `lib/std/zig/` (`Ast.zig`, `AstGen.zig`, `Zir.zig`, ...), `LICENSE`, `build.zig`.
- This was a targeted read of the caching and incremental-compilation subsystems only; the linker, codegen backends, and semantic analysis were
  not reviewed.

## Architecture and code map

### 1. Cache directories, defaults, and layout

Two cache directories, both opened eagerly by `Compilation.Directories.init`
(`src/Compilation.zig:709-847`): the **global cache** and the **local cache** (which may point
at the same directory; `withoutLocalCache()` at `src/Compilation.zig:737-744` replaces local
with global for sub-compilations such as compiler_rt).

- Defaults live in `src/introspect.zig`: global cache is `ZIG_GLOBAL_CACHE_DIR`, else `$XDG_CACHE_HOME/zig`, else `$HOME/.cache/zig`, else the
  platform app-data dir (`src/introspect.zig:101-121`); the local cache basename is `.zig-cache` (`src/introspect.zig:196`), chosen by walking
  upward from cwd until a directory containing `build.zig` is found (`src/introspect.zig:201-215`); if none is found the local cache falls back
  to the global one (`src/Compilation.zig:788-798`).
- CLI and environment: `--cache-dir` / `--global-cache-dir` are documented in the help text and parsed at `src/main.zig:447-448` and
  `src/main.zig:1335-1339`; `ZIG_LOCAL_CACHE_DIR` / `ZIG_GLOBAL_CACHE_DIR` are read at `src/main.zig:901-902` (also `src/main.zig:4884-4885`,
  `src/main.zig:5555`). An unwritable global cache produces a hint mentioning both escape hatches (`src/Compilation.zig:834-843`).
- Directory contents (created on demand under the local cache unless noted): `h/` holds `Cache.Manifest` `<32-hex>.txt` lock/hash files
  (`src/Compilation.zig:2119-2125`; the build runner opens the same directory, `lib/compiler/build_runner.zig:72-74`); `o/<digest>/` holds
  content-addressed artifact directories for whole-mode output (`src/Compilation.zig:3184-3201`), `@cImport` results
  (`src/Compilation.zig:5766-5772`), C objects, and incremental-mode artifacts (`src/Compilation.zig:2441-2455`); `tmp/<random-hex>/` stages
  output that whole mode later renames into `o/` (`src/Compilation.zig:3000-3009`, `src/Compilation.zig:3392-3438`) and that `none` mode deletes
  after the update (`src/Compilation.zig:2827-2860`); `z/` (in both local and global caches) holds serialized ZIR/ZOIR per source file
  (`src/Compilation.zig:2167-2187`); `b/` under the global cache holds generated `builtin.zig` files (`src/Compilation.zig:696-706`).

### 2. The hash-manifest mechanism

`lib/std/Build/Cache.zig` is the whole mechanism. Digests are 128-bit SipHash128(1,3) with a
fixed non-secret initial state; a manifest file is capped at 100 MiB and starts with the literal
header line `0` (`lib/std/Build/Cache.zig:117-140`, `lib/std/Build/Cache.zig:123-125`). Absolute
paths are never stored: up to four prefix directories (cwd, zig lib, local cache, global cache,
registered in that order at `src/Compilation.zig:2126-2130`) are replaced by a one-byte prefix
index plus a relative sub-path (`lib/std/Build/Cache.zig:24-39`,
`lib/std/Build/Cache.zig:69-115`).

A `Manifest` accumulates typed inputs (`hash.add*`) plus file inputs; `hit()` then: (1)
finalizes the input hash to a 32-hex digest and opens `<digest>.txt` in `h/`, trying a
non-blocking exclusive lock first and falling back to a shared lock when another process holds
it (`lib/std/Build/Cache.zig:488-570`); hit → shared lock suffices, miss → upgrade to exclusive
(`lib/std/Build/Cache.zig:595-652`); (2) builds a second hash seeded with the first digest, then
each file's stored content digest (`lib/std/Build/Cache.zig:576-591`); (3) parses manifest lines
of the form `size inode mtime_nsec hex_digest prefix sub_path` (write side
`lib/std/Build/Cache.zig:1136-1149`; parse at `lib/std/Build/Cache.zig:688-752`).

**The reuse condition is exact**: for each input file, re-`stat` it; only if size, mtime
(nanoseconds), and inode all equal the manifest snapshot is the stored content digest reused
without reading the file (`lib/std/Build/Cache.zig:771-782`). If any of the three differs, the
content is re-hashed with SipHash128 (`lib/std/Build/Cache.zig:1290-1301`), the snapshot is
updated, and the manifest is marked dirty; the final digest changes only if the content digest
actually changed (`lib/std/Build/Cache.zig:804-813`). Because fast filesystems can assign
identical mtimes to successive writes, any mtime at or after a freshly observed "problematic
timestamp" is treated as unreliable and forces a content re-hash; the timestamp is probed by
writing a `timestamp` file into the cache and reading its mtime back, cached globally
per-process (`lib/std/Build/Cache.zig:847-879`). Files discovered only during compilation
(imports, `.d` dependency files) are appended after `hit()` via `addFilePost*`
(`lib/std/Build/Cache.zig:935-1050`).

On a hit, `final()`/`finalBin()` returns the digest and the caller uses the existing
`o/<digest>/` directory; `writeManifest()` rewrites the manifest only when dirty (for example
mtime changed but content did not — the comment at `src/Compilation.zig:5783-5788` explains this
keeps future runs on the cheap path) and downgrades the lock back to shared
(`lib/std/Build/Cache.zig:1114-1134`). `unhit()` restores the miss-state hash after a
false-positive hit (`lib/std/Build/Cache.zig:826-845`).

[Cache.Manifest.hit](https://github.com/ziglang/zig/blob/e4cbd752c8c05f131051f8c873cff7823177d7d3/lib/std/Build/Cache.zig#L488-L653)
·
[the stat shortcut](https://github.com/ziglang/zig/blob/e4cbd752c8c05f131051f8c873cff7823177d7d3/lib/std/Build/Cache.zig#L754-L824)

**What a hit skips at the artifact level.** `Compilation.update` in `CacheMode.whole` adds all
stable inputs to one manifest (`addNonIncrementalStuffToCacheManifest`,
`src/Compilation.zig:3446-3596`: module table, C sources, rc files, dozens of linker options,
guarded by a compile-time `link_hash_implementation_version = 14` at
`src/Compilation.zig:3440-3451` so related hash sites are updated together), calls `hit()`, and
on a hit returns immediately (`src/Compilation.zig:2932-2992`): no Zig parse/AstGen, no Sema, no
LLVM codegen, no linking; the output path is communicated to the parent as `o/<digest>`. On a
miss the build writes into `tmp/<random>`, atomically renames it to `o/<digest>` once the final
digest is known, and writes the manifest only if `flush` produced no errors
(`src/Compilation.zig:3155-3247`). Sub-compilations (compiler_rt, ubsan_rt, musl/glibc CRT
objects, Windows libs) each run their own whole-mode compilation against the global cache only,
and merge their digests into the parent's manifest under a prefix map that remaps local→global
(`src/Compilation.zig:7792-7811`, `src/Compilation.zig:1583-1587`). `@cImport` and C objects use
their own manifests with dep-file post-adds (`src/Compilation.zig:5653-5798`,
`src/Compilation.zig:5610-5640`, `src/Compilation.zig:6124-6155`).

[CacheMode](https://github.com/ziglang/zig/blob/e4cbd752c8c05f131051f8c873cff7823177d7d3/src/Compilation.zig#L1549-L1606)
·
[the update hit path](https://github.com/ziglang/zig/blob/e4cbd752c8c05f131051f8c873cff7823177d7d3/src/Compilation.zig#L2917-L3009)

### 3. Incremental compilation status

The official vocabulary is `Compilation.CacheMode` (`src/Compilation.zig:1549-1606`), not
"hybrid": `none` — no artifact caching, used by direct CLI invocations such as a plain `zig
build-exe` (`src/Compilation.zig:1550-1557`); `incremental` — cached on options only, source
contents excluded from the hash so the old state can be updated in place, "rarely used",
requires `-fincremental` (`src/Compilation.zig:1558-1567`); `whole` — everything hashed, a miss
rebuilds everything, "the most commonly used cache mode", used by the build system via
`--listen` unless incremental is enabled (`src/Compilation.zig:1568-1580`). Mode selection at
`src/main.zig:3385-3391`: no cache-output context → `none`; `-fincremental` → `incremental`;
otherwise `whole`. `--listen` (i.e. `zig build`), `zig run`, and `zig test` with a default
output path set the cache-output context (`src/main.zig:3204-3214`). Consequences for a plain
`zig build-exe` re-run: the artifact is rebuilt from scratch (mode `none`), but per-file ZIR is
still restored from the `z/` cache (section 4) and `@cImport`/C-object caches still hit. In
`whole` mode (`zig build`), an unchanged build skips everything above.

True incremental work in 0.15.2: an in-process dependency graph drives re-analysis —
`findOutdatedToAnalyze` returns null unless `comp.incremental` (`src/Zcu.zig:3168-3187`), with
Potentially-Outdated propagation (`src/Zcu.zig:3150-3166`); when a file is re-AstGen'd the old
ZIR is retained as `prev_zir` so declaration instructions can be mapped old→new
(`src/Zcu/PerThread.zig:146-156`, use sites `src/Zcu/PerThread.zig:444` and
`src/Zcu/PerThread.zig:481`, freed at `src/Zcu/PerThread.zig:580-583`). Cross-invocation state
is written but not read: `saveState` serializes InternPool dependency tables and selected linker
state to `<root_name>.zcs` next to the binary in the artifact directory, atomically
(`src/Compilation.zig:3677-3776`, `src/Compilation.zig:3895-3905`), with explicit TODOs for
compile errors, namespaces, and declarations (`src/Compilation.zig:3777-3779`); there is no
`loadState` anywhere in `src/` (verified by grep), so the mode comment "the old cached
compilation state can be restored" (`src/Compilation.zig:1558-1567`) describes intent, not
shipped code. The debugging REPL `IncrementalDebugServer` (TCP port 7623, extra tracking state,
higher RSS) requires debug extensions plus `--debug-incremental`, which itself requires
`-fincremental` (`src/IncrementalDebugServer.zig:1-9`, `src/main.zig:1375-1383`,
`src/main.zig:3380-3383`, `src/Compilation.zig:849-855`); `-fincremental` is additionally gated
by the compiler's dev-environment feature matrix (`src/dev.zig:29-53`, `src/dev.zig:263`).

The 0.15.1 release notes call incremental compilation work-in-progress and experimental — "it
has known bugs and can lead to miscompilations or incorrect compile errors" — and state it is
now reliable "in combination with `-fno-emit-bin`", recommending `--watch` with `-fincremental`
and `-Dno-bin` for fast error checking (https://ziglang.org/download/0.15.1/release-notes.html,
read 2026-12-19). The notes never use the words "hybrid" or "compile strategy". So the common
claim "Zig 0.15 has full incremental compilation" is false at this commit: shipped
cross-invocation reuse is whole-artifact caching plus the per-file ZIR cache; incremental
analysis exists but is opt-in, in-process (`--watch` keeps one compiler process alive), and
explicitly unstable.

### 4. Per-file front-end representation and its on-disk cache

An `Ast` (`lib/std/zig/Ast.zig:4-24`) is a flat view of one file: source slice plus
`MultiArrayList` token and node slices, an `extra_data` u32 array, and an error list; it is
regenerated by `Ast.parse` whenever a file must be reloaded and is never cached on disk.
`AstGen` lowers it to `Zir` (`lib/std/zig/Zir.zig:1-37`): an instruction `MultiArrayList`, a
string byte buffer, and an `extra` u32 array — deliberately a flat memory image with a fixed
`Header` struct (`lib/std/zig/Zir.zig:39-45`) so it **is** persisted to disk. Per file,
`Zcu.PerThread.updateFile` (`src/Zcu/PerThread.zig:80-337`):

- Cache key: SipHash of the file's cache path plus `build_options.version` and `builtin.zig_backend`, hex-encoded
  (`src/Zcu/PerThread.zig:104-111`); stored as `<cache>/z/<hex>` — local cache for project files, global cache for zig-lib files
  (`src/Zcu/PerThread.zig:99-114`). The compiler version in the key invalidates all entries on ZIR format changes.
- Locking: shared flock to read the cache entry, exclusive to regenerate; on macOS a two-process `openat` ENOENT race is retried with `exclusive
  = true` (`src/Zcu/PerThread.zig:117-141`, `src/Zcu/PerThread.zig:168-241`).
- Staleness: the cached `Zir.Header` embeds the source file's size/inode/mtime at save time (`src/Zcu.zig:2937-2945`); a live stat mismatch marks
  the entry stale (`src/Zcu/PerThread.zig:345-398`). Within one update, a file whose stat matches its in-memory snapshot is skipped entirely
  (`src/Zcu/PerThread.zig:126-135`).
- On success, parse (`Ast.parse`) and `AstGen.generate` are skipped; the source bytes are not even read in this path — they load lazily later for
  diagnostics (`src/Zcu/PerThread.zig:221-302`). The AstGen phase runs this for every imported file in all cache modes
  (`src/Compilation.zig:4840-4876`).

[updateFile ZIR
cache](https://github.com/ziglang/zig/blob/e4cbd752c8c05f131051f8c873cff7823177d7d3/src/Zcu/PerThread.zig#L80-L302)

### 5. The build runner and step-level caching

`zig build` spawns the build runner (`lib/compiler/build_runner.zig`, read via `git show`),
which receives cache roots as argv (`lib/compiler/build_runner.zig:47-48`), opens local/global
cache directories (`lib/compiler/build_runner.zig:60-67`), creates the `h/` manifest dir
(`lib/compiler/build_runner.zig:72-74`), registers the same four prefixes as the compiler, and
folds the compiler version into the graph cache hash (`lib/compiler/build_runner.zig:87-91`).
For `Step.Compile`, `make` does not hash anything itself: it spawns `zig` with `--listen=-`
(`lib/std/Build/Step/Compile.zig:1786`, `lib/std/Build/Step/Compile.zig:1863-1881`), the
compiler performs whole-mode caching, and the runner maps the returned `emit_digest` message — a
`cache_hit` flag plus digest — to `step.result_cached` and the artifact path `o/<hex>`
(`lib/std/Build/Step.zig:574-583`). Non-compiler steps use the helpers `Step.cacheHit` /
`writeManifest` around the same `Cache.Manifest` (`lib/std/Build/Step.zig:829-885`). In watch
mode, steps that succeeded in the previous run are marked cached without re-execution
(`lib/compiler/build_runner.zig:540-552`), and the compiler streams `file_system_inputs` so the
runner can watch them (`lib/std/Build/Step.zig:585-608`).

### 6. Cache maintenance

There is none beyond tmp cleanup. A repo-wide search for prune/trim/gc/clean in `src/` and the
cache library finds only: deletion of the `none`-mode tmp directory
(`src/Compilation.zig:2827-2860`), and `deleteTree` of a conflicting `o/<digest>` on Windows
`AccessDenied` or `PathAlreadyExists` before a rename (`src/Compilation.zig:3415-3429`). `h/`,
`o/`, and `z/` grow without bound; there is no size cap, LRU, TTL, or documented guidance for
reclaiming space. The module docstring disclaims ambition: "This is not a general-purpose cache.
It is designed to be fast and simple, not to withstand attacks using specially-crafted input"
(`lib/std/Build/Cache.zig:1-3`).

## Patterns worth reusing

- **Content-addressed output directories with staged rename.** Build into `tmp/<random>`, compute the digest, then `rename` into `o/<digest>`
  (`src/Compilation.zig:3155-3201`). A directory rename is atomic, so readers never see partial output; collisions are handled by
  delete-and-retry (`src/Compilation.zig:3415-3429`).
- **Manifest = cheap stat check with exact content fallback.** Store size/mtime/inode per input; reuse the content hash only when all three
  match, re-hash when they do not, and treat fresh mtimes as untrustworthy via a written-probe timestamp (`lib/std/Build/Cache.zig:771-879`). Cy
  can adopt this three-way check and the granularity probe as-is.
- **Two-phase hashing for late-discovered dependencies.** Hash known inputs first, discover imports/dep-files, then `addFilePost` them into a
  second hash seeded by the first (`lib/std/Build/Cache.zig:576-591`, `lib/std/Build/Cache.zig:935-1003`). Maps directly onto Cy's HIR import
  discovery.
- **Prefix-relative path storage** to keep manifests portable across checkouts (`lib/std/Build/Cache.zig:24-39`).
- **Cooperative locking via flock on the manifest file itself**: shared lock for hit consumers, exclusive for producers, one lock file per cache
  unit (`lib/std/Build/Cache.zig:504-570`). No separate lock directory or daemon.
- **Per-file serialized front-end artifacts keyed by (path, compiler version) with an embedded source stat** (`src/Zcu/PerThread.zig:104-114`,
  `src/Zcu.zig:2937-2945`). The closest existing analog to Cy's "cache HIR per module": store a flat, versioned image of the front-end output,
  validated by stat, not by re-parsing.
- **Compile-time version constant guarding multi-site hash definitions** (`src/Compilation.zig:3440-3451`) forces every place extending a
  manifest to be revisited together.
- **Parent/child manifest merging with a prefix map** so sub-builds (Cy: support libraries, runtime) contribute to one top-level digest
  (`src/Compilation.zig:7792-7811`).

Lessons from the incremental work: serializing half the compiler state invites drift — `.zcs` is
written with TODOs and has no reader (`src/Compilation.zig:3777-3779`,
`src/Compilation.zig:3895-3905`), so Cy should not persist compiler state before a loader,
invalidation story, and format-stability plan exist. An in-process server (`--listen`/watch)
reusing one warm compiler process delivers most of the incremental benefit without on-disk
state, which is what the release notes actually recommend. Mtime granularity is a real bug
source on fast filesystems; the probe-file mitigation is mandatory. Unbounded `o/` growth is
accepted by Zig; Cy should decide its eviction policy explicitly instead of inheriting this.

## Reuse and integration assessment

Verified observations (all at commit `e4cbd752`): the manifest stat shortcut, lock semantics,
CacheMode semantics, ZIR disk cache, `.zcs` write-without-reader, tmp rename protocol, and
absence of cache GC are each grounded in the files and lines cited above; the 0.15.1
release-notes quotes were fetched from ziglang.org.

Inference about applicability to Cy: Cy is Python-hosted with an ANTLR CST, HIR/MIR, LLVM
codegen and LLJIT. The structural match is strong for the cache skeleton (hash manifests in
`h/`, content-addressed `o/<digest>` module outputs, staged tmp renames, flock coordination) and
for a per-module serialized HIR keyed by (path, compiler version, source stat) analogous to the
`z/` ZIR cache. Zig's mtime granularity probe and prefix-relative paths transfer directly. Zig's
whole-artifact mode corresponds to Cy's existing target-level cache; the missing Cy piece —
module-level reuse — corresponds to extending the ZIR-cache idea one stage later in the
pipeline, which Zig deliberately does not do (Sema results are not persisted).

Decision: **architecture study only, no code reuse.** Reasons: (1) Zig is Zig, not Python; every
mechanism would be a reimplementation, so only the design transfers; (2) the
incremental-compilation subsystem at this commit is incomplete (write-only state file,
dev-env-gated flags), so treating it as prior art for Cy would import unshipped behavior; (3)
Cy's pipeline stages and dependency notions (modules, imports, targets) differ enough that
manifest contents must be designed from Cy's own semantics; (4) MIT licensing would permit
copying, but nothing here is worth copying line-for-line into a Python codebase.

## License and security notes

- License: MIT (Expat), "Copyright (c) Zig contributors" — verified from the `LICENSE` file in the checkout; SPDX `MIT`. Permissive; attribution
  required, no copyleft.
- The cache is explicitly "not designed to withstand attacks using specially-crafted input" (`lib/std/Build/Cache.zig:1-3`); do not treat Zig's
  cache directory as a hardened format if Cy ever shares caches across trust boundaries.
- Manifest files are capped at 100 MiB on read (`lib/std/Build/Cache.zig:125`), a defensive bound worth mirroring.
- Advisory locks are flock-based; Windows unlock-before-close quirks are handled explicitly (`lib/std/Build/Cache.zig:294-307`) — Cy's cache must
  do the same if it supports Windows.
- No network, signing, or remote-cache features exist in 0.15.2; all caches are local directories.

## Reading log

### 2026-12-19 — targeted read of caching and incremental compilation

- **Ref**: tag `0.15.2`, commit `e4cbd752c8c05f131051f8c873cff7823177d7d3`, sparse checkout `docs/references/projects/ziglang-zig` (read-only;
  blobs outside the sparse set fetched individually via `git show HEAD:<path>`).
- **Files read**: `lib/std/Build/Cache.zig` (full, 1-1578); `lib/std/Build/Cache/Directory.zig` (full) and `Cache/Path.zig` (1-60);
  `src/Compilation.zig` (709-847, 1550-1606, 1844-1875, 2100-2230, 2400-2470, 2827-2860, 2895-3020, 3155-3320, 3390-3596, 3630-3905, 4824-4893,
  5600-5800, 5856-5890, 6100-6160, 7719-7830); `src/introspect.zig` (95-216); `src/main.zig` (440-530, 3200-3290, 3370-3450, 4060-4160,
  4310-4340); `src/Zcu.zig` (2855-2975, 3150-3187); `src/Zcu/PerThread.zig` (80-398, 440-485, 580-585, 630-660, 790-815);
  `src/IncrementalDebugServer.zig` (1-60); `src/dev.zig` (20-80, 263); `lib/std/Build/Step.zig` (240-320, 555-610, 829-900);
  `lib/std/Build/Step/Compile.zig` (1780-1900); `lib/compiler/build_runner.zig` (via `git show`; 40-100, 540-560); `lib/std/zig/Ast.zig` (1-40);
  `lib/std/zig/Zir.zig` (1-50).
- **Confirmed facts**: default cache paths and env vars; `h/`/`o/`/`tmp/`/`z/` layout; SipHash128 manifests with size+mtime+inode shortcut and
  timestamp probe; whole-mode hit skips the entire compilation; plain `zig build-exe` runs `CacheMode.none` with only ZIR/@cImport/C-object
  caching; ZIR is persisted per file under `z/` keyed by path+compiler version and validated by stat; `.zcs` incremental state is written but
  never loaded; `--debug-incremental` REPL is debug-build-only; no cache GC exists; 0.15.1 notes mark incremental as experimental and do not use
  "hybrid" terminology.
- **Uninspected areas**: linker implementations (`src/link/`), codegen backends (`src/codegen/`, `src/arch/`), Sema/AIR details beyond
  outdated-tracking entry points, `InternPool` GC comments, libc build internals (`lib/compiler/*`, listed only via `ls-tree`), the fuzz build
  system (`lib/std/Build/Fuzz.zig`), `Cache/DepTokenizer.zig` details, tests. No complete source review is claimed.
- **Decision impact**: Cy should adopt the manifest/stat/locking design and a `z/`-style per-module front-end cache; must not treat Zig 0.15 as
  having shipped cross-process incremental compilation; should plan cache eviction (Zig has none) and a probe-based mtime policy from day one.

### 2026-12-19 — citation spot-check

- A second reader re-read these citations at the same ref and found each as stated:
  `lib/std/Build/Cache.zig:1-3` and `:117-140` (module docstring, manifest header, 100 MiB cap,
  SipHash128), `:488-520` (lock acquisition), `:771-824` (size/mtime/inode shortcut),
  `:847-879` (`isProblematicTimestamp`); `src/Compilation.zig:1549-1582` (`CacheMode`),
  `:2932-2992` (a whole-mode hit returns before any compilation), `:3440-3451`
  (`link_hash_implementation_version = 14`), `:3680` and `:3896-3899` (`saveState`, `.zcs`),
  `:3777-3779` (the three TODOs); `src/Zcu/PerThread.zig:104-114` (ZIR cache key);
  `src/main.zig:3385-3391` (mode selection). A plain grep again finds no `loadState` under `src/`.
- The `CacheMode` enum spans `src/Compilation.zig:1549-1581`; the cited range `1549-1606` also
  covers the `CacheUse` union that follows it. No claim needed correction.

## Next reading targets

- `lib/std/Build/Step/InstallArtifact.zig` and install/copy semantics from `o/<digest>` into `zig-out` (referenced but not read this session).
- `src/link/Elf.zig` incremental-friendly object handling, if Cy ever wants object-level reuse across LLVM invocations.
- `lib/std/Build/Fuzz.zig` and `lib/std/Build/Watch.zig` — the other two consumers of cache manifests and file watching.
- 0.14.0 release notes (https://ziglang.org/download/0.14.0/release-notes.html) for the history of what was removed from the older
  per-declaration incremental caching (not fetched this session).
- `lib/std/Build/Cache/DepTokenizer.zig` if Cy adopts clang-style `.d` files for dependency discovery.

## Primary sources

- Repository checkout: `docs/references/projects/ziglang-zig`, tag `0.15.2` (commit `e4cbd752c8c05f131051f8c873cff7823177d7d3`), MIT license.
- Zig 0.15.1 release notes: https://ziglang.org/download/0.15.1/release-notes.html (fetched 2026-12-19; source of the experimental-status and
  `-fno-emit-bin` quotes; no "hybrid"/"compile strategy" terminology present).
- `lib/compiler/build_runner.zig` content obtained from the pinned commit via `git show HEAD:lib/compiler/build_runner.zig` on 2026-12-19.
- The Zig CLI documentation page (https://ziglang.org/documentation/master/#Zig-CLI) was not fetched; CLI option facts above were taken from the
  help text embedded in `src/main.zig` at the pinned commit.
