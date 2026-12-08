"""维护活动异常清理期间二次异常的 terminate landing。

zero-cost EH 中，异常传播路径上的析构若再次抛出，语言契约要求立即终止，
不能继续执行剩余析构，也不能进入外围 handler。MIR 为每个函数复用一个
catch-all landing，析构调用在活动清理模式下以 invoke 连接到该 landing。
"""

from __future__ import annotations

from cyc.mir.eh import DEFAULT_EH_PERSONALITY, MirCatchClause, MirLandingPad
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["TERMINATE_LANDING_LABEL", "ensure_terminate_landing"]

TERMINATE_LANDING_LABEL = "eh_active_unwind_terminate"


def ensure_terminate_landing(function: MirFunction) -> str:
    """返回函数唯一的活动清理 terminate landing 标签，必要时创建。

    Args:
        function: 需要连接 terminate unwind edge 的 MIR 函数。

    Returns:
        catch-all landing block 的标签。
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
