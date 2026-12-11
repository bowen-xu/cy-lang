"""Provide a runtime host shared by LLVM type fragments without shadowing the composite MRO."""

from __future__ import annotations

__all__: list[str] = ["LLVMTypeCodegenHost"]


class LLVMTypeCodegenHost:
    """Carry the static host contract without declaring any LLVM type methods at runtime."""
