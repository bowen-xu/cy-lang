"""Composed entry point for function, method, and module lifecycle lowering."""

from cyc.mir.callable_tracking import CallableTrackingMixin
from cyc.mir.exception_context import ExceptionAbiContextMixin
from cyc.mir.function_callable_container_analysis import (
    FunctionCallableContainerAnalysisMixin,
)
from cyc.mir.function_callable_list_analysis import FunctionCallableListAnalysisMixin
from cyc.mir.function_callable_mapping_analysis import (
    FunctionCallableMappingAnalysisMixin,
)
from cyc.mir.function_callable_reference_analysis import (
    FunctionCallableReferenceAnalysisMixin,
)
from cyc.mir.function_callable_return_analysis import (
    FunctionCallableReturnAnalysisMixin,
)
from cyc.mir.function_callable_scan_core import FunctionCallableScanCoreMixin
from cyc.mir.function_callable_scan_expressions import (
    FunctionCallableExpressionScanMixin,
)
from cyc.mir.function_callable_storage_returns import FunctionCallableStorageReturnMixin
from cyc.mir.function_callable_tuple_analysis import FunctionCallableTupleAnalysisMixin
from cyc.mir.function_callable_type_queries import FunctionCallableTypeQueryMixin
from cyc.mir.function_declaration_lowering import FunctionDeclarationLoweringMixin
from cyc.mir.function_dynamic_abi_calls import FunctionDynamicAbiCallAnalysisMixin
from cyc.mir.function_dynamic_abi_types import FunctionDynamicAbiTypeAnalysisMixin
from cyc.mir.function_dynamic_call_effects import FunctionDynamicCallEffectMixin
from cyc.mir.function_field_callable_metadata import FunctionFieldCallableMetadataMixin
from cyc.mir.function_iterator_dict_list_analysis import (
    FunctionIteratorDictListAnalysisMixin,
)
from cyc.mir.function_iterator_projection_analysis import (
    FunctionIteratorProjectionAnalysisMixin,
)
from cyc.mir.function_iterator_sequence_analysis import (
    FunctionIteratorSequenceAnalysisMixin,
)
from cyc.mir.function_iterator_storage_flow import FunctionIteratorStorageFlowMixin
from cyc.mir.function_module_global_abi import FunctionModuleGlobalAbiMixin
from cyc.mir.function_module_lifecycle import FunctionModuleLifecycleMixin
from cyc.mir.function_module_orchestration import FunctionModuleOrchestrationMixin
from cyc.mir.function_module_tables import FunctionModuleTableMixin
from cyc.mir.function_owned_container_analysis import (
    FunctionOwnedContainerAnalysisMixin,
)
from cyc.mir.function_protocol_zero_cost_analysis import (
    FunctionProtocolZeroCostAnalysisMixin,
)
from cyc.mir.function_vref_call_analysis import FunctionVrefCallAnalysisMixin
from cyc.mir.function_vref_callable_analysis import FunctionVrefCallableAnalysisMixin
from cyc.mir.function_vref_receiver_analysis import FunctionVrefReceiverAnalysisMixin
from cyc.mir.function_vref_requirements import FunctionVrefRequirementMixin
from cyc.mir.function_vref_surface import FunctionVrefSurfaceMixin
from cyc.mir.function_zero_cost_cache import FunctionZeroCostCacheMixin
from cyc.mir.function_zero_cost_control_flow import FunctionZeroCostControlFlowMixin
from cyc.mir.function_zero_cost_eligibility import FunctionZeroCostEligibilityMixin
from cyc.mir.function_zero_cost_flow import FunctionZeroCostFlowMixin
from cyc.mir.function_zero_cost_statements import FunctionZeroCostStatementMixin

__all__: list[str] = ["FunctionLoweringMixin"]


class FunctionLoweringMixin(
    FunctionModuleOrchestrationMixin,
    FunctionModuleTableMixin,
    FunctionVrefSurfaceMixin,
    FunctionVrefRequirementMixin,
    FunctionCallableScanCoreMixin,
    FunctionCallableExpressionScanMixin,
    FunctionCallableReturnAnalysisMixin,
    FunctionCallableStorageReturnMixin,
    FunctionCallableReferenceAnalysisMixin,
    FunctionCallableListAnalysisMixin,
    FunctionCallableMappingAnalysisMixin,
    FunctionCallableTupleAnalysisMixin,
    FunctionCallableContainerAnalysisMixin,
    FunctionCallableTypeQueryMixin,
    FunctionDeclarationLoweringMixin,
    FunctionZeroCostEligibilityMixin,
    FunctionZeroCostCacheMixin,
    FunctionZeroCostControlFlowMixin,
    FunctionZeroCostStatementMixin,
    FunctionZeroCostFlowMixin,
    FunctionFieldCallableMetadataMixin,
    FunctionProtocolZeroCostAnalysisMixin,
    FunctionOwnedContainerAnalysisMixin,
    FunctionDynamicCallEffectMixin,
    FunctionIteratorDictListAnalysisMixin,
    FunctionIteratorSequenceAnalysisMixin,
    FunctionIteratorStorageFlowMixin,
    FunctionIteratorProjectionAnalysisMixin,
    FunctionVrefCallAnalysisMixin,
    FunctionVrefReceiverAnalysisMixin,
    FunctionVrefCallableAnalysisMixin,
    FunctionDynamicAbiCallAnalysisMixin,
    FunctionDynamicAbiTypeAnalysisMixin,
    FunctionModuleGlobalAbiMixin,
    FunctionModuleLifecycleMixin,
    CallableTrackingMixin,
    ExceptionAbiContextMixin,
):
    """Compose independent responsibility implementations for function lowering."""
