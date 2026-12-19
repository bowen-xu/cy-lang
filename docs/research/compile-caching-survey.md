# Compile Caching in Go, Nim, Rust and Zig: A Survey for Cy

Goals of this document:

1. Compare how four production toolchains decide what may be reused between builds: what goes
   into a cache key, how changed inputs are detected, how results are published and evicted, and
   what happens when the cache itself is wrong.
2. Map each mechanism to what Cy has today and derive the practices worth adopting.

Related documents:

- [`../compiler/caching.md`](../compiler/caching.md): Cy's build cache, implemented and designed.
- [`../references/README.md`](../references/README.md): the reading records this survey compares.

Method and limits. Each compiler was read at one pinned commit, in a targeted way, in the caching
subsystem only. The records list the files and lines behind every claim, and the areas that were
not read. Nothing was benchmarked against those toolchains, and no third-party code is reused:
the value extracted is the invariants and the failure history, not the source. The Cy timings
come from one machine and generated programs (section 11). They show where the time goes and
what each change saved, not what another machine will measure.

| Compiler | Ref | Record |
|---|---|---|
| Go | `go1.27.5` | [`../references/golang-go.md`](../references/golang-go.md) |
| Nim | `v2.4.4` | [`../references/nim-lang-nim.md`](../references/nim-lang-nim.md) |
| Rust | `1.100.1` | [`../references/rust-lang-rust.md`](../references/rust-lang-rust.md) |
| Zig | `0.15.2` | [`../references/ziglang-zig.md`](../references/ziglang-zig.md) |

## 1. The Four Designs at a Glance

| | Go | Nim (classic pipeline) | rustc incremental | Zig |
|---|---|---|---|---|
| Reuse unit | Package archive, then link | Whole program (`nim r`), then per-module C file and object | Query results, then per-codegen-unit object files | Whole artifact directory, then per-file ZIR |
| Key | Salted SHA-256 over the complete description of the step | JSON state file compared field by field | `(kind, key fingerprint)` nodes in a dependency graph | 128-bit SipHash manifest |
| Changed inputs | Content hash of every input, every run | Content hash of every dependency file | Result fingerprints compared against the previous session | `size` + `mtime` + `inode` snapshot, content hash on any mismatch |
| Transitive effect | Dependency content IDs feed the caller's key | Recorded post-semantic imports, interface and implementation cookies | Red/green walk over recorded edges | Two-phase hashing for late-discovered files |
| Published | Write, verify, commit the last byte | State file after a successful link | Private session directory, then atomic rename | `tmp/` directory, then atomic rename |
| Eviction | 5 days, trimmed daily | Not documented | Newest session per crate, crashed sessions collected | None |
| When the cache is wrong | Debug switches to verify and trace | Unparsable state means "changed" | Internal compiler error, no automatic fallback | Incremental state is written and never loaded |

Two observations shape everything below.

- Every toolchain ships the same two coarse layers: a whole-target skip that costs one key
  comparison, and one artifact per package or per source file. Nothing finer is the default
  anywhere. Nim's classic pipeline has no module-level reuse in the compiler at all; Zig does not
  persist semantic analysis results; Go caches whole package archives; rustc's query granularity
  is the exception, and its history is a run of miscompiles (section 8).
- Each toolchain puts its own identity into validity: the Go version salts every hash, Nim hashes
  the compiler binary, every rustc cache file starts with the compiler version string, and Zig's
  per-file cache key includes the compiler version. A different compiler means no cache.

## 2. What Goes Into a Key

**Go** separates an *action ID*, the hash of a complete description of a repeatable computation,
from an *output ID*, the hash of the result. A compile action hashes the toolchain, target,
flags, cgo configuration, every source file's content hash and every dependency's content ID.
Tool identity comes from asking each tool for its own build ID. Outputs are content-addressed and
shared across actions; compiler stdout is stored under a sub-key derived from the action ID.

**Nim** names a cached binary by a hash of (compiler, options, project) but decides validity in a
separate state file: working directory, configuration files, a format constant, output path,
command line, a SHA-1 of the compiler binary, a hash of every file recorded during the previous
compile, and the output's modification time. The naming hash never detects a change.

**rustc** identifies nodes by `(kind, fingerprint)`, where the fingerprint is a stable hash of
the query key, comparable to a commit hash. Every cache file begins with a magic word, a format
version and the full compiler version string. The dependency-graph file also stores a hash of
every argument that affects dependency tracking.

**Zig** stores no absolute path in a manifest: up to four registered prefix directories are
replaced by a one-byte index and a relative path. A compile-time version constant guards the
places that extend the manifest, so they are revisited together.

For Cy:

- A key must cover everything that can change the result and nothing the result ignores. Cy's
  target key already follows this: options, the compiler distribution fingerprint and the native
  toolchain digests, with source files and import resolutions recorded separately.
- *Toolchain identity belongs in every derived cache entry*, not only in the target key. A cached
  front-end artifact that outlives a compiler change is a stale hit, and stale hits are the one
  failure a cache cannot recover from by itself.
- The identity must be derived mechanically. A hand-maintained list of "the files that matter"
  is correct only until the next refactor.

## 3. Detecting Changed Inputs

**Content hashing on every run.** Go's build action IDs have no modification-time shortcut at
`go1.27.5`; every source file is hashed each time. Where Go does trust `stat` it adds a guard:
the test-result cache refuses files modified less than two seconds ago, because file-system
timestamp precision can lose a write, and the C compiler identity is reused only after every
recorded stat value is revalidated. Nim's `nim r` skip compares content hashes as well; the
belief that it keys on source modification times is wrong at this commit.

**A stat shortcut with an exact fallback.** Zig reuses a stored content digest only when size,
modification time in nanoseconds and inode all still match, and re-hashes otherwise. Because
fast file systems can give successive writes the same timestamp, any modification time at or
after a freshly probed "problematic timestamp" is treated as unreliable and forces a re-hash.

For Cy: a Cy source file is a few kilobytes, so hashing all of them costs microseconds to
milliseconds, far less than loading the compiler front end. Cy hashes every recorded file with
SHA-256 on each freshness check and should keep doing so. If a project ever grows to thousands of
files, the shortcut to copy is Zig's three-way comparison together with its timestamp probe, never
a modification time on its own.

## 4. Granularity: What Is Reused

| Layer | Go | Nim | rustc | Zig | Cy |
|---|---|---|---|---|---|
| Whole target | Action cache per package and link | `nim r` state file | Cargo rebuild rules | `CacheMode.whole` | Build stamp (implemented) |
| Per package or file | Package archive | C file and object per module | Query results, object per codegen unit | ZIR per source file | Evaluated, deferred |
| Finer | No | Interface and implementation cookies (opt-in) | Red/green per query | In-process only | Designed (`caching.md` §3.3) |

Three lessons come with this table.

1. The coarse layers carry most of the value. A Zig `whole` hit returns before any parsing,
   semantic analysis, code generation or linking. Nim's classic pipeline skipped the whole
   recompilation for years before any module-level reuse existed in the compiler.
2. Per-file front-end artifacts are the proven second layer. Zig restores ZIR from `z/` in every
   cache mode, keyed by path and compiler version and validated by an embedded source snapshot,
   so a hit skips parsing and AST generation without reading the source. Nim's incremental mode
   does the same with parsed NIF files.
3. Fine-grained reuse is expensive to get right. Nim deleted its hand-rolled whole-program reuse
   machinery in favour of declarative build rules, and its coarse per-module cookies still cause
   a frontend cascade of about 13 seconds on a 57-module fan-out. rustc is the only design with
   per-query reuse, and it is the only one with a public history of miscompiles caused by the
   cache.

**Where Cy stands after measuring.** Cy has the coarse layer (section 11) and weighed the
second one against its own cost model instead of assuming it pays. Loading one imported module of
a 21-module test program takes about 70 ms in process: about 21 ms for the copy of the standard
prelude every module is given, 27 ms for its type inference, 6 ms for name binding, 4 ms for
parsing and building its HIR, and about 12 ms for the rest of loading it. An entry that spared a
module its parse and build would save about 5 percent of that. One that spared it name binding
and type inference would have to keep every reference from the module into its own copy of the
prelude valid, be keyed on the content of each direct import, and be compared against a
cache-bypassed build after every compiler change. Nearly a third of the cost is the prelude,
which most modules never mention. Cy therefore cut the fixed cost of a module first, from about
260 ms to about 70 ms, and left per-module reuse of semantic results for when a module's own
analysis is what remains.

## 5. Dependency Tracking and Transitive Invalidation

Four mechanisms, in increasing order of ambition:

- **Content IDs in the caller's key** (Go). A package's action ID includes each dependency's
  content ID, so a change propagates by construction: no graph is stored or walked.
- **Record what was consumed** (Nim, Go's test cache, Zig). Nim records the imports that exist
  after semantic analysis, including those produced by macros, and replays them next run. Go's
  test binary writes a log of the files and environment variables it read. Zig appends files
  discovered during compilation to a second hash seeded by the first. All of these are
  self-correcting with a delay of one run.
- **Recorded edges with a recursive check** (rustc). Edges are written while queries run. On the
  next session a node is green only if its result hash is unchanged and all of its dependencies
  are green.
- **Interface and implementation fingerprints** (Nim). A dependent defaults to a hash of the
  importer-visible surface and upgrades to the full-content hash only when a recorded edge proves
  that it consumed a body, so changing a private function does not rebuild importers.

For Cy: the first two mechanisms fit Cy's current shape. `CompilationInputs` already reports
every file at the place that reads it and every import resolution at the place that resolves it,
and a future module cache keyed on (own source hash, direct dependencies' content hashes,
compiler identity) would inherit transitive invalidation from Go's rule without storing a graph.
Interface hashing should wait until Cy records *how* a module consumed a dependency: Cy consumes
the bodies of imported declarations, for example when it instantiates a generic function, so a
hash of the visible surface alone would be a stale hit waiting to happen.

## 6. Publishing Safely

- **Go** writes an output file in full except for its last byte, verifies the hash, then commits
  the last byte, so a concurrent reader never sees a wrong-sized file. A "text file busy" error
  from a concurrent writer counts as success. Locks protect only the small index and marker
  files.
- **Nim** writes the `nim r` state file only after a successful link, and treats write failures
  as harmless because the file is a pure optimization. Its incremental mode writes every artifact
  that gates a rebuild only if the content changed, which keeps the old modification time and
  lets a make-like scheduler trust it.
- **rustc** writes each session into a private directory, hard-links unchanged files in from the
  previous one, and publishes by an atomic rename to a content-derived name. Nothing is saved
  when the compilation reported an error. A crashed session leaves an unpublished directory that
  the next run collects once it is at least ten seconds old and its lock can be taken.
- **Zig** builds into `tmp/<random>`, then renames the directory into `o/<digest>`. A directory
  rename is atomic, so readers never see partial output.

The common contract: a reader finds either the previous complete entry or the new complete
entry, never a half-written one, and a failed build publishes nothing. Keeping the *previous*
entry intact on failure has a second benefit that Cy's stamp already has: restoring the source to
its earlier content is a cache hit.

## 7. Format and Toolchain Versioning

All four treat a version mismatch as the benign outcome "no cache", not as corruption:

| | Mechanism | On mismatch |
|---|---|---|
| Go | Toolchain version salts every hash | Entries never collide across versions |
| Nim | `cacheVersion` constant; `ic.version` stamp | Rebuild; the incremental stamp wipes the whole cache directory |
| rustc | `RSIC` magic, header version, compiler version string in every file | Old session files are deleted |
| Zig | Compiler version in per-file keys; guarded hash-site version constant | Entries never collide across versions |

Cy's target stamp has a schema version and keys on the compiler distribution fingerprint, which
is the same discipline. The entries of the front-end artifact cache carry both as well, in a
file name made of a format version and the distribution fingerprint, so an entry of another
compiler is never looked up. Any derived entry Cy adds needs the same: a header or a key that
names the format version and the toolchain identity.

## 8. Correctness Oracles and Failure Policy

**Oracles come first.** Go ships three debug switches: one that makes every lookup miss and
panics if a recomputed entry differs from the stored one, one that prints every hash input, and
one that traces test-cache decisions. rustc re-verifies a rotating 1/32 of the values it loads
from disk against their stored hashes and has a test-only attribute asserting that a query was or
was not loaded from cache.

**Failure is loud.** When rustc's verification finds a mismatch it emits an internal compiler
error that names the exact command to run (`cargo clean -p <crate>`), and it never falls back to
a non-incremental build silently. There is no automatic retry: a silent retry would hide a bug
that also produces wrong code.

**The history justifies the caution.** rustc 1.52.0 turned on verification of loaded values,
found widespread fingerprint bugs that led to miscompiles, and 1.52.1 and 1.53.0 disabled
incremental compilation by default (it stayed available behind `RUSTC_FORCE_INCREMENTAL=1`). Zig
0.15 writes an incremental state file that nothing reads, and its release notes call the feature
experimental, with known bugs that can lead to miscompilations. Nim's first incremental
implementation was repeatedly broken and eventually disabled.

For Cy, three rules follow:

1. An entry that is unreadable or has the wrong version is a miss. This is safe exactly because
   entries are derived and keyed by content.
2. A stale hit must be impossible, which is a property of the key (section 2), and must be
   *tested*: `cy build --verify-cache` and `cy run --verify-cache` rebuild a target the cache
   would keep and compare what comes out with what the cache recorded. `--explain` names the
   check that made a target stale, which is the trace Go prints for a miss.
3. Do not write a cache entry that nothing reads. Every writer ships with its loader and its
   invalidation rule.

Go documents its blind spot in the user help: the build cache does not detect changes to C
libraries used through cgo, and `-a` is the workaround. Cy has the equivalent in the system LLVM
and lld libraries that its native library loads, which are a hundred and seventy megabytes. They
take part in the toolchain fingerprint by path, size, and modification time, the shortcut of
section 3 with its known limit: a tool that replaces a library while keeping the size and the
modification time of the old file leaves the cache stale, and so does a library that only another
one loads. `caching.md` documents both, and `cy build --force-build` is the workaround.

## 9. Eviction and Disk Growth

- **Go** is the only one with a measured policy: an entry's modification time is touched at most
  once an hour as a "last used" clock, trimming runs at most once a day, guarded by a marker
  file written under an exclusive lock *before* anything is deleted, and entries unused for five
  days are removed. The five days came from a month of usage data. The cutoff is padded by the
  touch interval.
- **rustc** keeps the newest finalized session per crate and collects the rest, with no
  time-based expiry.
- **Zig** has no eviction at all. Its manifest, output and per-file directories grow without
  bound, and the module disclaims being a general-purpose cache.
- **Nim** documents no eviction for its cache directory; it tells users to pass `-f` when the
  cache was produced by a different compiler.

For Cy: every cache directory now has a retention rule, which is Go's practice. A stamp whose
target or dependency source is gone is dropped with its artifacts. Entries of the other caches
and the directories keyed by content (materialized templates, native objects, and dynamic images
of `.cylib` archives) are dropped after 30 days without use, and so is a run image or dependency
object that no stamp refers to. Use refreshes the recorded time of an entry at most once a day,
and the prune runs at most once a day behind a marker file. The marker is written without a
lock, so two compilers can still prune at the same moment; that only costs a repeated scan.

## 10. Run Commands and the Fixed Cost of a Process

- `go run` is the only Go command that caches executables; the rationale is that they are reused
  far less often than packages and are much larger.
- `nim r` runs the binary from its cache directory after the whole-program skip.
- Zig's build runner keeps one compiler process alive through `--listen`, and its release notes
  recommend watch mode for fast error checking. Most of the benefit of incremental compilation
  comes from the warm process, with no on-disk state at all.
- Nim's incremental mode batches four modules per process and replays a precompiled
  configuration into each child, because per-process start-up dominated otherwise.

Cy pays a fixed cost in every invocation: interpreter start-up, imports, the digest of the compiler
distribution and, for the toolchain fingerprint, the loading of the native library. Every command
pays it, including the up-to-date check of a build that has nothing to compile and the compiles
an editor requests. An up-to-date `cy build` went from about 260 ms to about 130 ms on the
machine used for the numbers in this survey: about 12 ms of interpreter start-up, about 45 ms of
imports, about 30 ms to digest the compiler distribution (965 files, 13 MB, by content on every
run), about 35 ms to load the native library, whose path the toolchain fingerprint needs, and
under 5 ms for the checks themselves. The bootstrap of builtins and of the standard prelude,
which every process used to repeat for every module, is stored once per compiler instead
(section 11). For hello world the fixed cost is about a seventh of a full build and all of an
up-to-date one; for a large program it is paid once, so module-level reuse cannot help there. A
warm process, as Zig's `--listen` keeps, would remove most of what remains and is the larger
investment.

## 11. Where Cy Stands

| Topic | Cy today | Closest prior art | Gap |
|---|---|---|---|
| Whole-target skip | Versioned stamp with key, input digests and artifact digests; five ordered checks; `--explain` names the check that made a target stale | Nim `nim r`, Zig `whole` | None in mechanism |
| Toolchain identity in keys | Distribution fingerprint and native toolchain digests in the target key; the front-end entries are named by a format version and the distribution fingerprint | Go's salt, rustc's header | None |
| Changed inputs | SHA-256 of every recorded file; import resolutions re-checked | Go | None; no shortcut needed at Cy's file sizes |
| Consumed inputs | Reported at the read sites and at import resolution | Nim's recorded imports | None in mechanism |
| Per-file reuse | The prelude and the builtin declarations, stored once per compiler; the semantic result of a user module is reused within one process only | Zig `z/` | A per-module semantic cache was measured and deferred (section 4) |
| Publishing | Stamps, run images and the front-end entries are written atomically; a dependency object is written in place and its stamp, which carries its digests, after it | rustc, Zig | None: a stamp whose object was interrupted fails the digest check |
| Eviction | A rule for every directory: stamps by the existence of their targets and sources, the content-keyed directories by last use over 30 days, the front-end entries by count; a daily prune behind a marker | Go | The marker is written without a lock |
| Oracle | Unit tests of the freshness rules; `--verify-cache` rebuilds and compares; `--explain` names the failing check | Go `gocacheverify` | No printout of every hash input |
| Blind spots | Documented: the system LLVM and lld libraries take part by path, size and modification time | Go's cgo note | A replacement that keeps both leaves the cache stale; `--force-build` is the workaround |
| Run command | Reuses the linked IR image of an unchanged target | `go run`, `nim r` | A program with an active `.cylib` plan always takes the full path |
| Fixed cost | About 130 ms on an up-to-date `cy build`, half of what it was; imports are the largest part | Zig's warm process, Nim's batching | No warm process |

**Measured, before and after.** Except for the last two rows, both columns are medians of seven
runs in a fresh process, on one machine with a warm file cache and the same native toolchain.
"Before" is the commit the work started from and "after" the end of it. The programs are
generated: hello world; 600 functions with a loop each in one module (843 lines); and 120
functions that each call the previous one, split over one, five, ten and twenty modules.

| | Before | After |
|---|---|---|
| `cy build`, hello world | 1.77 s | 0.91 s |
| `cy ir`, hello world | 1.60 s | 0.79 s |
| `cy build`, 600 functions with a loop | 9.02 s | 2.10 s |
| `cy ir`, 600 functions with a loop | 8.92 s | 1.91 s |
| `cy build`, 120 functions in 1 / 5 / 10 / 20 modules | 6.17 / 7.25 / 8.73 / 11.76 s | 1.77 / 2.17 / 2.82 / 4.00 s |
| `cy build`, the first build after `cy cache clear`, hello world / 20 modules | 7.79 / 17.65 s | 1.81 / 5.04 s |
| `cy build`, target already up to date (best of seven) | 242 ms | 129 ms |
| Loading one imported module, in process (section 4) | 258 ms | 71 ms |

Each additional module cost about 290 ms of a full build and now costs about 120 ms. What
remains is the compiler itself: in a profiled compile of the 88-line
`examples/algorithms/sudoku9.cy`, LLVM IR generation takes about 41 percent of the time, MIR
lowering 29 and loading the semantic HIR 22.

## 12. Practices Worth Adopting

Ordered by the risk they remove or the cost they cut.

1. **Cut the fixed cost of a process first.** It is paid by every build, every `cy ir`, and
   every editor-triggered compile, and it is independent of program size. (section 10)
2. **Key every derived entry by a mechanical toolchain identity.** Replace hand-maintained file
   lists with the complete set of sources that can influence the entry. (section 2)
3. **Publish every entry atomically, and only after success.** Then, and only then, let a reader
   trust it. (section 6)
4. **Reuse at two granularities and stop there:** the whole target, and one artifact per file or
   module keyed on its own content and its direct dependencies' content. Defer interface hashing
   and any red/green scheme until consumption is recorded. (sections 4 and 5)
5. **Give every cache directory a retention rule**, measured by last use, with a trim marker.
   (section 9)
6. **Add a verification mode** that rebuilds with the cache bypassed and compares digests, and a
   hash-input trace that explains a miss. Test the caches with both. (section 8)
7. **Write no entry without a loader**, and version every format. (sections 7 and 8)
8. **Fingerprint or document every out-of-model input.** The system LLVM and lld libraries are
   the known one. (section 8)

The status in Cy, in the same order:

1. Partly done. The fixed cost of an up-to-date build was halved (section 10). There is no warm
   process.
2. Done. The target key and the front-end entries carry the distribution fingerprint, a digest
   of every file under the trees the compiler ships, and the target key the toolchain digests
   (section 2).
3. Done for stamps, run images and front-end entries. A dependency object is written in place
   and recorded by its stamp afterwards (section 6).
4. The whole target is done. The per-module artifact was measured and deferred; the numbers are
   in `caching.md` §3 (section 4).
5. Done, with the trim marker written without a lock (section 9).
6. `--verify-cache` rebuilds and compares. `--explain` names the check that failed a target and
   stands in for the printout of every hash input, which Cy does not have (section 8).
7. Done. Stamps have a schema version and front-end entries a format version (section 7).
8. Done. The system libraries take part in the toolchain fingerprint, and what that shortcut
   cannot see is documented (section 8).

The implementation is described in [`../compiler/caching.md`](../compiler/caching.md).
