"""Report-mode helpers for comparing semantic HIR with TypeFlow."""

from __future__ import annotations

from typeflow.reporting_models import (
    SemanticHIRAnnotationSuggestion,
    SemanticHIRBatchFailure,
    SemanticHIRBatchReport,
    SemanticHIREnforcementDecision,
    SemanticHIREnforcementPlan,
    SemanticHIRFunctionReport,
)
from typeflow.reporting_type_relation import SemanticHIRTypeRelation

from .reporting_enforcement import (
    apply_semantic_hir_annotation_suggestions,
    apply_semantic_hir_enforcement_plan,
    semantic_hir_annotation_suggestion_from_report,
    semantic_hir_enforcement_decision_from_suggestion,
    semantic_hir_function_return_batch_report,
    semantic_hir_module_return_batch_report,
    semantic_hir_report_return_batch_report,
    semantic_hir_return_annotation_suggestions,
    semantic_hir_return_enforcement_plan,
)
from .reporting_hir_selection import (
    analyze_semantic_hir_function_with_typeflow,
    last_semantic_hir_return,
    semantic_hir_module_functions,
    semantic_hir_report_functions,
    semantic_hir_report_modules,
    semantic_hir_return_statements,
)
from .reporting_return_analysis import (
    local_module_type_view,
    semantic_hir_function_return_report,
    semantic_hir_function_return_reports,
    semantic_hir_typeflow_incremental_session,
)

__all__: list[str] = [
    "SemanticHIRAnnotationSuggestion",
    "SemanticHIRBatchFailure",
    "SemanticHIRBatchReport",
    "SemanticHIREnforcementDecision",
    "SemanticHIREnforcementPlan",
    "SemanticHIRFunctionReport",
    "SemanticHIRTypeRelation",
    "analyze_semantic_hir_function_with_typeflow",
    "apply_semantic_hir_annotation_suggestions",
    "apply_semantic_hir_enforcement_plan",
    "last_semantic_hir_return",
    "local_module_type_view",
    "semantic_hir_annotation_suggestion_from_report",
    "semantic_hir_enforcement_decision_from_suggestion",
    "semantic_hir_function_return_batch_report",
    "semantic_hir_function_return_report",
    "semantic_hir_function_return_reports",
    "semantic_hir_module_functions",
    "semantic_hir_module_return_batch_report",
    "semantic_hir_report_functions",
    "semantic_hir_report_modules",
    "semantic_hir_report_return_batch_report",
    "semantic_hir_return_annotation_suggestions",
    "semantic_hir_return_enforcement_plan",
    "semantic_hir_return_statements",
    "semantic_hir_typeflow_incremental_session",
]

# Preserve module identity of public functions for qualified-name diagnostics and serialization.
for _function_name in [
    "semantic_hir_report_modules",
    "semantic_hir_module_functions",
    "semantic_hir_report_functions",
    "semantic_hir_return_statements",
    "last_semantic_hir_return",
    "analyze_semantic_hir_function_with_typeflow",
    "semantic_hir_typeflow_incremental_session",
    "semantic_hir_function_return_report",
    "semantic_hir_function_return_reports",
    "local_module_type_view",
    "semantic_hir_function_return_batch_report",
    "semantic_hir_annotation_suggestion_from_report",
    "semantic_hir_return_annotation_suggestions",
    "apply_semantic_hir_annotation_suggestions",
    "semantic_hir_enforcement_decision_from_suggestion",
    "semantic_hir_return_enforcement_plan",
    "apply_semantic_hir_enforcement_plan",
    "semantic_hir_module_return_batch_report",
    "semantic_hir_report_return_batch_report",
]:
    globals()[_function_name].__module__ = __name__
