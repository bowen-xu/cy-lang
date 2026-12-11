"""LLVM optimization level handling."""

from __future__ import annotations

import re
from typing import Literal, Protocol, cast

from cyc.lljit_loader import load_lljit
from cyc.support_runtime_policy import inline_primitive_symbols

__all__: list[str] = [
    "OptimizationLevel",
    "assert_no_inline_primitive_calls",
    "llvm_global_name_reference_pattern",
    "matched_llvm_global_name",
    "optimize_ir",
    "parse_optimization_level",
]

OptimizationLevel = Literal[0, 1, 2, 3]


class _LLJITOptimizationModule(Protocol):
    """Declare the LLJIT capabilities required by the optimization service."""

    def optimize_ir(
        self, ir: str, *, opt_level: int = 0, module_name: str | None = None
    ) -> str:
        """Return LLVM IR at the specified optimization level."""

        ...

_LLVM_GLOBAL_NAME = r'(?:"([^"\\]*(?:\\.[^"\\]*)*)"|([A-Za-z_$.-][A-Za-z0-9_$.-]*))'


def parse_optimization_level(value: str | int | None) -> OptimizationLevel:
    """Normalize CLI/API optimization level values to 0..3."""
    if value is None:
        return 0
    if isinstance(value, int):
        level = value
    else:
        text = value.strip()
        if text.startswith("-O"):
            text = text[2:]
        elif text.startswith("O"):
            text = text[1:]
        try:
            level = int(text)
        except ValueError as exc:
            raise ValueError(f"Invalid optimization level: {value}") from exc
    if level not in (0, 1, 2, 3):
        raise ValueError(f"Invalid optimization level: {value}")
    return level


def optimize_ir(ir_str: str, opt_level: str | int | None = 0) -> str:
    """Run LLVM optimization passes for the requested level."""
    level = parse_optimization_level(opt_level)
    if level == 0:
        return ir_str
    lljit = cast(_LLJITOptimizationModule, cast(object, load_lljit()))
    return lljit.optimize_ir(ir_str, opt_level=level, module_name="<cy-optimize>")


def llvm_global_name_reference_pattern(symbols: frozenset[str]) -> re.Pattern[str] | None:
    """Return a pattern matching LLVM global references for the given symbol set."""
    if not symbols:
        return None
    alternatives = "|".join(
        re.escape(symbol) for symbol in sorted(symbols, key=len, reverse=True)
    )
    return re.compile(rf'@(?:"({alternatives})"|({alternatives})(?![A-Za-z0-9_$.-]))')


def assert_no_inline_primitive_calls(ir_str: str, opt_level: str | int | None = 0) -> None:
    """Fail if optimized IR still references a grounded primitive marked always-inline."""
    level = parse_optimization_level(opt_level)
    if level == 0:
        return
    symbols = inline_primitive_symbols()
    if not symbols:
        return

    call_re = re.compile(rf"\b(?:call|invoke)\b[^@\n]*@{_LLVM_GLOBAL_NAME}")
    define_re = re.compile(rf"\bdefine\b([^\n]*)@{_LLVM_GLOBAL_NAME}")
    declare_re = re.compile(rf"\bdeclare\b[^\n]*@{_LLVM_GLOBAL_NAME}")
    symbol_ref_re = re.compile(rf"@{_LLVM_GLOBAL_NAME}")
    leaked_calls: list[str] = []
    leaked_defs: list[str] = []
    leaked_non_alwaysinline_defs: list[str] = []
    leaked_decls: list[str] = []
    leaked_refs: list[str] = []
    seen_calls: set[str] = set()
    seen_defs: set[str] = set()
    seen_non_alwaysinline_defs: set[str] = set()
    seen_decls: set[str] = set()
    seen_refs: set[str] = set()
    for match in call_re.finditer(ir_str):
        symbol = matched_llvm_global_name(match)
        if symbol in symbols and symbol not in seen_calls:
            seen_calls.add(symbol)
            leaked_calls.append(symbol)
    for line in ir_str.splitlines():
        define_match = define_re.search(line)
        if define_match:
            attrs = define_match.group(1)
            symbol = matched_llvm_global_name(
                define_match, quoted_group=2, unquoted_group=3
            )
            if symbol in symbols:
                if re.search(r"\binternal\b", attrs):
                    if (
                        not re.search(r"\balwaysinline\b", attrs)
                        and symbol not in seen_non_alwaysinline_defs
                    ):
                        seen_non_alwaysinline_defs.add(symbol)
                        leaked_non_alwaysinline_defs.append(symbol)
                    continue
                if symbol not in seen_defs:
                    seen_defs.add(symbol)
                    leaked_defs.append(symbol)
                continue
        declare_match = declare_re.search(line)
        if declare_match:
            symbol = matched_llvm_global_name(declare_match)
            if symbol in symbols and symbol not in seen_decls:
                seen_decls.add(symbol)
                leaked_decls.append(symbol)
            continue
        for match in symbol_ref_re.finditer(line):
            symbol = matched_llvm_global_name(match)
            if symbol in symbols and symbol not in seen_refs:
                seen_refs.add(symbol)
                leaked_refs.append(symbol)
    if leaked_calls:
        preview = ", ".join(sorted(leaked_calls)[:8])
        more = "" if len(leaked_calls) <= 8 else f", ... ({len(leaked_calls)} total)"
        raise RuntimeError(f"Inline primitive call survived O{level} optimization: {preview}{more}")
    if leaked_defs:
        preview = ", ".join(sorted(leaked_defs)[:8])
        more = "" if len(leaked_defs) <= 8 else f", ... ({len(leaked_defs)} total)"
        raise RuntimeError(
            "Inline primitive non-internal definition survived "
            + f"O{level} optimization: {preview}{more}"
        )
    if leaked_non_alwaysinline_defs:
        preview = ", ".join(sorted(leaked_non_alwaysinline_defs)[:8])
        more = (
            ""
            if len(leaked_non_alwaysinline_defs) <= 8
            else f", ... ({len(leaked_non_alwaysinline_defs)} total)"
        )
        raise RuntimeError(
            "Inline primitive definition without alwaysinline survived "
            + f"O{level} optimization: {preview}{more}"
        )
    if leaked_decls:
        preview = ", ".join(sorted(leaked_decls)[:8])
        more = "" if len(leaked_decls) <= 8 else f", ... ({len(leaked_decls)} total)"
        raise RuntimeError(
            "Inline primitive declaration survived "
            + f"O{level} optimization: {preview}{more}"
        )
    if leaked_refs:
        preview = ", ".join(sorted(leaked_refs)[:8])
        more = "" if len(leaked_refs) <= 8 else f", ... ({len(leaked_refs)} total)"
        raise RuntimeError(
            "Inline primitive reference survived "
            + f"O{level} optimization: {preview}{more}"
        )


def matched_llvm_global_name(
    match: re.Match[str],
    *,
    quoted_group: int = 1,
    unquoted_group: int = 2,
) -> str:
    """Extract the actual name from an LLVM global symbol match."""

    return match.group(quoted_group) or match.group(unquoted_group)
