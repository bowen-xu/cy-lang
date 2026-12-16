"""MIR lowering for index-based loop forms."""

from __future__ import annotations

from cyc.mir.array_index_loops import ArrayIndexLoopLoweringMixin
from cyc.mir.tuple_index_loops import TupleIndexLoopLoweringMixin

__all__: list[str] = ["IndexLoopLoweringMixin"]


class IndexLoopLoweringMixin(
    ArrayIndexLoopLoweringMixin,
    TupleIndexLoopLoweringMixin,
):
    """Lower built-in sequence loops that can be represented by indexes."""
