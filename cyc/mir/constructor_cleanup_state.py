"""Cross-feature MIR state contract for constructor field cleanup."""

from __future__ import annotations

from typing import TypedDict

from cyc.mir.ir import MirVar

__all__: list[str] = ["ConstructorCleanupContext"]


class ConstructorCleanupContext(TypedDict):
    """Track initialized constructor fields and their cleanup guards."""

    class_name: str
    self_var: MirVar | None
    field_flags: dict[str, MirVar]
    initialized_fields: set[str]
