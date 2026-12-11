"""Concrete adapter from Cy HIR nodes into the independent TypeFlow model."""

from __future__ import annotations

from .cy_hir_call_argument_adapter import CyHIRCallArgumentAdapter
from .cy_hir_call_resolution_adapter import CyHIRCallResolutionAdapter
from .cy_hir_context import IMPORT_ERROR, cy_hir_node_coverage, primitive_name
from .cy_hir_declaration_adapter import CyHIRDeclarationAdapter
from .cy_hir_delete_effect_adapter import CyHIRDeleteEffectAdapter
from .cy_hir_expression_adapter import CyHIRExpressionAdapter
from .cy_hir_module_adapter import CyHIRModuleAdapter
from .cy_hir_mutation_effect_adapter import CyHIRMutationEffectAdapter
from .cy_hir_protocol_adapter import CyHIRProtocolAdapter
from .cy_hir_return_effect_adapter import CyHIRReturnEffectAdapter
from .cy_hir_statement_adapter import CyHIRStatementAdapter


class CyHIRAdapter(
    CyHIRModuleAdapter,
    CyHIRDeclarationAdapter,
    CyHIRProtocolAdapter,
    CyHIRReturnEffectAdapter,
    CyHIRMutationEffectAdapter,
    CyHIRDeleteEffectAdapter,
    CyHIRStatementAdapter,
    CyHIRExpressionAdapter,
    CyHIRCallResolutionAdapter,
    CyHIRCallArgumentAdapter,
):
    """TypeFlow adapter composing Cy HIR semantic responsibilities."""


__all__: list[str] = [
    "IMPORT_ERROR",
    "CyHIRAdapter",
    "cy_hir_node_coverage",
    "primitive_name",
]
