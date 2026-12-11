"""Cy semantic-HIR bridge for TypeFlow compiler-entry auditing."""

from __future__ import annotations

from typeflow.reporting import semantic_hir_typeflow_incremental_session

from .cy_bridge_context import (
    CyTypeFlowBridgeError,
    CyTypeFlowEnforcementError,
    CyTypeFlowReturnBootstrapDecision,
    CyTypeFlowReturnBootstrapResult,
    CyTypeFlowReturnGateResult,
)
from .cy_bridge_return_analysis import (
    audit_cy_semantic_hir_returns,
    cy_typeflow_bootstrap_functions,
    cy_typeflow_bootstrap_local_storage_type,
    cy_typeflow_builtin_exception_classes,
    cy_typeflow_has_value_return,
    cy_typeflow_local_var_decls,
    cy_typeflow_local_var_decls_from_statements,
    cy_typeflow_result_binding,
    cy_typeflow_runtime_intrinsic_functions,
    normalize_cy_typeflow_return_gate_mode,
    split_type_args,
)
from .cy_bridge_return_gate import (
    apply_cy_typeflow_return_gate_writes,
    run_cy_typeflow_return_gate,
)
from .cy_bridge_return_gate import (
    format_failure as _fragment_format_failure,
)
from .cy_bridge_type_mapping import (
    apply_cy_typeflow_local_variant_bootstrap,
    apply_cy_typeflow_missing_return_type_bootstrap,
    cy_hir_class_type_from_type_key,
    cy_hir_type_from_type_key,
    cy_hir_type_from_typeflow_type,
    single_inner,
)

format_failure = _fragment_format_failure

__all__: list[str] = [
    "CyTypeFlowBridgeError",
    "CyTypeFlowEnforcementError",
    "CyTypeFlowReturnBootstrapDecision",
    "CyTypeFlowReturnBootstrapResult",
    "CyTypeFlowReturnGateResult",
    "apply_cy_typeflow_missing_return_type_bootstrap",
    "apply_cy_typeflow_return_gate_writes",
    "audit_cy_semantic_hir_returns",
    "cy_hir_type_from_typeflow_type",
    "cy_typeflow_builtin_exception_classes",
    "cy_typeflow_runtime_intrinsic_functions",
    "normalize_cy_typeflow_return_gate_mode",
    "run_cy_typeflow_return_gate",
]

_PRIVATE_FRAGMENT_FUNCTIONS = (
    cy_typeflow_bootstrap_functions,
    cy_typeflow_bootstrap_local_storage_type,
    cy_typeflow_has_value_return,
    cy_typeflow_local_var_decls,
    cy_typeflow_local_var_decls_from_statements,
    cy_typeflow_result_binding,
    split_type_args,
    apply_cy_typeflow_local_variant_bootstrap,
    cy_hir_class_type_from_type_key,
    cy_hir_type_from_type_key,
    single_inner,
)
_PATCH_POINTS = (semantic_hir_typeflow_incremental_session,)

# Preserve public function module identity for qualified-name diagnostics and serialization.
for _function_name in [
    "normalize_cy_typeflow_return_gate_mode",
    "audit_cy_semantic_hir_returns",
    "apply_cy_typeflow_missing_return_type_bootstrap",
    "run_cy_typeflow_return_gate",
    "cy_typeflow_bootstrap_functions",
    "cy_typeflow_has_value_return",
    "apply_cy_typeflow_local_variant_bootstrap",
    "cy_typeflow_local_var_decls",
    "cy_typeflow_local_var_decls_from_statements",
    "cy_typeflow_result_binding",
    "cy_typeflow_bootstrap_local_storage_type",
    "apply_cy_typeflow_return_gate_writes",
    "cy_hir_type_from_typeflow_type",
    "cy_typeflow_builtin_exception_classes",
    "cy_typeflow_runtime_intrinsic_functions",
    "format_failure",
    "cy_hir_type_from_type_key",
    "single_inner",
    "cy_hir_class_type_from_type_key",
    "split_type_args",
]:
    globals()[_function_name].__module__ = __name__
