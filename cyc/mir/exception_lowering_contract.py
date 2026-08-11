"""raise 与 zero-cost cleanup lowering 的强类型状态契约。"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ExceptionLoweringStateSlots",
    "ExceptionTryTransferFrame",
]


@dataclass(slots=True)
class ExceptionLoweringStateSlots:
    """保存 legacy 显式异常状态使用的全部 MIR slot。

    该模型仅表达仍由异常 lowering helper 消费的固定布局；zero-cost EH
    主线不会创建这类状态。
    """

    flag: MirVar
    object: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    payload_class_name: str | None = None
    propagates_to_caller: bool = False


@dataclass(frozen=True, slots=True)
class ExceptionTryTransferFrame:
    """记录 legacy try transfer 的显式检查目标。"""

    check_label: str | None
