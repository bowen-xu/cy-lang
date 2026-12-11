"""Compatibility shim for the former private build backend helper module."""

from cyc.build_backend_helpers import (
    emit_capability_event,
    emit_link_plan_event,
    format_unavailable_linker_message,
    linker_diagnostic_hint,
    reject_source_like_archive_inputs,
    reject_source_like_link_inputs,
    support_runtime_archive_status,
    with_cy_support_runtime_link_artifacts,
    with_existing_cy_support_runtime_link_artifacts,
)

__all__: list[str] = [
    "emit_capability_event",
    "emit_link_plan_event",
    "format_unavailable_linker_message",
    "linker_diagnostic_hint",
    "reject_source_like_archive_inputs",
    "reject_source_like_link_inputs",
    "support_runtime_archive_status",
    "with_cy_support_runtime_link_artifacts",
    "with_existing_cy_support_runtime_link_artifacts",
]


def __getattr__(name: str) -> object:
    """Forward legacy private helpers on demand to preserve historical import paths."""

    compatibility = {
        "_emit_capability_event": emit_capability_event,
        "_emit_link_plan_event": emit_link_plan_event,
        "_format_unavailable_linker_message": format_unavailable_linker_message,
        "_linker_diagnostic_hint": linker_diagnostic_hint,
        "_reject_source_like_archive_inputs": reject_source_like_archive_inputs,
        "_reject_source_like_link_inputs": reject_source_like_link_inputs,
        "_support_runtime_archive_status": support_runtime_archive_status,
        "_with_cy_support_runtime_link_artifacts": with_cy_support_runtime_link_artifacts,
        "_with_existing_cy_support_runtime_link_artifacts": (
            with_existing_cy_support_runtime_link_artifacts
        ),
    }
    if name in compatibility:
        return compatibility[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
