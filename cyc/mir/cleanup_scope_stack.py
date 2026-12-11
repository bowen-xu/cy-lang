"""MIR scoped cleanup stack and control-flow cleanup lowering."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import (
    AggregateCleanupMetadata,
    CleanupEntry,
    CleanupKind,
    CleanupLoopInfo,
    CleanupLoweringContext,
    CleanupRangeContext,
    required_class_cleanup_metadata,
    required_current_block,
    required_current_function,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "CleanupScopeLoweringOrchestrator",
    "CleanupScopeStackLoweringMixin",
]


def _required_cleanup_type(entry: CleanupEntry) -> HirType:
    """Return the HIR type metadata that a cleanup entry must carry."""

    if isinstance(entry.metadata, AggregateCleanupMetadata):
        return entry.metadata.value_type
    if isinstance(entry.metadata, HirType):
        return entry.metadata
    raise TypeError(f"{entry.kind} cleanup requires HIR type metadata")


def _synthetic_span_ctx(host: CleanupLoweringContext) -> AbstractContextManager[None]:
    active_func = cast(
        MirFunction | None,
        host._current_func,  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
    )
    return (
        active_func.push_synthetic_debug_span()
        if active_func is not None
        else nullcontext()
    )


@dataclass(slots=True)
class CleanupScopeLoweringOrchestrator:
    """Explicit entry point owning cleanup scope and loop-exit cleanup."""

    host: CleanupLoweringContext

    def emit_pending_destructors(self) -> None:
        """Emit remaining function-level ownership cleanup for the current exit path."""

        with _synthetic_span_ctx(self.host):
            CleanupScopeStackLoweringMixin._emit_pending_destructors(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with cleanup mixin
                self.host
            )

    def enter_scope(self) -> None:
        """Record the cleanup starting point for a new lexical scope."""

        CleanupScopeStackLoweringMixin._enter_scope(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with cleanup mixin
            self.host
        )

    def leave_scope(self) -> None:
        """Exit the lexical scope and emit its ownership cleanup in reverse order."""

        with _synthetic_span_ctx(self.host):
            CleanupScopeStackLoweringMixin._leave_scope(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with cleanup mixin
                self.host
            )

    def loop_info(
        self,
        merge_label: str,
        continue_label: str,
    ) -> CleanupLoopInfo:
        """Create loop control-flow metadata carrying the cleanup starting point."""

        return cast(
            CleanupLoopInfo,
            CleanupScopeStackLoweringMixin._loop_info(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with cleanup mixin
                self.host,
                merge_label,
                continue_label,
            ),
        )

    def emit_control_flow_cleanup(self, loop_info: CleanupLoopInfo) -> None:
        """Emit cleanup required to exit the loop at break/continue boundaries."""

        with _synthetic_span_ctx(self.host):
            CleanupScopeStackLoweringMixin._emit_control_flow_cleanup(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with cleanup mixin
                self.host, loop_info
            )

    def emit_temp_cleanup_entries(
        self,
        entries: Sequence[CleanupEntry],
        *,
        active_unwind: bool = False,
    ) -> None:
        """Clean up compiler temporaries in the given entries in reverse order while keeping user variables alive."""

        CleanupScopeStackLoweringMixin._emit_temp_cleanup_entries(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with cleanup mixin
            self.host, entries, active_unwind=active_unwind
        )

    def emit_single_temp_cleanup(self, temp_name: str) -> None:
        """Clean up and remove a single compiler temporary without affecting user variables created inside the loop body."""

        CleanupScopeStackLoweringMixin._emit_single_temp_cleanup(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with cleanup mixin
            self.host, temp_name
        )


class CleanupScopeStackLoweringMixin:
    """Maintain the scoped cleanup stack and emit cleanups in reverse order according to ownership state."""

    if TYPE_CHECKING:

        @property
        def _active_cleanup_range_context(self) -> CleanupRangeContext | None: ...

        @_active_cleanup_range_context.setter
        def _active_cleanup_range_context(
            self, _value: CleanupRangeContext | None
        ) -> None: ...

    def _set_active_cleanup_range_context(
        self, value: CleanupRangeContext | None
    ) -> None:
        """Install the active range for recursive cleanup emission."""

        self._active_cleanup_range_context = value

    def _emit_pending_destructors(self: CleanupLoweringContext) -> None:
        current_func = cast(MirFunction | None, self._current_func)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        if current_func is None or current_block is None:
            return
        if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            self._emit_dynamic_cleanup_drain(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                mark=None,
                active_unwind=False,
            )
            current_block = self._current_block  # pyright: ignore[reportPrivateUsage]  # cleanup may switch block
            current_block.cleanup_emitted_start = 0
            return
        self._emit_cleanup_range(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            0, len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        )
        # Exit only terminates the current path; keep the lexical stack so other branches generate their own cleanup.
        current_block = self._current_block  # pyright: ignore[reportPrivateUsage]  # cleanup may switch block
        current_block.cleanup_emitted_start = 0

    def _enter_scope(self: CleanupLoweringContext) -> None:
        self._scope_stack.append(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        )

    def _emit_temp_cleanup_entries(
        self: CleanupLoweringContext,
        entries: Sequence[CleanupEntry],
        *,
        active_unwind: bool = False,
    ) -> None:
        """Clean up compiler temporaries starting with ``%`` in the given slice in reverse order, keeping user variables intact."""

        for entry in reversed(entries):
            if not entry.variable_name.startswith("%"):
                continue
            current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            if current_block is None or current_block.terminator is not None:
                break
            allocation = self._alloc_for_name(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            if self._cleanup_owner_moved(entry.kind, allocation):  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                continue
            if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                if allocation is None:
                    continue
                slot_var = self._dynamic_slot_vars.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                if slot_var is not None:
                    self._emit_dynamic_cleanup_destroy_slot(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                        slot_var, active_unwind=active_unwind
                    )
            else:
                self._emit_cleanup_entry(entry)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract

    def _emit_single_temp_cleanup(
        self: CleanupLoweringContext,
        temp_name: str,
    ) -> None:
        """Clean up and remove a single compiler temporary (e.g., a loop iterator temporary)."""

        target_entry: CleanupEntry | None = None
        for index in range(len(self._cleanup_vars) - 1, -1, -1):  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            if self._cleanup_vars[index].variable_name == temp_name:  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                target_entry = self._cleanup_vars.pop(index)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                break
        if target_entry is None:
            return
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        if current_block is None or current_block.terminator is not None:
            return
        self._emit_temp_cleanup_entries(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            [target_entry], active_unwind=False
        )

    def _leave_scope(self: CleanupLoweringContext) -> None:
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        if not self._scope_stack or current_block is None:  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            return
        saved_length = self._scope_stack.pop()  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        current_length = len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        if current_length <= saved_length:
            return
        # User variables belong to function scope; only clean up compiler temporaries (prefixed with %) when exiting a control-flow block.
        tail = self._cleanup_vars[saved_length:current_length]  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        user_entries = [
            entry for entry in tail if not entry.variable_name.startswith("%")
        ]
        temp_entries = [
            entry for entry in tail if entry.variable_name.startswith("%")
        ]
        self._cleanup_vars[saved_length:current_length] = user_entries  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        if not temp_entries:
            return
        cleaned_start = current_block.cleanup_emitted_start
        already_cleaned = (
            current_block.terminator is not None
            and cleaned_start is not None
            and cleaned_start <= saved_length
        )
        if current_block.terminator is not None or already_cleaned:
            return
        self._emit_temp_cleanup_entries(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            temp_entries, active_unwind=False
        )

    def _loop_info(
        self: CleanupLoweringContext,
        merge_label: str,
        continue_label: str,
    ) -> CleanupLoopInfo:
        info: CleanupLoopInfo = {
            "merge": merge_label,
            "continue": continue_label,
            "cleanup_start": len(self._cleanup_vars),  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            "break_emitted": False,
        }
        return info

    def _emit_control_flow_cleanup(
        self: CleanupLoweringContext, loop_info: CleanupLoopInfo
    ) -> None:
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        if current_block is None:
            return
        start = loop_info["cleanup_start"]
        end = len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
        if end <= start:
            return
        # break/continue only clean up compiler temporaries inside the loop body; user variables live until overwritten or function exit.
        temp_entries = [
            entry
            for entry in self._cleanup_vars[start:end]  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            if entry.variable_name.startswith("%")
        ]
        if not temp_entries:
            return
        self._emit_temp_cleanup_entries(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            temp_entries, active_unwind=False
        )
        current_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # cleanup may change the current block
        previous = current_block.cleanup_emitted_start
        current_block.cleanup_emitted_start = (
            start if previous is None else min(previous, start)
        )

    def _emit_cleanup_range(self: CleanupLoweringContext, start: int, end: int) -> None:
        for index in range(end - 1, start - 1, -1):
            entry = self._cleanup_vars[index]  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            allocation = self._alloc_for_name(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            if self._cleanup_owner_moved(entry.kind, allocation):  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
                continue
            previous_context = self._active_cleanup_range_context  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            # Protocol property is implemented by the session facade; this write
            # temporarily narrows the cleanup range for recursive emission.
            context = (start, index)
            self._set_active_cleanup_range_context(context)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            try:
                self._emit_cleanup_entry(entry)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract
            finally:
                self._set_active_cleanup_range_context(previous_context)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup-scope host contract

    def _emit_guarded_aggregate_cleanup(
        self: CleanupLoweringContext,
        entry: CleanupEntry,
        metadata: AggregateCleanupMetadata,
    ) -> None:
        """Unregister the current owner before destruction starts to avoid double cleanup during exception unwinding."""
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
        active = function.new_var("aggregate_cleanup_initialized")
        active.type = metadata.initialized_flag.type
        block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=active,
                lhs=MirOperand(kind="var", value=metadata.initialized_flag),
            )
        )
        cleanup = function.new_block("aggregate_guarded_cleanup")
        done = function.new_block("aggregate_guarded_done")
        block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=active),
            rhs=MirOperand(kind="const", value=(cleanup.label, done.label)),
        )
        self._set_current_block(cleanup)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
        self._store_class_cleanup_initialized_flag(metadata.initialized_flag, False)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
        self._emit_cleanup_entry(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            CleanupEntry(entry.kind, entry.variable_name, metadata.value_type)
        )
        required_current_block(self._current_block).terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=done.label)
        )
        self._set_current_block(done)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host

    def _emit_cleanup_entry(self: CleanupLoweringContext, entry: CleanupEntry) -> None:
        if isinstance(entry.metadata, AggregateCleanupMetadata):
            self._emit_guarded_aggregate_cleanup(entry, entry.metadata)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
            return
        if entry.kind == "class":
            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is None:
                self._emit_class_destructor(  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
                    entry.variable_name,
                    metadata.class_name,
                )
            else:
                self._emit_guarded_class_destructor(  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
                    entry.variable_name,
                    metadata.class_name,
                    metadata.initialized_flag,
                )
            return

        if entry.kind == "type_object_owned_result":
            self._emit_type_object_owned_result_free(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
            return

        value_type = _required_cleanup_type(entry)
        if entry.kind == "variant":
            if not is_variant_family_type(value_type):
                raise TypeError("variant cleanup requires variant type metadata")
            variant_type = value_type
            self._emit_variant_destructor(entry.variable_name, variant_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "tuple":
            if not isinstance(value_type, HirTupleType):
                raise TypeError("tuple cleanup requires tuple type metadata")
            self._emit_tuple_destructor(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "list":
            if not isinstance(value_type, (HirListType, HirDictType, HirSetType)):
                raise TypeError("container cleanup requires container type metadata")
            self._emit_container_free(entry.variable_name, "list", value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "dict":
            if not isinstance(value_type, (HirListType, HirDictType, HirSetType)):
                raise TypeError("container cleanup requires container type metadata")
            self._emit_container_free(entry.variable_name, "dict", value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "set":
            if not isinstance(value_type, (HirListType, HirDictType, HirSetType)):
                raise TypeError("container cleanup requires container type metadata")
            self._emit_container_free(entry.variable_name, "set", value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "array":
            if not isinstance(value_type, HirArrayType):
                raise TypeError("array cleanup requires array type metadata")
            self._emit_array_destructor(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "callable":
            if not isinstance(value_type, HirFuncType):
                raise TypeError("callable cleanup requires function type metadata")
            self._emit_callable_free(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "iterator":
            self._emit_iterator_free(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        elif entry.kind == "dict_view":
            self._emit_dict_view_free(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract

    def _cleanup_range_has_effect(
        self: CleanupLoweringContext, start: int, end: int
    ) -> bool:
        bounded_end = min(end, len(self._cleanup_vars))  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        if bounded_end <= start:
            return False
        return any(
            self._cleanup_entry_has_effect(entry)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
            for entry in self._cleanup_vars[start:bounded_end]  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        )

    def _cleanup_entry_has_effect(
        self: CleanupLoweringContext, entry: CleanupEntry
    ) -> bool:
        allocation = self._alloc_for_name(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        if self._cleanup_owner_moved(entry.kind, allocation):  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
            return False
        if entry.kind == "class":
            class_name = required_class_cleanup_metadata(entry).class_name
            return class_name is not None and self._class_has_cleanup_effect(class_name)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup-scope host contract
        return True

    def _cleanup_owner_moved(
        self: CleanupLoweringContext,
        kind: CleanupKind,
        allocation: MirVar | None,
    ) -> bool:
        if allocation is None:
            return False
        if kind == "list":
            return allocation.cleanup_ownership_was_moved("list")
        if kind == "dict":
            return allocation.cleanup_ownership_was_moved("dict")
        if kind == "set":
            return allocation.cleanup_ownership_was_moved("set")
        if kind == "array":
            return allocation.cleanup_ownership_was_moved("array")
        if kind == "variant":
            return allocation.cleanup_ownership_was_moved("variant")
        if kind == "class":
            return allocation.cleanup_ownership_was_moved("class")
        if kind == "iterator":
            return allocation.cleanup_ownership_was_moved("iterator")
        if kind == "callable":
            return allocation.callable_environment_was_moved
        if kind == "tuple":
            return allocation.tuple_environment_was_moved
        return False
