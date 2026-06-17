"""Adapters from external IRs into TypeFlow's independent model."""

from typeflow.adapters.hir import HIRAdapter, UnsupportedHIRNode
from typeflow.adapters.cy_hir import CyHIRAdapter

__all__ = [
    "CyHIRAdapter",
    "HIRAdapter",
    "UnsupportedHIRNode",
]
