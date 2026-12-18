---
name: nim-lang-nim
description: >-
  The Nim v2.4.4 compiler ships two independent reuse layers: a classic
  whole-program "better run" cache behind `nim r` (a JSON build-state file that
  content-hashes every imported source, config file, the command line and the
  compiler binary to skip an entire recompilation) plus C-level per-file
  caching, and an opt-in NIF-based incremental compilation (`--ic:on`) that
  decomposes the frontend and backend into per-module artifacts (`.s.bif`,
  parsed NIFs, interface/implementation hash cookies, C-artifact NIFs) whose
  rebuilds an external `nifmake` tool schedules by file mtime. Load this
  reference when designing or debugging Cy's compile cache, per-module reuse,
  run-command binary reuse or invalidation keys: it offers two worked answers
  (cheap whole-program skip vs. true per-module incremental) plus a documented
  history of removed attempts. Informs Cy capabilities: build cache, run
  command, module-level reuse, invalidation design. Nim is MIT-licensed;
  concepts transfer freely, only verbatim code copies would require the
  license notice.
repository: https://github.com/nim-lang/Nim
license: MIT
reviewed_at: "2026-12-19"
reviewed_ref: v2.4.4 (fb70e19b9ad56e973408e95ddbf90eced9c41ce9)
review_status: targeted
---

## Why this project matters

Nim faces almost exactly Cy's problem: a batch compiler re-run from a clean process each
invocation, with an expensive frontend and an external code-generation layer. At v2.4.4
the tree carries three generations of answers: (1) the classic pipeline, which never
reuses Nim-side module work across processes but skips whole-program recompilation for
`nim r` via a persisted build-state file and avoids C-level work via content comparison
and object mtimes; (2) the opt-in NIF-based incremental compilation (`--ic:on`),
persisting per-module artifacts with scheduling delegated to an external make-like tool;
(3) the remains of two removed attempts (the ROD-based `--incremental:v2` of the 1.x era
and the whole-program NIF backend with hand-rolled reuse logic), documenting why the
current design looks the way it does. For Cy — which has a target-level "is the
executable current" cache and is designing module-level reuse — this is the closest
prior art that has made the whole-program-skip vs. per-module-incremental trade-off
explicitly, twice.

## Repository snapshot

Reviewed tag `v2.4.4`, commit `fb70e19b9ad56e973408e95ddbf90eced9c41ce9` (detached HEAD
of a sparse read-only checkout; default branch `devel`). Materialized: root files,
`compiler/`, `changelogs/`, `ci/`; `lib/`, `doc/` and others read lazily via `git show`
on individual blobs. The compiler lives under `compiler/`: the classic pipeline
(`main.nim` dispatch, `pipelines.nim` passes, `sem*.nim`, `cgen.nim`/`ccg*.nim`,
`extccomp.nim`) plus the incremental stack: `deps.nim` (the `nim ic` driver emitting
build files for the external `nifmake`), `ast2nif.nim` (semantic NIF serialization +
interface cookies), `ic/` (replayer, shared counters), `icnifcore.nim`/`icbif.nim`
(serialization, binary `.bif` loader), `icconfig.nim`, `icmodnames.nim`,
`nifbackend.nim` (per-stage backend: lower/cg/merge/emit/link). `nifler` (parser) and
`nifmake` (scheduler) are vendored Nimony binaries under `dist/nimony` (imported, not
inspected). Docs are `doc/*.md` in this release; `doc/ic.md` is new.

## Architecture and code map

### 1. What `nim c` and `nim r` avoid recompiling

`nim r` maps to `cmdCrun` (compiler/commands.nim:488) and turns on `{optRun,
optUseNimcache}` (compiler/main.nim:336). With `optUseNimcache` the default output name
becomes `<project>_<hash>`, the hash being a SHA1 over the compiler executable path, the
canonicalized command line (options only, program arguments excluded) and the absolute
project path (`hashMainCompilationParams`, compiler/main.nim:237-244, used by
`setOutFile`, compiler/main.nim:246-260); the default output directory is the nimcache
(compiler/main.nim:339-348), by default `$XDG_CACHE_HOME/nim/<project>_d|_r|_check`
(compiler/options.nim:1057-1073). Each distinct (compiler, options, project) triple gets
its own cached binary; program arguments do not change the name.

The skip decision is whole-program and content-hash based, classic pipeline only:
`commandCompileToC` early-returns when running (`optRun` set, `optForceFullMake` not
set, or the `nimBetterRun` define) and `changeDetectedViaJsonBuildInstructions` says
nothing changed (compiler/main.nim:153-158). That check (compiler/extccomp.nim:1253-1274)
requires `<out>.json` (build instructions), `<out>.json.state` and the output binary to
exist, and equality of: working directory, config-file list, a format constant
(`cacheVersion = "D20260925T120000"`, compiler/extccomp.nim:1160), output path,
canonical command line, a SHA1 of the compiler binary itself (`hashNimExe`,
compiler/extccomp.nim:1149), stdin/cmd input modes — then the SHA1 of every dependency
file recorded during the previous compile (`depfiles`, from
`graph.cachedFiles[path] = $secureHashFile(path)` for every module semmed or imported,
compiler/pipelines.nim:401 and :758, plus configs at compiler/extccomp.nim:1236-1243)
and the output's mtime. Any mismatch or unparsable state means rebuild. The state file
is written only after a successful link produced the output (`writeBuildState`,
compiler/extccomp.nim:1192-1215; `tracksBuildState` :1189-1190). So the belief "nim r
recompiles unless a source mtime changed" is wrong at this commit: it is content hashes;
one hit skips the entire Nim compile including C generation, and the binary runs from
the nimcache. The naming hash is not the validity key — it only namespaces outputs;
validity lives in the state file.

`--forceBuild` (`-f`, doc/basicopt.txt:21, parsed at compiler/commands.nim:792-793 into
`optForceFullMake`) disables every layer: the whole-program skip (compiler/main.nim:154),
per-module C regeneration (compiler/cgen.nim:3366) and the external-C-file cache
(compiler/extccomp.nim:734).

Per-module C-level caching, classic pipeline: `shouldRecompile`
(compiler/cgen.nim:3365-3385) regenerates a module's `.c` only when the new rope differs
from the on-disk file (`equalsFile`, content compare) and flags the module
`CfileFlag.Cached` (compiler/cgen.nim:3431) when the existing `.o` is newer than the
`.c`; `callCCompiler` skips cached modules (compiler/extccomp.nim:1025-1027) and sorts
the rest longest-first for parallelism (:1037-1051). The link step always re-runs; no
link cache. External `{.compile.}` C files use a stronger footprint: SHA1 of C content
plus target OS/CPU/CC names plus the full compile command (`footprint`,
compiler/extccomp.nim:691-697) in a `.sha1` sidecar (:699-707), checked by
`externalFileChanged` (:709-726).

### 2. The NIF-based incremental compilation (IC)

IC is opt-in: `--ic:on` on the ordinary compile commands makes the process the IC driver
(`isIcDriver`, compiler/options.nim:1035-1040; entry `commandIc`,
compiler/deps.nim:2023-2342); `nim ic`, `nim m` (per-module sem), `nim nifc` (per-stage
backend) and `nim track` (IDE queries, compiler/main.nim:457-470) drive the same
machinery. The switch family `--symbolfiles/--incremental/--ic` is parsed at
compiler/commands.nim:1140-1158; `--ic:on` sets `conf.ic = true`
(compiler/options.nim:459), while `legacy/v2/writeonly/readonly/stress` map onto the old
`SymbolFilesOption` (compiler/options.nim:331-332), default `disabledSf`
(zero-initialized, compiler/options.nim:740-790). Help still says experimental:
`--incremental:on|off  only recompile the changed modules (experimental!)`
(doc/advopt.txt:179). Off by default in this release.

Persisted state, per module suffix under the nimcache (suffix = 3-char name prefix +
base-36 hash of the canonical absolute path, deliberately CWD- and
search-path-independent, compiler/icmodnames.nim:35-55): `<nimcache>/parsed/<suffix>.p.nif`
+ `.p.deps.nif` (nifler parse AST + static imports, compiler/deps.nim:76-84);
`<nimcache>/configs/<sha1(config signature)>/sem/` per effective configuration:
`<suffix>.s.bif` (binary semmed module), `.iface.bif` (interface hash cookie),
`.impl.bif` (whole-content cookie), `.edges.bif` (NeedsImpl consumer set), `.s.deps.bif`
(real post-sem imports incl. macro-generated and `slurp` files; compiler/deps.nim:86-126,
writers compiler/icnifcore.nim:240-306); `<nimcache>/configs/<sig>/backend/<backend>/<entry>/`:
`<suffix>.t.bif` (lowered), `<module>.nim.c` + `.c.nif` (C text as artifact NIF),
`.stamp`, `.cflags` (per-module `{.passL/passC/compile.}` replay actions), `.bodydeps`,
plus global `ic.backend.merge.nif`, `ic.backend.live.txt`, `ic.backend.lowered`
(compiler/deps.nim:1575-1921; extensions compiler/ic/replayer.nim:22-28,
compiler/cnif.nim:729-758). Driver level: `ic.version` format stamp (value `"52"`,
compiler/options.nim:32; mismatch wipes the whole nimcache, compiler/deps.nim:2046-2055),
`ic_config_<suffix>.cfg.nif` (precompiled config, version "4", mtime staleness check +
args sidecar, compiler/icconfig.nim:39-44, 203-244, 257-346), `ic_link_args.txt`
(backend dir + project + exe + exe mtime/size; on mismatch the exe is deleted so nifmake
relinks while modules stay cached, compiler/deps.nim:2316-2340), `ic.counters` + `.lock`
(shared `CacheCounter` state under an OS file lock, compiler/ic/sharedcounters.nim:1-21,
82-84). Formats: parsed files are text NIF; semantic modules and sidecars are binary
`.bif` (magic `NIFBIN\0\5`, symbol index, mmap-loaded with lazily-copied name pools,
compiler/icbif.nim:1-38, 211-288). All rebuild-gating writes are content-stable
(`OnlyIfChanged`): identical bytes keep the old mtime
(`writeFileStable`/`storeBifStable`, compiler/icnifcore.nim:79-137).

Dependency tracking and invalidation: the driver builds a static import graph with
`nifler deps`, folds import cycles into SCC groups compiled from source in one `nim m`
process (compiler/deps.nim:1322-1359), and runs a discovery fixpoint folding each
module's recorded `.s.deps` back into the graph so macro-generated imports are caught
next round (compiler/deps.nim:1923-2010, 2180-2309). Per-module invalidation is the
cookie system (compiler/ast2nif.nim:1815-1862): the iface cookie hashes only the
importer-visible surface (exported signatures; full const/type content; hook records;
routine bodies excluded) and chains in direct dependencies' cookies for transitive
propagation, normalizing away process-local mint counters; the impl cookie hashes the
whole module. A dependent whose sem consumed a dependency body (template expansion,
generic instantiation, VM call, `getImpl`, reused generic type instance) records a
NeedsImpl edge and is gated on the impl cookie instead. `-d:icNoIfaceGate` restores
older full-NIF edges (compiler/deps.nim:1390).

Scheduling: the driver emits a nifmake build file — frontend rules (`nifler parse`,
`nim_m` per group with cookie inputs, compiler/deps.nim:1245-1458) and backend rules
(lower, a lowered barrier, cg per batch, merge, emit, link, :1575-1921) — and runs
`nifmake run --parallel` (concurrency via `-d:icNoParallel`/`-d:icJobs`/
`--parallelBuild`, :2199-2216). Rebuild decisions are pure input/output mtime comparisons
done by nifmake; the compiler contains no rebuild engine ("nifmake's `needsRebuild`"
appears only in comments, e.g. compiler/ast2nif.nim:1857, compiler/deps.nim:191).
Backend modules unreachable from the real post-sem import graph are pruned and their
artifacts deleted, invalidating the merge decision (compiler/deps.nim:1473-1501,
1615-1658). Codegen batches four modules per process by default (`-d:icBatchSize`,
:1510-1527). "Replaying" means loading a module from its `.bif` instead of re-semming
(loaded ASTs are never reconstructed under the NIF backend,
compiler/ic/replayer.nim:116-120) plus replaying recorded global-state actions:
macro-cache put/add/incl/inc recorded into `ctx.vmstateDiff`
(compiler/macrocacheimpl.nim:14-44, compiler/vmdef.nim:421) and backend pragma actions
(`.cflags`, compiler/ic/replayer.nim:30-114); `compiler/icprof.nim` is opt-in
instrumentation only (`-d:icBNodeProf`).

### 3. C generation and external compilation

Classic mode: per-module C files are written under mangled module names in the nimcache
(compiler/cgen.nim:3434-3441); which C files recompile is decided as in section 1. Under
IC: `cg` writes `.c.nif` artifacts, `merge` picks one owner per duplicated definition
across live `.c.nif`s, `emit` renders the final `.c` with a `.stamp` freshness proof
(the `.c` is OnlyIfChanged, so it cannot prove the rule ran), and `link` re-collects
modules' C directives from `.cflags` sidecars instead of reloading the module graph,
then runs `extccomp.callCCompiler` once, which still skips up-to-date objects
(doc/ic.md; compiler/deps.nim:1893-1919). ccache/sccache are not integrated into the
compiler; CI alone uses ccache with one GitHub Actions cache entry per job plus a prune
helper (ci/ccache_prune.nim:1-10).

### 4. Smaller caches

`compiler/pathcache.nim:15-52` caches canonicalized paths (cwd snapshot,
symlink-resolving expansions) per invocation only; failed resolutions are not cached;
`reset` discards it when cwd/symlinks may have changed. Nothing persists. The persistent
macro cache (`std/macrocache`, `CacheSeq/CacheTable/CacheCounter`, lib/core/macrocache.nim
via `git show`) is keyed by user-chosen string names shared across modules. Storage:
counter numbers persist in `<semcache>/ic.counters` under a file lock, recording per
counter a high-water mark and the exact number segments each module consumed, so a
re-semmed module gets its old numbers back and a no-op rebuild reproduces its artifacts
(compiler/ic/sharedcounters.nim:15-21, 108-166). Table/seq contents are not stored as
data: each module records the actions it performed (put/add/incl/inc) and a loading
module replays them (compiler/macrocacheimpl.nim:14-44;
compiler/ic/replayer.nim:116+); the action records also enter the iface cookie hash, so
a cache write invalidates importers (compiler/ast2nif.nim:1825-1827).

### 5. Cross-process reuse in ordinary compilation

Classic mode has no Nim-level, module-level cross-process reuse: no `.rod`/`.idx` files
exist. `compiler/rodutils.nim` retains only generic serialization helpers;
`compiler/index.nim` exists only to generate compiler API docs; `compiler/importer.nim`
has no symbol-file loading; the `when false:` block at compiler/cgen.nim:3300-3305 is
the last trace of `openCached`/merge-info reading. The only opt-in artifact is
`--genBif:on`, writing each semmed module as `.s.bif` for external tools without
changing compilation (doc/advopt.txt:133; doc/ic.md). Everything else reuses either the
whole-program JSON state or C-level files (section 1).

### 6. History from the changelogs

Nim 1.0 introduced the `nim c -r` skip: "does not recompile the Nim project via
`nim c -r` if no dependent Nim file changed... overridden by the `--forceBuild` command
line option" (changelogs/changelog_1_0_0.md:121-123). The 1.x-era ROD-based IC
(`--incremental:on`, then `:v2`) was repeatedly broken
(changelogs/changelog_1_2_0.md:442) and eventually disabled — the switch name survives
only as a deprecated alias whose non-`on` values select the old `SymbolFilesOption`
(compiler/commands.nim:1140-1158). The current line is the Nimony-derived NIF backend:
doc/ic.md records that the whole-program backend's hand-rolled reuse machinery
(`computeModuleReuse`, `enforceDefRetention`, `redirectToLiveModule`, standalone
`dce.nim`) was deleted in favor of nifmake rules plus the merge stage; cold-build
overhead dropped from ~7.5x to ~1.66x of the classic bootstrap; the stated direction
(decided 2026-06-13) is to promote `cmdNifC` to default and delete the classic path. The
in-tree next-release changelog notes the `nim ic` progress-line UX change
(changelog.md:346-347).

### 7. Official documentation

doc/nimc.md (via `git show`): generated files go to the nimcache,
`$XDG_CACHE_HOME/nim/$projectname(_r|_d)` on Posix, `_r` release / `_d` debug;
`--nimcache:PATH` overrides it; "If nimcache already contains compiled code from a
different compiler for the same project, add the `-f` flag to force all files to be
recompiled." doc/basicopt.txt:6 documents `r` as "compile to $nimcache/projname, run
with `arguments`"; doc/advopt.txt documents `--usenimcache` (:44), `-c/--compileOnly`
"compile Nim files only; do not assemble or link" (:91), `--genScript` implying
compileOnly (:98), `--listCmd` (:174), `--incremental` experimental (:179),
`--genBif:on|off` (:133). doc/ic.md is the authoritative IC description quoted
throughout section 2.

## Patterns worth reusing

- Two-tier cache design: a cheap whole-program validity check (content hashes of all
  inputs + command line + compiler binary + configs, persisted after a successful link)
  layered over per-file caching, with wholesale format-version stamps (`ic.version`,
  `cacheVersion`) as the correctness escape hatch. Cy's target cache maps to tier one;
  Cy's module cache would be tier two.
- Name cached artifacts by a hash of identity inputs (compiler binary, options, project)
  so configurations never collide, but decide validity from content hashes in a separate
  state file — the naming hash never detects changes (compiler/main.nim:237-260 vs.
  compiler/extccomp.nim:1253-1274). Hash the compiler's own executable into the key
  (compiler/extccomp.nim:1149, 1245).
- Content-stable outputs as invalidation fuel: a re-run producing identical bytes keeps
  the old mtime, making mtimes a sufficient signal for a make-like scheduler (compiler/icnifcore.nim:79-137);
  where an output is content-stable, add an always-different stamp sidecar as the
  freshness proof (compiler/deps.nim:1893-1896).
- Interface vs. implementation fingerprints: hash the importer-visible surface separately
  from full content; dependents default to the interface hash and upgrade to the impl
  hash only with recorded proof they consumed a body; hash-chaining dependency cookies
  gives transitive invalidation without a transitive walk (compiler/ast2nif.nim:1815-1862).
  Relatedly, record what you consumed, not what you might consume: `.s.deps`/`.bodydeps`/
  `.edges.bif` act like `-MD` depfiles, self-correcting with a one-run lag
  (compiler/deps.nim:106-126, 1700-1714).
- Config snapshots keyed by the hash of effective settings (not config file paths) let
  equivalent configurations share artifacts (compiler/deps.nim:1206-1240, 2092-2110); a
  precompiled config replayed by every child removes per-process config cost
  (compiler/icconfig.nim).
- Shared mutable compile-time state: per-key high-water marks plus owner-segmented number
  allocation under a file lock, so rebuilds reproduce artifacts and parallel processes
  cannot collide (compiler/ic/sharedcounters.nim).
- Anti-patterns: process-local mint counters (symbol ids) leaking into artifacts make two
  processes disagree — content-address or canonicalize names (compiler/icmodnames.nim:10-26);
  a driver duplicating the scheduler's freshness logic (`runNifler`'s
  `setLastModificationTime` hack, compiler/deps.nim:167-208) is a documented residual
  wart; hand-rolled intra-process reuse engines were deleted in favor of declarative
  build rules; coarse whole-module impl cookies over-invalidate hub modules (~13s
  frontend cascade on a 57-module fan-out, doc/ic.md) — per-symbol gating is the
  identified but unlanded fix.

## Reuse and integration assessment

Verified observations: all mechanisms above were read at the pinned commit in the cited
files; the `nim r` skip, C-level caching, IC artifact inventory, cookie hashing, shared
counters and config snapshots are quoted from source. Inference about Cy: Cy's existing
target-level cache matches Nim's classic tier — Nim's state-field list there (config
files, cwd, cmdline, compiler hash, per-input content hashes, output mtime, format
version) is a proven checklist for Cy's state schema; Cy's ANTLR parse step could adopt
the parsed-artifact + interface-cookie pattern (cookie over HIR surface, impl cookie
over full HIR), and content-stable writes plus a stamp file pair well with any mtime
scheduler; Nim's canonical-path-hash module suffix is directly relevant to Cy's
per-module keys. Explicit decision: **architecture study only, no code reuse.** Reasons:
different language and toolchain (Nim sources, C backend, external nifmake/nifler
binaries), so nothing drops in; the IC pipeline is explicitly experimental with
documented over-invalidation and a known residual hack, so copying its behavior would
import unsettled semantics; and Cy's Python host + LLJIT runtime has different cost
drivers (process startup, memory reclamation) that make Nim's per-process batching
trade-offs non-transferable without measurement.

## License and security notes

MIT (`copying.txt`, MIT notice; SPDX: MIT). Derived distributions must carry
"Copyright (C) 2006-2026 Andreas Rumpf"; as this is an architecture study with no code
reuse, no license obligations arise for Cy. Security notes: the build cache trusts file
contents on disk (a malicious nimcache could swap artifacts);
`changeDetectedViaJsonBuildInstructions` treats an unparsable state file as "changed"
(fail-safe to rebuild); `writeBuildState` swallows write errors as a pure optimization
(compiler/extccomp.nim:1211-1215). IC's shared-counter file uses OS file locks without
timeout logic; docs claim no deadlock because no holder waits on others while locked
(compiler/ic/sharedcounters.nim:15-21).

## Reading log

### 2026-12-19 — targeted read of caching and incremental compilation

- Ref: v2.4.4 (`fb70e19b9ad56e973408e95ddbf90eced9c41ce9`), sparse read-only checkout at
  `docs/references/projects/nim-lang-nim`, detached HEAD.
- Files read (working tree): `compiler/main.nim`, `compiler/extccomp.nim` (full);
  `compiler/deps.nim` (1-260, 1100-2342); `compiler/cgen.nim` (3280-3560 + greps);
  `compiler/options.nim`, `compiler/commands.nim` (targeted ranges); full reads of
  `compiler/icnifcore.nim`, `icconfig.nim`, `icbif.nim`, `icmodnames.nim`,
  `ic/sharedcounters.nim`, `pathcache.nim`, `macrocacheimpl.nim`, `index.nim`; partial
  reads of `compiler/ic/replayer.nim` (1-120), `ic/enum2nif.nim` (1-60), `icprof.nim`
  (1-40), `ast2nif.nim` (1810-1940), `pipelines.nim` (395-405, 750-762),
  `rodutils.nim` (1-40), `nim.nim` (50-135), `cnif.nim` (constants),
  `nifbackend.nim` (greps); plus `ci/ccache_prune.nim` (1-60), `changelog.md` (1-60,
  300-353), `changelogs/changelog_1_0_0.md`, `_1_2_0.md`, `_2_2_0.md` (grep hits with
  context), `copying.txt` (full). Via `git show`: `lib/core/macrocache.nim`,
  `doc/ic.md` (full), `doc/nimc.md`, `doc/advopt.txt`, `doc/basicopt.txt` (targeted).
- Confirmed facts: the `nim r` whole-program skip and its exact key set; classic
  per-module C caching (content compare + mtime + `.sha1` footprints); IC artifact
  inventory, directory layout, cookie design, discovery fixpoint, SCC grouping,
  per-stage backend, live pruning, relink guard, shared counters, precompiled config;
  switch names and defaults (`--ic` off, `symbolFiles = disabledSf`); `forceBuild`
  wiring; absence of ROD files; ccache used only in CI.
- Uninspected areas: `dist/nimony` implementations of nifmake/nifler/bif; most of
  `compiler/nifbackend.nim`, `ast2nif.nim` (4830 lines), `cnif.nim`, `pipelines.nim`,
  `modulegraphs.nim`, `sem*.nim`, `vm.nim`; `lib/` beyond macrocache.nim; `tools/`,
  `nimsuggest/`, `tests/`; JS backend caching; empirical warm/cold timings (quoted from
  doc/ic.md, not reproduced). No complete source review is claimed.
- Decision impact: Cy should keep a two-tier split (whole-program content-hash skip;
  per-module artifacts with interface/impl cookies and content-stable writes), key
  module entries on canonical-path-derived suffixes, and treat per-symbol impl gating as
  a v2 refinement, not a starting requirement.

### 2026-12-19 — citation spot-check

- A second reader re-read these citations in the local checkout at the same ref and found each as
  stated: `compiler/extccomp.nim:1149` (`hashNimExe`), `:1160` (`cacheVersion`), `:1189-1215`
  (`tracksBuildState`, `writeBuildState`), `:1253-1274`
  (`changeDetectedViaJsonBuildInstructions`), `:1025-1051` (cached modules skipped, longest job
  first); `compiler/main.nim:153-158` and `:237-260`; `compiler/cgen.nim:3365-3385`
  (`shouldRecompile`); `compiler/options.nim:32` (`icFormatVersion = "52"`);
  `compiler/deps.nim:2046-2055` (`ic.version` mismatch wipes the nimcache);
  `compiler/ast2nif.nim:1815-1862` (interface/impl cookie design); `compiler/icmodnames.nim:35-55`.
- `doc/advopt.txt` is not materialized by the sparse checkout, as the record says; it is only
  reachable through `git show`. No claim needed correction.

## Next reading targets

- Vendored `dist/nimony` sources: `nifmake` (actual `needsRebuild` semantics, deferred
  outputs) and the `bif` format — the scheduler contract Cy would emulate.
- `compiler/nifbackend.nim` in full (merge decision, emit stamping, link-stage
  reconstruction); `compiler/ast2nif.nim` cookie writers (2124-2200) and semmed-NIF
  writer (2400-2470).
- `compiler/pipelines.nim` / `modulegraphs.nim` for how a loaded module bypasses sem in
  `cmdM`; `doc/intern.md`; upstream `nim-lang/nimony` and its design docs; Nim's test
  suite (not checked out) for warm-build coverage.

## Primary sources

- Repository: https://github.com/nim-lang/Nim (tag v2.4.4, commit
  fb70e19b9ad56e973408e95ddbf90eced9c41ce9)
- https://github.com/nim-lang/Nim/blob/fb70e19b9ad56e973408e95ddbf90eced9c41ce9/compiler/extccomp.nim#L1253-L1274 — whole-program `nim r` validity check
- https://github.com/nim-lang/Nim/blob/fb70e19b9ad56e973408e95ddbf90eced9c41ce9/compiler/main.nim#L237-L260 — output naming by compilation-parameter hash
- https://github.com/nim-lang/Nim/blob/fb70e19b9ad56e973408e95ddbf90eced9c41ce9/compiler/cgen.nim#L3365-L3385 — per-module C regeneration decision
- https://github.com/nim-lang/Nim/blob/fb70e19b9ad56e973408e95ddbf90eced9c41ce9/compiler/deps.nim#L2023-L2342 — the IC driver: cache layout, discovery fixpoint, relink guard
- https://github.com/nim-lang/Nim/blob/fb70e19b9ad56e973408e95ddbf90eced9c41ce9/compiler/ast2nif.nim#L1815-L1862 — iface/impl cookie design notes
- In-tree docs at the pinned commit: `doc/ic.md`, `doc/nimc.md`, `doc/advopt.txt`,
  `doc/basicopt.txt`; changelogs `changelogs/changelog_1_0_0.md` and root `changelog.md`
