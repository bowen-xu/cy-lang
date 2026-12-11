"""Cy-facing LLJIT backend adapter.

This module is intentionally narrower than the ``lljit`` package. It owns Cy's
execution policy and profiler event names while delegating LLVM / ORC mechanics
to the native backend package.
"""

from __future__ import annotations

import hashlib
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from cyc.grounding.grounding_space import support_sources
from cyc.lljit_loader import lljit_backend_error_types, load_lljit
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

def _native_backend_failures() -> tuple[type[Exception], ...]:
    """Return error types allowed to be converted into reports during LLJIT capability/EH probing."""

    return (
        AttributeError,
        ImportError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        *lljit_backend_error_types(),
    )


@dataclass(frozen=True)
class CyJITOptions:
    """Describe the optimization level and EH constraints required for a Cy LLJIT execution."""

    opt_level: int = 0
    require_eh: bool = False
    module_name: str = "<jit>"


@dataclass(frozen=True)
class CyJITResult:
    """Store the exit code and backend status of an LLJIT execution."""

    exit_code: int
    backend: str
    used_eh: bool
    optimized: bool


@dataclass(frozen=True)
class CyJITEHReport:
    """Describe the native LLJIT probe result for Cy zero-cost EH."""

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
    """Describe the full capability check result for the Cy-facing LLJIT backend."""

    available: bool
    runtime_symbols: bool
    runtime_metadata: bool
    eh_supported: bool | None
    eh_runtime_symbols: bool | None
    cy_runtime_eh: bool | None
    missing: tuple[str, ...]
    message: str


class _JITProfiler(Protocol):
    """Describe the minimal profiler protocol required by the LLJIT adapter."""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """Return an LLJIT stage context."""

        ...

    def event(self, name: str, **meta: object) -> None:
        """Record an LLJIT event."""

        ...


class _RuntimeInfo(Protocol):
    """Describe native runtime capability metadata."""

    available: bool
    sources: tuple[str, ...]
    source_hash: str


class _EHProbe(Protocol):
    """Describe structured fields returned by the native EH probe."""

    supported: bool
    jitlink: bool
    eh_frame_registration: bool
    platform_unwind: bool
    safe_entry: bool
    message: str
    runtime_symbols: bool
    cy_runtime_eh: bool


class _LLJITModule(Protocol):
    """Describe the minimal module interface exposed by the Cy LLJIT loader to the adapter."""

    def run_ir(self, ir: str, **kwargs: object) -> int:
        """Execute LLVM IR and return the entrypoint exit code."""

        ...

    def link_ir_modules(
        self, main_ir: str, modules: list[str], **kwargs: object
    ) -> str:
        """Link the main module with dependency LLVM IR."""

        ...

    def cy_support_runtime_symbols(self) -> object:
        """Return the native Cy runtime symbol table."""

        ...

    def cy_support_runtime_info(self) -> _RuntimeInfo:
        """Return native Cy runtime source metadata."""

        ...

    def probe_cy_eh_support(self) -> _EHProbe:
        """Return the native zero-cost EH capability probe."""

        ...


def _load_lljit() -> _LLJITModule:
    module = load_lljit()
    typed_module = cast(_LLJITModule, cast(object, module))
    try:
        _ = typed_module.run_ir
    except AttributeError:
        raise RuntimeError(
            "lljit package is importable but does not expose the Cy run_ir backend"
        ) from None
    return typed_module


def _missing_lljit_attributes(module: object) -> tuple[str, ...]:
    """Return Cy-facing method names missing from the LLJIT facade."""

    typed_module = cast(_LLJITModule, module)
    accessors = (
        ("run_ir", lambda: typed_module.run_ir),
        ("link_ir_modules", lambda: typed_module.link_ir_modules),
        ("cy_support_runtime_symbols", lambda: typed_module.cy_support_runtime_symbols),
        ("cy_support_runtime_info", lambda: typed_module.cy_support_runtime_info),
        ("probe_cy_eh_support", lambda: typed_module.probe_cy_eh_support),
    )
    missing: list[str] = []
    for name, accessor in accessors:
        try:
            _ = accessor()
        except AttributeError:
            missing.append(name)
    return tuple(missing)


def _emit_capability_event(
    profiler: _JITProfiler, report: CyJITCapabilityReport
) -> CyJITCapabilityReport:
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
    """Determine whether a usable Cy LLJIT backend is available in the current environment."""

    return check_lljit_backend_capabilities().available


def check_lljit_backend_capabilities(
    *, require_eh: bool = False, profiler: _JITProfiler | None = None
) -> CyJITCapabilityReport:
    """Return the Cy-facing readiness state for the LLJIT backend."""

    profiler = profiler or NULL_COMPILER_PROFILER
    try:
        module = cast(_LLJITModule, cast(object, load_lljit()))
    except _native_backend_failures() as exc:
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

    missing = _missing_lljit_attributes(module)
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
                message=(
                    "lljit package is missing Cy backend attribute(s): "
                    f"{', '.join(missing)}"
                ),
            ),
        )

    try:
        runtime_symbols = bool(module.cy_support_runtime_symbols())
    except _native_backend_failures() as exc:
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
    except _native_backend_failures() as exc:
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
    runtime_sources = frozenset(str(source) for source in runtime_info.sources)
    if not runtime_info.available:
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
        details: list[str] = []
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
    runtime_source_hash = runtime_info.source_hash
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
    eh_runtime_symbols: bool | None = None
    cy_runtime_eh: bool | None = None
    message = "ok"
    if require_eh:
        report = probe_cy_eh_support(profiler=profiler)
        eh_supported = report.supported
        eh_runtime_symbols = report.runtime_symbols
        cy_runtime_eh = report.cy_runtime_eh
        message = report.message or (
            "ok" if report.supported else "EH support probe failed"
        )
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
            eh_runtime_symbols=eh_runtime_symbols,
            cy_runtime_eh=cy_runtime_eh,
            missing=(),
            message=message,
        ),
    )


def probe_cy_eh_support(*, profiler: _JITProfiler | None = None) -> CyJITEHReport:
    """Probe native LLJIT capabilities required for Cy zero-cost EH."""

    profiler = profiler or NULL_COMPILER_PROFILER
    with profiler.stage("support.lljit.probe_eh"):
        try:
            lljit = _load_lljit()
            report = lljit.probe_cy_eh_support()
        except _native_backend_failures() as exc:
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
        supported=report.supported,
        jitlink=report.jitlink,
        eh_frame_registration=report.eh_frame_registration,
        platform_unwind=report.platform_unwind,
        safe_entry=report.safe_entry,
        message=report.message,
        runtime_symbols=report.runtime_symbols,
        cy_runtime_eh=report.cy_runtime_eh,
    )


def execute_linked_ir_with_lljit(
    ir: str,
    *,
    options: CyJITOptions,
    profiler: _JITProfiler | None = None,
) -> CyJITResult:
    """Execute linked Cy LLVM IR through the native LLJIT backend."""

    profiler = profiler or NULL_COMPILER_PROFILER
    opt_level = parse_optimization_level(options.opt_level)
    capabilities = check_lljit_backend_capabilities(
        require_eh=options.require_eh, profiler=profiler
    )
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
    return frozenset(source for source in support_sources() if source.endswith(".cpp"))


def _expected_cy_support_runtime_source_hash() -> str:
    """Return the CMake-compatible hash for current Cy support runtime sources."""

    root = Path(__file__).resolve().parents[1]
    manifest = ""
    for source in sorted(_expected_cy_support_runtime_sources()):
        source_path = root / source
        digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
        manifest += f"{source}:{digest}\n"
    return hashlib.sha256(manifest.encode("utf-8")).hexdigest()
