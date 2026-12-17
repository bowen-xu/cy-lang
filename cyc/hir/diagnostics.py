"""Structured diagnostic collection model shared across frontend lexing, parsing, and semantic analysis."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "CompilerDiagnostic",
    "DiagnosticLocation",
    "DiagnosticSeverity",
    "DiagnosticSink",
    "DiagnosticStage",
    "SemanticDiagnosticError",
    "exception_source_location",
    "strip_stage_prefix",
]


class SemanticDiagnosticError(Exception):
    """Base class for frontend name or type semantic errors carrying an optional source span and path."""

    span: SourceSpan | None
    source_path: str | None

    def __init__(
        self,
        message: str,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        self.span = span
        self.source_path = source_path
        super().__init__(message)

type DiagnosticSeverity = Literal["error", "warning", "information", "hint"]
type DiagnosticStage = Literal[
    "lexer",
    "parser",
    "import",
    "name_resolution",
    "type_inference",
    "const_eval",
]


@runtime_checkable
class _SpannedException(Protocol):
    """Minimal protocol for frontend exceptions carrying an optional source span and path."""

    span: SourceSpan | None
    source_path: str | None


@dataclass(frozen=True, slots=True)
class CompilerDiagnostic:
    """Represent a single structured diagnostic emitted by the compiler frontend."""

    message: str
    stage: DiagnosticStage
    severity: DiagnosticSeverity = "error"
    source_path: str | None = None
    span: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class DiagnosticLocation:
    """Source span and file path carried by a compiler exception; either may be unknown."""

    span: SourceSpan | None
    source_path: str | None


@dataclass(slots=True)
class DiagnosticSink:
    """Collect compiler diagnostics in source traversal order and maintain a span stack for active syntax nodes."""

    default_source_path: str | None = None
    _items: list[CompilerDiagnostic] = field(default_factory=list)
    _seen_keys: set[tuple[str, str, str | None, SourceSpan | None]] = field(
        default_factory=set
    )
    _span_stack: list[SourceSpan] = field(default_factory=list)

    @property
    def diagnostics(self) -> tuple[CompilerDiagnostic, ...]:
        """Return the read-only sequence of collected and deduplicated diagnostics."""
        return tuple(self._items)

    @property
    def has_errors(self) -> bool:
        """Report whether at least one error-level diagnostic has been recorded."""
        return any(item.severity == "error" for item in self._items)

    @property
    def current_span(self) -> SourceSpan | None:
        """Return the innermost valid non-synthetic source span currently being analyzed."""
        return self._span_stack[-1] if self._span_stack else None

    @contextmanager
    def push_span(self, span: SourceSpan | None) -> Generator[None]:
        """Push the current node's source span while analyzing a subtree.

        Args:
            span: Source span attached to the node; skipped if ``None`` or synthetic.
        """
        pushed = span is not None and not span.is_synthetic
        if pushed and span is not None:
            self._span_stack.append(span)
        try:
            yield
        finally:
            if pushed:
                _ = self._span_stack.pop()

    def add(
        self,
        message: str,
        *,
        stage: DiagnosticStage,
        severity: DiagnosticSeverity = "error",
        source_path: str | None = None,
        span: SourceSpan | None = None,
    ) -> None:
        """Record a structured diagnostic while avoiding duplicates at the same location with the same message.

        Args:
            message: User-readable error or note text.
            stage: Compiler stage that produced the diagnostic.
            severity: Diagnostic severity level.
            source_path: Associated source file path; defaults to ``default_source_path`` when omitted.
            span: Associated source span; falls back to ``current_span`` when omitted.
        """
        effective_path = (
            source_path if source_path is not None else self.default_source_path
        )
        effective_span = span if span is not None else self.current_span
        dedup_key = (stage, message, effective_path, effective_span)
        if dedup_key in self._seen_keys:
            return
        self._seen_keys.add(dedup_key)
        self._items.append(
            CompilerDiagnostic(
                message=message,
                stage=stage,
                severity=severity,
                source_path=effective_path,
                span=effective_span,
            )
        )

    def record_exception(
        self,
        error: Exception,
        *,
        stage: DiagnosticStage,
        source_path: str | None = None,
        fallback_span: SourceSpan | None = None,
    ) -> None:
        """Extract a readable message and span from a frontend exception and record them in this collector.

        Args:
            error: Caught lexical, syntax, or semantic exception.
            stage: Compiler stage where the exception occurred.
            source_path: Explicit source file path.
            fallback_span: Fallback declaration/statement span when neither the exception nor the active stack provides one.
        """
        err_span: SourceSpan | None = None
        err_path: str | None = None
        if isinstance(error, _SpannedException):
            err_span = error.span
            err_path = error.source_path
        chosen_span = err_span or self.current_span or fallback_span
        chosen_path = source_path or err_path or self.default_source_path
        raw_msg = strip_stage_prefix(str(error))
        self.add(
            raw_msg,
            stage=stage,
            severity="error",
            source_path=chosen_path,
            span=chosen_span,
        )


def exception_source_location(error: BaseException) -> DiagnosticLocation:
    """Read the source location carried by a compiler exception.

    Several unrelated exception base classes carry ``span`` and ``source_path`` attributes,
    so the structural probe is centralized here instead of being repeated by every consumer.

    Args:
        error: Exception raised by a compiler stage.

    Returns:
        The carried location, or a location with both fields unset when the exception type
        does not model one.
    """

    if not isinstance(error, _SpannedException):
        return DiagnosticLocation(span=None, source_path=None)
    return DiagnosticLocation(span=error.span, source_path=error.source_path)


def strip_stage_prefix(message: str) -> str:
    """Strip fixed prefixes from internal exception class names.

    The prefixes keep diagnostic text concise while the classes stay organized by stage.
    """

    for prefix in (
        "Name resolution error: ",
        "Type error: ",
        "Const eval error: ",
    ):
        if message.startswith(prefix):
            return message[len(prefix) :]
    return message
