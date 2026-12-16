"""Build the Cy standard library `.cylib` archive and `.cyi` interface stub.

Generates `stdlib/unicode_tables.cy` from `cyc/codegen/unicode_grapheme_data.py`
as stateless balanced binary-search predicates, assembles the standard library
modules (`slice`, `unicode_tables`, `str`) into a self-contained `std` module,
and packages `stdlib/std.cylib` + read-only `stdlib/std.cyi` using bootstrap
(`--no-std`) mode.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from collections.abc import Sequence
from typing import Final

from cyc.codegen.unicode_grapheme_data import (
    EXTENDED_PICTOGRAPHIC_RANGES,
    GRAPHEME_CONTROL_RANGES,
    GRAPHEME_CR_RANGES,
    GRAPHEME_EXTEND_RANGES,
    GRAPHEME_HANGUL_L_RANGES,
    GRAPHEME_HANGUL_T_RANGES,
    GRAPHEME_HANGUL_V_RANGES,
    GRAPHEME_INCB_CONSONANT_RANGES,
    GRAPHEME_INCB_EXTEND_RANGES,
    GRAPHEME_INCB_LINKER_RANGES,
    GRAPHEME_LF_RANGES,
    GRAPHEME_PREPEND_RANGES,
    GRAPHEME_REGIONAL_INDICATOR_RANGES,
    GRAPHEME_ZWJ_RANGES,
)
from cyc.cylib.builder import CylibBuilder, CylibBuildRequest, CylibBuildResult
from cyc.cylib.manifest import Linkage

__all__: list[str] = [
    "STDLIB_DIR",
    "STD_CYI_PATH",
    "STD_CYLIB_PATH",
    "assemble_std_source",
    "build_stdlib",
    "main",
    "render_unicode_tables_cy",
    "write_unicode_tables_cy",
]

PROJECT_ROOT: Final[str] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STDLIB_DIR: Final[str] = os.path.join(PROJECT_ROOT, "stdlib")
STD_CYLIB_PATH: Final[str] = os.path.join(STDLIB_DIR, "std.cylib")
STD_CYI_PATH: Final[str] = os.path.join(STDLIB_DIR, "std.cyi")

_LEAF_MAX_RANGES: Final[int] = 4
_PARTITION_MAX_RANGES: Final[int] = 32
_INTERNAL_STDLIB_IMPORT_RE: Final[re.Pattern[str]] = re.compile(
    r"^from\s+(?:unicode_tables|raw_containers|iterators|slice|str|list|dict|set)\s+"
    + r"import\s+(?:\([^)]*\)|[^\n]+)\n?",
    re.MULTILINE,
)

_RangeEntry = tuple[int, int]
_UNICODE_TABLE_SPECS: Final[tuple[tuple[str, tuple[tuple[int, int, str], ...]], ...]] = (
    ("_std_unicode_is_cr", GRAPHEME_CR_RANGES),
    ("_std_unicode_is_lf", GRAPHEME_LF_RANGES),
    ("_std_unicode_is_control", GRAPHEME_CONTROL_RANGES),
    ("_std_unicode_is_extend", GRAPHEME_EXTEND_RANGES),
    ("_std_unicode_is_prepend", GRAPHEME_PREPEND_RANGES),
    ("_std_unicode_is_ri", GRAPHEME_REGIONAL_INDICATOR_RANGES),
    ("_std_unicode_is_hangul_l", GRAPHEME_HANGUL_L_RANGES),
    ("_std_unicode_is_hangul_v", GRAPHEME_HANGUL_V_RANGES),
    ("_std_unicode_is_hangul_t", GRAPHEME_HANGUL_T_RANGES),
    ("_std_unicode_is_zwj", GRAPHEME_ZWJ_RANGES),
    ("_std_unicode_is_ep", EXTENDED_PICTOGRAPHIC_RANGES),
    ("_std_unicode_is_incb_consonant", GRAPHEME_INCB_CONSONANT_RANGES),
    ("_std_unicode_is_incb_extend", GRAPHEME_INCB_EXTEND_RANGES),
    ("_std_unicode_is_incb_linker", GRAPHEME_INCB_LINKER_RANGES),
)


def _normalize_ranges(ranges: Sequence[tuple[int, int, str]]) -> tuple[_RangeEntry, ...]:
    """Sort and coalesce adjacent or overlapping inclusive Unicode codepoint ranges."""

    sorted_pairs = sorted((low, high) for low, high, _label in ranges)
    merged: list[_RangeEntry] = []
    for low, high in sorted_pairs:
        if merged and low <= merged[-1][1] + 1:
            prev_low, prev_high = merged[-1]
            merged[-1] = (prev_low, max(prev_high, high))
        else:
            merged.append((low, high))
    return tuple(merged)


def _format_range_check(low: int, high: int) -> str:
    """Render one inclusive codepoint membership test."""

    if low == high:
        return f"cp == 0x{low:04X}"
    return f"(cp >= 0x{low:04X} and cp <= 0x{high:04X})"


def _emit_binary_search_lines(
    ranges: Sequence[_RangeEntry],
    indent: int,
) -> list[str]:
    """Emit balanced binary-search Cy statements for a small sorted range slice."""

    prefix = " " * indent
    if not ranges:
        return [f"{prefix}return False"]
    if len(ranges) <= _LEAF_MAX_RANGES:
        checks = " or ".join(_format_range_check(low, high) for low, high in ranges)
        return [f"{prefix}return {checks}"]
    mid = len(ranges) // 2
    pivot = ranges[mid][0]
    left_lines = _emit_binary_search_lines(ranges[:mid], indent + 4)
    right_lines = _emit_binary_search_lines(ranges[mid:], indent)
    return [f"{prefix}if cp < 0x{pivot:04X}:", *left_lines, *right_lines]


def _emit_predicate_functions(name: str, ranges: Sequence[_RangeEntry]) -> list[str]:
    """Emit one stateless predicate function (plus partitioned helpers for large tables)."""

    if len(ranges) <= _PARTITION_MAX_RANGES:
        body = _emit_binary_search_lines(ranges, indent=4)
        return [f"def {name}(cp: int64) -> bool:", *body]

    chunks: list[tuple[int, str, Sequence[_RangeEntry]]] = []
    for idx in range(0, len(ranges), _PARTITION_MAX_RANGES):
        chunk = ranges[idx : idx + _PARTITION_MAX_RANGES]
        helper_name = f"{name}_p{idx // _PARTITION_MAX_RANGES}"
        chunks.append((chunk[0][0], helper_name, chunk))

    lines: list[str] = []
    for _start, helper_name, chunk in chunks:
        lines.append(f"def {helper_name}(cp: int64) -> bool:")
        lines.extend(_emit_binary_search_lines(chunk, indent=4))
        lines.append("")
        lines.append("")

    def emit_dispatch(part_chunks: Sequence[tuple[int, str, Sequence[_RangeEntry]]], indent: int) -> list[str]:
        prefix = " " * indent
        if len(part_chunks) == 1:
            return [f"{prefix}return {part_chunks[0][1]}(cp)"]
        mid = len(part_chunks) // 2
        pivot = part_chunks[mid][0]
        left = emit_dispatch(part_chunks[:mid], indent + 4)
        right = emit_dispatch(part_chunks[mid:], indent)
        return [f"{prefix}if cp < 0x{pivot:04X}:", *left, *right]

    lines.append(f"def {name}(cp: int64) -> bool:")
    lines.extend(emit_dispatch(chunks, indent=4))
    return lines


def render_unicode_tables_cy() -> str:
    """Render deterministic Cy source for all UAX #29 and UCD InCB property tables."""

    header = [
        "# Generated from cyc/codegen/unicode_grapheme_data.py by tools/build_stdlib.py.",
        "# Do not hand-edit; regenerate with `python tools/build_stdlib.py`.",
        "",
    ]
    blocks: list[str] = []
    for func_name, raw_ranges in _UNICODE_TABLE_SPECS:
        normalized = _normalize_ranges(raw_ranges)
        blocks.append("\n".join(_emit_predicate_functions(func_name, normalized)))
    return "\n".join(header) + "\n\n\n".join(blocks) + "\n"


def write_unicode_tables_cy(path: str | None = None) -> str:
    """Write `stdlib/unicode_tables.cy` if content changed and return its path."""

    target = os.path.abspath(path or os.path.join(STDLIB_DIR, "unicode_tables.cy"))
    rendered = render_unicode_tables_cy()
    existing: str | None = None
    if os.path.isfile(target):
        with open(target, encoding="utf-8") as handle:
            existing = handle.read()
    if existing != rendered:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            _ = handle.write(rendered)
    return target


def assemble_std_source(stdlib_dir: str | None = None) -> str:
    """Assemble all stdlib `.cy` source files into one self-contained `std` module."""

    root = os.path.abspath(stdlib_dir or STDLIB_DIR)
    module_files = (
        "slice.cy",
        "unicode_tables.cy",
        "str.cy",
        "raw_containers.cy",
        "iterators.cy",
        "list.cy",
        "dict.cy",
        "set.cy",
    )
    sections: list[str] = []
    for filename in module_files:
        path = os.path.join(root, filename)
        with open(path, encoding="utf-8") as handle:
            raw_source = handle.read()
        cleaned = _INTERNAL_STDLIB_IMPORT_RE.sub("", raw_source).strip()
        sections.append(cleaned)

    return (
        "# Assembled Cy standard library module (`std`).\n\n"
        + "\n\n\n".join(sections)
        + "\n"
    )


def build_stdlib(
    *,
    stdlib_dir: str | None = None,
    output_path: str | None = None,
    opt_level: int = 2,
    regenerate_unicode_tables: bool = True,
) -> CylibBuildResult:
    """Build `stdlib/std.cylib` and read-only `stdlib/std.cyi` in bootstrap mode."""

    root = os.path.abspath(stdlib_dir or STDLIB_DIR)
    if regenerate_unicode_tables:
        _ = write_unicode_tables_cy(os.path.join(root, "unicode_tables.cy"))
    assembled = assemble_std_source(root)
    target_cylib = os.path.abspath(output_path or os.path.join(root, "std.cylib"))

    with tempfile.TemporaryDirectory(prefix=".cy-build-stdlib-") as workdir:
        std_source = os.path.join(workdir, "std.cy")
        with open(std_source, "w", encoding="utf-8") as handle:
            _ = handle.write(assembled)
        request = CylibBuildRequest(
            source_path=std_source,
            output_path=target_cylib,
            linkage=Linkage.STATIC,
            opt_level=opt_level,
            emit_cyi=True,
            load_std_prelude=False,
            prune_private_template_functions=True,
        )
        return CylibBuilder().build(request)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for generating `stdlib/unicode_tables.cy` and `stdlib/std.cylib`."""

    parser = argparse.ArgumentParser(description="Build Cy standard library std.cylib and std.cyi.")
    _ = parser.add_argument(
        "--output",
        default=STD_CYLIB_PATH,
        help="Destination path for std.cylib (default: stdlib/std.cylib).",
    )
    _ = parser.add_argument(
        "--opt-level",
        type=int,
        default=2,
        choices=(0, 1, 2, 3),
        help="LLVM optimization level for std.cylib (default: 2).",
    )
    _ = parser.add_argument(
        "--check-tables",
        action="store_true",
        help="Check that stdlib/unicode_tables.cy matches unicode_grapheme_data.py without building.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.check_tables:
        table_path = os.path.join(STDLIB_DIR, "unicode_tables.cy")
        expected = render_unicode_tables_cy()
        if not os.path.isfile(table_path):
            print(f"missing {table_path}", file=sys.stderr)
            return 1
        with open(table_path, encoding="utf-8") as handle:
            actual = handle.read()
        if actual != expected:
            print(f"{table_path} is out of date; run tools/build_stdlib.py", file=sys.stderr)
            return 1
        print(f"{table_path}: up to date")
        return 0

    result = build_stdlib(output_path=args.output, opt_level=args.opt_level)
    print(f"Built {result.cylib_path}")
    if result.cyi_path is not None:
        print(f"Wrote {result.cyi_path}")
    print(f"Fingerprint: {result.archive.fingerprint}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
