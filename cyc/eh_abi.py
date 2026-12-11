"""Shared symbol names for the zero-cost exception runtime ABI."""

from __future__ import annotations

__all__: list[str] = [
    "EH_BEGIN_CATCH_SYMBOL",
    "EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL",
    "EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL",
    "EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL",
    "EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL",
    "EH_CLEANUP_STACK_DEACTIVATE_SYMBOL",
    "EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL",
    "EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL",
    "EH_CLEANUP_STACK_DRAIN_SYMBOL",
    "EH_CLEANUP_STACK_INIT_SYMBOL",
    "EH_CLEANUP_STACK_MARK_SYMBOL",
    "EH_CLEANUP_STACK_PUSH_SYMBOL",
    "EH_CLEANUP_STACK_WORDS",
    "EH_END_CATCH_SYMBOL",
    "EH_ENTER_ACTIVE_UNWIND_SYMBOL",
    "EH_IS_ACTIVE_UNWIND_SYMBOL",
    "EH_LEAVE_ACTIVE_UNWIND_SYMBOL",
    "EH_PERSONALITY_SYMBOL",
    "EH_RETHROW_SYMBOL",
    "EH_TERMINATE_SYMBOL",
    "EH_THROW_SYMBOL",
    "EH_TYPEINFO_PREFIX",
    "eh_typeinfo_symbol",
]

EH_PERSONALITY_SYMBOL = "__cy_personality_v0"
EH_THROW_SYMBOL = "cy_throw"
EH_RETHROW_SYMBOL = "cy_rethrow"
EH_BEGIN_CATCH_SYMBOL = "cy_begin_catch"
EH_END_CATCH_SYMBOL = "cy_end_catch"
EH_TERMINATE_SYMBOL = "cy_terminate"
EH_ENTER_ACTIVE_UNWIND_SYMBOL = "cy_eh_enter_active_unwind"
EH_LEAVE_ACTIVE_UNWIND_SYMBOL = "cy_eh_leave_active_unwind"
EH_IS_ACTIVE_UNWIND_SYMBOL = "cy_eh_is_active_unwind"
EH_CLEANUP_STACK_INIT_SYMBOL = "cy_cleanup_stack_init"
EH_CLEANUP_STACK_MARK_SYMBOL = "cy_cleanup_stack_mark"
EH_CLEANUP_STACK_PUSH_SYMBOL = "cy_cleanup_stack_push"
EH_CLEANUP_STACK_DEACTIVATE_SYMBOL = "cy_cleanup_stack_deactivate"
EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL = "cy_cleanup_stack_destroy_slot"
EH_CLEANUP_STACK_DRAIN_SYMBOL = "cy_cleanup_stack_drain"
EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL = "cy_cleanup_stack_drain_and_destroy"
EH_CLEANUP_STACK_WORDS = 35
EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL = "cy_caught_exception_type_id"
EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL = "cy_caught_exception_message_ptr"
EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL = "cy_caught_exception_message_len"
EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL = "cy_caught_exception_payload"
EH_TYPEINFO_PREFIX = "__cy_typeinfo_"


def eh_typeinfo_symbol(type_name: str) -> str:
    """Build the zero-cost EH typeinfo symbol for the specified exception type."""

    return f"{EH_TYPEINFO_PREFIX}{type_name}"
