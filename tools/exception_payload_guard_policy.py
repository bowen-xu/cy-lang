"""Required source markers for the user-exception payload escape guard."""

from __future__ import annotations

__all__: list[str] = []


REQUIRED_USER_EXCEPTION_PAYLOAD_ESCAPE_GUARD_PATTERNS: dict[str, tuple[str, ...]] = {
    # These evidence names are stable audit outputs; source markers target current public APIs,
    # and no longer rely on pre-refactor private mixin method names or dynamic field access text.
    "persistent_storage": (
        "def statement_stores_payload_ref(",
        "def persistent_storage_alias_names(",
        "def expression_targets_persistent_storage(",
    ),
    "helper_call_arguments": ("def statement_passes_payload_ref_to_call(",),
    "read_only_helper_arguments": (
        "def _payload_ref_call_arg_is_safe_read_only(",
        "def payload_ref_call_param_for_arg(",
        "def _function_uses_user_exception_payload_ref_param_read_only(",
    ),
    "read_only_helper_borrowed_return": ("def _expr_is_direct_borrowed_payload_ref_return(",),
    "read_only_helper_borrowed_return_alias": (
        "def payload_ref_escape_alias_info(",
        "def expression_is_payload_ref_alias(",
    ),
    "read_only_helper_borrowed_return_alias_chain": (
        "def expression_yields_payload_ref_alias(",
        "def payload_ref_escape_alias_info(",
    ),
    "read_only_helper_borrowed_return_call_alias": (
        "def expression_is_payload_ref_alias(",
        "def expression_yields_payload_ref_alias(",
    ),
    "read_only_helper_borrowed_return_branch": (
        "def return_escapes_payload_ref(",
        "def return_syntactically_escapes_user_exception_payload_ref(",
    ),
    "read_only_helper_borrowed_return_chain": (
        "def _expr_is_direct_borrowed_payload_ref_return(",
        "def payload_ref_call_param_for_arg(",
    ),
    "read_only_helper_borrowed_return_keyword_chain": (
        "call.kw_unpack_args",
        "call.kwargs",
    ),
    "read_only_helper_borrowed_return_method_chain": (
        "def payload_ref_method_receiver_is_safe_read_only(",
        "def payload_ref_call_param_for_arg(",
    ),
    "read_only_helper_keyword_arguments": (
        "def payload_ref_call_param_for_arg(",
        "call.kw_unpack_args",
    ),
    "read_only_helper_payload_ref_containers": (
        "def type_is_user_exception_payload_ref_container(",
        "def expression_is_payload_ref_container_literal(",
    ),
    "read_only_helper_borrowed_container_return": (
        "def _expr_is_direct_borrowed_payload_ref_container_return(",
    ),
    "read_only_method_borrowed_container_return": (
        "def payload_ref_method_receiver_is_safe_read_only(",
        "def type_is_user_exception_payload_ref_container(",
    ),
    "read_only_method_borrowed_return": (
        "def _expr_is_direct_borrowed_payload_ref_return(",
        "def payload_ref_method_receiver_is_safe_read_only(",
    ),
    "read_only_method_receivers": (
        "def payload_ref_method_receiver(",
        "def payload_ref_method_receiver_is_safe_read_only(",
    ),
    "exception_record_container_read_only_helper": (
        "def exception_record_container_view_param_is_safe(",
        "def type_contains_exception_record_view(",
        "def expr_references_exception_record_container_only_as_safe_view(",
    ),
    "local_container_mutation": (
        "def payload_ref_container_mutation(",
        "def payload_ref_mutated_container_name(",
    ),
    "local_object_field_alias": (
        "def expression_yields_payload_ref_container_alias(",
        "def expression_targets_persistent_storage(",
    ),
    "local_alias_groups": (
        "local_alias_groups",
        "def link_local_alias(",
    ),
    "statement_scoped_alias_info": ("until_stmt",),
    "recursive_return_types": (
        "def type_contains_ref_to_user_exception_class(",
        "is_variant_family_type",
    ),
    "function_level_gate": (
        "def _statement_uses_payload_ref_lifetime_unsafely(",
        "def statement_mutates_payload_ref(",
        "def catch_return_is_supported(",
    ),
}

LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS: frozenset[str] = frozenset(
    {
        "cyc/mir/exception_abi.py",
        "cyc/mir/exception_context.py",
    }
)
