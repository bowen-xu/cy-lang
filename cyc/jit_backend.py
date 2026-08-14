"""Cy-facing LLJIT backend adapter.

This module is intentionally narrower than the ``lljit`` package. It owns Cy's
execution policy and profiler event names while delegating LLVM / ORC mechanics
to the native backend package.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cyc.grounding.grounding_space import support_sources
from cyc.lljit_loader import load_lljit
from cyc.optimization import parse_optimization_level
from cyc.profiler import NULL_COMPILER_PROFILER

__all__: list[str] = [
    "CyJITCapabilityReport",
    "CyJITEHReport",
    "CyJITOptions",
    "CyJITResult",
    "check_lljit_backend_capabilities",
    "execute_linked_ir_with_lljit",
    "lljit_available",
    "probe_cy_eh_support",
]

_REQUIRED_LLJIT_ATTRIBUTES = (
    "run_ir",
    "link_ir_modules",
    "cy_support_runtime_symbols",
    "cy_support_runtime_info",
    "probe_cy_eh_support",
)


@dataclass(frozen=True)
class CyJITOptions:
    opt_level: int = 0
    require_eh: bool = False
    module_name: str = "<jit>"


@dataclass(frozen=True)
class CyJITResult:
    exit_code: int
    backend: str
    used_eh: bool
    optimized: bool


@dataclass(frozen=True)
class CyJITEHReport:
    supported: bool
    jitlink: bool
    eh_frame_registration: bool
    platform_unwind: bool
    safe_entry: bool
    message: str
    runtime_symbols: bool = False
    cy_runtime_eh: bool = False


@dataclass(frozen=True)
class CyJITCapabilityReport:
    available: bool
    runtime_symbols: bool
    runtime_metadata: bool
    eh_supported: bool | None
    eh_runtime_symbols: bool | None
    cy_runtime_eh: bool | None
    missing: tuple[str, ...]
    message: str


def _load_lljit() -> Any:
    module = load_lljit()
    if not hasattr(module, "run_ir"):
        raise RuntimeError("lljit package is importable but does not expose the Cy run_ir backend")
    return module


def _emit_capability_event(profiler, report: CyJITCapabilityReport) -> CyJITCapabilityReport:
    profiler.event(
        "support.lljit.capabilities",
        available=report.available,
        runtime_symbols=report.runtime_symbols,
        runtime_metadata=report.runtime_metadata,
        eh_supported=report.eh_supported,
        eh_runtime_symbols=report.eh_runtime_symbols,
        cy_runtime_eh=report.cy_runtime_eh,
        missing=list(report.missing),
        message=report.message,
    )
    return report


def lljit_available() -> bool:
    return check_lljit_backend_capabilities().available


def check_lljit_backend_capabilities(*, require_eh: bool = False, profiler=None) -> CyJITCapabilityReport:
    """Return the Cy-facing readiness state for the LLJIT backend."""

    profiler = profiler or NULL_COMPILER_PROFILER
    try:
        module = load_lljit()
    except Exception as exc:  # noqa: BLE001 - 外部 LLJIT capability 探测必须 fail closed。
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=False,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=("lljit",),
                message=f"{type(exc).__name__}: {exc}",
            ),
        )

    missing = tuple(name for name in _REQUIRED_LLJIT_ATTRIBUTES if not hasattr(module, name))
    if missing:
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=False,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=missing,
                message=f"lljit package is missing Cy backend attribute(s): {', '.join(missing)}",
            ),
        )

    try:
        runtime_symbols = bool(module.cy_support_runtime_symbols())
    except Exception as exc:  # noqa: BLE001 - 外部 LLJIT capability 探测必须 fail closed。
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=False,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=("cy_support_runtime_symbols",),
                message=f"{type(exc).__name__}: {exc}",
            ),
        )
    if not runtime_symbols:
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=False,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=("cy_support_runtime_symbols",),
                message="lljit native library was not built with Cy support runtime symbols",
            ),
        )

    try:
        runtime_info = module.cy_support_runtime_info()
    except Exception as exc:  # noqa: BLE001 - 外部 LLJIT capability 探测必须 fail closed。
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=True,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=("cy_support_runtime_info",),
                message=f"{type(exc).__name__}: {exc}",
            ),
        )
    expected_sources = _expected_cy_support_runtime_sources()
    runtime_sources = frozenset(str(source) for source in getattr(runtime_info, "sources", ()))
    if not bool(getattr(runtime_info, "available", False)):
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=True,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=("cy_support_runtime_info",),
                message="lljit native library does not report embedded Cy support runtime metadata",
            ),
        )
    if runtime_sources != expected_sources:
        missing_sources = tuple(sorted(expected_sources - runtime_sources))
        extra_sources = tuple(sorted(runtime_sources - expected_sources))
        details = []
        if missing_sources:
            details.append(f"missing sources: {', '.join(missing_sources)}")
        if extra_sources:
            details.append(f"unexpected sources: {', '.join(extra_sources)}")
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=True,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=("cy_support_runtime_sources",),
                message="lljit native Cy support runtime source list is out of sync"
                + (f" ({'; '.join(details)})" if details else ""),
            ),
        )
    expected_source_hash = _expected_cy_support_runtime_source_hash()
    runtime_source_hash = str(getattr(runtime_info, "source_hash", ""))
    if runtime_source_hash != expected_source_hash:
        return _emit_capability_event(
            profiler,
            CyJITCapabilityReport(
                available=False,
                runtime_symbols=True,
                runtime_metadata=False,
                eh_supported=None,
                eh_runtime_symbols=None,
                cy_runtime_eh=None,
                missing=("cy_support_runtime_source_hash",),
                message=(
                    "lljit native Cy support runtime source hash is out of sync "
                    f"(expected {expected_source_hash}, got {runtime_source_hash or '<missing>'})"
                ),
            ),
        )

    eh_supported: bool | None = None
    message = "ok"
    if require_eh:
        report = probe_cy_eh_support(profiler=profiler)
        eh_supported = report.supported
        message = report.message or ("ok" if report.supported else "EH support probe failed")
        if not report.supported:
            return _emit_capability_event(
                profiler,
                CyJITCapabilityReport(
                    available=False,
                    runtime_symbols=True,
                    runtime_metadata=True,
                    eh_supported=False,
                    eh_runtime_symbols=report.runtime_symbols,
                    cy_runtime_eh=report.cy_runtime_eh,
                    missing=("cy_eh_support",),
                    message=message,
                ),
            )

    return _emit_capability_event(
        profiler,
        CyJITCapabilityReport(
            available=True,
            runtime_symbols=True,
            runtime_metadata=True,
            eh_supported=eh_supported,
            eh_runtime_symbols=None if not require_eh else report.runtime_symbols,
            cy_runtime_eh=None if not require_eh else report.cy_runtime_eh,
            missing=(),
            message=message,
        ),
    )


def probe_cy_eh_support(*, profiler=None) -> CyJITEHReport:
    profiler = profiler or NULL_COMPILER_PROFILER
    with profiler.stage("support.lljit.probe_eh"):
        try:
            lljit = _load_lljit()
            report = lljit.probe_cy_eh_support()
        except Exception as exc:  # noqa: BLE001 - 外部 EH 探测必须返回结构化不可用结果。
            return CyJITEHReport(
                supported=False,
                jitlink=False,
                eh_frame_registration=False,
                platform_unwind=False,
                safe_entry=False,
                message=f"{type(exc).__name__}: {exc}",
                runtime_symbols=False,
                cy_runtime_eh=False,
            )
    return CyJITEHReport(
        supported=bool(getattr(report, "supported", False)),
        jitlink=bool(getattr(report, "jitlink", False)),
        eh_frame_registration=bool(getattr(report, "eh_frame_registration", False)),
        platform_unwind=bool(getattr(report, "platform_unwind", False)),
        safe_entry=bool(getattr(report, "safe_entry", False)),
        message=str(getattr(report, "message", "")),
        runtime_symbols=bool(getattr(report, "runtime_symbols", False)),
        cy_runtime_eh=bool(getattr(report, "cy_runtime_eh", False)),
    )


def execute_linked_ir_with_lljit(
    ir: str,
    *,
    options: CyJITOptions,
    profiler=None,
) -> CyJITResult:
    """Execute linked Cy LLVM IR through the native LLJIT backend."""

    profiler = profiler or NULL_COMPILER_PROFILER
    opt_level = parse_optimization_level(options.opt_level)
    capabilities = check_lljit_backend_capabilities(require_eh=options.require_eh, profiler=profiler)
    if not capabilities.available:
        raise RuntimeError(f"LLJIT backend unavailable: {capabilities.message}")
    with profiler.stage(
        "support.lljit.run_ir",
        module=options.module_name,
        opt_level=opt_level,
        require_eh=options.require_eh,
    ):
        lljit = _load_lljit()
        exit_code = int(
            lljit.run_ir(
                ir,
                opt_level=opt_level,
                module_name=options.module_name,
                entry_symbol="main",
                require_eh=options.require_eh,
                use_jitlink=True,
                profiler=profiler,
            )
        )
    return CyJITResult(
        exit_code=exit_code,
        backend="lljit",
        used_eh=options.require_eh,
        optimized=opt_level > 0,
    )


def _expected_cy_support_runtime_sources() -> frozenset[str]:
    return frozenset(
        source
        for source in support_sources()
        if source.endswith(".cpp")
    )


def _expected_cy_support_runtime_source_hash() -> str:
    """Return the CMake-compatible hash for current Cy support runtime sources."""

    root = Path(__file__).resolve().parents[1]
    manifest = ""
    for source in sorted(_expected_cy_support_runtime_sources()):
        source_path = root / source
        digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
        manifest += f"{source}:{digest}\n"
    return hashlib.sha256(manifest.encode("utf-8")).hexdigest()
