"""Build backend 的稳定 capability report 模型。"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = ["CyBuildLinkCapabilityReport"]


@dataclass(frozen=True)
class CyBuildLinkCapabilityReport:
    """描述 native build/link backend 的能力、缺失项和诊断信息。"""

    available: bool
    backend: str
    missing: tuple[str, ...]
    message: str
    artifact_kind: str = "executable"
    strict_no_external_linker: bool = True
    details: dict[str, object] = field(default_factory=dict)
    diagnostic_hint: str = ""
