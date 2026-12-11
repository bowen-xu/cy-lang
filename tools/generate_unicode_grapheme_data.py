"""Generate codegen Unicode grapheme property tables from local UCD files.

The script intentionally works offline: download Unicode data files separately,
then pass their local paths to this tool.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

__all__: list[str] = [
    "CONTROL_GCB_PROPERTIES",
    "CR_GCB_PROPERTIES",
    "EMOJI_EXTEND_PROPERTIES",
    "EXTENDED_PICTOGRAPHIC_PROPERTIES",
    "EXTEND_GCB_PROPERTIES",
    "HANGUL_L_GCB_PROPERTIES",
    "HANGUL_T_GCB_PROPERTIES",
    "HANGUL_V_GCB_PROPERTIES",
    "INCB_PROPERTIES",
    "LF_GCB_PROPERTIES",
    "PREPEND_GCB_PROPERTIES",
    "REGIONAL_INDICATOR_GCB_PROPERTIES",
    "ZWJ_GCB_PROPERTIES",
    "GraphemeBreakTestCase",
    "NamedRange",
    "Range",
    "collect_grapheme_tables",
    "format_python_module",
    "grapheme_cluster_count",
    "main",
    "merge_ranges",
    "named_ranges",
    "parse_grapheme_break_tests",
    "parse_property_ranges",
    "validate_grapheme_break_tests",
]

Range = tuple[int, int]
NamedRange = tuple[int, int, str]


CR_GCB_PROPERTIES = frozenset({"CR"})
LF_GCB_PROPERTIES = frozenset({"LF"})
CONTROL_GCB_PROPERTIES = frozenset({"Control"})
EXTEND_GCB_PROPERTIES = frozenset({"Extend", "SpacingMark"})
PREPEND_GCB_PROPERTIES = frozenset({"Prepend"})
REGIONAL_INDICATOR_GCB_PROPERTIES = frozenset({"Regional_Indicator"})
HANGUL_L_GCB_PROPERTIES = frozenset({"L"})
HANGUL_V_GCB_PROPERTIES = frozenset({"V"})
HANGUL_T_GCB_PROPERTIES = frozenset({"T"})
ZWJ_GCB_PROPERTIES = frozenset({"ZWJ"})
INCB_PROPERTIES = frozenset({"InCB; Consonant", "InCB; Extend", "InCB; Linker"})
EMOJI_EXTEND_PROPERTIES = frozenset({"Emoji_Modifier"})
EXTENDED_PICTOGRAPHIC_PROPERTIES = frozenset({"Extended_Pictographic"})


@dataclass(frozen=True)
class GraphemeBreakTestCase:
    """One parsed line from Unicode's GraphemeBreakTest.txt."""

    codepoints: tuple[int, ...]
    expected_cluster_count: int
    line_number: int
    comment: str = ""


class _Arguments(Protocol):
    """Typed command-line arguments for the offline generator."""

    grapheme_break_property: Path
    emoji_data: Path
    derived_core_properties: Path | None
    grapheme_break_test: Path | None
    output: Path
    check: bool


def parse_property_ranges(text: str, wanted_properties: Iterable[str]) -> dict[str, list[Range]]:
    """Provide the tool-layer parse_property_ranges operation."""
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
    """Provide the tool-layer merge_ranges operation."""
    merged: list[Range] = []
    for low, high in sorted(ranges):
        if not merged or low > merged[-1][1] + 1:
            merged.append((low, high))
            continue
        prev_low, prev_high = merged[-1]
        merged[-1] = (prev_low, max(prev_high, high))
    return merged


def parse_grapheme_break_tests(text: str) -> list[GraphemeBreakTestCase]:
    """Parse official GraphemeBreakTest.txt cases.

    The Unicode test file encodes boundaries with "÷" and non-boundaries with
    "×", for example "÷ 0061 × 0308 ÷" for a single cluster.
    """

    cases: list[GraphemeBreakTestCase] = []
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        body, _, comment = raw_line.partition("#")
        body = body.strip()
        if not body:
            continue
        tokens = body.split()
        codepoints: list[int] = []
        boundaries = 0
        expecting_codepoint = False
        for token in tokens:
            if token == "÷":
                boundaries += 1
                expecting_codepoint = True
                continue
            if token == "×":
                expecting_codepoint = True
                continue
            if not expecting_codepoint:
                raise ValueError(f"unexpected codepoint token on line {line_number}: {token}")
            codepoints.append(int(token, 16))
            expecting_codepoint = False
        if boundaries < 2:
            raise ValueError(f"missing grapheme boundaries on line {line_number}")
        cases.append(
            GraphemeBreakTestCase(
                codepoints=tuple(codepoints),
                expected_cluster_count=boundaries - 1,
                line_number=line_number,
                comment=comment.strip(),
            )
        )
    return cases


def validate_grapheme_break_tests(
    tables: dict[str, list[Range]],
    cases: Sequence[GraphemeBreakTestCase],
) -> list[str]:
    """Provide the tool-layer validate_grapheme_break_tests operation."""
    failures: list[str] = []
    for case in cases:
        actual = grapheme_cluster_count(case.codepoints, tables)
        if actual == case.expected_cluster_count:
            continue
        rendered = " ".join(f"{codepoint:04X}" for codepoint in case.codepoints)
        failures.append(
            f"line {case.line_number}: expected {case.expected_cluster_count}, "
            + f"got {actual}: {rendered}"
        )
    return failures


def grapheme_cluster_count(codepoints: Sequence[int], tables: dict[str, list[Range]]) -> int:
    """Count extended grapheme clusters using the generated UAX #29 tables."""

    count = 0
    previous = None
    ri_run = 0
    cluster_ep = False
    prev_zwj_ep = False
    incb_state = 0
    for codepoint in codepoints:
        current = _grapheme_property(codepoint, tables)
        starts_cluster = previous is None or _has_grapheme_break(
            previous,
            current,
            ri_run,
            prev_zwj_ep,
            incb_state,
        )
        if starts_cluster:
            count += 1
        ri_run = _next_ri_run(current, starts_cluster, ri_run)
        cluster_ep = (
            bool(current["extended_pictographic"])
            if starts_cluster
            else cluster_ep or bool(current["extended_pictographic"])
        )
        prev_zwj_ep = current["gcb"] == "ZWJ" and cluster_ep
        incb_state = _next_incb_state(current, starts_cluster, incb_state)
        previous = current
    return count


def _has_grapheme_break(
    previous: dict[str, object],
    current: dict[str, object],
    ri_run: int,
    ep_before_zwj: bool,
    incb_state: int,
) -> bool:
    prev_gcb = previous["gcb"]
    curr_gcb = current["gcb"]

    if prev_gcb == "CR" and curr_gcb == "LF":
        return False
    if prev_gcb in {"Control", "CR", "LF"} or curr_gcb in {"Control", "CR", "LF"}:
        return True
    if prev_gcb == "L" and curr_gcb in {"L", "V", "LV", "LVT"}:
        return False
    if prev_gcb in {"LV", "V"} and curr_gcb in {"V", "T"}:
        return False
    if prev_gcb in {"LVT", "T"} and curr_gcb == "T":
        return False
    if curr_gcb in {"Extend", "ZWJ"}:
        return False
    if curr_gcb == "SpacingMark":
        return False
    if prev_gcb == "Prepend":
        return False
    if ep_before_zwj and current["extended_pictographic"]:
        return False
    if incb_state == 2 and current["incb"] == "Consonant":
        return False
    return not (curr_gcb == "Regional_Indicator" and ri_run % 2 == 1)


def _grapheme_property(codepoint: int, tables: dict[str, list[Range]]) -> dict[str, object]:
    gcb = "Other"
    if _in_ranges(codepoint, tables.get("GRAPHEME_CR_RANGES", ())):
        gcb = "CR"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_LF_RANGES", ())):
        gcb = "LF"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_CONTROL_RANGES", ())):
        gcb = "Control"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_ZWJ_RANGES", ())):
        gcb = "ZWJ"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_EXTEND_RANGES", ())):
        gcb = "Extend"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_PREPEND_RANGES", ())):
        gcb = "Prepend"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_REGIONAL_INDICATOR_RANGES", ())):
        gcb = "Regional_Indicator"
    else:
        hangul = _hangul_grapheme_property(codepoint, tables)
        if hangul is not None:
            gcb = hangul

    incb = "None"
    if _in_ranges(codepoint, tables.get("GRAPHEME_INCB_CONSONANT_RANGES", ())):
        incb = "Consonant"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_INCB_LINKER_RANGES", ())):
        incb = "Linker"
    elif _in_ranges(codepoint, tables.get("GRAPHEME_INCB_EXTEND_RANGES", ())):
        incb = "Extend"

    return {
        "codepoint": codepoint,
        "gcb": gcb,
        "incb": incb,
        "extended_pictographic": _in_ranges(
            codepoint, tables.get("EXTENDED_PICTOGRAPHIC_RANGES", ())
        ),
    }


def _hangul_grapheme_property(codepoint: int, tables: dict[str, list[Range]]) -> str | None:
    if _in_ranges(codepoint, tables.get("GRAPHEME_HANGUL_L_RANGES", ())):
        return "L"
    if _in_ranges(codepoint, tables.get("GRAPHEME_HANGUL_V_RANGES", ())):
        return "V"
    if _in_ranges(codepoint, tables.get("GRAPHEME_HANGUL_T_RANGES", ())):
        return "T"
    if 0xAC00 <= codepoint <= 0xD7A3:
        return "LV" if (codepoint - 0xAC00) % 28 == 0 else "LVT"
    return None


def _next_ri_run(current: dict[str, object], starts_cluster: bool, previous_ri_run: int) -> int:
    if current["gcb"] == "Regional_Indicator":
        return 1 if starts_cluster else previous_ri_run + 1
    return 0


def _next_incb_state(current: dict[str, object], starts_cluster: bool, previous_state: int) -> int:
    incb = current["incb"]
    if starts_cluster:
        return 1 if incb == "Consonant" else 0
    if incb == "Consonant":
        return 1
    if previous_state and incb == "Extend":
        return previous_state
    if previous_state and incb == "Linker":
        return 2
    return 0


def _in_ranges(codepoint: int, ranges: Iterable[Range]) -> bool:
    return any(low <= codepoint <= high for low, high in ranges)


def collect_grapheme_tables(
    grapheme_break_property_text: str,
    emoji_data_text: str,
    derived_core_properties_text: str = "",
) -> dict[str, list[Range]]:
    """Provide the tool-layer collect_grapheme_tables operation."""
    gcb = parse_property_ranges(
        grapheme_break_property_text,
        CR_GCB_PROPERTIES
        | LF_GCB_PROPERTIES
        | CONTROL_GCB_PROPERTIES
        | EXTEND_GCB_PROPERTIES
        | PREPEND_GCB_PROPERTIES
        | REGIONAL_INDICATOR_GCB_PROPERTIES
        | HANGUL_L_GCB_PROPERTIES
        | HANGUL_V_GCB_PROPERTIES
        | HANGUL_T_GCB_PROPERTIES
        | ZWJ_GCB_PROPERTIES,
    )
    emoji = parse_property_ranges(
        emoji_data_text,
        EMOJI_EXTEND_PROPERTIES | EXTENDED_PICTOGRAPHIC_PROPERTIES,
    )
    incb = parse_property_ranges(derived_core_properties_text, INCB_PROPERTIES)

    extend_ranges: list[Range] = []
    for prop in EXTEND_GCB_PROPERTIES:
        extend_ranges.extend(gcb.get(prop, []))
    for prop in EMOJI_EXTEND_PROPERTIES:
        extend_ranges.extend(emoji.get(prop, []))

    prepend_ranges: list[Range] = []
    for prop in PREPEND_GCB_PROPERTIES:
        prepend_ranges.extend(gcb.get(prop, []))

    zwj_ranges: list[Range] = []
    for prop in ZWJ_GCB_PROPERTIES:
        zwj_ranges.extend(gcb.get(prop, []))

    extended_pictographic_ranges: list[Range] = []
    for prop in EXTENDED_PICTOGRAPHIC_PROPERTIES:
        extended_pictographic_ranges.extend(emoji.get(prop, []))

    return {
        "GRAPHEME_CR_RANGES": merge_ranges(gcb.get("CR", [])),
        "GRAPHEME_LF_RANGES": merge_ranges(gcb.get("LF", [])),
        "GRAPHEME_CONTROL_RANGES": merge_ranges(gcb.get("Control", [])),
        "GRAPHEME_EXTEND_RANGES": merge_ranges(extend_ranges),
        "GRAPHEME_PREPEND_RANGES": merge_ranges(prepend_ranges),
        "GRAPHEME_REGIONAL_INDICATOR_RANGES": merge_ranges(gcb.get("Regional_Indicator", [])),
        "GRAPHEME_HANGUL_L_RANGES": merge_ranges(gcb.get("L", [])),
        "GRAPHEME_HANGUL_V_RANGES": merge_ranges(gcb.get("V", [])),
        "GRAPHEME_HANGUL_T_RANGES": merge_ranges(gcb.get("T", [])),
        "GRAPHEME_ZWJ_RANGES": merge_ranges(zwj_ranges),
        "GRAPHEME_INCB_CONSONANT_RANGES": merge_ranges(incb.get("InCB; Consonant", [])),
        "GRAPHEME_INCB_EXTEND_RANGES": merge_ranges(incb.get("InCB; Extend", [])),
        "GRAPHEME_INCB_LINKER_RANGES": merge_ranges(incb.get("InCB; Linker", [])),
        "EXTENDED_PICTOGRAPHIC_RANGES": merge_ranges(extended_pictographic_ranges),
    }


def named_ranges(ranges: Sequence[Range], prefix: str) -> list[NamedRange]:
    """Provide the tool-layer named_ranges operation."""
    return [(low, high, _range_label(prefix, low, high)) for low, high in ranges]


def _range_label(prefix: str, low: int, high: int) -> str:
    if low == high:
        return f"{prefix}_{low:04x}"
    return f"{prefix}_{low:04x}_{high:04x}"


def format_python_module(tables: dict[str, list[Range]]) -> str:
    """Provide the tool-layer format_python_module operation."""
    constant_specs = (
        ("GRAPHEME_CR_RANGES", "grapheme_cr"),
        ("GRAPHEME_LF_RANGES", "grapheme_lf"),
        ("GRAPHEME_CONTROL_RANGES", "grapheme_control"),
        ("GRAPHEME_EXTEND_RANGES", "grapheme_extend"),
        ("GRAPHEME_PREPEND_RANGES", "grapheme_prepend"),
        ("GRAPHEME_REGIONAL_INDICATOR_RANGES", "grapheme_regional_indicator"),
        ("GRAPHEME_HANGUL_L_RANGES", "grapheme_hangul_l"),
        ("GRAPHEME_HANGUL_V_RANGES", "grapheme_hangul_v"),
        ("GRAPHEME_HANGUL_T_RANGES", "grapheme_hangul_t"),
        ("GRAPHEME_ZWJ_RANGES", "grapheme_zwj"),
        ("GRAPHEME_INCB_CONSONANT_RANGES", "grapheme_incb_consonant"),
        ("GRAPHEME_INCB_EXTEND_RANGES", "grapheme_incb_extend"),
        ("GRAPHEME_INCB_LINKER_RANGES", "grapheme_incb_linker"),
        ("EXTENDED_PICTOGRAPHIC_RANGES", "extended_pictographic"),
    )
    parts = [
        '"""Generated Unicode property ranges used by first-stage grapheme segmentation."""',
        "",
        "from __future__ import annotations",
        "",
        "__all__: list[str] = [",
        *(f'    "{name}",' for name, _ in constant_specs),
        "]",
        "",
        "",
    ]
    for const_name, prefix in constant_specs:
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
    """Run the command-line entry point.

    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("--grapheme-break-property", required=True, type=Path)
    _ = parser.add_argument("--emoji-data", required=True, type=Path)
    _ = parser.add_argument("--derived-core-properties", type=Path)
    _ = parser.add_argument("--grapheme-break-test", type=Path)
    _ = parser.add_argument("--output", required=True, type=Path)
    _ = parser.add_argument(
        "--check",
        action="store_true",
        help="fail if output differs instead of rewriting it",
    )
    args = cast(_Arguments, cast(object, parser.parse_args(argv)))

    tables = collect_grapheme_tables(
        args.grapheme_break_property.read_text(),
        args.emoji_data.read_text(),
        args.derived_core_properties.read_text() if args.derived_core_properties else "",
    )
    if args.grapheme_break_test is not None:
        cases = parse_grapheme_break_tests(args.grapheme_break_test.read_text())
        failures = validate_grapheme_break_tests(tables, cases)
        if failures:
            sample = "\n".join(failures[:20])
            extra = "" if len(failures) <= 20 else f"\n... {len(failures) - 20} more failures"
            raise SystemExit(f"GraphemeBreakTest validation failed:\n{sample}{extra}")

    module_text = format_python_module(tables)

    if args.check:
        existing = args.output.read_text() if args.output.exists() else None
        if existing != module_text:
            raise SystemExit(f"{args.output} is out of date")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    _ = args.output.write_text(module_text)
    return 0


if __name__ == "__main__":
    exit_code = main()
    raise SystemExit(exit_code)
