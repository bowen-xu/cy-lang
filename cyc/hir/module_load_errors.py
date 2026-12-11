"""Public error types for the HIR module loading phase."""

from __future__ import annotations

from cyc.hir.source_location import SourceSpan

__all__: list[str] = ["ModuleLoadError"]


class ModuleLoadError(Exception):
    """Indicate a failure in module loading or frontend semantic orchestration."""

    def __init__(
        self,
        msg: str,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        self.span: SourceSpan | None = span
        self.source_path: str | None = source_path
        super().__init__(msg)

