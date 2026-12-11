"""Function responsibility shard 3 for reporting."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import cast

__all__: list[str] = []

from typeflow.classes import ClassDef
from typeflow.differential import DifferentialCategory
from typeflow.functions import FunctionDef
from typeflow.incremental import TypeFlowIncrementalSession
from typeflow.reporting_hir_contract import HIRAnnotationTargetContract
from typeflow.reporting_models import (
    SemanticHIRAnnotationSuggestion,
    SemanticHIRBatchFailure,
    SemanticHIRBatchReport,
    SemanticHIREnforcementDecision,
    SemanticHIREnforcementPlan,
    SemanticHIRFunctionReport,
)
from typeflow.types import TypeKind

from .reporting_hir_selection import (
    semantic_hir_module_functions,
    semantic_hir_report_functions,
    semantic_hir_report_modules,
)
from .reporting_return_analysis import (
    semantic_hir_function_return_report,
    semantic_hir_function_return_reports,
    semantic_hir_typeflow_incremental_session,
)


def semantic_hir_function_return_batch_report(
    functions: Mapping[str, tuple[object, object]],
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
    incremental_session: TypeFlowIncrementalSession | None = None,
    include_all_return_sites: bool = False,
) -> SemanticHIRBatchReport:
    """Analyze function return types in batch and summarize failures."""
    builtin_classes = tuple(builtin_classes)
    builtin_functions = tuple(builtin_functions)
    sessions: dict[tuple[int, ...], TypeFlowIncrementalSession] = {}

    def session_for(module: object) -> TypeFlowIncrementalSession:
        if incremental_session is not None:
            return incremental_session
        report_modules = semantic_hir_report_modules(module)
        key = tuple(id(item) for item in report_modules)
        session = sessions.get(key)
        if session is None:
            session = semantic_hir_typeflow_incremental_session(
                module,
                adapter=adapter,
                builtin_classes=builtin_classes,
                builtin_functions=builtin_functions,
            )
            sessions[key] = session
        return session

    reports: list[SemanticHIRFunctionReport] = []
    failures: list[SemanticHIRBatchFailure] = []
    for label, (module, function) in sorted(functions.items()):
        try:
            if include_all_return_sites:
                reports.extend(
                    semantic_hir_function_return_reports(
                        module,
                        function,
                        adapter=adapter,
                        label=label,
                        builtin_classes=builtin_classes,
                        builtin_functions=builtin_functions,
                        require_resolved_return=require_resolved_return,
                        incremental_session=session_for(module),
                    )
                )
            else:
                reports.append(
                    semantic_hir_function_return_report(
                        module,
                        function,
                        adapter=adapter,
                        label=label,
                        builtin_classes=builtin_classes,
                        builtin_functions=builtin_functions,
                        require_resolved_return=require_resolved_return,
                        incremental_session=session_for(module),
                    )
                )
        except (
            AttributeError,
            KeyError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            if not continue_on_error:
                raise
            failures.append(
                SemanticHIRBatchFailure(label, type(exc).__name__, str(exc))
            )
    return SemanticHIRBatchReport(tuple(reports), tuple(failures))


def semantic_hir_annotation_suggestion_from_report(
    report: SemanticHIRFunctionReport,
    *,
    target_attribute: str = "resolved_type",
) -> SemanticHIRAnnotationSuggestion:
    """Generate an annotation update suggestion from a diff report."""
    result = report.entry.result
    if result.category == DifferentialCategory.TYPEFLOW_MORE_PRECISE:
        if result.typeflow_type.kind == TypeKind.NEVER:
            action = "unchanged"
        else:
            action = "write_typeflow_type"
    elif result.category == DifferentialCategory.SAME:
        action = "unchanged"
    elif result.category == DifferentialCategory.CURRENT_MORE_PRECISE:
        action = "keep_current_type"
    elif result.category == DifferentialCategory.POLICY_DIFFERENCE:
        action = "manual_review"
    else:
        action = "blocked"
    return SemanticHIRAnnotationSuggestion(
        label=report.label,
        target_node=report.current_node,
        target_attribute=target_attribute,
        current_type=str(result.current_type),
        typeflow_type=str(result.typeflow_type),
        category=result.category,
        action=action,
        reason=result.reason,
    )


def semantic_hir_return_annotation_suggestions(
    report: SemanticHIRBatchReport,
    *,
    target_attribute: str = "resolved_type",
) -> tuple[SemanticHIRAnnotationSuggestion, ...]:
    """Generate all return annotation suggestions for a batch report."""
    return tuple(
        semantic_hir_annotation_suggestion_from_report(
            item, target_attribute=target_attribute
        )
        for item in report.reports
    )


def apply_semantic_hir_annotation_suggestions(
    suggestions: Iterable[SemanticHIRAnnotationSuggestion],
    *,
    type_factory: Callable[[str], object],
) -> int:
    """Apply auto-applicable return annotation suggestions."""
    applied = 0
    for suggestion in suggestions:
        if not suggestion.should_apply:
            continue
        _write_annotation_target(
            suggestion.target_node,
            suggestion.target_attribute,
            type_factory(suggestion.typeflow_type),
        )
        applied += 1
    return applied


def semantic_hir_enforcement_decision_from_suggestion(
    suggestion: SemanticHIRAnnotationSuggestion,
) -> SemanticHIREnforcementDecision:
    """Convert an annotation suggestion into an enforcement decision."""
    if suggestion.action == "unchanged":
        status = "accepted"
    elif suggestion.action == "write_typeflow_type":
        status = "pending_write"
    elif suggestion.action == "keep_current_type":
        status = "current_more_precise"
    elif suggestion.action == "manual_review":
        status = "manual_review"
    else:
        status = "blocked"
    return SemanticHIREnforcementDecision(
        label=suggestion.label,
        target_node=suggestion.target_node,
        target_attribute=suggestion.target_attribute,
        current_type=suggestion.current_type,
        typeflow_type=suggestion.typeflow_type,
        category=suggestion.category,
        suggestion_action=suggestion.action,
        enforcement_status=status,
        reason=suggestion.reason,
    )


def semantic_hir_return_enforcement_plan(
    report: SemanticHIRBatchReport,
    *,
    target_attribute: str = "resolved_type",
) -> SemanticHIREnforcementPlan:
    """Generate an annotation enforcement plan for a batch report."""
    return SemanticHIREnforcementPlan(
        tuple(
            semantic_hir_enforcement_decision_from_suggestion(suggestion)
            for suggestion in semantic_hir_return_annotation_suggestions(
                report,
                target_attribute=target_attribute,
            )
        )
    )


def apply_semantic_hir_enforcement_plan(
    plan: SemanticHIREnforcementPlan,
    *,
    type_factory: Callable[[str], object],
) -> int:
    """Apply executable decisions from an enforcement plan."""
    applied = 0
    for decision in plan.decisions:
        if not decision.can_apply:
            continue
        _write_annotation_target(
            decision.target_node,
            decision.target_attribute,
            type_factory(decision.typeflow_type),
        )
        applied += 1
    return applied


def _write_annotation_target(target: object, attribute: str, value: object) -> None:
    typed_target = cast(HIRAnnotationTargetContract, target)
    if attribute == "resolved_type":
        typed_target.resolved_type = value
        return
    if attribute == "return_type":
        typed_target.return_type = value
        return
    if attribute == "type_annotation":
        typed_target.type_annotation = value
        return
    raise ValueError(f"unsupported semantic HIR annotation target: {attribute}")


def semantic_hir_module_return_batch_report(
    module: object,
    *,
    adapter: object,
    function_names: Iterable[str] | None = None,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
    incremental_session: TypeFlowIncrementalSession | None = None,
    include_all_return_sites: bool = False,
) -> SemanticHIRBatchReport:
    """Analyze function return types in a single semantic HIR module."""
    return semantic_hir_function_return_batch_report(
        semantic_hir_module_functions(module, names=function_names),
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        require_resolved_return=require_resolved_return,
        continue_on_error=continue_on_error,
        incremental_session=incremental_session,
        include_all_return_sites=include_all_return_sites,
    )


def semantic_hir_report_return_batch_report(
    module: object,
    *,
    adapter: object,
    function_names: Iterable[str] | None = None,
    include_imported: bool = True,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
    incremental_session: TypeFlowIncrementalSession | None = None,
    include_all_return_sites: bool = False,
) -> SemanticHIRBatchReport:
    """Analyze function return types across a collection of semantic HIR report modules."""
    return semantic_hir_function_return_batch_report(
        semantic_hir_report_functions(
            module,
            names=function_names,
            include_imported=include_imported,
        ),
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        require_resolved_return=require_resolved_return,
        continue_on_error=continue_on_error,
        incremental_session=incremental_session,
        include_all_return_sites=include_all_return_sites,
    )
