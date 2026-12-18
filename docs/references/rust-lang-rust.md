---
name: rust-lang-rust
description: >-
  Study of how rustc and Cargo implement incremental compilation: a query-based
  dependency graph with red/green revalidation, crash-safe session directories,
  work products for reusing object files, and per-profile defaults and caveats.
  Load this reference when designing or debugging Cy's module-level build cache
  with dependency tracking (HIR/MIR/LLVM artifact reuse), when deciding how to
  detect changed inputs, persist caches safely, or recover from a cache-induced
  internal error. It informs Cy capabilities: incremental compilation, build
  cache, dependency tracking, and cache invalidation policy. The code is
  dual-licensed MIT/Apache-2.0, so reuse would be permissible with attribution,
  but this record documents an architecture study only.
repository: https://github.com/rust-lang/rust
license: MIT OR Apache-2.0
reviewed_at: "2026-12-19"
reviewed_ref: 1.100.1 (20ddd01716a87c0fcf06ae4752d85a4abc15bcdf)
review_status: targeted
---

## Why this project matters

rustc recompiles unchanged inputs on nearly every Rust build, so its incremental compilation
subsystem is the most battle-tested production design for "re-execute only what changed" in a
compiler: a query memoization layer whose results and dependency edges are streamed to disk, a
red/green algorithm that decides reuse by recursively checking dependency colors, and a codegen
layer that reuses object files per codegen unit when the producing dep-node stays green. Cargo
layers a build-system-level cache (per-package cleaning, profile-controlled opt-in) on top. Cy
is designing exactly this layer: a target-level "is this executable up to date" cache exists,
and module-level reuse with dependency tracking is next. The rustc design answers the questions
Cy faces: how to name cache entries stably across sessions, how to detect changed inputs without
re-running everything, how to keep the cache crash- and concurrency-safe, how to bound disk
growth, and what to do when the cache itself is buggy.

## Repository snapshot

- Default branch: `main` (as shown on the upstream GitHub repository page).
- Reviewed: tag `1.100.1`, commit `20ddd01716a87c0fcf06ae4752d85a4abc15bcdf` (detached sparse
  checkout at `docs/references/projects/rust-lang-rust`, read-only).
- Materialized and read: `compiler/rustc_incremental/src` (all of `persist/`),
  `compiler/rustc_middle/src/dep_graph` (all files),
  `compiler/rustc_middle/src/{verify_ich,diagnostics}.rs`, `src/doc/rustc/src`,
  `tests/incremental` (129 entries), root files (`RELEASES.md`, licenses); more files fetched as
  single blobs with `git show HEAD:<path>` (see Reading log).
- Note: this snapshot has no `compiler/rustc_query_system/` crate; the query engine lives in
  `compiler/rustc_query_impl/` plus `rustc_middle::dep_graph`. Cargo docs are not in this
  repository; Cargo facts come from the official Cargo book pages (see Primary sources).

## Architecture and code map

### 1. On-disk format and session directories

Layout (`compiler/rustc_incremental/src/persist/fs.rs:121-125`):
`<incremental-dir>/<crate-name>-<stable-crate-id-base36>/` holds one directory per session plus
`<prefix>.lock` files. `StableCrateId` hashes the crate name text, sorted deduplicated `-C
metadata` values, exe-vs-lib, and the rustc version
(`compiler/rustc_span/src/def_id.rs:147-182`). Session directories are
`s-{timestamp-micros-base36}-{random}-working` while private (`fs.rs:379-394`) and are finalized
by renaming to `s-{timestamp}-{svh-base36}` after a successful compile (`fs.rs:277-357`). Files
written per session: `dep-graph.bin`, `work-products.bin` (the work-product index,
`data.rs:7-13`), `query-cache.bin`, plus object files hard-linked in by codegen. While
compiling, the dep graph streams to `dep-graph.part.bin` ("staging") and is renamed to
`dep-graph.bin` only at save time, so an aborted session never publishes a half-written graph
(`load.rs:219-228`, `save.rs:45-55`).

Crash safety and concurrency: the protocol in `persist/README.md:13-96` and `fs.rs:1-97` is
rebuild-from-scratch: each session writes only its own private directory, hard-links unchanged
files from the previous finalized directory, then atomically renames it into place. Every
session directory has a lock file (`flock`); readers take a shared lock, collectors an exclusive
lock, and OS-released locks make crashed compilers collectable (`fs.rs:407-447`, `554-771`).

Version invalidation: every file starts with magic `"RSIC"`, a header format version, and the
full rustc version string (which embeds the git commit hash), so a different compiler build
makes the whole old directory unusable (`persist/file_format.rs:26-40`, `112-173`, `190-199`);
on mismatch the old session dir's files are deleted (`fs.rs:359-375`). The dep graph file also
stores a hash of all dependency-tracked command-line arguments; a mismatch discards the cache
(`load.rs:93-107`; `DepTrackingHash` in `rustc_session/src/config.rs:3303-3320`).

### 2. Automatic cleaning of old session directories

Garbage collection lives in `fs.rs`, not `persist/clean.rs`: at session start (and again at
finalize, `fs.rs:356`) `garbage_collect_session_directories` (`fs.rs:554-771`) deletes leftover
`.lock` files older than 10 seconds without a directory (`fs.rs:550-552`), deletes session
directories whose lock can be acquired (crashed processes; `-working` dirs must also be at least
10 seconds old to avoid the create-before-lock race, `fs.rs:707-744`), and keeps only the most
recent finalized directory per crate (`fs.rs:754-768`). There is no time-based expiry of the
kept cache and no Cargo-side incremental cleaning beyond `cargo clean` / `cargo clean -p <pkg>`
(official docs). `persist/clean.rs` in this version is instead the `#[rustc_clean]` /
`loaded_from_disk=` assertion checker for incremental tests, gated by `-Zquery-dep-graph`
(`persist/clean.rs:1-20`, `127-166`). `-Z incremental-ignore-spans`
(`rustc_session/src/options.rs:2558-2559`) only excludes spans from ICH hashing for tests.

### 3. The dependency graph and work products

A `DepNode` is `{kind: DepKind, key_fingerprint: 128-bit}` and is identified
session-independently by that pair, like a git commit hash
(`rustc_middle/src/dep_graph/dep_node.rs:1-48`, `99-117`). The fingerprint is a stable hash of
the query key; for `DefId`-keyed queries it is literally the item's `DefPathHash`, allowing key
reconstruction in the next session (`dep_graph/dep_node_key.rs:13-27`, `71-80`); key styles are
declared per dep-kind in a vtable alongside `eval_always`, `force_from_dep_node_fn`, and
`promote_from_disk_fn` (`dep_node.rs:168-230`, `dep_graph/mod.rs:31-56`).

Edges are recorded while queries run: each task accumulates its deduplicated reads in first-read
order (`dep_graph/edges.rs:8-63`), `read_index` appends a read to the current task's deps
(`graph.rs:507-547`), and on completion the node plus edge list streams to disk immediately —
the current graph is not kept in memory unless `-Zquery-dep-graph` retains a debug copy
(`dep_graph/serialized.rs:1-41`, `dep_graph/retained.rs:6-11`). The serialized format uses
fixed-size headers and varint edge lists, with node/edge counts and a session counter at the end
of the file (`serialized.rs:309-431`, `442-448`, `772-834`). Anonymous (non-DefId-keyed) tasks
get an ID hashed from their read set combined with a per-session `anon_id_seed` derived from the
session count, so anon IDs never collide or shadow across sessions; zero-read anon tasks reuse
one preallocated node and single-read tasks reuse the read's index (`graph.rs:417-484`,
`1197-1224`, `189-194`). Diagnostics emitted inside queries are encoded as side-effect dep nodes
whose forced replay re-emits them (`graph.rs:43-55`, `549-563`, `726-789`).

A work product is one codegen unit's saved artifact set (object file, dwarf object), keyed by a
hash of the CGU name and hard-linked into the session directory
(`persist/work_product.rs:20-51`, `dep_graph/graph.rs:1104-1153`). At codegen, each CGU checks
whether a cached work product exists, then tries `try_mark_green` on its `CompileCodegenUnit`
dep node; success means the pre- or post-LTO bitcode/object is still valid and LLVM is skipped
(`rustc_codegen_ssa/src/base.rs:1262-1290`, `869-895`). On load, every recorded work product
must have all its files present, otherwise the whole previous session is treated as out of date
(`persist/load.rs:53-81`).

### 4. Red/green revalidation and query memoization

Colors are stored in one atomic `u32` per previous-session node: green stores the node's
new-session index; red and unknown are sentinel values (`graph.rs:1333-1395`). When a query
executes (`rustc_query_impl/src/execution.rs:470-516`), the engine first tries `try_mark_green`
(`graph.rs:909-939`): if the node existed last session and is already colored, use that;
otherwise recursively walk the previous session's edges in original read order, short-circuiting
on any red dependency (`graph.rs:943-1035`). A dependency of unknown color is resolved by
recursion or by forcing the query from the dep-node (reconstructing the key from the fingerprint
when the key style permits, `dep_graph/mod.rs:91-120`); if it cannot be forced, the chain fails
and the root query re-executes (`dep_node.rs:186-199`).

A re-executed query is green iff its fresh result hash equals the previous session's stored
value fingerprint; `no_hash` queries are always red because no value hash exists
(`graph.rs:791-835`). So red = must recompute, green = reusable, and re-execution itself can
still yield green. Green queries load their value from the on-disk query cache; if it is not on
disk it is recomputed under `with_ignore` and its hash verified against the previous
fingerprint, turning query nondeterminism into an ICE instead of a miscompilation
(`execution.rs:521-593`, citing issue #82920; `rustc_middle/src/verify_ich.rs:14-35`).
Disk-loaded values are only spot re-verified: a deterministic rotating subset (key-hash `% 32 ==
session_count % 32`) unless `-Zincremental-verify-ich` forces full checking
(`rustc_query_impl/src/incremental.rs:85-104`). Changed inputs are detected by fingerprint
comparison: the new session's dep-node is looked up in the previous graph via a lazily built
per-kind `key_fingerprint -> index` map (`serialized.rs:145-208`, `239-248`) — the `PrevDepNode
-> DepNode` mapping. At save time, green nodes' disk values are promoted into memory so they
survive into the next session's `query-cache.bin` (`save.rs:60-86`, `graph.rs:1070-1091`).

### 5. Robustness: inconsistency detection and the recovery path

There is no automatic "re-run without incremental compilation" in this snapshot — I searched
`rustc_interface/` and `rustc_driver_impl/` and found no such retry loop. Instead the design
makes inconsistency loud and non-persistent. `incremental_verify_ich` compares recomputed green
values against stored hashes; on mismatch it emits the `IncrementCompilation` ICE ("encountered
incremental compilation error with {dep_node}") whose notes ask for a before/patch reproduction
and state the workaround, then panics (`verify_ich.rs:49-86`; message in
`rustc_middle/src/diagnostics.rs:158-173`). The workaround is context-aware: "run `cargo clean
-p <crate>` or `cargo clean`" when Cargo invoked the compiler (detected via the
`CARGO_CRATE_NAME` env var, `rustc_session/src/utils.rs:110-119`), otherwise "clean your build
cache". That diagnostic is what the user sees.

Inconsistent state is never published: `save_dep_graph` and `save_work_product_index` skip
saving when errors exist (`save.rs:32-35`, `102-105`), `finalize_session_directory` asserts no
errors or delayed bugs before publishing (`fs.rs:282`), and the private `-working` directory of
a crashed session stays unfinalized and is later garbage-collected (`fs.rs:707-744`). For tests,
`-Zassert-incr-state=loaded|not-loaded` fatally asserts whether a cache was loaded
(`load.rs:149-173`; `options.rs:2376-2378`). Dep-graph regression tests use
`#[rustc_if_this_changed]` / `#[rustc_then_this_would_need]` path checks plus graphviz dumping
via `-Zquery-dep-graph` and `-Zdump-dep-graph` (`assert_dep_graph.rs:1-34`, `56-101`;
`options.rs:2461-2463`, `2791-2792`). `-Zincremental-info` prints reuse statistics and
cache-rejection reasons (`file_format.rs:175-185`, `serialized.rs:836-892`).

### 6. Switches and Cargo integration

- `-C incremental=<dir>` enables incremental compilation and sets the cache directory; the rustc
  book warns it "inhibits certain optimizations (for example by increasing the amount of codegen
  units) and is therefore not recommended for release builds"
  (`src/doc/rustc/src/codegen-options/index.md:184-191`; plumbing at
  `rustc_session/src/config.rs:2765`).
- Cargo's `incremental` profile setting maps to `-C incremental`: `true` for `dev`, `false` for
  `release`, inherited by `test` (from dev) and `bench` (from release); only workspace members and
  path dependencies; overridden by `CARGO_INCREMENTAL` (`1` force on, `0` force off) or
  `build.incremental` (official Cargo book). Cargo also disables it by default when a `CI` env var
  is set (`RELEASES.md:283`, cargo PR #17220).
- Cargo stores rustc's incremental output under `<build-dir>/debug/incremental/`, a layout
  "internal to Cargo, and is subject to change"; its own rebuild decisions use `.d` dep-info
  files, and cross-workspace caching is delegated to sccache via `RUSTC_WRAPPER` (official
  build-cache page). `cargo clean -p` is the documented per-package invalidation, the same command
  rustc recommends in its incremental ICE workaround.

### 7. Perf caveats and bug history

- Fingerprinting every result is "the main reason why incremental compilation can be slower than
  non-incremental compilation", and whole cache files are rewritten each session (rustc dev guide,
  incremental-compilation-in-detail).
- History shows the failure mode is silent miscompilation, not just slowness: 1.52.0 enabled
  green-value verification, found widespread fingerprint bugs leading to miscompiles, and
  1.52.1/1.53.0 soft-disabled incremental compilation behind `RUSTC_FORCE_INCREMENTAL=1`
  (`RELEASES.md:6527-6542`, `5491-5500`).
- `tests/incremental/` (129 entries) encodes the regression corpus. Twelve representative cases,
  each with its lesson: `cache_file_headers.rs` (a different compiler version must invalidate the
  whole cache); `commandline-args.rs` (tracked flags invalidate, untracked do not);
  `hash-module-order.rs` (module hash covers item order); `change_private_fn/struct_point.rs`
  (rebuild set after a private-method body edit); `issue-42602.rs` (cross-item typeck edges via
  trait resolution once produced bad graphs); `circular-dependencies.rs` (errors and cycles across
  dependent crates); `delayed_span_bug.rs` (delayed bugs replay from cache so ICEs reproduce);
  `clean.rs` (`#[rustc_clean]`/`loaded_from_disk` assertions); `cache-lint-expectation.rs` (lint
  expectations replay, #154878); `hello_world.rs` (body-only change keeps callers clean);
  `env/env_macro.rs` (`env!` output depends on env changes across sessions);
  `ich_resolve_results.rs` (item hash follows `use` target changes).

## Patterns worth reusing

- Session-directory protocol: write a brand-new private directory, hard-link unchanged payload
  files from the previous one, publish by atomic rename with a content-derived name (SVH), keep an
  OS-level lock file per directory so crashed writers are collectable and concurrent readers are
  safe.
- Self-describing cache files: magic + format version + toolchain version header on every
  artifact, so any mismatch degrades to a clean rebuild instead of subtle corruption; treat "not
  found" and "version mismatch" as the same benign "no cache" outcome.
- A whole-commandline-arguments hash recorded in the cache as a fast reject before any per-item
  work; stable, session-independent cache keys from content-stable source identity hashes (rustc's
  DefPathHash analog: module path + item path hashes in Cy), never session-local object identity.
- Red/green: store per-node result hashes; on reuse, verify the dependency chain recursively in
  original read order, and let a re-executed node go green again if its result hash is unchanged.
  Work products: bind each artifact to the dep-node that produced it, hard-link instead of copy,
  and require all files of a product to exist or poison the cache.
- Fail loud, persist nothing: on any compilation error skip publishing the cache; on fingerprint
  mismatch emit a diagnostic naming the dep-node and the exact user command to invalidate the
  cache; add a rotating partial verification (1/32 of entries per session) as a cheap integrity
  check.

## Reuse and integration assessment

- Verified observations: the mechanisms above are directly cited from the pinned source; the
  design is query-centric and relies on per-node value hashing, compiler-stable key hashes, and
  streaming serialization that Cy would need to replicate for its own HIR/MIR query-like passes.
- Inference about applicability to Cy: Cy's ANTLR front end and HIR/MIR are not yet a query
  system, but the session-directory protocol, file headers, DefPathHash-style stable keys, work
  products for LLVM object files, and the red/green decision procedure all map cleanly onto a
  module-level cache: one session dir per module set, per-module value fingerprints from source
  text hashes, dep edges recorded while semantic analysis and codegen run. The 10-second GC grace
  period, lock files, and rename-based publishing are directly transferable; forcing queries from
  dep-node fingerprints and serialization tuning can be skipped in a first Cy implementation.
- Decision: architecture study only, no code reuse. Reasons: the Cy compiler is Python-hosted
  with different IR boundaries, so copying Rust source provides little value; the mechanisms are
  described here precisely enough to re-implement; and project rules keep external reference
  checkouts read-only.

## License and security notes

- Verified in the checkout: `LICENSE-MIT` ("Copyright (c) The Rust Project Contributors", MIT
  text), `LICENSE-APACHE` (Apache License 2.0), and `COPYRIGHT` stating dual licensing; SPDX
  expression `MIT OR Apache-2.0`. Both licenses permit reuse with attribution and carry no
  copyleft obligations.
- Security posture: the cache is a local trust artifact — rustc memory-maps cache files and
  notes it "cannot prevent another process from modifying this file" (`file_format.rs:124-129`);
  cache files inherit filesystem access rights, so Cy should treat its build cache the same way
  (no integrity authentication, do not place it in a shared world-writable directory). The cache
  contains absolute paths and command-line-derived hashes; hashing is not a security boundary
  (128-bit fingerprints; collisions deemed negligible but possible, per the dev guide).

## Reading log

### 2026-12-19 — targeted read of incremental compilation

- Ref: 1.100.1 (`20ddd01716a87c0fcf06ae4752d85a4abc15bcdf`), sparse checkout under
  `docs/references/projects/rust-lang-rust`.
- Files read: all of `rustc_incremental/src/persist/` and `rustc_middle/src/dep_graph/`, plus
  `rustc_middle/src/{verify_ich,diagnostics}.rs` and
  `rustc_incremental/src/{assert_dep_graph,diagnostics}.rs`; via `git show`:
  `rustc_query_impl/src/{execution,incremental}.rs`, `rustc_interface/src/{passes,queries}.rs`,
  `rustc_session/src/{options,utils,config}.rs`, `rustc_span/src/def_id.rs`,
  `rustc_hashes/src/lib.rs`, `rustc_codegen_ssa/src/base.rs` (codegen reuse region),
  `src/doc/rustc/src/codegen-options/index.md` (incremental section), `tests/incremental` samples,
  `RELEASES.md` excerpts.
- Official docs fetched: rustc dev guide `query.html`, `queries/incremental-compilation.html`,
  `queries/incremental-compilation-in-detail.html`; Cargo book `profiles.html`,
  `environment-variables.html`, `build-cache.html`, `cargo-clean.html`; GitHub repo page (default
  branch `main`).
- Confirmed facts: session-dir protocol and naming; file headers and version rejection; GC rules
  (10 s grace, newest finalized kept); edge recording and streaming serialization; anon-node
  session namespacing; red/green walk and forcing; value-fingerprint green decision; rotating 1/32
  re-verification; work-product codegen reuse; no re-run-without-incremental recovery, only the
  `cargo clean -p` ICE workaround; profile defaults and Cargo env knobs; 1.52.1/1.53.0
  soft-disable history.
- Uninspected areas: the on-disk query cache encoder/decoder (`OnDiskCache`), cycle handling
  (`rustc_query_impl/src/{job,handle_cycle_error}.rs`), the parallel frontend's interaction with
  dep-graph recording, the full `rustc_interface` pass pipeline, Cargo implementation source
  (separate rust-lang/cargo repository — Cargo claims rest on the official book pages and
  RELEASES.md), and all but twelve sampled `tests/incremental` files. This is a targeted read, not
  a complete source review.
- Decision impact: confirmed "architecture study only, no code reuse"; identified the
  session-directory protocol, header scheme, and red/green procedure as the patterns Cy's module
  cache should adopt.

### 2026-12-19 — citation spot-check

- A second reader re-read these citations at the same ref and found each as stated:
  `persist/file_format.rs:26-40` (`RSIC` magic, header version, rustc version string),
  `persist/save.rs:32-35` and `:102-105` (nothing saved when errors exist), `persist/fs.rs:550-552`
  (10-second grace) and `:700-771` (lockable `-working` directories collected, newest finalized
  kept), `persist/clean.rs:1-20` (`#[rustc_clean]` assertion checker),
  `rustc_middle/src/verify_ich.rs:49-86` (ICE with the `cargo clean -p` workaround),
  `rustc_middle/src/dep_graph/graph.rs:909-939` (`try_mark_green`), and
  `rustc_query_impl/src/incremental.rs:85-104` (the rotating 1/32 check, read through `git show`).
- No claim needed correction.

## Next reading targets

- `rustc_query_impl/src/job.rs` and `handle_cycle_error.rs`: how query cycles coexist with the
  dep graph (Cy will hit cycles between module signatures).
- The `OnDiskCache` implementation for `query-cache.bin` (span/expn-id rebasing on load) — the
  model for Cy's span reconstruction when reusing cached diagnostics; plus `rustc_codegen_ssa`
  partitioning and `CguReuse` details beyond `base.rs:1262-1290` (per-CGU LTO states as reuse
  tiers).
- rust-lang/cargo source: fingerprint computation and the `.fingerprint` directory, for the
  build-system layer Cy's driver will need above the compiler cache; and the original red/green
  design doc and tracking issue #42293 for the algorithm's rationale and known edge cases.

## Primary sources

- Repository checkout (pinned): `docs/references/projects/rust-lang-rust` at
  `20ddd01716a87c0fcf06ae4752d85a4abc15bcdf` (tag 1.100.1), upstream
  https://github.com/rust-lang/rust
- Key source files:
  https://github.com/rust-lang/rust/blob/20ddd01716a87c0fcf06ae4752d85a4abc15bcdf/compiler/rustc_incremental/src/persist/fs.rs#L13-L96
  (session protocol),
  https://github.com/rust-lang/rust/blob/20ddd01716a87c0fcf06ae4752d85a4abc15bcdf/compiler/rustc_incremental/src/persist/file_format.rs#L25-L40
  (header/version),
  https://github.com/rust-lang/rust/blob/20ddd01716a87c0fcf06ae4752d85a4abc15bcdf/compiler/rustc_middle/src/dep_graph/graph.rs#L894-L1035
  (try_mark_green),
  https://github.com/rust-lang/rust/blob/20ddd01716a87c0fcf06ae4752d85a4abc15bcdf/compiler/rustc_middle/src/dep_graph/serialized.rs#L1-L41
  (serialization format),
  https://github.com/rust-lang/rust/blob/20ddd01716a87c0fcf06ae4752d85a4abc15bcdf/compiler/rustc_middle/src/verify_ich.rs#L14-L86
  (fingerprint verification, ICE workaround)
- rustc dev guide: https://rustc-dev-guide.rust-lang.org/query.html and
  https://rustc-dev-guide.rust-lang.org/queries/incremental-compilation.html,
  https://rustc-dev-guide.rust-lang.org/queries/incremental-compilation-in-detail.html
  (`incremental-compilation.html` now 404s; content moved into the query pages)
- Cargo book: https://doc.rust-lang.org/cargo/reference/profiles.html,
  https://doc.rust-lang.org/cargo/reference/environment-variables.html,
  https://doc.rust-lang.org/cargo/reference/build-cache.html,
  https://doc.rust-lang.org/cargo/commands/cargo-clean.html
- In-repo docs: `src/doc/rustc/src/codegen-options/index.md` (`-C incremental`), root
  `RELEASES.md` (1.52.1 and 1.53.0 incremental disables; cargo CI default).
