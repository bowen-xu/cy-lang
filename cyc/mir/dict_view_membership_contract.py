"""Shared control-flow contract for dict-view membership lowering."""

from dataclasses import dataclass

from cyc.mir.ir import MirBasicBlock

__all__: list[str] = ["DictViewMembershipBlocks"]


@dataclass(slots=True)
class DictViewMembershipBlocks:
    """Hold the control-flow blocks for a single dict-view membership scan."""

    cond: MirBasicBlock
    body: MirBasicBlock
    found: MirBasicBlock
    step: MirBasicBlock
    merge: MirBasicBlock
