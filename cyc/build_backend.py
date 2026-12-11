"""Cy build backend capability checks.

This module is deliberately narrower than ``cyc.support``. It reports whether
the native backend can produce final file artifacts without invoking
``clang++`` / ``c++`` / the platform linker.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, cast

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
from cyc.build_backend_models import CyBuildLinkCapabilityReport
from cyc.lljit_loader import lljit_backend_error_types, load_lljit
from cyc.profiler import NULL_COMPILER_PROFILER

__all__: list[str] = [
    "CyBuildLinkCapabilityReport",
    "check_in_process_linker_capabilities",
    "check_in_process_shared_library_linker_capabilities",
    "create_static_archive_in_process",
    "link_executable_in_process",
    "link_shared_library_in_process",
    "planned_executable_linker_args_in_process",
    "planned_shared_library_linker_args_in_process",
    "require_in_process_linker",
    "require_in_process_shared_library_linker",
]


def _native_backend_failures() -> tuple[type[Exception], ...]:
    """Return error types allowed to be converted into reports at the capability probing boundary."""

    return (
        AttributeError,
        ImportError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        *lljit_backend_error_types(),
    )


# Keep historical reflection path; model definitions are independent of backend orchestration.
CyBuildLinkCapabilityReport.__module__ = __name__


class _BuildProfiler(Protocol):
    """Describe the minimal event logger used by the build backend."""

    def event(self, name: str, **meta: object) -> None:
        """Record a build capability event."""


class _NativeLinkCapabilityReport(Protocol):
    """Declare public fields of the LLJIT linker capability report."""

    available: bool
    backend: str
    missing: tuple[str, ...]
    message: str
    strict_no_external_linker: bool
    details: dict[str, object]


class _LLJITBackend(Protocol):
    """Declare top-level LLJIT capabilities used by the build backend."""

    def executable_linker_capabilities(self) -> _NativeLinkCapabilityReport:
        """Probe executable linker capabilities."""

        ...

    def shared_library_linker_capabilities(self) -> _NativeLinkCapabilityReport:
        """Probe shared-library linker capabilities."""

        ...

    def planned_executable_linker_args(
        self,
        obj_path: str,
        exe_path: str,
        *,
        extra_objects: Sequence[str],
    ) -> Sequence[str]:
        """Plan executable linker arguments."""

        ...

    def planned_shared_library_linker_args(
        self,
        obj_path: str,
        shared_library_path: str,
        *,
        extra_objects: Sequence[str],
    ) -> Sequence[str]:
        """Plan shared-library linker arguments."""

        ...

    def create_static_archive(self, archive_path: str, object_paths: list[str]) -> int:
        """Create a static archive."""

        ...

    def link_executable(
        self, obj_path: str, exe_path: str, *, extra_objects: Sequence[str]
    ) -> object:
        """Link an executable artifact."""

        ...

    def link_shared_library(
        self,
        obj_path: str,
        shared_library_path: str,
        *,
        extra_objects: Sequence[str],
    ) -> object:
        """Link a shared-library artifact."""

        ...


def _native_report_strict_no_external_linker(
    report: _NativeLinkCapabilityReport,
) -> bool:
    """Read the optional strict field from a capability report for legacy LLJIT report compatibility."""
    try:
        return bool(report.strict_no_external_linker)
    except AttributeError:
        return True


def _native_report_backend(report: _NativeLinkCapabilityReport) -> str:
    """Read the backend field, which may be omitted in legacy reports."""
    try:
        return report.backend
    except AttributeError:
        return "lljit"


def _native_report_missing(
    report: _NativeLinkCapabilityReport,
    default: tuple[str, ...],
) -> tuple[str, ...]:
    """Read the missing field, which may be omitted in legacy reports."""
    try:
        return tuple(report.missing or default)
    except AttributeError:
        return default


def _native_report_message(report: _NativeLinkCapabilityReport, default: str) -> str:
    """Read the message field, which may be omitted in legacy reports."""
    try:
        return str(report.message or default)
    except AttributeError:
        return default


def _native_report_details(report: _NativeLinkCapabilityReport) -> dict[str, object]:
    """Read the details field, which may be omitted in legacy reports."""
    try:
        return dict(report.details)
    except AttributeError:
        return {}


def check_in_process_linker_capabilities(
    *, profiler: _BuildProfiler | None = None
) -> CyBuildLinkCapabilityReport:
    """Report whether ``cy build`` can link executables in-process."""

    return _check_final_artifact_linker_capabilities(
        artifact_kind="executable",
        capability_api="executable_linker_capabilities",
        default_missing=("link_executable",),
        unavailable_message="in-process executable linking is unavailable",
        profiler=profiler,
    )


def check_in_process_shared_library_linker_capabilities(
    *, profiler: _BuildProfiler | None = None
) -> CyBuildLinkCapabilityReport:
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
    profiler: _BuildProfiler | None = None,
) -> CyBuildLinkCapabilityReport:
    """Report whether the native backend can link a final artifact in-process."""

    profiler = profiler or NULL_COMPILER_PROFILER
    try:
        lljit = load_lljit()
    except _native_backend_failures() as exc:
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend="lljit",
            missing=("lljit",),
            message=f"{type(exc).__name__}: {exc}",
            artifact_kind=artifact_kind,
            diagnostic_hint=linker_diagnostic_hint(("lljit",), {}),
        )
        emit_capability_event(profiler, report)
        return report

    lljit = cast(_LLJITBackend, cast(object, lljit))
    try:
        capability_fn = (
            lljit.executable_linker_capabilities
            if artifact_kind == "executable"
            else lljit.shared_library_linker_capabilities
        )
    except AttributeError:
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend="lljit",
            missing=(capability_api,),
            message=(
                f"the Cy LLJIT backend does not expose {artifact_kind} linker capabilities; "
                "external clang++/c++ linking is disabled"
            ),
            artifact_kind=artifact_kind,
            diagnostic_hint=linker_diagnostic_hint((capability_api,), {}),
        )
        emit_capability_event(profiler, report)
        return report
    native_report = capability_fn()
    support_missing, support_details = support_runtime_archive_status(lljit)
    if not native_report.available:
        details = _native_report_details(native_report)
        details.update(support_details)
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend=_native_report_backend(native_report),
            missing=_native_report_missing(native_report, default_missing),
            message=_native_report_message(native_report, unavailable_message),
            artifact_kind=artifact_kind,
            strict_no_external_linker=_native_report_strict_no_external_linker(
                native_report
            ),
            details=details,
            diagnostic_hint=linker_diagnostic_hint(
                _native_report_missing(native_report, default_missing),
                details,
            ),
        )
        emit_capability_event(profiler, report)
        return report

    if support_missing:
        details = _native_report_details(native_report)
        details.update(support_details)
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend=_native_report_backend(native_report),
            missing=support_missing,
            message=(
                f"in-process {artifact_kind} linking requires a package-built "
                "Cy support runtime archive"
            ),
            artifact_kind=artifact_kind,
            strict_no_external_linker=_native_report_strict_no_external_linker(
                native_report
            ),
            details=details,
            diagnostic_hint=linker_diagnostic_hint(support_missing, details),
        )
        emit_capability_event(profiler, report)
        return report

    report = CyBuildLinkCapabilityReport(
        available=True,
        backend=_native_report_backend(native_report),
        missing=(),
        message=_native_report_message(native_report, "ok"),
        artifact_kind=artifact_kind,
        strict_no_external_linker=_native_report_strict_no_external_linker(
            native_report
        ),
        details={**_native_report_details(native_report), **support_details},
        diagnostic_hint="",
    )
    emit_capability_event(profiler, report)
    return report


def require_in_process_linker(
    *, profiler: _BuildProfiler | None = None, context: str
) -> CyBuildLinkCapabilityReport:
    """Return the in-process linker capability report or raise a contextual error."""

    report = check_in_process_linker_capabilities(profiler=profiler)
    if report.available:
        return report
    raise RuntimeError(
        f"{context} requires in-process executable linking: "
        + f"{format_unavailable_linker_message(report)}"
    )


def require_in_process_shared_library_linker(
    *, profiler: _BuildProfiler | None = None, context: str
) -> CyBuildLinkCapabilityReport:
    """Return the shared-library linker capability report or raise a contextual error."""

    report = check_in_process_shared_library_linker_capabilities(profiler=profiler)
    if report.available:
        return report
    raise RuntimeError(
        f"{context} requires in-process shared-library linking: "
        + f"{format_unavailable_linker_message(report)}"
    )


def link_executable_in_process(
    obj_path: str,
    exe_path: str,
    *,
    extra_objects: Sequence[str] | None = None,
    extra_sources: Sequence[str] | None = None,
    profiler: _BuildProfiler | None = None,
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
            + "pass prebuilt object files instead"
        )
    reject_source_like_link_inputs(
        artifact_kind="executable",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )

    _ = require_in_process_linker(
        profiler=profiler, context="cy build executable linking"
    )
    lljit = cast(_LLJITBackend, cast(object, load_lljit()))
    link_objects = with_cy_support_runtime_link_artifacts(lljit, extra_objects or ())

    _ = lljit.link_executable(
        obj_path,
        exe_path,
        extra_objects=link_objects,
    )


def planned_executable_linker_args_in_process(
    obj_path: str,
    exe_path: str,
    *,
    extra_objects: Sequence[str] | None = None,
    profiler: _BuildProfiler | None = None,
) -> tuple[str, ...]:
    """Return the final executable linker argv that Cy would hand to LLJIT.

    This is a diagnostics/planning helper. It does not require LLD to be
    available and it never invokes an external linker, but it uses the same
    input contract as ``link_executable_in_process``: callers must provide
    prebuilt artifacts and the backend appends the package-built Cy support
    runtime archive.
    """

    profiler = profiler or NULL_COMPILER_PROFILER
    reject_source_like_link_inputs(
        artifact_kind="executable",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )
    lljit_module = load_lljit()
    lljit = cast(_LLJITBackend, cast(object, lljit_module))
    try:
        planned_fn = lljit.planned_executable_linker_args
    except AttributeError:
        emit_link_plan_event(
            profiler,
            artifact_kind="executable",
            available=False,
            missing=("planned_executable_linker_args",),
            message="the Cy LLJIT backend does not expose executable linker argument planning",
        )
        raise RuntimeError(
            "the Cy LLJIT backend does not expose executable linker argument planning"
        ) from None
    link_objects = with_existing_cy_support_runtime_link_artifacts(
        lljit,
        extra_objects or (),
        artifact_kind="executable",
        profiler=profiler,
    )
    args = tuple(
        str(arg) for arg in planned_fn(obj_path, exe_path, extra_objects=link_objects)
    )
    emit_link_plan_event(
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
    profiler: _BuildProfiler | None = None,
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
            + "pass prebuilt object files instead"
        )
    reject_source_like_link_inputs(
        artifact_kind="shared-library",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )

    _ = require_in_process_shared_library_linker(
        profiler=profiler, context="cy build shared-library linking"
    )
    lljit = cast(_LLJITBackend, cast(object, load_lljit()))
    link_objects = with_cy_support_runtime_link_artifacts(lljit, extra_objects or ())

    _ = lljit.link_shared_library(
        obj_path,
        shared_library_path,
        extra_objects=link_objects,
    )


def planned_shared_library_linker_args_in_process(
    obj_path: str,
    shared_library_path: str,
    *,
    extra_objects: Sequence[str] | None = None,
    profiler: _BuildProfiler | None = None,
) -> tuple[str, ...]:
    """Return the final shared-library linker argv that Cy would hand to LLJIT."""

    profiler = profiler or NULL_COMPILER_PROFILER
    reject_source_like_link_inputs(
        artifact_kind="shared-library",
        paths=[obj_path, *(extra_objects or ())],
        profiler=profiler,
    )
    lljit_module = load_lljit()
    lljit = cast(_LLJITBackend, cast(object, lljit_module))
    try:
        planned_fn = lljit.planned_shared_library_linker_args
    except AttributeError:
        emit_link_plan_event(
            profiler,
            artifact_kind="shared-library",
            available=False,
            missing=("planned_shared_library_linker_args",),
            message="the Cy LLJIT backend does not expose shared-library linker argument planning",
        )
        raise RuntimeError(
            "the Cy LLJIT backend does not expose shared-library linker argument planning"
        ) from None
    link_objects = with_existing_cy_support_runtime_link_artifacts(
        lljit,
        extra_objects or (),
        artifact_kind="shared-library",
        profiler=profiler,
    )
    args = tuple(
        str(arg)
        for arg in planned_fn(obj_path, shared_library_path, extra_objects=link_objects)
    )
    emit_link_plan_event(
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
    profiler: _BuildProfiler | None = None,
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
    reject_source_like_archive_inputs(object_paths, profiler=profiler)

    lljit = cast(_LLJITBackend, cast(object, load_lljit()))
    try:
        archive_fn = lljit.create_static_archive
    except AttributeError:
        profiler.event(
            "build.archive.capabilities",
            available=False,
            backend="lljit",
            missing=["create_static_archive"],
            message="the Cy LLJIT backend does not expose static archive creation",
            external_tool_subprocess=False,
        )
        raise RuntimeError(
            "the Cy LLJIT backend does not expose static archive creation"
        ) from None

    profiler.event(
        "build.archive.capabilities",
        available=True,
        backend="lljit",
        missing=[],
        message="ok",
        external_tool_subprocess=False,
    )
    return int(archive_fn(archive_path, list(object_paths)))
