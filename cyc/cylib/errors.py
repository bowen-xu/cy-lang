"""Error types raised by the unified Cy library artifact subsystem."""

from __future__ import annotations

__all__: list[str] = [
    "CydCacheError",
    "CyiStubError",
    "CylibBuildError",
    "CylibError",
    "CylibFormatError",
    "CylibIntegrityError",
]


class CylibError(RuntimeError):
    """Base class for every `.cylib`, `.cyi`, and `.cyd` failure.

    Derives from ``RuntimeError`` so CLI commands report it like other
    compilation and linking failures.
    """


class CylibFormatError(CylibError):
    """Raised when bytes do not follow the `.cylib` / `.cyd` container format."""


class CylibIntegrityError(CylibError):
    """Raised when a fingerprint, digest, or ABI anchor does not match its content."""


class CylibBuildError(CylibError):
    """Raised when a source module cannot be packaged into a `.cylib`."""


class CyiStubError(CylibError):
    """Raised when a `.cyi` stub cannot be rendered or parsed."""


class CydCacheError(CylibError):
    """Raised when the incremental dynamic cache cannot satisfy a request."""
