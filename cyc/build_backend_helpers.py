"""Input validation, runtime artifacts, and diagnostic policies for the build backend."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, cast

from cyc.build_backend_models import CyBuildLinkCapabilityReport
from cyc.lljit_loader import lljit_backend_error_types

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


def _native_backend_failures() -> tuple[type[Exception], ...]:
    """Return error types allowed to be converted into diagnostics by runtime artifact capability checks."""

    return (
        AttributeError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        *lljit_backend_error_types(),
    )


_SOURCE_LIKE_LINK_SUFFIXES = {
    ".c",
    ".cc",
    ".cpp",
    ".cxx",
    ".m",
    ".mm",
    ".cy",
    ".ll",
    ".bc",
}


class _BuildProfiler(Protocol):
    """Describe the minimal event logger used by build capability helpers."""

    def event(self, name: str, **meta: object) -> None:
        """Record a capability or linker plan event."""


class _RuntimeArtifactProvider(Protocol):
    """Declare the compatibility interface for LLJIT support runtime artifacts."""

    def cy_support_runtime_link_artifacts(self) -> Sequence[str]:
        """Return all support runtime artifact paths."""

        ...

    def cy_support_runtime_archive_path(self) -> str | None:
        """Return a single support runtime archive path."""

        ...


def _reject_source_like_link_inputs(
    *, artifact_kind: str, paths: Sequence[str], profiler: _BuildProfiler
) -> None:
    bad_path = _first_source_like_path(paths)
    if bad_path is None:
        return
    profiler.event(
        "build.linker.capabilities",
        available=False,
        backend="lljit",
        missing=["prebuilt_object_inputs"],
        message=f"in-process {artifact_kind} linking requires prebuilt object/archive inputs",
        artifact_kind=artifact_kind,
        strict_no_external_linker=True,
        external_tool_subprocess=False,
    )
    raise RuntimeError(
        f"in-process {artifact_kind} linking requires prebuilt object/archive inputs; "
        + f"got source or IR input {bad_path!r}"
    )


def _reject_source_like_archive_inputs(
    paths: Sequence[str], *, profiler: _BuildProfiler
) -> None:
    bad_path = _first_source_like_path(paths)
    if bad_path is None:
        return
    profiler.event(
        "build.archive.capabilities",
        available=False,
        backend="lljit",
        missing=["prebuilt_object_inputs"],
        message="static archive creation requires prebuilt object inputs",
        external_tool_subprocess=False,
    )
    raise RuntimeError(
        "static archive creation requires prebuilt object inputs; "
        + f"got source or IR input {bad_path!r}"
    )


def _first_source_like_path(paths: Sequence[str]) -> str | None:
    for path in paths:
        suffix = Path(str(path)).suffix.lower()
        if suffix in _SOURCE_LIKE_LINK_SUFFIXES:
            return str(path)
    return None


def _emit_capability_event(
    profiler: _BuildProfiler, report: CyBuildLinkCapabilityReport
) -> None:
    profiler.event(
        "build.linker.capabilities",
        available=report.available,
        backend=report.backend,
        missing=list(report.missing),
        message=report.message,
        artifact_kind=report.artifact_kind,
        strict_no_external_linker=report.strict_no_external_linker,
        external_tool_subprocess=False,
        details=dict(report.details),
        diagnostic_hint=report.diagnostic_hint,
    )


def _support_runtime_archive_status(
    lljit: object,
) -> tuple[tuple[str, ...], dict[str, object]]:
    """Return missing items/details for final-artifact Cy support runtime linkage."""

    try:
        artifacts = _cy_support_runtime_link_artifacts(lljit)
    except _native_backend_failures() as exc:
        return (
            ("cy_support_runtime_archive",),
            {
                "support_runtime_archive_found": False,
                "support_runtime_archive_error": f"{type(exc).__name__}: {exc}",
            },
        )
    if not artifacts:
        return (
            ("cy_support_runtime_archive",),
            {
                "support_runtime_archive_found": False,
                "support_runtime_archive_path": "",
                "support_runtime_archive_count": 0,
            },
        )
    missing_paths = [path for path in artifacts if not Path(path).is_file()]
    if missing_paths:
        return (
            ("cy_support_runtime_archive",),
            {
                "support_runtime_archive_found": False,
                "support_runtime_archive_path": str(missing_paths[0]),
                "support_runtime_archive_count": len(artifacts),
            },
        )
    return (
        (),
        {
            "support_runtime_archive_found": True,
            "support_runtime_archive_path": artifacts[0],
            "support_runtime_archive_count": len(artifacts),
        },
    )


def _cy_support_runtime_link_artifacts(lljit: object) -> tuple[str, ...]:
    provider = cast(_RuntimeArtifactProvider, lljit)
    try:
        return tuple(str(path) for path in provider.cy_support_runtime_link_artifacts())
    except AttributeError:
        try:
            archive = provider.cy_support_runtime_archive_path()
        except AttributeError:
            return ()
        return () if not archive else (str(archive),)


def _with_cy_support_runtime_link_artifacts(
    lljit: object, extra_objects: Sequence[str]
) -> list[str]:
    artifacts = _cy_support_runtime_link_artifacts(lljit)
    objects = [str(path) for path in extra_objects]
    for artifact in artifacts:
        if artifact not in objects:
            objects.append(artifact)
    return objects


def _with_existing_cy_support_runtime_link_artifacts(
    lljit: object,
    extra_objects: Sequence[str],
    *,
    artifact_kind: str,
    profiler: _BuildProfiler,
) -> list[str]:
    missing, details = _support_runtime_archive_status(lljit)
    if missing:
        _emit_link_plan_event(
            profiler,
            artifact_kind=artifact_kind,
            available=False,
            missing=missing,
            message=(
                f"in-process {artifact_kind} linker planning requires a "
                + "package-built Cy support runtime archive"
            ),
            details=details,
        )
        raise RuntimeError(
            f"in-process {artifact_kind} linker planning requires a package-built "
            + "Cy support runtime archive"
        )
    return _with_cy_support_runtime_link_artifacts(lljit, extra_objects)


def _emit_link_plan_event(
    profiler: _BuildProfiler,
    *,
    artifact_kind: str,
    available: bool,
    missing: tuple[str, ...],
    message: str,
    details: dict[str, object] | None = None,
    argument_count: int | None = None,
) -> None:
    meta: dict[str, object] = {
        "available": available,
        "backend": "lljit",
        "missing": list(missing),
        "message": message,
        "artifact_kind": artifact_kind,
        "strict_no_external_linker": True,
        "external_tool_subprocess": False,
        "details": dict(details or {}),
    }
    if argument_count is not None:
        meta["argument_count"] = argument_count
    profiler.event("build.linker.plan", **meta)


def _format_unavailable_linker_message(report: CyBuildLinkCapabilityReport) -> str:
    detail_summary = _format_linker_details(report.details)
    suffix_parts: list[str] = []
    if detail_summary:
        suffix_parts.append(f"details: {detail_summary}")
    if report.diagnostic_hint:
        suffix_parts.append(f"hint: {report.diagnostic_hint}")
    if not suffix_parts:
        return report.message
    return f"{report.message} ({'; '.join(suffix_parts)})"


def _format_linker_details(details: dict[str, object]) -> str:
    ordered_keys = (
        "lld_config_found",
        "lld_headers_found",
        "lld_link_libraries_found",
        "support_runtime_archive_found",
        "support_runtime_archive_path",
        "lld_include_dir",
        "lld_library_dir",
        "lld_common_library",
        "lld_macho_library",
    )
    parts: list[str] = []
    for key in ordered_keys:
        if key not in details:
            continue
        value = details[key]
        if value in (None, ""):
            continue
        parts.append(f"{key}={_format_detail_value(value)}")
    return ", ".join(parts)


def _format_detail_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _linker_diagnostic_hint(
    missing: tuple[str, ...], details: dict[str, object]
) -> str:
    """Return an actionable hint for unavailable final-artifact linking."""

    if "lljit" in missing:
        return "install or build the lljit native backend before requesting final artifact linking"
    if "cy_support_runtime_archive" in missing:
        return (
            "rebuild lljit so the package includes liblljit_cy_support_runtime.a "
            "for final Cy artifact linking"
        )
    if "in_process_lld" in missing or _lld_probe_incomplete(details):
        return (
            "install an LLVM/LLD build that includes LLD headers and libraries, "
            "then rebuild lljit with lld_DIR, CMAKE_PREFIX_PATH, LLJIT_LLD_ROOT, "
            "LLJIT_LLD_INCLUDE_DIR plus LLJIT_LLD_LIBRARY_DIR, or explicit "
            "LLJIT_LLD_COMMON_LIBRARY/LLJIT_LLD_MACHO_LIBRARY"
        )
    if any(item.startswith("link_") for item in missing):
        return "rebuild lljit with the required in-process linker capability enabled"
    return ""


def _lld_probe_incomplete(details: dict[str, object]) -> bool:
    lld_keys = ("lld_config_found", "lld_headers_found", "lld_link_libraries_found")
    return any(details.get(key) is False for key in lld_keys)


# Public responsibility aliases: keep legacy private implementations to preserve internal helper calls and history.
# patch seam。
emit_capability_event = _emit_capability_event
emit_link_plan_event = _emit_link_plan_event
format_unavailable_linker_message = _format_unavailable_linker_message
linker_diagnostic_hint = _linker_diagnostic_hint
reject_source_like_archive_inputs = _reject_source_like_archive_inputs
reject_source_like_link_inputs = _reject_source_like_link_inputs
support_runtime_archive_status = _support_runtime_archive_status
with_cy_support_runtime_link_artifacts = _with_cy_support_runtime_link_artifacts
with_existing_cy_support_runtime_link_artifacts = (
    _with_existing_cy_support_runtime_link_artifacts
)
