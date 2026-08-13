"""Adapters from external IRs into TypeFlow's independent model."""

from typeflow.adapters.cy_hir import CyHIRAdapter, cy_hir_node_coverage
from typeflow.adapters.hir import HIRAdapter, UnsupportedHIRNode

__all__ = [
    "CyHIRAdapter",
    "HIRAdapter",
    "UnsupportedHIRNode",
    "cy_hir_node_coverage",
]
