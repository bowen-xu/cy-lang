"""Dict-view membership lowering 的共享控制流 contract。"""

from dataclasses import dataclass

from cyc.mir.ir import MirBasicBlock

__all__: list[str] = ["DictViewMembershipBlocks"]


@dataclass(slots=True)
class DictViewMembershipBlocks:
    """保存一次 dict-view membership 扫描的控制流 block。"""

    cond: MirBasicBlock
    body: MirBasicBlock
    found: MirBasicBlock
    step: MirBasicBlock
    merge: MirBasicBlock
