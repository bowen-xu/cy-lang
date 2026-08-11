"""MIR 异常 lowering 模式的中性模型。"""

from enum import Enum

__all__: list[str] = ["ExceptionLoweringMode"]


class ExceptionLoweringMode(Enum):
    """Cy 异常在 MIR 中采用的 lowering 策略。"""

    LEGACY_STATE = "explicit_state"
    ZERO_COST = "zero_cost"
