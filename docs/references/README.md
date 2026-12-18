# External References

Reading records of third-party compilers that were studied for a concrete Cy decision. Each record
covers one repository at an exact commit: it maps the source areas that were actually inspected,
lists patterns worth reusing, and states the reuse decision. The records are architecture studies;
no third-party code is copied into Cy. Only this `README.md` may be a non-record document in this
directory: tooling treats every other `*.md` here as a reference record.

| Record | Subject | Reviewed ref | Informs | Decision |
|---|---|---|---|---|
| [golang-go.md](golang-go.md) | Go build cache: action/output IDs, trimming, test-result cache, `GOCACHEPROG` | `go1.27.5` | Build driver, cache keys, cache trimming | Study only |
| [nim-lang-nim.md](nim-lang-nim.md) | Nim: the `nim r` build-state skip, C-level caching, NIF incremental compilation | `v2.4.4` | `run` command reuse, invalidation keys | Study only |
| [rust-lang-rust.md](rust-lang-rust.md) | rustc incremental compilation: dependency graph, red/green revalidation, session directories | `1.100.1` | Module-level cache with dependency tracking | Study only |
| [ziglang-zig.md](ziglang-zig.md) | Zig: hash manifests, the stat shortcut, `CacheMode`, the per-file ZIR cache | `0.15.2` | Manifest design, directory layout, locking | Study only |

The comparison of these four designs against Cy's own cost model, and what Cy adopts from each,
is in [`../research/compile-caching-survey.md`](../research/compile-caching-survey.md).

## Record format

A record is named `<owner>-<repository>.md` in lowercase and starts with frontmatter fields
`name` (equal to the file stem), `description`, `repository`, `license`, `reviewed_at`,
`reviewed_ref`, and `review_status` (`initial`, `targeted`, or `deep`). The body keeps these
level-two sections exactly once and in this order:

1. Why this project matters
2. Repository snapshot
3. Architecture and code map
4. Patterns worth reusing
5. Reuse and integration assessment
6. License and security notes
7. Reading log
8. Next reading targets
9. Primary sources

Every claim about the external source links to the file and lines at the reviewed commit. A
later reading appends a dated entry to the reading log instead of rewriting history.

## Source cache

`projects/` holds shallow, sparse checkouts of the reviewed repositories at the recorded commits.
It is a local reading cache only: it is listed in `.gitignore`, is never committed, and is not an
application dependency. To read a file that a sparse checkout did not materialize, fetch that
single blob with `git -C projects/<name> show HEAD:<path>`; do not grep a tree-ish there, because
a blob-filtered clone would download the whole repository.
