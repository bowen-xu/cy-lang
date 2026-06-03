"""MIR-level exception ABI helpers.

The current compiler still lowers exceptions through function-local slots. This
module names that state explicitly so cross-function propagation can evolve
toward a hidden exception-state parameter without spreading ad-hoc flag/type
pairs through lowering code.
"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import HirFunction, HirPrimitiveType, HirRefType, HirUnresolvedType, PrimitiveKind
from cyc.mir.ir import MirInstr, MirVar, Opcode


EXC_FLAG_PARAM = "__cy_exc_flag"
EXC_TYPE_PARAM = "__cy_exc_type"
EXC_MESSAGE_PARAM = "__cy_exc_message"
EXCLUDED_METHOD_NAMES = {"__del__"}


@dataclass(frozen=True)
class ExceptionStateSlots:
    """Slots carrying the active exception flag, type id, and message payload."""

    flag: MirVar
    type_id: MirVar
    message: MirVar
    propagates_to_caller: bool = False


def builtin_exception_type_id(type_id_fn, name: str) -> int:
    """Return the stable type id for a currently supported built-in exception."""
    if name not in BUILTIN_EXCEPTIONS:
        raise NotImplementedError(f"raise currently supports only built-in exceptions, got {name}")
    return type_id_fn(HirUnresolvedType(name=name))


def exception_state_param_type() -> HirRefType:
    return HirRefType(HirPrimitiveType(kind=PrimitiveKind.INT64))


def hidden_exception_param_vars() -> ExceptionStateSlots:
    typ = exception_state_param_type()
    message_type = HirRefType(HirPrimitiveType(kind=PrimitiveKind.STR))
    return ExceptionStateSlots(
        flag=MirVar(name=f"%{EXC_FLAG_PARAM}", type=typ),
        type_id=MirVar(name=f"%{EXC_TYPE_PARAM}", type=typ),
        message=MirVar(name=f"%{EXC_MESSAGE_PARAM}", type=message_type),
        propagates_to_caller=True,
    )


def is_hidden_exception_param_set(params: list[MirVar]) -> bool:
    return (
        len(params) >= 3
        and params[-3].name == f"%{EXC_FLAG_PARAM}"
        and params[-2].name == f"%{EXC_TYPE_PARAM}"
        and params[-1].name == f"%{EXC_MESSAGE_PARAM}"
    )


def method_public_name(func: HirFunction) -> str:
    source = func.source_name or func.name
    owner = getattr(func, "_owner_class_name", None)
    if owner:
        prefix = f"{owner}__"
        if source.startswith(prefix):
            return source[len(prefix):]
    return source


def function_uses_exception_abi(func: HirFunction) -> bool:
    if func.name == "main":
        return False
    return True


def method_uses_exception_abi(func: HirFunction) -> bool:
    return method_public_name(func) not in EXCLUDED_METHOD_NAMES


def append_exception_state_args(args: list[MirVar], state: ExceptionStateSlots | None) -> bool:
    if state is None:
        return False
    if (
        len(args) >= 3
        and args[-3].name == state.flag.name
        and args[-2].name == state.type_id.name
        and args[-1].name == state.message.name
    ):
        return False
    args.extend([state.flag, state.type_id, state.message])
    return True


def patch_exception_abi_calls(functions) -> None:
    abi_names = {func.name for func in functions if func.uses_exception_abi}
    for func in functions:
        if not func.uses_exception_abi or not is_hidden_exception_param_set(func.params):
            continue
        state = ExceptionStateSlots(
            flag=func.params[-3],
            type_id=func.params[-2],
            message=func.params[-1],
            propagates_to_caller=True,
        )
        for block in func.blocks.values():
            for instr in block.instructions:
                if instr.opcode != Opcode.CALL:
                    continue
                if instr.lhs is None or instr.lhs.kind != "const":
                    continue
                callee = instr.lhs.value if instr.lhs else None
                if callee not in abi_names:
                    continue
                args = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, list) else []
                append_exception_state_args(args, state)
