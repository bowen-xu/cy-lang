"""MIR-level exception ABI helpers.

The current compiler still lowers exceptions through function-local slots. This
module names that state explicitly so cross-function propagation can evolve
toward a hidden exception-state parameter without spreading ad-hoc flag/type
pairs through lowering code.
"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import HirFunction, HirPrimitiveType, HirRefType, HirUnresolvedType, HirUrefType, PrimitiveKind
from cyc.mir.ir import MirVar, Opcode


EXC_STATE_PARAM = "__cy_exc_state"
EXCEPTION_STATE_TYPE_NAME = "ExceptionState"
EXCLUDED_METHOD_NAMES = {"__del__"}


@dataclass
class ExceptionStateSlots:
    """Slots carrying the active exception flag, type id, and message payload."""

    flag: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    abi_arg: MirVar | None = None
    propagates_to_caller: bool = False
    payload_class_name: str | None = None

    def field_slots(self) -> list[MirVar]:
        return [self.flag, self.type_id, self.message, self.payload]

    def as_arg_list(self) -> list[MirVar]:
        return [self.abi_arg] if self.abi_arg is not None else self.field_slots()

    def as_meta(self) -> dict[str, MirVar]:
        meta = {"flag": self.flag, "type_id": self.type_id, "message": self.message, "payload": self.payload}
        if self.abi_arg is not None:
            meta["state"] = self.abi_arg
        return meta


@dataclass(frozen=True)
class HiddenExceptionStateParam:
    """Hidden ABI parameter plus field slots derived from it."""

    param: MirVar
    slots: ExceptionStateSlots


def builtin_exception_type_id(type_id_fn, name: str) -> int:
    """Return the stable type id for a currently supported built-in exception."""
    if name not in BUILTIN_EXCEPTIONS:
        raise NotImplementedError(f"raise currently supports only built-in exceptions, got {name}")
    return type_id_fn(HirUnresolvedType(name=name))


def exception_state_value_type() -> HirUnresolvedType:
    return HirUnresolvedType(name=EXCEPTION_STATE_TYPE_NAME)


def exception_state_param_type() -> HirRefType:
    return HirRefType(exception_state_value_type())


def hidden_exception_param_vars() -> HiddenExceptionStateParam:
    param = MirVar(name=f"%{EXC_STATE_PARAM}", type=exception_state_param_type())
    return HiddenExceptionStateParam(
        param=param,
        slots=ExceptionStateSlots(
            flag=MirVar(name=f"%{EXC_STATE_PARAM}_flag", type=HirPrimitiveType(kind=PrimitiveKind.INT64)),
            type_id=MirVar(name=f"%{EXC_STATE_PARAM}_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64)),
            message=MirVar(name=f"%{EXC_STATE_PARAM}_message", type=HirPrimitiveType(kind=PrimitiveKind.STR)),
            payload=MirVar(name=f"%{EXC_STATE_PARAM}_payload", type=HirUrefType()),
            abi_arg=param,
            propagates_to_caller=True,
        ),
    )


def append_hidden_exception_params(params: list[MirVar], hidden: HiddenExceptionStateParam) -> None:
    params.append(hidden.param)


def is_hidden_exception_param_set(params: list[MirVar]) -> bool:
    if not params:
        return False
    return params[-1].name == f"%{EXC_STATE_PARAM}"


def exception_state_param_from_hidden_params(params: list[MirVar]) -> HiddenExceptionStateParam:
    if not is_hidden_exception_param_set(params):
        raise ValueError("function does not end with hidden exception ABI params")
    hidden = hidden_exception_param_vars()
    return HiddenExceptionStateParam(param=params[-1], slots=hidden.slots)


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
    state_args = state.as_arg_list()
    if len(args) >= len(state_args) and args[-len(state_args):] == state_args:
        return False
    args.extend(state_args)
    return True


def patch_exception_abi_calls(functions) -> None:
    abi_names = {func.name for func in functions if func.uses_exception_abi}
    for func in functions:
        if not func.uses_exception_abi or not is_hidden_exception_param_set(func.params):
            continue
        state = exception_state_param_from_hidden_params(func.params).slots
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
