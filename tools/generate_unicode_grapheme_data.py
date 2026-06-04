"""Generate codegen Unicode grapheme property tables from local UCD files.

The script intentionally works offline: download Unicode data files separately,
then pass their local paths to this tool.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable, Sequence

Range = tuple[int, int]
NamedRange = tuple[int, int, str]


EXTEND_GCB_PROPERTIES = frozenset({"Extend", "SpacingMark"})
PREPEND_GCB_PROPERTIES = frozenset({"Prepend"})
EMOJI_EXTEND_PROPERTIES = frozenset({"Emoji_Modifier"})
EXTENDED_PICTOGRAPHIC_PROPERTIES = frozenset({"Extended_Pictographic"})


def parse_property_ranges(text: str, wanted_properties: Iterable[str]) -> dict[str, list[Range]]:
    wanted = set(wanted_properties)
    ranges: dict[str, list[Range]] = {prop: [] for prop in wanted}
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ";" not in line:
            continue
        code_range, prop = (part.strip() for part in line.split(";", 1))
        if prop not in wanted:
            continue
        ranges.setdefault(prop, []).append(_parse_codepoint_range(code_range))
    return ranges


def _parse_codepoint_range(text: str) -> Range:
    if ".." in text:
        low_text, high_text = text.split("..", 1)
    else:
        low_text = high_text = text
    low = int(low_text, 16)
    high = int(high_text, 16)
    if high < low:
        raise ValueError(f"Invalid descending Unicode range: {text}")
    return low, high


def merge_ranges(ranges: Iterable[Range]) -> list[Range]:
    merged: list[Range] = []
    for low, high in sorted(ranges):
        if not merged or low > merged[-1][1] + 1:
            merged.append((low, high))
            continue
        prev_low, prev_high = merged[-1]
        merged[-1] = (prev_low, max(prev_high, high))
    return merged


def collect_grapheme_tables(grapheme_break_property_text: str, emoji_data_text: str) -> dict[str, list[Range]]:
    gcb = parse_property_ranges(
        grapheme_break_property_text,
        EXTEND_GCB_PROPERTIES | PREPEND_GCB_PROPERTIES,
    )
    emoji = parse_property_ranges(
        emoji_data_text,
        EMOJI_EXTEND_PROPERTIES | EXTENDED_PICTOGRAPHIC_PROPERTIES,
    )

    extend_ranges = []
    for prop in EXTEND_GCB_PROPERTIES:
        extend_ranges.extend(gcb.get(prop, ()))
    for prop in EMOJI_EXTEND_PROPERTIES:
        extend_ranges.extend(emoji.get(prop, ()))

    prepend_ranges = []
    for prop in PREPEND_GCB_PROPERTIES:
        prepend_ranges.extend(gcb.get(prop, ()))

    extended_pictographic_ranges = []
    for prop in EXTENDED_PICTOGRAPHIC_PROPERTIES:
        extended_pictographic_ranges.extend(emoji.get(prop, ()))

    return {
        "GRAPHEME_EXTEND_RANGES": merge_ranges(extend_ranges),
        "GRAPHEME_PREPEND_RANGES": merge_ranges(prepend_ranges),
        "EXTENDED_PICTOGRAPHIC_RANGES": merge_ranges(extended_pictographic_ranges),
    }


def named_ranges(ranges: Sequence[Range], prefix: str) -> list[NamedRange]:
    return [(low, high, _range_label(prefix, low, high)) for low, high in ranges]


def _range_label(prefix: str, low: int, high: int) -> str:
    if low == high:
        return f"{prefix}_{low:04x}"
    return f"{prefix}_{low:04x}_{high:04x}"


def format_python_module(tables: dict[str, list[Range]]) -> str:
    parts = [
        '"""Generated Unicode property ranges used by first-stage grapheme segmentation."""',
        "",
        "from __future__ import annotations",
        "",
        "",
    ]
    for const_name, prefix in (
        ("GRAPHEME_EXTEND_RANGES", "grapheme_extend"),
        ("GRAPHEME_PREPEND_RANGES", "grapheme_prepend"),
        ("EXTENDED_PICTOGRAPHIC_RANGES", "extended_pictographic"),
    ):
        parts.append(_format_constant(const_name, named_ranges(tables.get(const_name, []), prefix)))
        parts.append("")
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def _format_constant(name: str, ranges: Sequence[NamedRange]) -> str:
    lines = [f"{name} = ("]
    for low, high, label in ranges:
        lines.append(f'    (0x{low:04X}, 0x{high:04X}, "{label}"),')
    lines.append(")")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grapheme-break-property", required=True, type=Path)
    parser.add_argument("--emoji-data", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--check", action="store_true", help="fail if output differs instead of rewriting it")
    args = parser.parse_args(argv)

    module_text = format_python_module(
        collect_grapheme_tables(
            args.grapheme_break_property.read_text(),
            args.emoji_data.read_text(),
        )
    )

    if args.check:
        existing = args.output.read_text() if args.output.exists() else None
        if existing != module_text:
            raise SystemExit(f"{args.output} is out of date")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(module_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
