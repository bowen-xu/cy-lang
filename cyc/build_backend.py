"""Cy build backend capability checks.

This module is deliberately narrower than ``cyc.support``. It reports whether
the native backend can produce final file artifacts without invoking
``clang++`` / ``c++`` / the platform linker.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from cyc.lljit_loader import load_lljit
from cyc.profiler import NULL_COMPILER_PROFILER


@dataclass(frozen=True)
class CyBuildLinkCapabilityReport:
    available: bool
    backend: str
    missing: tuple[str, ...]
    message: str
    artifact_kind: str = "executable"
    strict_no_external_linker: bool = True
    details: dict[str, object] = field(default_factory=dict)
    diagnostic_hint: str = ""


def check_in_process_linker_capabilities(*, profiler=None) -> CyBuildLinkCapabilityReport:
    """Report whether ``cy build`` can link executables in-process."""

    return _check_final_artifact_linker_capabilities(
        artifact_kind="executable",
        capability_api="executable_linker_capabilities",
        default_missing=("link_executable",),
        unavailable_message="in-process executable linking is unavailable",
        profiler=profiler,
    )


def check_in_process_shared_library_linker_capabilities(*, profiler=None) -> CyBuildLinkCapabilityReport:
    """Report whether ``cy build`` can link shared libraries in-process."""

    return _check_final_artifact_linker_capabilities(
        artifact_kind="shared-library",
        capability_api="shared_library_linker_capabilities",
        default_missing=("link_shared_library",),
        unavailable_message="in-process shared-library linking is unavailable",
        profiler=profiler,
    )


def _check_final_artifact_linker_capabilities(
    *,
    artifact_kind: str,
    capability_api: str,
    default_missing: tuple[str, ...],
    unavailable_message: str,
    profiler=None,
) -> CyBuildLinkCapabilityReport:
    """Report whether the native backend can link a final artifact in-process."""

    profiler = profiler or NULL_COMPILER_PROFILER
    try:
        lljit = load_lljit()
    except Exception as exc:
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend="lljit",
            missing=("lljit",),
            message=f"{type(exc).__name__}: {exc}",
            artifact_kind=artifact_kind,
            diagnostic_hint=_linker_diagnostic_hint(("lljit",), {}),
        )
        _emit_capability_event(profiler, report)
        return report

    capability_fn = getattr(lljit, capability_api, None)
    if capability_fn is None:
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend="lljit",
            missing=(capability_api,),
            message=(
                f"the Cy LLJIT backend does not expose {artifact_kind} linker capabilities; "
                "external clang++/c++ linking is disabled"
            ),
            artifact_kind=artifact_kind,
            diagnostic_hint=_linker_diagnostic_hint((capability_api,), {}),
        )
        _emit_capability_event(profiler, report)
        return report

    native_report = capability_fn()
    support_missing, support_details = _support_runtime_archive_status(lljit)
    if not native_report.available:
        details = dict(getattr(native_report, "details", {}))
        details.update(support_details)
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend=getattr(native_report, "backend", "lljit"),
            missing=tuple(getattr(native_report, "missing", default_missing)),
            message=str(getattr(native_report, "message", unavailable_message)),
            artifact_kind=artifact_kind,
            strict_no_external_linker=bool(getattr(native_report, "strict_no_external_linker", True)),
            details=details,
            diagnostic_hint=_linker_diagnostic_hint(
                tuple(getattr(native_report, "missing", default_missing)),
                details,
            ),
        )
        _emit_capability_event(profiler, report)
        return report

    if support_missing:
        details = dict(getattr(native_report, "details", {}))
        details.update(support_details)
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend=getattr(native_report, "backend", "lljit"),
            missing=support_missing,
            message=(
                f"in-process {artifact_kind} linking requires a package-built "
                "Cy support runtime archive"
            ),
            artifact_kind=artifact_kind,
            strict_no_external_linker=bool(getattr(native_report, "strict_no_external_linker", True)),
            details=details,
            diagnostic_hint=_linker_diagnostic_hint(support_missing, details),
        )
        _emit_capability_event(profiler, report)
        return report

    report = CyBuildLinkCapabilityReport(
        available=True,
        backend=getattr(native_report, "backend", "lljit"),
        missing=(),
        message=str(getattr(native_report, "message", "ok")),
        artifact_kind=artifact_kind,
        strict_no_external_linker=bool(getattr(native_report, "strict_no_external_linker", True)),
        details={**dict(getattr(native_report, "details", {})), **support_details},
        diagnostic_hint="",
    )
    _emit_capability_event(profiler, report)
    return report


def require_in_process_linker(*, profiler=None, context: str) -> CyBuildLinkCapabilityReport:
    """Return the in-process linker capability report or raise a contextual error."""

    report = check_in_process_linker_capabilities(profiler=profiler)
    if report.available:
        return report
    raise RuntimeError(
        f"{context} requires in-process executable linking: "
        f"{_format_unavailable_linker_message(report)}"
    )


def require_in_process_shared_library_linker(*, profiler=None, context: str) -> CyBuildLinkCapabilityReport:
    """Return the shared-library linker capability report or raise a contextual error."""

    report = check_in_process_shared_library_linker_capabilities(profiler=profiler)
    if report.available:
        return report
    raise RuntimeError(
        f"{context} requires in-process shared-library linking: "
        f"{_format_unavailable_linker_message(report)}"
    )


def link_executable_in_process(
    obj_path: str,
    exe_path: str,
    *,
    extra_objects: Sequence[str] | None = None,
    extra_sources: Sequence[str] | None = None,
    profiler=None,
) -> None:
    """Link an executable without invoking an external compiler or linker."""

    profiler = profiler or NULL_COMPILER_PROFILER
    if extra_sources:
        profiler.event(
            "build.linker.capabilities",
            available=False,
            backend="lljit",
            missing=["source_compilation"],
            message="in-process executable linking cannot compile C++ source inputs",
            artifact_kind="executable",
            strict_no_external_linker=True,
            external_tool_subprocess=False,
        )
        raise RuntimeError(
            "in-process executable linking cannot compile C++ source inputs; "
            "pass prebuilt object files instead"
        )
    _reject_source_like_link_inputs(
        artifact_kind="executable",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )

    require_in_process_linker(profiler=profiler, context="cy build executable linking")
    lljit = load_lljit()
    link_objects = _with_cy_support_runtime_link_artifacts(lljit, extra_objects or ())

    lljit.link_executable(
        obj_path,
        exe_path,
        extra_objects=link_objects,
    )


def planned_executable_linker_args_in_process(
    obj_path: str,
    exe_path: str,
    *,
    extra_objects: Sequence[str] | None = None,
    profiler=None,
) -> tuple[str, ...]:
    """Return the final executable linker argv that Cy would hand to LLJIT.

    This is a diagnostics/planning helper. It does not require LLD to be
    available and it never invokes an external linker, but it uses the same
    input contract as ``link_executable_in_process``: callers must provide
    prebuilt artifacts and the backend appends the package-built Cy support
    runtime archive.
    """

    profiler = profiler or NULL_COMPILER_PROFILER
    _reject_source_like_link_inputs(
        artifact_kind="executable",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )
    lljit = load_lljit()
    planned_fn = getattr(lljit, "planned_executable_linker_args", None)
    if planned_fn is None:
        _emit_link_plan_event(
            profiler,
            artifact_kind="executable",
            available=False,
            missing=("planned_executable_linker_args",),
            message="the Cy LLJIT backend does not expose executable linker argument planning",
        )
        raise RuntimeError("the Cy LLJIT backend does not expose executable linker argument planning")
    link_objects = _with_existing_cy_support_runtime_link_artifacts(
        lljit,
        extra_objects or (),
        artifact_kind="executable",
        profiler=profiler,
    )
    args = tuple(str(arg) for arg in planned_fn(obj_path, exe_path, extra_objects=link_objects))
    _emit_link_plan_event(
        profiler,
        artifact_kind="executable",
        available=True,
        missing=(),
        message="ok",
        argument_count=len(args),
    )
    return args


def link_shared_library_in_process(
    obj_path: str,
    shared_library_path: str,
    *,
    extra_objects: Sequence[str] | None = None,
    extra_sources: Sequence[str] | None = None,
    profiler=None,
) -> None:
    """Link a shared library without invoking an external compiler or linker."""

    profiler = profiler or NULL_COMPILER_PROFILER
    if extra_sources:
        profiler.event(
            "build.linker.capabilities",
            available=False,
            backend="lljit",
            missing=["source_compilation"],
            message="in-process shared-library linking cannot compile C++ source inputs",
            artifact_kind="shared-library",
            strict_no_external_linker=True,
            external_tool_subprocess=False,
        )
        raise RuntimeError(
            "in-process shared-library linking cannot compile C++ source inputs; "
            "pass prebuilt object files instead"
        )
    _reject_source_like_link_inputs(
        artifact_kind="shared-library",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )

    require_in_process_shared_library_linker(profiler=profiler, context="cy build shared-library linking")
    lljit = load_lljit()
    link_objects = _with_cy_support_runtime_link_artifacts(lljit, extra_objects or ())

    lljit.link_shared_library(
        obj_path,
        shared_library_path,
        extra_objects=link_objects,
    )


def planned_shared_library_linker_args_in_process(
    obj_path: str,
    shared_library_path: str,
    *,
    extra_objects: Sequence[str] | None = None,
    profiler=None,
) -> tuple[str, ...]:
    """Return the final shared-library linker argv that Cy would hand to LLJIT."""

    profiler = profiler or NULL_COMPILER_PROFILER
    _reject_source_like_link_inputs(
        artifact_kind="shared-library",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )
    lljit = load_lljit()
    planned_fn = getattr(lljit, "planned_shared_library_linker_args", None)
    if planned_fn is None:
        _emit_link_plan_event(
            profiler,
            artifact_kind="shared-library",
            available=False,
            missing=("planned_shared_library_linker_args",),
            message="the Cy LLJIT backend does not expose shared-library linker argument planning",
        )
        raise RuntimeError("the Cy LLJIT backend does not expose shared-library linker argument planning")
    link_objects = _with_existing_cy_support_runtime_link_artifacts(
        lljit,
        extra_objects or (),
        artifact_kind="shared-library",
        profiler=profiler,
    )
    args = tuple(str(arg) for arg in planned_fn(obj_path, shared_library_path, extra_objects=link_objects))
    _emit_link_plan_event(
        profiler,
        artifact_kind="shared-library",
        available=True,
        missing=(),
        message="ok",
        argument_count=len(args),
    )
    return args


def create_static_archive_in_process(
    archive_path: str,
    object_paths: Sequence[str],
    *,
    profiler=None,
) -> int:
    """Create a static archive without invoking ``ar`` / ``llvm-ar`` / ``ranlib``."""

    profiler = profiler or NULL_COMPILER_PROFILER
    if not object_paths:
        profiler.event(
            "build.archive.capabilities",
            available=False,
            backend="lljit",
            missing=["object_inputs"],
            message="static archive creation requires at least one object file",
            external_tool_subprocess=False,
        )
        raise RuntimeError("static archive creation requires at least one object file")
    _reject_source_like_archive_inputs(object_paths, profiler=profiler)

    lljit = load_lljit()
    archive_fn = getattr(lljit, "create_static_archive", None)
    if archive_fn is None:
        profiler.event(
            "build.archive.capabilities",
            available=False,
            backend="lljit",
            missing=["create_static_archive"],
            message="the Cy LLJIT backend does not expose static archive creation",
            external_tool_subprocess=False,
        )
        raise RuntimeError("the Cy LLJIT backend does not expose static archive creation")

    profiler.event(
        "build.archive.capabilities",
        available=True,
        backend="lljit",
        missing=[],
        message="ok",
        external_tool_subprocess=False,
    )
    return int(archive_fn(archive_path, list(object_paths)))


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


def _reject_source_like_link_inputs(*, artifact_kind: str, paths: Sequence[str], profiler) -> None:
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
        f"got source or IR input {bad_path!r}"
    )


def _reject_source_like_archive_inputs(paths: Sequence[str], *, profiler) -> None:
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
        f"got source or IR input {bad_path!r}"
    )


def _first_source_like_path(paths: Sequence[str]) -> str | None:
    for path in paths:
        suffix = Path(str(path)).suffix.lower()
        if suffix in _SOURCE_LIKE_LINK_SUFFIXES:
            return str(path)
    return None


def _emit_capability_event(profiler, report: CyBuildLinkCapabilityReport) -> None:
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


def _support_runtime_archive_status(lljit) -> tuple[tuple[str, ...], dict[str, object]]:
    """Return missing items/details for final-artifact Cy support runtime linkage."""

    try:
        artifacts = _cy_support_runtime_link_artifacts(lljit)
    except Exception as exc:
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


def _cy_support_runtime_link_artifacts(lljit) -> tuple[str, ...]:
    artifacts_fn = getattr(lljit, "cy_support_runtime_link_artifacts", None)
    if artifacts_fn is not None:
        return tuple(str(path) for path in artifacts_fn())
    archive_fn = getattr(lljit, "cy_support_runtime_archive_path", None)
    if archive_fn is not None:
        archive = archive_fn()
        return () if not archive else (str(archive),)
    return ()


def _with_cy_support_runtime_link_artifacts(lljit, extra_objects: Sequence[str]) -> list[str]:
    artifacts = _cy_support_runtime_link_artifacts(lljit)
    objects = [str(path) for path in extra_objects]
    for artifact in artifacts:
        if artifact not in objects:
            objects.append(artifact)
    return objects


def _with_existing_cy_support_runtime_link_artifacts(
    lljit,
    extra_objects: Sequence[str],
    *,
    artifact_kind: str,
    profiler,
) -> list[str]:
    missing, details = _support_runtime_archive_status(lljit)
    if missing:
        _emit_link_plan_event(
            profiler,
            artifact_kind=artifact_kind,
            available=False,
            missing=missing,
            message=f"in-process {artifact_kind} linker planning requires a package-built Cy support runtime archive",
            details=details,
        )
        raise RuntimeError(
            f"in-process {artifact_kind} linker planning requires a package-built "
            "Cy support runtime archive"
        )
    return _with_cy_support_runtime_link_artifacts(lljit, extra_objects)


def _emit_link_plan_event(
    profiler,
    *,
    artifact_kind: str,
    available: bool,
    missing: tuple[str, ...],
    message: str,
    details: dict[str, object] | None = None,
    argument_count: int | None = None,
) -> None:
    meta = {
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
    suffix_parts = []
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
    parts = []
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


def _linker_diagnostic_hint(missing: tuple[str, ...], details: dict[str, object]) -> str:
    """Return an actionable hint for unavailable final-artifact linking."""

    if "lljit" in missing:
        return "install or build the lljit native backend before requesting final artifact linking"
    if "cy_support_runtime_archive" in missing:
        return "rebuild lljit so the package includes liblljit_cy_support_runtime.a for final Cy artifact linking"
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
