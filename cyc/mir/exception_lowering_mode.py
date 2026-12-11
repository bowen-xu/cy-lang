"""Neutral model for MIR exception lowering modes."""

from enum import Enum

__all__: list[str] = ["ExceptionLoweringMode"]


class ExceptionLoweringMode(Enum):
    """Lowering strategy used for Cy exceptions in MIR."""

    LEGACY_STATE = "explicit_state"
    ZERO_COST = "zero_cost"
