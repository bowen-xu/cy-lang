"""Run semantic-HIR TypeFlow analysis with optional process isolation."""

from __future__ import annotations

import multiprocessing
import queue
from collections.abc import Iterable
from multiprocessing.process import BaseProcess
from multiprocessing.queues import Queue

from tools.typeflow_report_core import (
    ANNOTATION_APPLY_VALIDATION_MAX_ITERATIONS,
    annotation_apply_validation_to_jsonable,
    builtin_exception_classes,
    failure_record_to_jsonable,
    failure_to_jsonable,
    load_semantic_hir_for_report,
    report_to_jsonable,
    runtime_intrinsic_functions,
    timeout_to_jsonable,
)
from typeflow import (
    apply_semantic_hir_enforcement_plan,
    semantic_hir_report_return_batch_report,
    semantic_hir_return_enforcement_plan,
)
from typeflow.adapters import CyHIRAdapter
from typeflow.cy_bridge import cy_hir_type_from_typeflow_type

__all__: list[str] = [
    "analyze_path_to_jsonable",
    "analyze_path_to_jsonable_with_timeout",
    "terminate_worker_process",
]

type ReportWorkerPayload = dict[str, object] | str


def analyze_path_to_jsonable(
    path: str,
    *,
    search_paths: Iterable[str],
    functions: Iterable[str] | None = None,
    include_imported: bool = True,
    include_all_return_sites: bool = False,
    strict: bool = False,
    include_annotation_suggestions: bool = False,
    include_enforcement: bool = False,
    include_diagnostics: bool = False,
    include_lowering_issues: bool = False,
    validate_annotation_apply: bool = False,
) -> dict[str, object]:
    """Provides the analyze_path_to_jsonable operation in the tools layer."""
    module = load_semantic_hir_for_report(path, search_paths=search_paths)
    adapter = CyHIRAdapter()
    builtin_classes = builtin_exception_classes()
    builtin_functions = runtime_intrinsic_functions()
    report = semantic_hir_report_return_batch_report(
        module,
        adapter=adapter,
        function_names=functions,
        include_imported=include_imported,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        continue_on_error=not strict,
        include_all_return_sites=include_all_return_sites,
    )
    payload = report_to_jsonable(
        path,
        report,
        include_annotation_suggestions=include_annotation_suggestions,
        include_enforcement=include_enforcement,
        include_diagnostics=include_diagnostics,
        include_lowering_issues=include_lowering_issues,
    )
    if validate_annotation_apply:
        applied_total = 0
        iteration_count = 0
        applied_report = report
        reached_iteration_limit = False
        for _ in range(ANNOTATION_APPLY_VALIDATION_MAX_ITERATIONS):
            plan = semantic_hir_return_enforcement_plan(applied_report)
            applied = apply_semantic_hir_enforcement_plan(
                plan,
                type_factory=cy_hir_type_from_typeflow_type,
            )
            if applied == 0:
                break
            iteration_count += 1
            applied_total += applied
            applied_report = semantic_hir_report_return_batch_report(
                module,
                adapter=adapter,
                function_names=functions,
                include_imported=include_imported,
                builtin_classes=builtin_classes,
                builtin_functions=builtin_functions,
                continue_on_error=not strict,
                include_all_return_sites=include_all_return_sites,
            )
        else:
            reached_iteration_limit = True
        payload["annotation_apply_validation"] = annotation_apply_validation_to_jsonable(
            report,
            applied_report,
            applied_write_count=applied_total,
            iteration_count=iteration_count,
            reached_iteration_limit=reached_iteration_limit,
        )
    return payload


def _analyze_path_worker(
    out: Queue[ReportWorkerPayload],
    path: str,
    search_paths: tuple[str, ...],
    functions: tuple[str, ...] | None,
    include_imported: bool,
    include_all_return_sites: bool,
    strict: bool,
    include_annotation_suggestions: bool,
    include_enforcement: bool,
    include_diagnostics: bool,
    include_lowering_issues: bool,
    validate_annotation_apply: bool,
) -> None:
    try:
        out.put(
            analyze_path_to_jsonable(
                path,
                search_paths=search_paths,
                functions=functions,
                include_imported=include_imported,
                include_all_return_sites=include_all_return_sites,
                strict=strict,
                include_annotation_suggestions=include_annotation_suggestions,
                include_enforcement=include_enforcement,
                include_diagnostics=include_diagnostics,
                include_lowering_issues=include_lowering_issues,
                validate_annotation_apply=validate_annotation_apply,
            )
        )
    # Child process must serialize any failure back to parent, otherwise it is misreported as a timeout.
    except (
        AttributeError,
        KeyError,
        OSError,
        RuntimeError,
        SyntaxError,
        TypeError,
        ValueError,
    ) as exc:
        out.put(failure_to_jsonable(path, exc))


def _close_worker_queue(out: Queue[ReportWorkerPayload]) -> None:
    try:
        out.close()
        out.join_thread()
    except (OSError, ValueError) as exc:
        raise RuntimeError("failed to close TypeFlow report worker queue") from exc


def _terminate_worker_process(proc: BaseProcess, *, grace_seconds: float = 1.0) -> None:
    if proc.is_alive():
        proc.terminate()
        proc.join(grace_seconds)
    if proc.is_alive():
        proc.kill()
        proc.join(grace_seconds)


def terminate_worker_process(
    proc: BaseProcess,
    *,
    grace_seconds: float = 1.0,
) -> None:
    """Terminate a report worker and force-kill it after the grace period."""

    _terminate_worker_process(proc, grace_seconds=grace_seconds)


def analyze_path_to_jsonable_with_timeout(
    path: str,
    *,
    search_paths: Iterable[str],
    functions: Iterable[str] | None = None,
    include_imported: bool = True,
    include_all_return_sites: bool = False,
    strict: bool = False,
    timeout: float | None = None,
    include_annotation_suggestions: bool = False,
    include_enforcement: bool = False,
    include_diagnostics: bool = False,
    include_lowering_issues: bool = False,
    validate_annotation_apply: bool = False,
) -> dict[str, object]:
    """Provides the analyze_path_to_jsonable_with_timeout operation in the tools layer."""
    if timeout is None:
        return analyze_path_to_jsonable(
            path,
            search_paths=search_paths,
            functions=functions,
            include_imported=include_imported,
            include_all_return_sites=include_all_return_sites,
            strict=strict,
            include_annotation_suggestions=include_annotation_suggestions,
            include_enforcement=include_enforcement,
            include_diagnostics=include_diagnostics,
            include_lowering_issues=include_lowering_issues,
            validate_annotation_apply=validate_annotation_apply,
        )
    if timeout <= 0:
        return timeout_to_jsonable(path, timeout)
    ctx = multiprocessing.get_context("spawn")
    out: Queue[ReportWorkerPayload] = ctx.Queue()
    proc = ctx.Process(
        target=_analyze_path_worker,
        args=(
            out,
            path,
            tuple(search_paths),
            tuple(functions) if functions is not None else None,
            include_imported,
            include_all_return_sites,
            strict,
            include_annotation_suggestions,
            include_enforcement,
            include_diagnostics,
            include_lowering_issues,
            validate_annotation_apply,
        ),
    )
    proc.start()
    proc.join(timeout)
    if proc.is_alive():
        _terminate_worker_process(proc)
        _close_worker_queue(out)
        return timeout_to_jsonable(path, timeout)
    try:
        payload = out.get_nowait()
        if isinstance(payload, dict):
            return payload
        return failure_record_to_jsonable(
            path,
            label="<worker>",
            error_type="RuntimeError",
            message=payload,
        )
    except queue.Empty:
        return failure_record_to_jsonable(
            path,
            label="<load>",
            error_type="RuntimeError",
            message=f"semantic HIR report worker exited with code {proc.exitcode} without a report",
        )
    finally:
        _close_worker_queue(out)
