"""MIR-level exception ABI helpers.

Zero-cost exception handling is the target default. This module keeps the
migration-period explicit state layout centralized for legacy shims and
unsupported boundaries, so those paths stay searchable and removable.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import HirFunction, HirPrimitiveType, HirRefType, HirType, HirUnresolvedType, HirUrefType, PrimitiveKind
from cyc.mir.ir import MirVar


EXC_STATE_PARAM = "__cy_legacy_exc_state"
EXCEPTION_STATE_TYPE_NAME = "LegacyExplicitState"
EXCEPTION_OBJECT_TYPE_NAME = "ExceptionObject"
EXCEPTION_RECORD_TYPE_NAME = "ExceptionRecord"
EXCLUDED_METHOD_NAMES = {"__del__"}


class ExceptionLoweringMode(Enum):
    """Compiler strategy for lowering Cy exceptions."""

    LEGACY_STATE = "explicit_state"
    ZERO_COST = "zero_cost"


# The target ABI is zero-cost by default. Lowering code must explicitly choose
# the legacy explicit-state mode only for compatibility shims or unsupported boundaries.
DEFAULT_EXCEPTION_LOWERING_MODE = ExceptionLoweringMode.ZERO_COST


@dataclass(frozen=True)
class ExceptionAbiField:
    """Named field in an exception ABI record-like value."""

    name: str
    index: int
    type: HirType


EXCEPTION_OBJECT_FIELDS = (
    ExceptionAbiField("type_id", 0, HirPrimitiveType(kind=PrimitiveKind.INT64)),
    ExceptionAbiField("message", 1, HirPrimitiveType(kind=PrimitiveKind.STR)),
    ExceptionAbiField("payload", 2, HirUrefType()),
)

_EXCEPTION_OBJECT_FIELD_TYPES = {field.name: field.type for field in EXCEPTION_OBJECT_FIELDS}


EXCEPTION_STATE_FIELDS = (
    ExceptionAbiField("flag", 0, HirPrimitiveType(kind=PrimitiveKind.INT64)),
    ExceptionAbiField("object", 1, HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)),
)


EXCEPTION_RECORD_FIELDS = (
    ExceptionAbiField("message", 0, _EXCEPTION_OBJECT_FIELD_TYPES["message"]),
    ExceptionAbiField("type_id", 1, _EXCEPTION_OBJECT_FIELD_TYPES["type_id"]),
    ExceptionAbiField("payload", 2, _EXCEPTION_OBJECT_FIELD_TYPES["payload"]),
)

_EXCEPTION_STATE_FIELDS_BY_NAME = {field.name: field for field in EXCEPTION_STATE_FIELDS}
_EXCEPTION_OBJECT_FIELDS_BY_NAME = {field.name: field for field in EXCEPTION_OBJECT_FIELDS}
_EXCEPTION_RECORD_FIELDS_BY_NAME = {field.name: field for field in EXCEPTION_RECORD_FIELDS}


def _exception_state_slot_suffix(field_name: str) -> str:
    return "type" if field_name == "type_id" else field_name


@dataclass
class LegacyExplicitStateSlots:
    """Slots carrying the active exception flag plus the nested exception object."""

    flag: MirVar
    object: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    abi_arg: MirVar | None = None
    propagates_to_caller: bool = False
    payload_class_name: str | None = None

    def field_slots(self) -> list[MirVar]:
        return [self.flag, self.object]

    def as_arg_list(self) -> list[MirVar]:
        return [self.abi_arg] if self.abi_arg is not None else self.field_slots()

    def as_meta(self) -> dict[str, MirVar]:
        meta = {
            "flag": self.flag,
            "object": self.object,
            "type_id": self.type_id,
            "message": self.message,
            "payload": self.payload,
        }
        if self.abi_arg is not None:
            meta["state"] = self.abi_arg
        return meta


@dataclass(frozen=True)
class ExceptionObjectSlots:
    """Slots for the current nested ``ExceptionObject`` ABI value."""

    object: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    payload_class_name: str | None = None

    def as_meta(self) -> dict[str, MirVar]:
        return {
            "object": self.object,
            "type_id": self.type_id,
            "message": self.message,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class ExceptionBindingStateSlots:
    """Exception state slots associated with an ``except ... as`` binding."""

    object: MirVar
    message: MirVar
    type_id: MirVar
    payload: MirVar
    payload_class_name: str | None = None


@dataclass(frozen=True)
class ExceptionObjectValues:
    """Runtime values representing one active exception in the current ABI."""

    type_id: int | MirVar
    message: MirVar | None
    payload: MirVar | None
    payload_class_name: str | None = None


def exception_object_values(
    *,
    type_id: int | MirVar,
    message: MirVar | None,
    payload: MirVar | None,
    payload_class_name: str | None = None,
) -> ExceptionObjectValues:
    return ExceptionObjectValues(
        type_id=type_id,
        message=message,
        payload=payload,
        payload_class_name=payload_class_name,
    )


def exception_object_value_field(values: ExceptionObjectValues, field_name: str) -> int | MirVar | None:
    if field_name == "payload_class_name":
        return values.payload_class_name
    if exception_object_field(field_name) is None:
        raise KeyError(f"Unknown exception object values field {field_name}")
    if field_name == "type_id":
        return values.type_id
    if field_name == "message":
        return values.message
    if field_name == "payload":
        return values.payload
    raise AssertionError(f"Unhandled ExceptionObject field {field_name}")


@dataclass(frozen=True)
class HiddenLegacyExplicitStateParam:
    """Hidden ABI parameter plus field slots derived from it."""

    param: MirVar
    slots: LegacyExplicitStateSlots


def builtin_exception_type_id(type_id_fn, name: str) -> int:
    """Return the stable type id for a currently supported built-in exception."""
    if name not in BUILTIN_EXCEPTIONS:
        raise NotImplementedError(f"raise currently supports only built-in exceptions, got {name}")
    return type_id_fn(HirUnresolvedType(name=name))


def exception_state_value_type() -> HirUnresolvedType:
    return HirUnresolvedType(name=EXCEPTION_STATE_TYPE_NAME)


def exception_record_value_type() -> HirUnresolvedType:
    return HirUnresolvedType(name=EXCEPTION_RECORD_TYPE_NAME)


def exception_object_value_type() -> HirUnresolvedType:
    return HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)


def is_exception_record_type(typ) -> bool:
    return isinstance(typ, HirUnresolvedType) and typ.name == EXCEPTION_RECORD_TYPE_NAME


def exception_state_field(field_name: str) -> ExceptionAbiField | None:
    return _EXCEPTION_STATE_FIELDS_BY_NAME.get(field_name)


def exception_state_field_index(field_name: str) -> int | None:
    field = exception_state_field(field_name)
    return field.index if field is not None else None


def exception_state_field_type(field_name: str) -> HirType | None:
    field = exception_state_field(field_name)
    return field.type if field is not None else None


def exception_state_slot(slots: dict[str, object], field_name: str):
    if exception_state_field(field_name) is None:
        return None
    return slots.get(field_name)


def exception_state_object_slots(state: LegacyExplicitStateSlots) -> ExceptionObjectSlots:
    return ExceptionObjectSlots(
        object=state.object,
        type_id=state.type_id,
        message=state.message,
        payload=state.payload,
        payload_class_name=state.payload_class_name,
    )


def exception_object_slot(slots: ExceptionObjectSlots, field_name: str) -> MirVar | None:
    if field_name == "object":
        return slots.object
    if exception_object_field(field_name) is None:
        return None
    if field_name == "type_id":
        return slots.type_id
    if field_name == "message":
        return slots.message
    if field_name == "payload":
        return slots.payload
    return None


def exception_state_value_slot(state: LegacyExplicitStateSlots, field_name: str) -> MirVar:
    slot = exception_object_slot(exception_state_object_slots(state), field_name)
    if slot is None or field_name == "object":
        raise KeyError(f"Unknown exception state value field {field_name}")
    return slot


def exception_object_field(field_name: str) -> ExceptionAbiField | None:
    return _EXCEPTION_OBJECT_FIELDS_BY_NAME.get(field_name)


def exception_object_field_index(field_name: str) -> int | None:
    field = exception_object_field(field_name)
    return field.index if field is not None else None


def exception_object_field_type(field_name: str) -> HirType | None:
    field = exception_object_field(field_name)
    return field.type if field is not None else None


def exception_record_field(field_name: str) -> ExceptionAbiField | None:
    return _EXCEPTION_RECORD_FIELDS_BY_NAME.get(field_name)


def exception_record_field_index(field_name: str) -> int | None:
    field = exception_record_field(field_name)
    return field.index if field is not None else None


def exception_record_field_type(field_name: str) -> HirType | None:
    field = exception_record_field(field_name)
    return field.type if field is not None else None


def set_except_binding_state(
    except_decl,
    state: LegacyExplicitStateSlots,
    *,
    payload_class_name: str | None,
) -> None:
    except_decl._except_state_slots = ExceptionBindingStateSlots(
        object=state.object,
        message=state.message,
        type_id=state.type_id,
        payload=state.payload,
        payload_class_name=payload_class_name,
    )


def except_binding_state(except_decl) -> ExceptionBindingStateSlots | None:
    return getattr(except_decl, "_except_state_slots", None)


def except_binding_object_slots(except_decl) -> ExceptionObjectSlots | None:
    state = except_binding_state(except_decl)
    if state is None:
        return None
    return ExceptionObjectSlots(
        object=state.object,
        type_id=state.type_id,
        message=state.message,
        payload=state.payload,
        payload_class_name=state.payload_class_name,
    )


def except_binding_state_slot(except_decl, field_name: str) -> MirVar | None:
    slots = except_binding_object_slots(except_decl)
    if slots is None:
        return None
    return exception_object_slot(slots, field_name)


def exception_object_slots(prefix: str | MirVar, *, payload_class_name: str | None = None) -> ExceptionObjectSlots:
    name = prefix.name.lstrip("%") if isinstance(prefix, MirVar) else prefix
    object_var = prefix if isinstance(prefix, MirVar) else MirVar(name=f"%{name}", type=exception_object_value_type())
    slots = {
        field.name: MirVar(name=f"%{name}_{_exception_state_slot_suffix(field.name)}", type=field.type)
        for field in EXCEPTION_OBJECT_FIELDS
    }
    return ExceptionObjectSlots(
        object=object_var,
        type_id=slots["type_id"],
        message=slots["message"],
        payload=slots["payload"],
        payload_class_name=payload_class_name,
    )


def exception_state_slots(
    prefix: str,
    *,
    abi_arg: MirVar | None = None,
    propagates_to_caller: bool = False,
) -> LegacyExplicitStateSlots:
    state_slots = {
        field.name: MirVar(name=f"%{prefix}_{_exception_state_slot_suffix(field.name)}", type=field.type)
        for field in EXCEPTION_STATE_FIELDS
    }
    object_slots = {
        field.name: MirVar(name=f"%{prefix}_{_exception_state_slot_suffix(field.name)}", type=field.type)
        for field in EXCEPTION_OBJECT_FIELDS
    }
    return LegacyExplicitStateSlots(
        flag=state_slots["flag"],
        object=state_slots["object"],
        type_id=object_slots["type_id"],
        message=object_slots["message"],
        payload=object_slots["payload"],
        abi_arg=abi_arg,
        propagates_to_caller=propagates_to_caller,
    )


def exception_state_param_type() -> HirRefType:
    return HirRefType(exception_state_value_type())


def hidden_exception_param_vars() -> HiddenLegacyExplicitStateParam:
    param = MirVar(name=f"%{EXC_STATE_PARAM}", type=exception_state_param_type())
    return HiddenLegacyExplicitStateParam(
        param=param,
        slots=exception_state_slots(
            EXC_STATE_PARAM,
            abi_arg=param,
            propagates_to_caller=True,
        ),
    )


def append_hidden_exception_params(params: list[MirVar], hidden: HiddenLegacyExplicitStateParam) -> None:
    params.append(hidden.param)


def method_public_name(func: HirFunction) -> str:
    source = func.source_name or func.name
    owner = getattr(func, "_owner_class_name", None)
    if owner:
        prefix = f"{owner}__"
        if source.startswith(prefix):
            return source[len(prefix):]
    return source


def hir_function_allows_explicit_exception_state_abi(func: HirFunction) -> bool:
    if func.name == "main":
        return False
    return True


def function_requires_explicit_exception_state_fallback(
    func,
    supports_zero_cost,
) -> bool:
    return (
        isinstance(func, HirFunction)
        and hir_function_allows_explicit_exception_state_abi(func)
        and not supports_zero_cost(func)
    )


def exception_lowering_mode_for_zero_cost_support(supports_zero_cost: bool) -> ExceptionLoweringMode:
    return ExceptionLoweringMode.ZERO_COST if supports_zero_cost else ExceptionLoweringMode.LEGACY_STATE


def function_exception_lowering_mode(
    func,
    supports_zero_cost,
    *,
    lowered_name: str | None = None,
    forced_explicit_names: set[str] | frozenset[str] | None = None,
) -> ExceptionLoweringMode:
    """Choose the exception lowering mode through the centralized ABI policy."""
    forced_explicit_names = forced_explicit_names or frozenset()
    if lowered_name is not None and lowered_name in forced_explicit_names:
        return ExceptionLoweringMode.LEGACY_STATE
    return exception_lowering_mode_for_zero_cost_support(
        isinstance(func, HirFunction) and supports_zero_cost(func)
    )


def hir_method_allows_explicit_exception_state_abi(func: HirFunction) -> bool:
    return method_public_name(func) not in EXCLUDED_METHOD_NAMES


def hir_function_uses_explicit_exception_abi_for_mode(
    func: HirFunction,
    mode: ExceptionLoweringMode,
    *,
    is_method: bool,
) -> bool:
    if mode == ExceptionLoweringMode.ZERO_COST:
        return False
    if is_method:
        return hir_method_allows_explicit_exception_state_abi(func)
    return hir_function_allows_explicit_exception_state_abi(func)


def set_explicit_exception_state_abi_marker(
    mir_func,
    hir_func: HirFunction,
    mode: ExceptionLoweringMode,
    *,
    is_method: bool,
) -> None:
    """Set the migration-period explicit-state ABI marker on a MIR function."""

    mir_func.uses_explicit_exception_state_abi = hir_function_uses_explicit_exception_abi_for_mode(
        hir_func,
        mode,
        is_method=is_method,
    )


def uses_explicit_exception_state_abi(func) -> bool:
    mode = getattr(func, "exception_lowering_mode", DEFAULT_EXCEPTION_LOWERING_MODE)
    if mode is None:
        mode = DEFAULT_EXCEPTION_LOWERING_MODE
    return mode == ExceptionLoweringMode.LEGACY_STATE and bool(getattr(func, "uses_explicit_exception_state_abi", False))


def append_exception_state_args(args: list[MirVar], state: LegacyExplicitStateSlots | None) -> bool:
    if state is None:
        return False
    state_args = state.as_arg_list()
    if len(args) >= len(state_args) and args[-len(state_args):] == state_args:
        return False
    args.extend(state_args)
    return True


def legacy_exception_state_arg_slots(state) -> list[MirVar] | None:
    """Return MIR argument slots for the migration-period explicit state, if present."""
    if not isinstance(state, LegacyExplicitStateSlots):
        return None
    return state.as_arg_list()
