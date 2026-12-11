"""Empty runtime host shared by native IR provider responsibility modules."""

from __future__ import annotations

__all__: list[str] = ["NativeIRProviderHost"]


class NativeIRProviderHost:
    """Serves only as a static typing host; provides or shadows no capabilities at runtime."""
