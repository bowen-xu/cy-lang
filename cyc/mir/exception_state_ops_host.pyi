"""Declare lowerer capabilities required by explicit exception state read/write roles."""

from typing import Protocol

from cyc.hir.nodes import HirType
from cyc.mir.exception_abi import (
    ExceptionObjectSlots,
    ExceptionObjectValues,
)
from cyc.mir.exception_lowering_contract import ExceptionLoweringStateSlots
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = ["ExplicitExceptionOpsHost"]

class ExplicitExceptionOpsHost(Protocol):
    """Declare capabilities required for exception state slot load/store."""

    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    _current_func: MirFunction

    def _exception_type_id(self, name: str) -> int: ...
    def _type_id(self, typ: HirType | None) -> int: ...
    def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...
    def _load_payload(self, slot: MirVar, name: str) -> MirVar: ...
    def _load_str(self, slot: MirVar, prefix: str) -> MirVar: ...
    def _store_empty_str(self, slot: MirVar, prefix: str) -> None: ...
    def _store_int64(self, slot: MirVar, value: int, prefix: str) -> None: ...
    def _store_var(self, slot: MirVar, value: MirVar) -> None: ...
    def _store_var_int64(self, slot: MirVar, value: MirVar) -> None: ...

    def _store_inactive_exception_state(
        self, target: ExceptionLoweringStateSlots
    ) -> None: ...
    def _store_exception_values(
        self,
        target: ExceptionLoweringStateSlots,
        values: ExceptionObjectValues,
        *,
        flag_name: str = "exc_on",
    ) -> None: ...
    def _load_exception_values_from_state(
        self, source: ExceptionLoweringStateSlots, name: str
    ) -> ExceptionObjectValues: ...
    def _load_exception_values_from_slots(
        self,
        type_slot: MirVar,
        message_slot: MirVar,
        payload_slot: MirVar,
        name: str,
        *,
        payload_class_name: str | None,
    ) -> ExceptionObjectValues: ...
    def _load_exception_object_values(
        self, source: ExceptionObjectSlots, name: str
    ) -> ExceptionObjectValues: ...
    def _exception_state_object_slots(
        self, source: ExceptionLoweringStateSlots
    ) -> ExceptionObjectSlots: ...
    def _exception_state_value_slot(
        self, source: ExceptionLoweringStateSlots, field_name: str
    ) -> MirVar: ...
    def _store_active_exception_state(
        self,
        target: ExceptionLoweringStateSlots,
        values: ExceptionObjectValues,
        *,
        flag_name: str = "exc_on",
        type_name: str = "exc_type_value",
        message_name: str = "exc_message_empty",
    ) -> None: ...
    def _store_active_exception_object(
        self,
        target: ExceptionObjectSlots,
        values: ExceptionObjectValues,
        *,
        type_name: str = "exc_type_value",
        message_name: str = "exc_message_empty",
    ) -> None: ...
    def _store_inactive_exception_object(
        self,
        target: ExceptionObjectSlots,
        *,
        type_name: str = "exc_type_none",
        message_name: str = "exc_message_empty",
    ) -> None: ...
    def _store_null_payload(self, payload_slot: MirVar) -> None: ...
