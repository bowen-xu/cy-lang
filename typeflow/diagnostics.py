"""Diagnostics and source origins for TypeFlow."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__: list[str] = ["Diagnostic", "DiagnosticSeverity", "Origin"]


@dataclass(frozen=True)
class Origin:
    """Represent the Origin domain object or collaborator in TypeFlow."""

    reason: str
    file: str | None = None
    line: int | None = None
    column: int | None = None
    node_id: str | None = None

    def label(self) -> str:
        """Provide the label operation for TypeFlow."""
        location = ""
        if self.file is not None:
            location = self.file
            if self.line is not None:
                location += f":{self.line}"
                if self.column is not None:
                    location += f":{self.column}"
        return f"{location}: {self.reason}" if location else self.reason


class DiagnosticSeverity(str, Enum):
    """Represent the DiagnosticSeverity domain object or collaborator in TypeFlow."""

    ERROR = "error"
    WARNING = "warning"
    NOTE = "note"


@dataclass(frozen=True)
class Diagnostic:
    """Represent the Diagnostic domain object or collaborator in TypeFlow."""

    message: str
    severity: DiagnosticSeverity = DiagnosticSeverity.ERROR
    origin: Origin | None = None
    notes: tuple[str, ...] = ()

    def format(self) -> str:
        """Provide the format operation for TypeFlow."""
        prefix = f"{self.severity.value}: {self.message}"
        if self.origin is not None:
            prefix += f" ({self.origin.label()})"
        if not self.notes:
            return prefix
        return "\n".join((prefix, *(f"  note: {note}" for note in self.notes)))
