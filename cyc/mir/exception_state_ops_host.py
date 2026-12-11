"""Empty runtime host providing explicit exception-state read/write responsibilities."""

from __future__ import annotations

__all__: list[str] = ["ExplicitExceptionOpsHost"]


class ExplicitExceptionOpsHost:
    """Static capability anchor for exception-state operation mixins without runtime implementations."""
