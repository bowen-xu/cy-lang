"""Support-runtime symbol policy for the Cy LLJIT backend.

This module is the code-level version of the support-tiering design:

* Tier A inline primitives are emitted by codegen as internal ``alwaysinline``
  IR and are checked by ``cyc.optimization`` after LLVM optimization.
* Tier B bitcode fragments are not implemented yet; this module keeps the
  boundary explicit so they do not become a hidden ``support.ll`` fallback.
* Tier C runtime symbols are exported by the native ``lljit`` support runtime
  and must resolve through ORC absolute/process symbols.

``cyc.support`` owns the linking flow. This module owns the symbol policy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from functools import cache
from pathlib import PurePosixPath
from typing import Protocol

from cyc.eh_abi import (
    EH_BEGIN_CATCH_SYMBOL,
    EH_CLEANUP_STACK_DEACTIVATE_SYMBOL,
    EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_SYMBOL,
    EH_CLEANUP_STACK_INIT_SYMBOL,
    EH_CLEANUP_STACK_MARK_SYMBOL,
    EH_CLEANUP_STACK_PUSH_SYMBOL,
    EH_END_CATCH_SYMBOL,
    EH_ENTER_ACTIVE_UNWIND_SYMBOL,
    EH_IS_ACTIVE_UNWIND_SYMBOL,
    EH_LEAVE_ACTIVE_UNWIND_SYMBOL,
    EH_PERSONALITY_SYMBOL,
    EH_RETHROW_SYMBOL,
    EH_TERMINATE_SYMBOL,
    EH_THROW_SYMBOL,
)
from cyc.grounding.grounded import GroundedFunction, is_supported_inline_primitive
from cyc.grounding.grounding_space import all_grounded_functions

__all__: list[str] = [
    "BITCODE_FRAGMENT_ALLOWED_SUFFIXES",
    "BITCODE_FRAGMENT_FORBIDDEN_SOURCE_SUFFIXES",
    "BITCODE_FRAGMENT_REGISTRY",
    "LLVM_EXTERNAL_GLOBAL_RE",
    "LLVM_FUNCTION_DECLARE_RE",
    "LLVM_FUNCTION_DEFINE_RE",
    "LLVM_SYMBOL_RE",
    "NATIVE_RUNTIME_EXACT_SYMBOLS",
    "RESERVED_EH_RUNTIME_SYMBOLS",
    "ZERO_COST_EH_PERSONALITY_SYMBOL",
    "BitcodeFragmentSpec",
    "NativeRuntimeSymbolCheck",
    "NativeRuntimeSymbolTableCheck",
    "SupportRuntimePolicyReport",
    "SupportSymbolTier",
    "bitcode_fragment_specs",
    "bitcode_fragment_specs_by_symbol",
    "bitcode_fragment_symbols",
    "check_native_runtime_symbol_table",
    "check_native_runtime_symbols",
    "classify_symbol",
    "declared_bitcode_fragment_specs",
    "declared_bitcode_fragment_symbols",
    "declared_native_runtime_symbols",
    "declared_symbols",
    "defined_reserved_eh_runtime_symbols",
    "inline_primitive_functions",
    "inline_primitive_symbols",
    "support_runtime_policy_report",
    "support_runtime_policy_report_dict",
    "validate_native_runtime_symbol_table",
    "validate_native_runtime_symbols",
]

ZERO_COST_EH_PERSONALITY_SYMBOL = EH_PERSONALITY_SYMBOL
RESERVED_EH_RUNTIME_SYMBOLS = frozenset({
    EH_PERSONALITY_SYMBOL,
    EH_THROW_SYMBOL,
    EH_RETHROW_SYMBOL,
    EH_BEGIN_CATCH_SYMBOL,
    EH_CLEANUP_STACK_DEACTIVATE_SYMBOL,
    EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_SYMBOL,
    EH_CLEANUP_STACK_INIT_SYMBOL,
    EH_CLEANUP_STACK_MARK_SYMBOL,
    EH_CLEANUP_STACK_PUSH_SYMBOL,
    EH_END_CATCH_SYMBOL,
    EH_TERMINATE_SYMBOL,
    EH_ENTER_ACTIVE_UNWIND_SYMBOL,
    EH_LEAVE_ACTIVE_UNWIND_SYMBOL,
    EH_IS_ACTIVE_UNWIND_SYMBOL,
    EH_CLEANUP_STACK_INIT_SYMBOL,
    EH_CLEANUP_STACK_MARK_SYMBOL,
    EH_CLEANUP_STACK_PUSH_SYMBOL,
    EH_CLEANUP_STACK_DEACTIVATE_SYMBOL,
    EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL,
})
LLVM_SYMBOL_RE = r'(?:"([^"]+)"|([A-Za-z_$._][A-Za-z0-9_$.-]*))'
LLVM_FUNCTION_DECLARE_RE = re.compile(rf"^\s*declare\b[^\n@]*@{LLVM_SYMBOL_RE}\s*\(", re.MULTILINE)
LLVM_FUNCTION_DEFINE_RE = re.compile(rf"^\s*define\b[^\n@]*@{LLVM_SYMBOL_RE}\s*\(", re.MULTILINE)
LLVM_EXTERNAL_GLOBAL_RE = re.compile(rf"^\s*@{LLVM_SYMBOL_RE}\s*=\s*external\b", re.MULTILINE)

NATIVE_RUNTIME_EXACT_SYMBOLS = frozenset({
    "_print",
    "_time",
    "_int8_to_str",
    "_int16_to_str",
    "_int32_to_str",
    "_int64_to_str",
    "_uint8_to_str",
    "_uint16_to_str",
    "_uint32_to_str",
    "_uint64_to_str",
    "_float32_to_str",
    "_float64_to_str",
    "_bool_to_str",
})


class SupportSymbolTier(str, Enum):
    """How a declared LLVM symbol should be provided to the linked module."""

    INLINE_PRIMITIVE = "inline_primitive"
    BITCODE_FRAGMENT = "bitcode_fragment"
    NATIVE_RUNTIME = "native_runtime"
    COMPILER_GENERATED_ABI = "compiler_generated_abi"
    EXTERNAL_USER = "external_user"


@dataclass(frozen=True)
class BitcodeFragmentSpec:
    """Manifest entry for a Tier B support helper that needs IR-level optimization."""

    symbol: str
    artifact: str
    reason: str


@dataclass(frozen=True)
class NativeRuntimeSymbolCheck:
    """Summarize runtime symbols declared in LLVM IR along with missing or wrong-tier entries."""

    declared: frozenset[str]
    missing: tuple[str, ...]
    unsupported_bitcode_fragments: tuple[str, ...]


@dataclass(frozen=True)
class NativeRuntimeSymbolTableCheck:
    """Summarize wrong-tier symbols in the native runtime export table."""

    exported_count: int
    forbidden_inline_primitives: tuple[str, ...]
    forbidden_bitcode_fragments: tuple[str, ...]


@dataclass(frozen=True)
class SupportRuntimePolicyReport:
    """Structured Tier A/B/C policy view for a linked LLVM IR module."""

    ok: bool
    declared: tuple[str, ...]
    declared_by_tier: dict[str, tuple[str, ...]]
    native_runtime_exported_count: int
    native_runtime_missing: tuple[str, ...]
    unsupported_bitcode_fragments: tuple[str, ...]
    forbidden_inline_primitives: tuple[str, ...]
    forbidden_bitcode_fragments: tuple[str, ...]


# Tier B is intentionally empty today. Add entries here only when a package-built
# cached bitcode/IR artifact exists and the linker path has a materializer for it.
BITCODE_FRAGMENT_REGISTRY: tuple[BitcodeFragmentSpec, ...] = ()
BITCODE_FRAGMENT_ALLOWED_SUFFIXES = frozenset({".bc", ".ll"})
BITCODE_FRAGMENT_FORBIDDEN_SOURCE_SUFFIXES = frozenset({
    ".c",
    ".cc",
    ".cpp",
    ".cxx",
    ".h",
    ".hh",
    ".hpp",
    ".hxx",
})


class _PolicyProfiler(Protocol):
    """Describe the profiler boundary required for support runtime policy validation."""

    def event(self, name: str, **meta: object) -> None:
        """Record a runtime policy validation event."""


@cache
def inline_primitive_functions() -> tuple[GroundedFunction, ...]:
    """Return grounded Tier A functions that codegen must emit inline."""

    return tuple(
        grounded
        for grounded in all_grounded_functions()
        if is_supported_inline_primitive(grounded)
    )


@cache
def inline_primitive_symbols() -> frozenset[str]:
    """Return Tier A symbols that must be emitted inline, not linked from runtime."""

    return frozenset(
        grounded.c_symbol or grounded.name
        for grounded in inline_primitive_functions()
    )


def bitcode_fragment_symbols() -> frozenset[str]:
    """Return Tier B helper symbols that require cached bitcode materialization."""

    return frozenset(bitcode_fragment_specs_by_symbol())


def bitcode_fragment_specs() -> tuple[BitcodeFragmentSpec, ...]:
    """Return the Tier B support-fragment manifest."""

    return BITCODE_FRAGMENT_REGISTRY


def bitcode_fragment_specs_by_symbol() -> dict[str, BitcodeFragmentSpec]:
    """Return validated Tier B manifest entries keyed by LLVM symbol name."""

    specs: dict[str, BitcodeFragmentSpec] = {}
    for spec in bitcode_fragment_specs():
        if not spec.symbol:
            raise RuntimeError("Tier B bitcode fragment spec is missing a symbol")
        if not spec.artifact:
            raise RuntimeError(f"Tier B bitcode fragment {spec.symbol} is missing an artifact")
        if not spec.reason:
            raise RuntimeError(f"Tier B bitcode fragment {spec.symbol} is missing a reason")
        _validate_bitcode_fragment_artifact(spec)
        if spec.symbol in specs:
            raise RuntimeError(f"duplicate Tier B bitcode fragment symbol: {spec.symbol}")
        specs[spec.symbol] = spec
    return specs


def declared_symbols(ir: str) -> frozenset[str]:
    """Return externally declared function/global symbols from an LLVM IR module."""

    symbols: set[str] = set()
    for match in LLVM_FUNCTION_DECLARE_RE.finditer(ir):
        symbols.add(_llvm_symbol_name(match))
    for match in LLVM_EXTERNAL_GLOBAL_RE.finditer(ir):
        symbols.add(_llvm_symbol_name(match))
    return frozenset(symbols)


def defined_reserved_eh_runtime_symbols(ir: str) -> tuple[str, ...]:
    """Return protected EH runtime symbols illegally defined in LLVM IR."""

    defined = {
        _llvm_symbol_name(match)
        for match in LLVM_FUNCTION_DEFINE_RE.finditer(ir)
    }
    return tuple(sorted(defined & RESERVED_EH_RUNTIME_SYMBOLS))


def classify_symbol(name: str) -> SupportSymbolTier:
    """Classify a declared LLVM symbol for support/runtime validation."""

    if name in inline_primitive_symbols():
        return SupportSymbolTier.INLINE_PRIMITIVE
    if name in bitcode_fragment_symbols():
        return SupportSymbolTier.BITCODE_FRAGMENT
    if _looks_like_native_runtime_symbol(name):
        return SupportSymbolTier.NATIVE_RUNTIME
    if _looks_like_compiler_generated_abi_symbol(name):
        return SupportSymbolTier.COMPILER_GENERATED_ABI
    return SupportSymbolTier.EXTERNAL_USER


def declared_native_runtime_symbols(ir: str) -> frozenset[str]:
    """Return Tier C runtime declarations that must resolve from ``lljit_native``."""

    return frozenset(
        symbol
        for symbol in declared_symbols(ir)
        if classify_symbol(symbol) == SupportSymbolTier.NATIVE_RUNTIME
    )


def declared_bitcode_fragment_symbols(ir: str) -> frozenset[str]:
    """Return Tier B declarations that need cached bitcode fragments."""

    return frozenset(
        symbol
        for symbol in declared_symbols(ir)
        if classify_symbol(symbol) == SupportSymbolTier.BITCODE_FRAGMENT
    )


def declared_bitcode_fragment_specs(ir: str) -> tuple[BitcodeFragmentSpec, ...]:
    """Return Tier B manifest entries referenced by an LLVM IR module."""

    specs_by_symbol = bitcode_fragment_specs_by_symbol()
    return tuple(
        specs_by_symbol[symbol]
        for symbol in sorted(declared_bitcode_fragment_symbols(ir))
    )


def check_native_runtime_symbols(
    ir: str, runtime_symbols: dict[str, int]
) -> NativeRuntimeSymbolCheck:
    """Return native runtime declarations and any missing runtime exports.

    The linked IR is about a megabyte even for a small program, so it is scanned for its
    declared symbols once, and every declared symbol is classified once.
    """

    declared_native: set[str] = set()
    unsupported_bitcode_fragments: set[str] = set()
    for symbol in declared_symbols(ir):
        tier = classify_symbol(symbol)
        if tier is SupportSymbolTier.NATIVE_RUNTIME:
            declared_native.add(symbol)
        elif tier is SupportSymbolTier.BITCODE_FRAGMENT:
            unsupported_bitcode_fragments.add(symbol)
    return NativeRuntimeSymbolCheck(
        declared=frozenset(declared_native),
        missing=tuple(sorted(declared_native - set(runtime_symbols))),
        unsupported_bitcode_fragments=tuple(sorted(unsupported_bitcode_fragments)),
    )


def check_native_runtime_symbol_table(
    runtime_symbols: dict[str, int],
) -> NativeRuntimeSymbolTableCheck:
    """Return policy violations in the native Cy support runtime export table."""

    exported = frozenset(runtime_symbols)
    return NativeRuntimeSymbolTableCheck(
        exported_count=len(exported),
        forbidden_inline_primitives=tuple(sorted(exported & inline_primitive_symbols())),
        forbidden_bitcode_fragments=tuple(sorted(exported & bitcode_fragment_symbols())),
    )


def support_runtime_policy_report(
    ir: str,
    runtime_symbols: dict[str, int],
    *,
    check: NativeRuntimeSymbolCheck | None = None,
) -> SupportRuntimePolicyReport:
    """Return a structured report for the support-runtime tier policy.

    Args:
        ir: Linked LLVM IR module to report on.
        runtime_symbols: Symbols exported by the native runtime.
        check: Result of ``check_native_runtime_symbols`` for the same ``ir`` and
            ``runtime_symbols``, when the caller has it already.
    """

    symbols_by_tier: dict[str, list[str]] = {
        tier.value: [] for tier in SupportSymbolTier
    }
    declared = declared_symbols(ir)
    for symbol in declared:
        symbols_by_tier[classify_symbol(symbol).value].append(symbol)
    declared_by_tier = {
        tier: tuple(sorted(symbols)) for tier, symbols in symbols_by_tier.items()
    }
    native_check = (
        check
        if check is not None
        else check_native_runtime_symbols(ir, runtime_symbols)
    )
    table_check = check_native_runtime_symbol_table(runtime_symbols)
    ok = (
        not native_check.missing
        and not native_check.unsupported_bitcode_fragments
        and not table_check.forbidden_inline_primitives
        and not table_check.forbidden_bitcode_fragments
    )
    return SupportRuntimePolicyReport(
        ok=ok,
        declared=tuple(sorted(declared)),
        declared_by_tier=declared_by_tier,
        native_runtime_exported_count=table_check.exported_count,
        native_runtime_missing=native_check.missing,
        unsupported_bitcode_fragments=native_check.unsupported_bitcode_fragments,
        forbidden_inline_primitives=table_check.forbidden_inline_primitives,
        forbidden_bitcode_fragments=table_check.forbidden_bitcode_fragments,
    )


def support_runtime_policy_report_dict(
    ir: str, runtime_symbols: dict[str, int]
) -> dict[str, object]:
    """Return a JSON-friendly support-runtime tier policy report."""

    report = support_runtime_policy_report(ir, runtime_symbols)
    return {
        "ok": report.ok,
        "declared": list(report.declared),
        "declared_by_tier": {
            tier: list(symbols)
            for tier, symbols in report.declared_by_tier.items()
        },
        "native_runtime_exported_count": report.native_runtime_exported_count,
        "native_runtime_missing": list(report.native_runtime_missing),
        "unsupported_bitcode_fragments": list(report.unsupported_bitcode_fragments),
        "forbidden_inline_primitives": list(report.forbidden_inline_primitives),
        "forbidden_bitcode_fragments": list(report.forbidden_bitcode_fragments),
    }


def validate_native_runtime_symbol_table(
    runtime_symbols: dict[str, int], *, profiler: _PolicyProfiler
) -> None:
    """Fail if ``lljit_native`` exports symbols owned by non-native tiers."""

    check = check_native_runtime_symbol_table(runtime_symbols)
    profiler.event(
        "support.native_runtime_symbol_table_check",
        exported_count=check.exported_count,
        forbidden_inline_primitive_count=len(check.forbidden_inline_primitives),
        forbidden_bitcode_fragment_count=len(check.forbidden_bitcode_fragments),
    )
    if check.forbidden_inline_primitives:
        preview = ", ".join(check.forbidden_inline_primitives[:8])
        suffix = (
            ""
            if len(check.forbidden_inline_primitives) <= 8
            else f", ... ({len(check.forbidden_inline_primitives)} total)"
        )
        raise RuntimeError(
            "lljit_native exports Tier A inline primitive symbol(s); these must "
            + f"be emitted as internal alwaysinline IR by codegen: {preview}{suffix}"
        )
    if check.forbidden_bitcode_fragments:
        preview = ", ".join(check.forbidden_bitcode_fragments[:8])
        suffix = (
            ""
            if len(check.forbidden_bitcode_fragments) <= 8
            else f", ... ({len(check.forbidden_bitcode_fragments)} total)"
        )
        raise RuntimeError(
            "lljit_native exports Tier B bitcode fragment symbol(s); these must "
            + f"be materialized from cached bitcode fragments: {preview}{suffix}"
        )


def validate_native_runtime_symbols(
    ir: str,
    runtime_symbols: dict[str, int],
    *,
    profiler: _PolicyProfiler,
    check: NativeRuntimeSymbolCheck | None = None,
) -> None:
    """Fail if linked IR declares Cy runtime symbols not exported by ``lljit``.

    Args:
        ir: Linked LLVM IR module to validate.
        runtime_symbols: Symbols exported by the native runtime.
        profiler: Profiler receiving the result of the check.
        check: Result of ``check_native_runtime_symbols`` for the same ``ir`` and
            ``runtime_symbols``, when the caller has it already.
    """

    if check is None:
        check = check_native_runtime_symbols(ir, runtime_symbols)
    profiler.event(
        "support.native_runtime_symbol_check",
        declared_count=len(check.declared),
        missing_count=len(check.missing),
        bitcode_fragment_count=len(check.unsupported_bitcode_fragments),
    )
    if check.unsupported_bitcode_fragments:
        specs_by_symbol = bitcode_fragment_specs_by_symbol()
        preview_parts: list[str] = []
        for symbol in check.unsupported_bitcode_fragments[:8]:
            spec = specs_by_symbol.get(symbol)
            if spec is None:
                preview_parts.append(symbol)
            else:
                preview_parts.append(f"{symbol} ({spec.artifact}; {spec.reason})")
        preview = ", ".join(preview_parts)
        suffix = (
            ""
            if len(check.unsupported_bitcode_fragments) <= 8
            else f", ... ({len(check.unsupported_bitcode_fragments)} total)"
        )
        raise RuntimeError(
            "linked LLVM IR declares Tier B support helper(s), but cached "
            + f"bitcode materialization is not implemented yet: {preview}{suffix}"
        )
    if check.missing:
        preview = ", ".join(check.missing[:8])
        suffix = "" if len(check.missing) <= 8 else f", ... ({len(check.missing)} total)"
        raise RuntimeError(
            "linked LLVM IR declares Cy runtime symbol(s) that are not exported "
            + f"by lljit_native: {preview}{suffix}"
        )
    reserved_defined = defined_reserved_eh_runtime_symbols(ir)
    if reserved_defined:
        preview = ", ".join(reserved_defined[:8])
        suffix = (
            ""
            if len(reserved_defined) <= 8
            else f", ... ({len(reserved_defined)} total)"
        )
        raise RuntimeError(
            "linked LLVM IR must not define reserved EH runtime symbol(s): "
            + f"{preview}{suffix}"
        )


def _llvm_symbol_name(match: re.Match[str]) -> str:
    return next(group for group in match.groups() if group is not None)


def _validate_bitcode_fragment_artifact(spec: BitcodeFragmentSpec) -> None:
    """Reject Tier B artifacts that would reintroduce source/support hot paths."""

    artifact = spec.artifact
    path = PurePosixPath(artifact)
    if path.is_absolute() or ".." in path.parts:
        raise RuntimeError(
            f"Tier B bitcode fragment {spec.symbol} must use a package-relative "
            + f"artifact path: {artifact}"
        )
    if artifact == "support/support.ll" or artifact.endswith("/support/support.ll"):
        raise RuntimeError(
            f"Tier B bitcode fragment {spec.symbol} must not use the full support/support.ll module"
        )
    suffix = path.suffix
    if suffix in BITCODE_FRAGMENT_FORBIDDEN_SOURCE_SUFFIXES:
        raise RuntimeError(
            f"Tier B bitcode fragment {spec.symbol} must reference a built "
            + f"bitcode/IR artifact, not source file: {artifact}"
        )
    if suffix not in BITCODE_FRAGMENT_ALLOWED_SUFFIXES:
        allowed = ", ".join(sorted(BITCODE_FRAGMENT_ALLOWED_SUFFIXES))
        raise RuntimeError(
            f"Tier B bitcode fragment {spec.symbol} artifact must end with one "
            + f"of {allowed}: {artifact}"
        )


def _looks_like_native_runtime_symbol(name: str) -> bool:
    return (
        name.startswith(("cy_", "__cy_typeinfo_"))
        or name == ZERO_COST_EH_PERSONALITY_SYMBOL
        or name in NATIVE_RUNTIME_EXACT_SYMBOLS
    )


def _looks_like_compiler_generated_abi_symbol(name: str) -> bool:
    return (
        name.startswith(
            ("__cy_type_object_", "__cy_vref_", "__cy_interface_abi_")
        )
    )
