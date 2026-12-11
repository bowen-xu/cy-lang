"""Stable capability report model for the build backend."""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = ["CyBuildLinkCapabilityReport"]


@dataclass(frozen=True)
class CyBuildLinkCapabilityReport:
    """Describe capabilities, missing items, and diagnostics for a native build/link backend."""

    available: bool
    backend: str
    missing: tuple[str, ...]
    message: str
    artifact_kind: str = "executable"
    strict_no_external_linker: bool = True
    details: dict[str, object] = field(default_factory=dict)
    diagnostic_hint: str = ""
