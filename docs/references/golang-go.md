---
name: golang-go
description: >-
  The Go toolchain ships one of the most-studied content-addressed build caches:
  a two-level action-ID/output-ID scheme in which every build step's key is a salted
  SHA-256 over the complete input description (toolchain version, flags, environment,
  source contents) and outputs are stored by their own content hash, with mtime-based
  trim bookkeeping, cached test results keyed by observed environment/file access,
  and an external cache-process protocol. Load this reference when designing or
  debugging Cy's compile cache or incremental compilation: the target-level
  "is this executable up to date" check already exists and module-level reuse is being
  designed, and Go's model informs the build driver, per-module cache keys, cache
  trimming, stdout replay, test-result caching and external cache backends. The code
  is Go under a BSD-3-Clause license; nothing here is directly reusable in Cy's Python
  codebase, so this is a design reference only.
repository: https://github.com/golang/go
license: BSD-3-Clause
reviewed_at: "2026-12-19"
reviewed_ref: go1.27.5 (f5502b774a978526436e7e00b1ddcdd37467d183)
review_status: targeted
---

## Why this project matters

Cy is adding module-level reuse on top of its existing target-level up-to-date check. Go solved the same problem
class with a purely content-addressed cache: no output timestamps participate in staleness decisions, the key of
every action is recomputed from its inputs on every run, and correctness does not depend on source-file mtimes.
That makes the design robust against clock skew, checkouts that restore mtimes, and concurrent processes —
exactly the failure family a Python-hosted compiler with an ANTLR front end, HIR/MIR, LLVM codegen and an LLJIT
runtime must survive. Go's cache also demonstrates the pieces Cy has not built yet: trimming with a shared
marker file, cached test results with recorded environment/file access, stdout replay on hits, and a JSON
protocol for external cache backends.

## Repository snapshot

- Repository: https://github.com/golang/go. The upstream default branch is `main` on GitHub; this could not be
  verified locally because the checkout is a detached, sparse partial clone with no `origin/HEAD` symref.
- Reviewed ref: tag `go1.27.5`, commit `f5502b774a978526436e7e00b1ddcdd37467d183` (verified via `git rev-parse
  HEAD` and `git log -1`).
- Materialized locally:
  `src/cmd/go/internal/{cache,cacheprog,work,clean,base,cfg,test,modfetch,lockedfile,mmap,help}` plus root
  files. Everything else (notably `src/cmd/compile`, `src/cmd/go/alldocs.go`, `src/cmd/go/internal/run`) was
  read lazily through `git show HEAD:<path>` at the same commit; nothing else was inspected.
- Cache code organisation: `internal/cache/cache.go` holds `DiskCache` (entry format, Get/Put, executable
  entries, verify mode, GODEBUG switches, trim constants and `Trim`); `default.go` resolves GOCACHE and
  constructs the disk cache or an external `GOCACHEPROG` cache; `hash.go` has the salted hash, `Subkey` and
  `FileHash`; `cache/prog.go` is the external-cache client; `internal/cacheprog/cacheprog.go` holds the wire
  protocol types. `internal/work/` is the action graph and build driver: `action.go` (Action struct),
  `buildid.go` (build IDs, `toolID`, `useCache`, `updateBuildID`), `exec.go` (action execution plus
  `buildActionID`, `linkActionID`, `gccCompilerID`), `gc.go` (compiler invocation). `internal/test/test.go`
  implements test-result caching; `internal/clean/clean.go` implements `go clean
  -cache/-testcache/-modcache/-fuzzcache`; `internal/modfetch/cache.go` is the module download cache (studied as
  a contrast).

## Architecture and code map

1. Two-level design and on-disk layout. `ActionID` is "the hash of a complete description of a repeatable
   computation (command line, environment variables, input file contents, executable contents)"; `OutputID` is
   the hash of the output itself (`src/cmd/go/internal/cache/cache.go:28-34`). The `Cache` interface is
   Get/Put/Close/OutputFile/FuzzDir (`cache.go:36-76`). The disk cache creates 256 fan-out subdirectories
   `00`..`ff` at open (`cache.go:103-108`); entries are `<dir>/<first byte hex>/<hex id>-a` (action index) or
   `...-d` (output data) (`cache.go:117-119`). An index entry is one line `v1 <hex action id> <hex output id>
   <size padded to 20> <unixnano padded to 20>` (`cache.go:138-142`, written at `cache.go:483`). Outputs are
   content-addressed by SHA-256 computed in `put` (`cache.go:564-588`); `copyFile` reuses an existing output
   only after size and hash match, writes all but the last byte, verifies the hash, then commits the last byte
   so concurrent readers never see a wrong-sized file, and treats ETXTBSY as "already written by another
   process" (`cache.go:598-708`). Executables are stored inside a directory `<hex output>-d`, with `OutputFile`
   returning the single inner file (`cache.go:318-333`; `PutExecutable` at `cache.go:542-554`). `GetBytes`
   verifies the SHA-256 of returned data while `GetFile` only checks the size (`cache.go:263-294`). Multiple
   processes may share one cache directory on a local filesystem via OS file locks; a network filesystem is
   explicitly unsupported (`cache.go:84-94`). Default location: `os.UserCacheDir()` + `go-build`, i.e. the
   standard per-OS user cache directory; a non-empty `GOCACHE` overrides it and must be an absolute path or the
   literal `off` (`default.go:74-105`); the cache writes a README into the directory (`default.go:28-32`). Perm
   links:
   [cache.go#L28-L34](https://github.com/golang/go/blob/f5502b774a978526436e7e00b1ddcdd37467d183/src/cmd/go/internal/cache/cache.go#L28-L34),
   [cache.go#L335-L467](https://github.com/golang/go/blob/f5502b774a978526436e7e00b1ddcdd37467d183/src/cmd/go/internal/cache/cache.go#L335-L467).
2. Action ID computation. `cache.NewHash` seeds SHA-256 with `hashSalt`, the running go command's version string
   (`runtime.Version()`, GOEXPERIMENT suffix stripped), so different toolchain versions never share entries
   (`src/cmd/go/internal/cache/hash.go:24-46,82-92`). `cache.Subkey(parent, desc)` derives child keys from a
   parent action ID (`hash.go:62-78`); `cache.FileHash` is an unsalted SHA-256 of file content, memoized per
   process (`hash.go:140-183`). A compile action hashes, in `buildActionID`
   (`src/cmd/go/internal/work/exec.go:263-442`): the literal "compile"; directory context (`-trimpath`, module
   path@version, package dir unless under the work dir); module go version; `goos`/`goarch`; import path;
   debug/omit flags; cgo configuration (cgo tool ID, `CC` executable plus cpp/c/ld flags, the C compiler's tool
   ID, likewise CXX/FC); coverage mode; fuzz instrumentation; module build info; the compile tool ID plus forced
   and per-package `-gcflags`; asm flags when `.s` files exist; arch env (`GOARM`/`GOMIPS`/...); `GOEXPERIMENT`;
   four "magic" debug env vars (`GOCLOBBERDEADHASH`, `GOSSAFUNC`, `GOSSADIR`, `GOCOMPILEDEBUG`); then every
   input file's content hash (`exec.go:428-430`) and each dependency's content ID (`exec.go:431-439`). The link
   action hashes buildmode/goos/goarch, import path, GODEBUG default, trimpath, linker tool ID and flags, final
   `GOROOT`, `GO_EXTLINK_ENABLED`, and each dependency's content ID (`linkActionID` at `exec.go:1545-1586`,
   `printLinkerConfig` at `exec.go:1590-1631`). Tool IDs come from running each tool with `-V=full`, which
   prints the tool's own build ID; for release toolchains the version line is used instead so cross-compilation
   stays reproducible (`src/cmd/go/internal/work/buildid.go:115-184`). C compiler identity comes from `gcc -v
   -###` plus a content hash of the underlying compiler (`buildid.go:186-306`). Perm link:
   [exec.go#L263-L442](https://github.com/golang/go/blob/f5502b774a978526436e7e00b1ddcdd37467d183/src/cmd/go/internal/work/exec.go#L263-L442).
3. The mtime shortcut question. At this ref, build action IDs do NOT use an mtime/size shortcut: every source
   file is content-hashed on every run through `b.fileHash` → `cache.FileHash` (`buildid.go:388-395`,
   `hash.go:151-183`). A `hashFiles`/mtime-based helper in `cache/hash.go` as described by older writeups does
   not exist at go1.27.5 (verified by grep over the materialized tree). What does exist: (a) test-cache input
   hashing hashes opened files by stat only — "assume the mtime and size recorded in hashWriteStat above are
   good enough" — but rejects caching if a read file is younger than `modTimeCutoff = 2 * time.Second`, the
   guard against filesystem mtime precision losing a write (`src/cmd/go/internal/test/test.go:2090-2131`); (b)
   `gccCompilerID` caches the compiler's action ID together with stat descriptions of the compiler binaries and
   revalidates every stat before reuse, recomputing otherwise (`exec.go:2676-2780`); (c) mtimes inside the cache
   itself are used only as throttled "last used" marks for trimming, never for staleness (`cache.go:335-373`).
4. Staleness philosophy and hit behavior. Every run recomputes the action ID from inputs; output timestamps
   never feed the decision. Build IDs stamped into artifacts carry `actionID/contentID` (`buildid.go:26-98`);
   binaries carry the expanded form `actionID(binary)/actionID(main.a)/contentID(main.a)/contentID(binary)`
   (`buildid.go:76-86`), which lets the installed binary itself act as a one-element cache entry: if its
   embedded action-ID prefix matches the freshly computed link action ID, the link is skipped and the existing
   binary kept (`buildid.go:484-537`). For a hit on the action output, `a.built` becomes the cached file inside
   GOCACHE and `a.Target` is poisoned to "DO NOT USE - using cache" (`buildid.go:565-600`); an install action
   copies it to the requested output via `moveOrCopyFile` (`exec.go:1946-2043`), and for binaries installed in
   place the mtime is touched so users cannot infer cache internals (`exec.go:1972-2003`). Compiler/linker
   stdout is cached under subkeys and replayed on hits (`buildid.go:627-645,673-689`). On a miss the output is
   written back with its final content ID patched in (`updateBuildID`, `buildid.go:661-728`) and package
   archives are `Put` under the action ID (`buildid.go:736-755`). Executables are not cached by default — "they
   are not reused nearly as often as individual packages, and they're much larger" (`buildid.go:730-735`); only
   `go run` sets `CacheExecutable` (verified via `git show src/cmd/go/internal/run/run.go`, line 175), stored
   via `PutExecutable` (`buildid.go:756-773`). `-a` forces rebuild: `useCache` returns false without even
   consulting the cache and marks packages stale with reason "build -a flag in use" (`buildid.go:457-466`;
   behavior confirmed by `src/cmd/go/testdata/script/build_cache_compile.txt`, where the second `go build` runs
   no compiler but `go build -a` does). `GOCACHE=off` is fatal for anything that needs the cache ("build cache
   is required... as of Go 1.12", `default.go:41-43`) while non-building commands keep working
   (`src/cmd/go/testdata/script/build_cache_disabled.txt`). Debug switches: `GODEBUG=gocacheverify=1` (Get
   always misses; Put panics if a recomputed entry differs; `cache.go:144-155,183-192,479-491`), `gocachehash=1`
   (dump every hash input; `hash.go:19,84-120`), `gocachetest=1` (trace test-cache decisions;
   `cache.go:157-180`). `GOCACHEPROG` is a plain environment variable, not a GODEBUG
   (`src/cmd/go/internal/cfg/cfg.go:464`). Perm link:
   [buildid.go#L436-L625](https://github.com/golang/go/blob/f5502b774a978526436e7e00b1ddcdd37467d183/src/cmd/go/internal/work/buildid.go#L436-L625).
5. Trimming. Constants: `mtimeInterval = 1h`, `trimInterval = 24h`, `trimLimit = 5d`, with the note that a month
   of usage data showed "essentially all reuse of cached entries happened within 5 days" (issue 22990)
   (`cache.go:335-351`). `markUsed` touches the entry file's mtime at most once per hour, keeping mtime ≈ last
   use without inode churn (`cache.go:353-373`). `Trim` runs at cache `Close` (`cache.go:375`); it consults
   `dir/trim.txt` (last-trim unix seconds) and skips if trimmed less than 24h ago; it writes the new timestamp
   under an exclusive file lock *before* deleting anything to keep concurrent go commands from trimming
   simultaneously, then deletes every `*-a`/`*-d` entry (executable directories via RemoveAll) whose mtime is
   older than `now - trimLimit - mtimeInterval`, scanning all 256 subdirectories (`cache.go:377-467`). Fuzz
   corpus data in `dir/fuzz` is exempt from Trim and `go clean -cache` (`cache.go:710-720`). `go clean -cache`
   removes the 256 subdirectories plus `log.txt` but keeps the top directory
   (`src/cmd/go/internal/clean/clean.go:159-184`); `go clean -testcache` deletes nothing but writes
   `testexpire.txt`, and cached test results older than that timestamp are ignored (`clean.go:186-217`,
   `test.go:857-866,1979-1984`; confirmed by `src/cmd/go/testdata/script/clean_testcache.txt`).
6. Test-result caching. Only package-list-mode `go test` results are cached, and only when every command-line
   flag is in a documented cacheable set (`-benchtime -coverprofile -cpu -failfast -fullpath -list -outputdir
   -parallel -run -short -skip -timeout -v`); any other flag or argument disables caching, which is why
   `-count=1` is the idiomatic off switch (`test.go:120-140` docs; enforcement at `test.go:1841-1879`). Caching
   is also disabled in local-directory mode (bare `go test`) and for packages outside any module/GOPATH/GOROOT
   root (`test.go:1795-1812`). Lookup is two-level (`test.go:1882-1935`): id1 hashes the *linker inputs* (so a
   hit skips even the link) and id2 hashes the actual test binary; under each, a stored test log (magic `# test
   log\n`, produced by the test binary itself) lists the env vars read and files opened/stat'd/chdir'd last run,
   and `computeTestInputsID` hashes the *current* values of those env vars and the stats/contents of those files
   into `testInputsID`; the result lives at `Subkey(testID, "inputs:<hex>")` (`test.go:2012-2155`). Files
   outside the package root are not rechecked (`test.go:2051-2062`). On a hit the previous `ok <pkg>\t` line is
   reprinted with the elapsed time replaced by `(cached)` (`test.go:2001-2008`); cover profiles are cached per
   `(testID, testInputsID, covMeta)` so `-coverpkg` invalidates when covered packages change
   (`test.go:1814-1839,1944-1967,2157-2166`; confirmed by
   `src/cmd/go/testdata/script/test_cache_coverpkg_no_profile.txt`). Results are stored with `PutNoVerify`
   because stdout contains timings (`test.go:2199-2225`, `cache.go:556-562`). Documented limitation: tests that
   read files or consult env only match if those inputs are unchanged (`test.go:135-138`); inputs the test never
   reports (network, time, randomness) are invisible to the mechanism. Perm link:
   [test.go#L1794-L2010](https://github.com/golang/go/blob/f5502b774a978526436e7e00b1ddcdd37467d183/src/cmd/go/internal/test/test.go#L1794-L2010).
7. External cache protocol. Setting `GOCACHEPROG=<cmd> [args...]` routes the whole cache through a child process
   speaking newline-delimited JSON on stdin/stdout, with stderr inherited
   (`src/cmd/go/internal/cache/prog.go:27-64`, `src/cmd/go/internal/cacheprog/cacheprog.go:5-19`). The child
   must immediately send a Response with `KnownCommands` (capability negotiation is the versioning mechanism);
   supported commands are `put`, `get`, `close` (`cacheprog.go:26-59`; negotiation at `prog.go:118-146`).
   Requests carry ID, command, ActionID, OutputID and a base64-encoded body line for puts
   (`cacheprog.go:61-128`; framing at `prog.go:225-258`). The go command still computes OutputID locally as
   SHA-256 before sending (`prog.go:311-326`); get hits must return `DiskPath` of a local file that stays alive
   until close (`prog.go:260-297`); a get-less child may be write-only and a put-less child read-only
   (`prog.go:261-270,328-331`). The disk cache always exists alongside and keeps serving `FuzzDir`
   (`prog.go:43-49,371-375`); wiring is at `default.go:57-59`.
8. Does cmd/compile do anything incremental? From the cmd/go side, no: the compile tool is invoked once per
   package and produces the whole archive (`-pack`, `src/cmd/go/internal/work/gc.go:56-65,154-156`) or an object
   file; the cache unit is the whole-package archive including export data. The only intra-package parallelism
   is the compiler's own concurrent backend via `-c=N` (`gc.go:129-134`), which is parallelism, not incremental
   reuse. Nothing in the materialized tree or the alldocs text claims function- or declaration-level incremental
   compilation; caching granularity is the package, and separately the link — consistent with the commentary
   that even executables are not cached by default (`buildid.go:730-735`).
9. Module download cache, as a contrast. `GOMODCACHE` holds `cache/download/<escaped
   path>/@v/<version>.{info,mod,zip,ziphash}` plus extracted source trees at `<escaped path>@<version>`
   (`src/cmd/go/internal/modfetch/cache.go:37-120`), guarded by `.partial` markers during extraction. Keys are
   module path@version, not content hashes; it stores input material, never compile output, and is only removed
   explicitly via `go clean -modcache` (`clean.go:219-240`) — no automatic trimming. Cy's analogue is closer to
   "sources are re-hashed into build cache keys", so this cache mainly teaches what must NOT be conflated with a
   build cache.

Official user-facing text: the `# Build and test caching` section of `src/cmd/go/alldocs.go:2358-2406` states
the default go-build location, concurrency safety, periodic trimming ("The go command periodically deletes
cached data that has not been used recently"), that explicit cleaning should not be necessary because the cache
"correctly accounts for changes to Go source files, compilers, compiler options", the known blind spot "the
build cache does not detect changes to C libraries imported with cgo" (use `-a`), the three GODEBUG switches,
and `GOCACHEPROG`. `GOCACHE`/`GOCACHEPROG` env descriptions are at `alldocs.go:2438-2444`; the `-a` flag ("force
rebuilding of packages that are already up-to-date") at `alldocs.go:114-115`. The docs nowhere promise a
specific trim interval; the 1h/24h/5d constants live only in the source.

## Patterns worth reusing

- Recompute the cache key from a complete input description on every run; never key on output timestamps or
  input mtimes. Salt the hash with the compiler version (and Cy's ANTLR grammar version) so toolchain changes
  cannot cross-contaminate.
- Separate action ID (key) from output ID (content address): the index entry (action → output hash, size, time)
  stays tiny and rewritable while payloads are deduplicated by content and shared across action IDs.
- Derive sub-keys from a parent action ID (`Subkey`) for auxiliary artifacts such as compiler stdout, so
  auxiliary data inherits the same invalidation discipline.
- Embed an `actionID/contentID` stamp in produced artifacts so an installed target serves as a one-element cache
  entry, and feed content IDs (not action IDs) of inputs into downstream keys so self-hosting/bootstrapping
  converges.
- Write-then-verify commit protocol for payloads (write all but the last byte, hash-check, commit last byte)
  with tolerant handling of concurrent writers, so many processes share one cache directory without locking
  payloads; file locks only for the small index and marker files.
- Throttled mtime touch as an approximate "last used" clock (once per hour max), a marker file (`trim.txt`)
  written under lock before deleting, retention tuned from measured reuse (5 days), cutoff padded by the touch
  interval.
- Two-level test-result lookup keyed first by link inputs (skip the link on a hit) and second by the linked
  binary, with a run-generated log of env/file access re-hashed against the live environment on the next run;
  untracked inputs (files outside the root) are simply not rechecked, and results containing timestamps bypass
  verify mode.
- Capability-negotiated JSON subprocess protocol for external cache backends; the host keeps owning key and
  output-hash computation, the backend only stores blobs it can expose as local paths.
- Verify mode (`gocacheverify`) and hash-input tracing (`gocachehash`) as built-in oracles for cache correctness
  — cheap to copy into any cache implementation.

## Reuse and integration assessment

- Verified observations: all statements above were read at the pinned commit in the listed files, cross-checked
  against the cited `testdata/script/*.txt` cases. Key mechanics: entry line format (`cache.go:138-142`), trim
  constants (`cache.go:347-351`), action ID inputs (`exec.go:263-442`), `-a` handling (`buildid.go:457-466`),
  hit path (`buildid.go:565-600`, copy via `exec.go:2041`), test cache rules (`test.go:120-140,1841-1879`).
- Inference about applicability to Cy: Cy can adopt the action-ID/output-ID split directly — a module cache key
  = salt(Cy version, ANTLR grammar version, target triple, codegen options, HIR/MIR producer version, module
  source content hash, resolved dependency content IDs), with outputs (MIR, LLVM IR/bitcode, objects)
  content-addressed. The salted-hash and Subkey patterns map cleanly onto Python `hashlib`; the trimming policy
  (marker file + measured retention) is directly portable. The test-result cache shows how Cy could cache test
  runs, but its soundness leans on the runtime cooperative test log, which Cy would have to build into its own
  test runner. The `GOCACHEPROG` protocol is a good template if Cy ever wants a remote/shared cache backend.
- Decision: architecture study only, no code reuse. Reasons: Go is a statically compiled, self-hosted toolchain
  whose artifact formats (Go archives, build IDs embedded in binaries) have no counterpart in Cy's
  Python-hosted, LLVM-based pipeline; the on-disk layout and wire protocol would be dead weight unless Cy
  deliberately reimplements them; and Cy's ANTLR/HIR/MIR pipeline needs different input fingerprinting (grammar
  version, generated-parser version). The value extracted is the invariants and failure-mode analysis, not
  source.

## License and security notes

- License: BSD-3-Clause (verified from the `LICENSE` file in the checkout, "Copyright 2009 The Go Authors").
  Permissive; redistribution and use permitted with the license text retained.
- Security posture worth copying *and* respecting: the cache directory is per-user and its contents are trusted
  as if produced by the user themselves; `GetFile` validates only the entry size, and only `GetBytes`
  re-verifies SHA-256, so a corrupted or tampered payload read via `GetFile` would be used unchecked.
  Multi-process sharing is guaranteed only on a local filesystem, explicitly not on network filesystems
  (`cache.go:84-94`). Enabling `GOCACHEPROG` executes an arbitrary user-configured command and trusts its
  `DiskPath` responses. The cache never detects changes to C libraries used via cgo (`alldocs.go:2370-2377`) — a
  reminder that out-of-model inputs must be hashed or documented as blind spots in Cy too.

## Reading log

### 2026-12-19 — targeted read of the build cache

- Ref: `go1.27.5` at `f5502b774a978526436e7e00b1ddcdd37467d183`, sparse checkout at
  `docs/references/projects/golang-go`, plus `git show HEAD:<path>` for `src/cmd/go/alldocs.go`,
  `src/cmd/go/internal/run/run.go` (grep only), and
  `src/cmd/go/testdata/script/{build_cache_compile,build_cache_disabled,build_cache_output,build_cache_trimpath,clean_testcache,test_cache_coverpkg_no_profile}.txt`.
- Files read in full or in relevant part: `internal/cache/cache.go`, `default.go`, `hash.go`, `prog.go`;
  `internal/cacheprog/cacheprog.go`; `internal/work/buildid.go`, `exec.go` (action ID computation, install,
  `gccCompilerID`), `gc.go` (compiler invocation), `action.go` (Action fields), `build.go` (docs header);
  `internal/test/test.go` (cache sections); `internal/clean/clean.go`; `internal/modfetch/cache.go` (header +
  layout functions); `internal/cfg/cfg.go` (GOCACHEPROG line).
- Confirmed facts: action/output ID split and entry format; salted hashing; full input list of
  `buildActionID`/`linkActionID`; absence of any mtime shortcut in build action IDs at this ref; `-a` bypasses
  cache lookup; hit path uses the cached file in place and copies for install; executables cached only for `go
  run`; trim constants 1h/24h/5d with the `trim.txt` marker; `go clean -cache/-testcache` mechanics; test cache
  flag allowlist, two-level lookup, testlog inputs, 2-second too-new guard, `(cached)` rewrite; GOCACHEPROG
  protocol and capability negotiation; mod download cache layout; alldocs statements including the cgo blind
  spot.
- Uninspected areas: `src/cmd/compile`, `src/cmd/link`, `src/internal/buildid` (FindAndHash details),
  `testing/internal/testdeps` (testlog producer), `internal/load` staleness computation,
  `internal/lockedfile`/`internal/mmap` implementations, `cache_test.go`, the fuzz cache consumer,
  Windows/network filesystem edge cases, and the full modfetch download/verify pipeline. This is a targeted
  read, not a complete source review.
- Decision impact: supports the "architecture study only, no code reuse" decision and gives Cy a concrete
  checklist (key salt, index/payload split, trim marker, verify mode) for the module-level cache design.

### 2026-12-19 — citation spot-check

- A second reader re-read these citations in the local checkout at the same ref and found each as
  stated: `cache.go:28-34` (ActionID/OutputID), `cache.go:335-351` (trim constants),
  `buildid.go:389-395` (`fileHash` → `cache.FileHash`; `cache/hash.go` has no `hashFiles`),
  `buildid.go:457-466` (`-a`), `buildid.go:565-600` and `:728-736` (hit path; executables cached
  only on request), `exec.go:264-442` (`buildActionID` with file hashes and dependency content
  IDs), `cfg.go:464` (`GOCACHEPROG`), `clean.go:186-217` (`testexpire.txt`), `test.go:2090`
  (`modTimeCutoff`), and `run/run.go:175` through `git show`.
- Correction of detail only: `buildActionID` starts at `exec.go:264`, not 263. No claim about
  behavior needed correction.

## Next reading targets

- `src/internal/buildid` — how build IDs are located and patched in binaries (informs any Cy artifact stamping
  scheme).
- `testing/internal/testdeps/deps.go` — how the testlog is produced by the running test binary (the piece that
  makes test-result caching sound).
- `src/cmd/go/internal/load` — how `p.Stale`/`StaleReason` are computed for `go list`.
- `src/cmd/compile/internal/` — whether export data or IR offers any finer reuse granularity than the package
  archive (only inferred so far from cmd/go).
- `internal/lockedfile` and `internal/mmap` — the concurrency primitives under the index files.
- Real-world `GOCACHEPROG` implementations (e.g. Tailscale's or GoCloud's prog cache) as prior art if Cy wants a
  backend protocol.

## Primary sources

- `src/cmd/go/internal/cache/cache.go`, `default.go`, `hash.go`, `prog.go` at
  `f5502b774a978526436e7e00b1ddcdd37467d183`
- `src/cmd/go/internal/cacheprog/cacheprog.go` (same ref)
- `src/cmd/go/internal/work/buildid.go`, `exec.go`, `gc.go`, `action.go` (same ref)
- `src/cmd/go/internal/test/test.go` (same ref)
- `src/cmd/go/internal/clean/clean.go`, `internal/modfetch/cache.go`, `internal/cfg/cfg.go` (same ref)
- `src/cmd/go/alldocs.go` (same ref, via `git show`)
- `src/cmd/go/testdata/script/build_cache_*.txt`, `clean_testcache.txt`, `test_cache_coverpkg_no_profile.txt`
  (same ref, via `git show`)
