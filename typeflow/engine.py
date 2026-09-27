"""TypeFlow 引擎公共入口。"""

from __future__ import annotations

from typeflow._engine_bindings_part_01 import _EngineBindingsPart01
from typeflow._engine_bindings_part_02 import _EngineBindingsPart02
from typeflow._engine_bindings_part_03 import _EngineBindingsPart03
from typeflow._engine_bindings_part_04 import _EngineBindingsPart04
from typeflow._engine_bindings_part_05 import _EngineBindingsPart05
from typeflow._engine_bindings_part_06 import _EngineBindingsPart06
from typeflow._engine_bindings_part_07 import _EngineBindingsPart07
from typeflow._engine_bindings_part_08 import _EngineBindingsPart08
from typeflow._engine_bindings_part_09 import _EngineBindingsPart09
from typeflow._engine_bindings_part_11 import _EngineBindingsPart11
from typeflow._engine_bindings_part_12 import _EngineBindingsPart12
from typeflow._engine_bindings_part_13 import _EngineBindingsPart13
from typeflow._engine_builtins_part_01 import _EngineBuiltinsPart01
from typeflow._engine_builtins_part_02 import _EngineBuiltinsPart02
from typeflow._engine_builtins_part_03 import _EngineBuiltinsPart03
from typeflow._engine_builtins_part_04 import _EngineBuiltinsPart04
from typeflow._engine_builtins_part_05 import _EngineBuiltinsPart05
from typeflow._engine_builtins_part_06 import _EngineBuiltinsPart06
from typeflow._engine_builtins_part_07 import _EngineBuiltinsPart07
from typeflow._engine_builtins_part_08 import _EngineBuiltinsPart08
from typeflow._engine_builtins_part_09 import _EngineBuiltinsPart09
from typeflow._engine_builtins_part_10 import _EngineBuiltinsPart10
from typeflow._engine_builtins_part_11 import _EngineBuiltinsPart11
from typeflow._engine_builtins_part_12 import _EngineBuiltinsPart12
from typeflow._engine_builtins_part_13 import _EngineBuiltinsPart13
from typeflow._engine_builtins_part_14 import _EngineBuiltinsPart14
from typeflow._engine_builtins_part_15 import _EngineBuiltinsPart15
from typeflow._engine_builtins_part_16 import _EngineBuiltinsPart16
from typeflow._engine_builtins_part_17 import _EngineBuiltinsPart17
from typeflow._engine_builtins_part_18 import _EngineBuiltinsPart18
from typeflow._engine_builtins_part_19 import _EngineBuiltinsPart19
from typeflow._engine_expression_part_01 import _EngineExpressionPart01
from typeflow._engine_expression_part_02 import _EngineExpressionPart02
from typeflow._engine_expression_part_03 import _EngineExpressionPart03
from typeflow._engine_expression_part_04 import _EngineExpressionPart04
from typeflow._engine_expression_part_05 import _EngineExpressionPart05
from typeflow._engine_expression_part_06 import _EngineExpressionPart06
from typeflow._engine_expression_part_07 import _EngineExpressionPart07
from typeflow._engine_expression_part_08 import _EngineExpressionPart08
from typeflow._engine_expression_part_09 import _EngineExpressionPart09
from typeflow._engine_expression_part_10 import _EngineExpressionPart10
from typeflow._engine_expression_part_11 import _EngineExpressionPart11
from typeflow._engine_model import (
    TypeFlowError,
    TypeFlowResult,
)
from typeflow._engine_refinement_part_01 import _EngineRefinementPart01
from typeflow._engine_refinement_part_02 import _EngineRefinementPart02
from typeflow._engine_refinement_part_03 import _EngineRefinementPart03
from typeflow._engine_refinement_part_04 import _EngineRefinementPart04
from typeflow._engine_refinement_part_05 import _EngineRefinementPart05
from typeflow._engine_refinement_part_06 import _EngineRefinementPart06
from typeflow._engine_refinement_part_07 import _EngineRefinementPart07
from typeflow._engine_refinement_part_08 import _EngineRefinementPart08
from typeflow._engine_refinement_part_09 import _EngineRefinementPart09
from typeflow._engine_refinement_part_10 import _EngineRefinementPart10
from typeflow._engine_refinement_part_11 import _EngineRefinementPart11
from typeflow._engine_refinement_part_12 import _EngineRefinementPart12
from typeflow._engine_refinement_part_13 import _EngineRefinementPart13
from typeflow._engine_refinement_part_14 import _EngineRefinementPart14
from typeflow._engine_refinement_part_15 import _EngineRefinementPart15
from typeflow._engine_refinement_part_16 import _EngineRefinementPart16
from typeflow._engine_stop_iteration_part_01 import _EngineStopIterationPart01
from typeflow._engine_stop_iteration_part_02 import _EngineStopIterationPart02
from typeflow._engine_stop_iteration_part_03 import _EngineStopIterationPart03
from typeflow._engine_stop_iteration_part_04 import _EngineStopIterationPart04
from typeflow._engine_stop_iteration_part_05 import _EngineStopIterationPart05
from typeflow._engine_stop_iteration_part_06 import _EngineStopIterationPart06
from typeflow._engine_stop_iteration_part_07 import _EngineStopIterationPart07
from typeflow._engine_stop_iteration_part_08 import _EngineStopIterationPart08
from typeflow._engine_stop_iteration_part_09 import _EngineStopIterationPart09
from typeflow._engine_stop_iteration_part_10 import _EngineStopIterationPart10
from typeflow._engine_stop_iteration_part_11 import _EngineStopIterationPart11
from typeflow._engine_stop_iteration_part_12 import _EngineStopIterationPart12
from typeflow._engine_summaries_part_01 import _EngineSummariesPart01
from typeflow._engine_summaries_part_02 import _EngineSummariesPart02
from typeflow._engine_summaries_part_03 import _EngineSummariesPart03
from typeflow._engine_summaries_part_04 import _EngineSummariesPart04
from typeflow._engine_summaries_part_05 import _EngineSummariesPart05
from typeflow._engine_summaries_part_06 import _EngineSummariesPart06
from typeflow._engine_summaries_part_07 import _EngineSummariesPart07
from typeflow._engine_summaries_part_08 import _EngineSummariesPart08
from typeflow._engine_summaries_part_09 import _EngineSummariesPart09
from typeflow._engine_summaries_part_10 import _EngineSummariesPart10
from typeflow._engine_values_part_01 import _EngineValuesPart01
from typeflow._engine_values_part_02 import _EngineValuesPart02
from typeflow._engine_values_part_03 import _EngineValuesPart03
from typeflow._engine_values_part_04 import _EngineValuesPart04
from typeflow._engine_values_part_05 import _EngineValuesPart05
from typeflow._engine_values_part_06 import _EngineValuesPart06
from typeflow._engine_values_part_07 import _EngineValuesPart07
from typeflow._engine_values_part_08 import _EngineValuesPart08
from typeflow._engine_values_part_09 import _EngineValuesPart09
from typeflow._engine_values_part_10 import _EngineValuesPart10
from typeflow._engine_values_part_11 import _EngineValuesPart11
from typeflow._engine_values_part_12 import _EngineValuesPart12
from typeflow._engine_values_part_13 import _EngineValuesPart13
from typeflow._engine_values_part_14 import _EngineValuesPart14
from typeflow._engine_values_part_15 import _EngineValuesPart15
from typeflow.engine_analysis import AnalysisOrchestration
from typeflow.engine_assignability import Assignability
from typeflow.engine_class_interface_relations import ClassInterfaceRelations
from typeflow.engine_control_flow import ControlFlowAnalysis
from typeflow.engine_expected_expression import ExpectedExpressionAnalysis
from typeflow.engine_expected_index_and_call import ExpectedIndexCallAnalysis
from typeflow.engine_expected_method_call import ExpectedMethodCallAnalysis
from typeflow.engine_expected_patterns import ExpectedPatternAnalysis
from typeflow.engine_expected_predicates import ExpectedPredicateAnalysis
from typeflow.engine_function_keys import FunctionKeyAnalysis
from typeflow.engine_function_specialization import FunctionSpecialization
from typeflow.engine_initialization import EngineInitialization
from typeflow.engine_interface_validation import InterfaceValidation
from typeflow.engine_statement_transfer import StatementTransferAnalysis
from typeflow.engine_symbol_resolution import SymbolResolution
from typeflow.engine_type_assignability import TypeAssignability
from typeflow.engine_value_coercion import ValueCoercion
from typeflow.engine_widening_policy import WideningPolicy

__all__: list[str] = ["TypeFlowEngine", "TypeFlowError", "TypeFlowResult"]


class TypeFlowEngine(
    EngineInitialization,
    AnalysisOrchestration,
    _EngineBindingsPart01,
    _EngineBindingsPart02,
    _EngineBindingsPart03,
    _EngineBindingsPart04,
    _EngineBindingsPart05,
    _EngineBindingsPart06,
    _EngineBindingsPart07,
    _EngineBindingsPart08,
    _EngineBindingsPart09,
    _EngineBindingsPart11,
    _EngineBindingsPart12,
    _EngineBindingsPart13,
    _EngineBuiltinsPart01,
    _EngineBuiltinsPart02,
    _EngineBuiltinsPart03,
    _EngineBuiltinsPart04,
    _EngineBuiltinsPart05,
    _EngineBuiltinsPart06,
    _EngineBuiltinsPart07,
    _EngineBuiltinsPart08,
    _EngineBuiltinsPart09,
    _EngineBuiltinsPart10,
    _EngineBuiltinsPart11,
    _EngineBuiltinsPart12,
    _EngineBuiltinsPart13,
    _EngineBuiltinsPart14,
    _EngineBuiltinsPart15,
    _EngineBuiltinsPart16,
    _EngineBuiltinsPart17,
    _EngineBuiltinsPart18,
    _EngineBuiltinsPart19,
    ControlFlowAnalysis,
    StatementTransferAnalysis,
    ExpectedExpressionAnalysis,
    ExpectedIndexCallAnalysis,
    ExpectedMethodCallAnalysis,
    ExpectedPredicateAnalysis,
    ExpectedPatternAnalysis,
    _EngineExpressionPart01,
    _EngineExpressionPart02,
    _EngineExpressionPart03,
    _EngineExpressionPart04,
    _EngineExpressionPart05,
    _EngineExpressionPart06,
    _EngineExpressionPart07,
    _EngineExpressionPart08,
    _EngineExpressionPart09,
    _EngineExpressionPart10,
    _EngineExpressionPart11,
    _EngineRefinementPart01,
    _EngineRefinementPart02,
    _EngineRefinementPart03,
    _EngineRefinementPart04,
    _EngineRefinementPart05,
    _EngineRefinementPart06,
    _EngineRefinementPart07,
    _EngineRefinementPart08,
    _EngineRefinementPart09,
    _EngineRefinementPart10,
    _EngineRefinementPart11,
    _EngineRefinementPart12,
    _EngineRefinementPart13,
    _EngineRefinementPart14,
    _EngineRefinementPart15,
    _EngineRefinementPart16,
    _EngineStopIterationPart01,
    _EngineStopIterationPart02,
    _EngineStopIterationPart03,
    _EngineStopIterationPart04,
    _EngineStopIterationPart05,
    _EngineStopIterationPart06,
    _EngineStopIterationPart07,
    _EngineStopIterationPart08,
    _EngineStopIterationPart09,
    _EngineStopIterationPart10,
    _EngineStopIterationPart11,
    _EngineStopIterationPart12,
    _EngineSummariesPart01,
    _EngineSummariesPart02,
    _EngineSummariesPart03,
    _EngineSummariesPart04,
    _EngineSummariesPart05,
    _EngineSummariesPart06,
    _EngineSummariesPart07,
    _EngineSummariesPart08,
    _EngineSummariesPart09,
    _EngineSummariesPart10,
    SymbolResolution,
    ClassInterfaceRelations,
    InterfaceValidation,
    FunctionKeyAnalysis,
    FunctionSpecialization,
    Assignability,
    ValueCoercion,
    TypeAssignability,
    WideningPolicy,
    _EngineValuesPart01,
    _EngineValuesPart02,
    _EngineValuesPart03,
    _EngineValuesPart04,
    _EngineValuesPart05,
    _EngineValuesPart06,
    _EngineValuesPart07,
    _EngineValuesPart08,
    _EngineValuesPart09,
    _EngineValuesPart10,
    _EngineValuesPart11,
    _EngineValuesPart12,
    _EngineValuesPart13,
    _EngineValuesPart14,
    _EngineValuesPart15,
):
    """组合按变更原因拆分的 TypeFlow 分析职责。"""
