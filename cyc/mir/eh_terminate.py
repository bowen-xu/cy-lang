"""Maintain the terminate landing for secondary exceptions during active exception cleanup.

In zero-cost EH, if a destructor throws again on the exception propagation path,
the language contract requires immediate termination without running remaining
destructors or entering outer handlers. MIR reuses one catch-all landing per
function, and destructor calls connect to it via invoke in active cleanup mode.
"""

from __future__ import annotations

from cyc.mir.eh import DEFAULT_EH_PERSONALITY, MirCatchClause, MirLandingPad
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["TERMINATE_LANDING_LABEL", "ensure_terminate_landing"]

TERMINATE_LANDING_LABEL = "eh_active_unwind_terminate"


def ensure_terminate_landing(function: MirFunction) -> str:
    """Return the function's unique active-cleanup terminate landing label, creating it if needed.

    Args:
        function: MIR function requiring a terminate unwind edge connection.

    Returns:
        Label of the catch-all landing block.
    """

    if TERMINATE_LANDING_LABEL in function.landing_blocks:
        return TERMINATE_LANDING_LABEL
    if TERMINATE_LANDING_LABEL in function.blocks:
        raise RuntimeError("terminate landing label collides with an ordinary block")
    block = function.new_block(TERMINATE_LANDING_LABEL)
    landing_pad = MirLandingPad(
        label=block.label,
        cleanup=False,
        catches=[MirCatchClause(type_name=None, type_id=None, target_label=block.label)],
    )
    landing_pad.result = MirVar(name=f"%{block.label}_lp")
    function.locals.append(landing_pad.result)
    function.landing_blocks[block.label] = landing_pad
    if function.personality is None:
        function.personality = DEFAULT_EH_PERSONALITY
    block.terminator = MirInstr(
        opcode=Opcode.EH_TERMINATE,
        lhs=MirOperand(kind="var", value=landing_pad.result),
    )
    return block.label
