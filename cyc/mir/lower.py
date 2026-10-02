"""HIR → MIR lowering.

Transforms fully-resolved HIR into MIR (CFG + three-address code).
For the minimal subset, handles:
- Function definitions (entry/exit blocks)
- Integer/float literals
- Binary operations
- Return statements
- Variable declarations

Reading guide: this class is a dispatcher assembled from feature mixins. Start
with ``cyc.mir.ir`` for the data model, then read ``_lower_stmt`` here to learn
which mixin owns each language feature. Lowering should consume resolved HIR
metadata rather than redo name/type/overload decisions.
"""

from abc import ABC
from typing import cast, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirProtocol,
    HirType,
    HirVarDecl,
)
from cyc.mir.array_membership import ArrayMembershipLoweringMixin
from cyc.mir.assignments import AssignmentLoweringMixin
from cyc.mir.class_assign import ClassAssignLoweringMixin
from cyc.mir.cleanup import CleanupLoweringMixin
from cyc.mir.cleanup_contract import (
    CleanupEntry,
    CleanupLoopInfo,
)
from cyc.mir.constructors import ConstructorCallLoweringMixin
from cyc.mir.contains_calls import ContainsCallLoweringMixin
from cyc.mir.control_flow import ControlFlowLoweringMixin
from cyc.mir.dict_view_membership import DictViewMembershipLoweringMixin
from cyc.mir.dict_views import DictViewLoweringMixin
from cyc.mir.eh import MirEHRegion
from cyc.mir.exceptions import ExceptionLoweringMixin
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.expression_calls import CallExpressionLoweringMixin
from cyc.mir.expression_constructors import ConstructorExpressionLoweringMixin
from cyc.mir.expressions import ExpressionLoweringMixin
from cyc.mir.function_contract import (
    ClassCallableFieldStorageMetadata,
    FunctionCaptureParameterModes,
    FunctionExecutionState,
    FunctionModuleState,
    MirCallableStorageState,
    MirFunctionContextState,
    MirLoopState,
    MirLoweringAnalysisState,
)
from cyc.mir.function_params import FunctionParamLoweringMixin
from cyc.mir.functions import FunctionLoweringMixin
from cyc.mir.globals import GlobalVariableLoweringMixin
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
    MirVar,
)
from cyc.mir.lifetimes import LifetimeLoweringMixin
from cyc.mir.list_membership import ListMembershipLoweringMixin
from cyc.mir.loops import LoopLoweringMixin
from cyc.mir.lower_aggregate_returns import AggregateReturnLoweringMixin
from cyc.mir.lower_container_returns import ContainerReturnLoweringMixin
from cyc.mir.lower_return_dispatch import ReturnDispatchLoweringMixin
from cyc.mir.lower_statement_finally import StatementFinallyLoweringMixin
from cyc.mir.lowering_capabilities import validate_mir_lowering_capabilities
from cyc.mir.lowering_module_session import MirLoweringModuleSession
from cyc.mir.lowering_session import MirLoweringSession
from cyc.mir.lvalues import LvalueLoweringMixin
from cyc.mir.membership import MembershipExpressionLoweringMixin
from cyc.mir.reflection import ReflectionLoweringMixin
from cyc.mir.sequence_membership import SequenceMembershipLoweringMixin
from cyc.mir.tuple_membership import TupleMembershipLoweringMixin
from cyc.mir.tuples import TupleLoweringMixin
from cyc.mir.type_helpers import MirTypeHelperMixin
from cyc.mir.variables import VariableLoweringMixin
from cyc.mir.variants import VariantLoweringMixin

__all__: list[str] = ["MirLowerer"]


class MirLowerer(
    StatementFinallyLoweringMixin,
    ReturnDispatchLoweringMixin,
    ContainerReturnLoweringMixin,
    AggregateReturnLoweringMixin,
    ArrayMembershipLoweringMixin,
    AssignmentLoweringMixin,
    ClassAssignLoweringMixin,
    CleanupLoweringMixin,
    ContainsCallLoweringMixin,
    ControlFlowLoweringMixin,
    ConstructorCallLoweringMixin,
    DictViewMembershipLoweringMixin,
    DictViewLoweringMixin,
    ExceptionLoweringMixin,
    CallExpressionLoweringMixin,
    ConstructorExpressionLoweringMixin,
    ExpressionHelperMixin,
    ExpressionLoweringMixin,
    FunctionParamLoweringMixin,
    FunctionLoweringMixin,
    GlobalVariableLoweringMixin,
    ListMembershipLoweringMixin,
    MembershipExpressionLoweringMixin,
    LifetimeLoweringMixin,
    LoopLoweringMixin,
    LvalueLoweringMixin,
    ReflectionLoweringMixin,
    SequenceMembershipLoweringMixin,
    TupleMembershipLoweringMixin,
    TupleLoweringMixin,
    VariableLoweringMixin,
    VariantLoweringMixin,
    MirTypeHelperMixin,
    ABC,
):
    """Lower HIR to MIR.

    The large inheritance list is intentional: each mixin owns one feature
    family, while this class owns shared state such as current block, scopes,
    cleanup stacks, exception context, and match narrowing maps.
    """

    @property
    @override
    def _zero_cost_eh_region_stack(self) -> list[MirEHRegion]:
        return self._function_context.zero_cost_regions

    @_zero_cost_eh_region_stack.setter
    def _zero_cost_eh_region_stack(self, value: list[MirEHRegion]) -> None:
        self._function_context.zero_cost_regions = value
    _session: MirLoweringSession

    @property
    def _module_session(self) -> MirLoweringModuleSession:
        """返回当前 lowering session 的模块状态。"""

        return self._session.module

    @_module_session.setter
    def _module_session(self, value: MirLoweringModuleSession) -> None:
        self._session.module = value

    @property
    @override
    def _function_context(self) -> MirFunctionContextState:
        """返回当前 lowering session 的函数状态。"""

        return self._session.function

    @_function_context.setter
    def _function_context(self, value: MirFunctionContextState) -> None:
        self._session.function = value

    @property
    def _analysis_state(self) -> MirLoweringAnalysisState:
        """返回当前 lowering session 的分析状态。"""

        return self._session.analysis

    @_analysis_state.setter
    def _analysis_state(self, value: MirLoweringAnalysisState) -> None:
        self._session.analysis = value

    @property
    def _callable_storage_state(self) -> MirCallableStorageState:
        """返回当前 lowering session 的 callable-storage 状态。"""

        return self._session.callable_storage

    @_callable_storage_state.setter
    def _callable_storage_state(self, value: MirCallableStorageState) -> None:
        self._session.callable_storage = value

    @property
    def _loop_state(self) -> MirLoopState:
        """返回当前 lowering session 的循环状态。"""

        return self._session.loop

    @_loop_state.setter
    def _loop_state(self, value: MirLoopState) -> None:
        self._session.loop = value

    def __init__(self, *, externalize_imported_dependencies: bool = False) -> None:
        # Exception state mixins initialize the zero-cost region stack during
        # ``super().__init__``; install its backing session before that call so
        # the delegated property remains valid throughout MRO construction.
        self._session = MirLoweringSession.create()
        super().__init__()
        # Step 1：先校验 ownership/ABI/unwind 能力，避免缺失 mixin 时静默选择不安全默认值。
        validate_mir_lowering_capabilities(self)
        self._session = MirLoweringSession.create()
        self._externalize_imported_dependencies: bool = externalize_imported_dependencies
        # 函数/block/变量由 function context 统一拥有；feature fragment 只消费
        # 已进入 lowering 后的非空视图，快照仍显式保留这个生命周期边界。
        # 模块级声明、nested function 与 ABI 索引由 ``_module_session`` 持有。
        self._saved_internal_module_state: FunctionExecutionState | None = None
        # HIR 已完成语义解析后 effect 不再变化；按 function identity 缓存根查询，
        # 避免 eligibility 与各 lowering consumer 重复遍历同一调用图。

    @property
    def _exception_effect_summary_cache(self) -> dict[int, ExceptionEffectSummary]:
        """返回 effect summary 的共享缓存。"""

        return self._analysis_state.exception_effect_summary_cache

    @_exception_effect_summary_cache.setter
    def _exception_effect_summary_cache(
        self, value: dict[int, ExceptionEffectSummary]
    ) -> None:
        self._analysis_state.exception_effect_summary_cache = value

    @property
    def _control_flow_effect_summary_cache(self) -> dict[int, ExceptionEffectSummary]:
        """返回 control-flow effect summary 的共享缓存。"""

        return self._analysis_state.control_flow_effect_summary_cache

    @_control_flow_effect_summary_cache.setter
    def _control_flow_effect_summary_cache(
        self, value: dict[int, ExceptionEffectSummary]
    ) -> None:
        self._analysis_state.control_flow_effect_summary_cache = value

    @property
    @override
    def _zero_cost_support_stack(self) -> set[int]:
        """返回 zero-cost eligibility 的共享支持集合。"""

        return self._analysis_state.zero_cost_support_stack

    @_zero_cost_support_stack.setter
    def _zero_cost_support_stack(self, value: set[int]) -> None:
        self._analysis_state.zero_cost_support_stack = value

    @property
    @override
    def _expected_clean_callable_type_stack(self) -> list[HirType | None]:
        return self._callable_storage_state.expected_clean_callable_type_stack

    @_expected_clean_callable_type_stack.setter
    def _expected_clean_callable_type_stack(
        self, value: list[HirType | None]
    ) -> None:
        self._callable_storage_state.expected_clean_callable_type_stack = value

    @property
    @override
    def _expected_clean_container_type_stack(self) -> list[HirType]:
        return self._callable_storage_state.expected_clean_container_type_stack

    @_expected_clean_container_type_stack.setter
    def _expected_clean_container_type_stack(self, value: list[HirType]) -> None:
        self._callable_storage_state.expected_clean_container_type_stack = value

    @property
    @override
    def _expected_tuple_elem_callable_abis_stack(
        self,
    ) -> list[tuple[str | None, ...]]:
        return self._callable_storage_state.expected_tuple_elem_callable_abis_stack

    @_expected_tuple_elem_callable_abis_stack.setter
    def _expected_tuple_elem_callable_abis_stack(
        self, value: list[tuple[str | None, ...]]
    ) -> None:
        self._callable_storage_state.expected_tuple_elem_callable_abis_stack = value

    @property
    @override
    def _force_legacy_callable_value_stack(self) -> list[bool]:
        return self._callable_storage_state.force_legacy_callable_value_stack

    @_force_legacy_callable_value_stack.setter
    def _force_legacy_callable_value_stack(self, value: list[bool]) -> None:
        self._callable_storage_state.force_legacy_callable_value_stack = value

    @property
    @override
    def _loop_stack(self) -> list[CleanupLoopInfo]:
        return self._loop_state.loop_stack

    @_loop_stack.setter
    def _loop_stack(self, value: list[CleanupLoopInfo]) -> None:
        self._loop_state.loop_stack = value

    @property
    @override
    def _for_depth(self) -> int:
        return self._loop_state.for_depth

    @_for_depth.setter
    def _for_depth(self, value: int) -> None:
        self._loop_state.for_depth = value

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        """返回当前模块的 class 声明索引。"""

        return self._module_session.classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._module_session.classes = value

    @property
    @override
    def _protocols(self) -> dict[str, HirProtocol]:
        """返回当前模块的 protocol 声明索引。"""

        return self._module_session.protocols

    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None:
        self._module_session.protocols = value

    @property
    @override
    def _class_fields(self) -> dict[str, dict[str, int]]:
        """返回 class field 到 ABI index 的模块索引。"""

        return self._module_session.class_fields

    @_class_fields.setter
    def _class_fields(self, value: dict[str, dict[str, int]]) -> None:
        """兼容旧测试与 fragment 的显式 class-field 注入。"""

        self._module_session.class_fields = value

    @property
    @override
    def _class_methods(self) -> dict[str, set[str]]:
        """返回 class method 名称的模块索引。"""

        return self._module_session.class_methods

    @_class_methods.setter
    def _class_methods(self, value: dict[str, set[str]]) -> None:
        """兼容旧测试与 fragment 的显式 class-method 注入。"""

        self._module_session.class_methods = value

    @property
    @override
    def _module_name(self) -> str | None:
        return self._module_session.module_name

    @_module_name.setter
    def _module_name(self, value: str | None) -> None:
        self._module_session.module_name = value

    @property
    @override
    def _lowered_class_ids(self) -> set[int]:
        return self._module_session.lowered_class_ids

    @_lowered_class_ids.setter
    def _lowered_class_ids(self, value: set[int]) -> None:
        self._module_session.lowered_class_ids = value

    @property
    @override
    def _lowered_class_keys(self) -> set[tuple[str | None, str]]:
        return self._module_session.lowered_class_keys

    @_lowered_class_keys.setter
    def _lowered_class_keys(self, value: set[tuple[str | None, str]]) -> None:
        self._module_session.lowered_class_keys = value

    @property
    @override
    def _nested_functions(self) -> list[MirFunction]:
        return self._module_session.nested_functions

    @_nested_functions.setter
    def _nested_functions(self, value: list[MirFunction]) -> None:
        self._module_session.nested_functions = value

    @property
    @override
    def _nested_function_names(self) -> dict[int, str]:
        return self._module_session.nested_function_names

    @_nested_function_names.setter
    def _nested_function_names(self, value: dict[int, str]) -> None:
        self._module_session.nested_function_names = value

    @property
    @override
    def _nested_function_counter(self) -> int:
        return self._module_session.nested_function_counter

    @_nested_function_counter.setter
    def _nested_function_counter(self, value: int) -> None:
        self._module_session.nested_function_counter = value

    @property
    @override
    def _lowered_protocol_default_names(self) -> set[str]:
        return self._module_session.lowered_protocol_default_names

    @_lowered_protocol_default_names.setter
    def _lowered_protocol_default_names(self, value: set[str]) -> None:
        self._module_session.lowered_protocol_default_names = value

    @property
    @override
    def _module_global_decls(self) -> list[HirVarDecl]:
        return self._module_session.module_global_declarations

    @_module_global_decls.setter
    def _module_global_decls(self, value: list[HirVarDecl]) -> None:
        self._module_session.module_global_declarations = value

    @property
    @override
    def _module_lifecycle_zero_cost_enabled(self) -> bool:
        return self._module_session.lifecycle_zero_cost_enabled

    @_module_lifecycle_zero_cost_enabled.setter
    def _module_lifecycle_zero_cost_enabled(self, value: bool) -> None:
        self._module_session.lifecycle_zero_cost_enabled = value

    @property
    @override
    def _legacy_callable_storage_target_names(self) -> set[str]:
        return self._module_session.legacy_callable_storage_target_names

    @_legacy_callable_storage_target_names.setter
    def _legacy_callable_storage_target_names(self, value: set[str]) -> None:
        self._module_session.legacy_callable_storage_target_names = value

    @property
    @override
    def _type_object_static_witness_tables(
        self,
    ) -> list[MirTypeObjectStaticWitnessTable]:
        return self._module_session.static_witness_tables

    @_type_object_static_witness_tables.setter
    def _type_object_static_witness_tables(
        self, value: list[MirTypeObjectStaticWitnessTable]
    ) -> None:
        self._module_session.static_witness_tables = value

    @property
    @override
    def _type_object_constructor_tables(
        self,
    ) -> list[MirTypeObjectConstructorTable]:
        return self._module_session.constructor_tables

    @_type_object_constructor_tables.setter
    def _type_object_constructor_tables(
        self, value: list[MirTypeObjectConstructorTable]
    ) -> None:
        self._module_session.constructor_tables = value

    @property
    @override
    def _type_object_static_witness_table_counter(self) -> int:
        return self._module_session.static_witness_table_counter

    @_type_object_static_witness_table_counter.setter
    def _type_object_static_witness_table_counter(self, value: int) -> None:
        self._module_session.static_witness_table_counter = value

    @property
    @override
    def _type_object_constructor_table_counter(self) -> int:
        return self._module_session.constructor_table_counter

    @_type_object_constructor_table_counter.setter
    def _type_object_constructor_table_counter(self, value: int) -> None:
        self._module_session.constructor_table_counter = value

    @property
    @override
    def _external_function_declaration_names(self) -> set[str]:
        return self._module_session.external_function_declaration_names

    @_external_function_declaration_names.setter
    def _external_function_declaration_names(self, value: set[str]) -> None:
        self._module_session.external_function_declaration_names = value

    @property
    @override
    def _vref_clean_callable_param_indices(self) -> dict[int, frozenset[int]]:
        return self._module_session.vref_clean_callable_param_indices

    @_vref_clean_callable_param_indices.setter
    def _vref_clean_callable_param_indices(
        self, value: dict[int, frozenset[int]]
    ) -> None:
        self._module_session.vref_clean_callable_param_indices = value

    @property
    @override
    def function_runtime_vref_method_names(self) -> set[str]:
        """返回当前函数使用的运行时 vref 方法名。"""

        return self._module_session.runtime_vref_method_names

    @function_runtime_vref_method_names.setter
    def function_runtime_vref_method_names(self, value: set[str]) -> None:
        """更新当前函数使用的运行时 vref 方法名。"""

        self._module_session.runtime_vref_method_names = value

    @property
    @override
    def function_runtime_vref_reachable_method_names(self) -> set[str]:
        """返回当前函数可达的运行时 vref 方法名。"""

        return self._module_session.runtime_vref_reachable_method_names

    @function_runtime_vref_reachable_method_names.setter
    def function_runtime_vref_reachable_method_names(self, value: set[str]) -> None:
        """更新当前函数可达的运行时 vref 方法名。"""

        self._module_session.runtime_vref_reachable_method_names = value

    @property
    @override
    def function_class_callable_storage(
        self,
    ) -> dict[str, ClassCallableFieldStorageMetadata]:
        """返回当前函数使用的 class callable storage 元数据。"""

        return self._module_session.class_callable_storage

    @function_class_callable_storage.setter
    def function_class_callable_storage(
        self, value: dict[str, ClassCallableFieldStorageMetadata]
    ) -> None:
        """更新当前函数使用的 class callable storage 元数据。"""

        self._module_session.class_callable_storage = value

    @property
    @override
    def _external_dependency_value_type_names(self) -> set[str]:
        return self._module_session.external_value_type_names

    @_external_dependency_value_type_names.setter
    def _external_dependency_value_type_names(self, value: set[str]) -> None:
        self._module_session.external_value_type_names = value

    @property
    @override
    def _external_dependency_value_type_origins(self) -> dict[str, str]:
        return self._module_session.external_value_type_origins

    @_external_dependency_value_type_origins.setter
    def _external_dependency_value_type_origins(self, value: dict[str, str]) -> None:
        self._module_session.external_value_type_origins = value

    @property
    @override
    def _global_var_map(self) -> dict[tuple[str | None, str], MirVar]:
        return self._module_session.global_var_map

    @_global_var_map.setter
    def _global_var_map(self, value: dict[tuple[str | None, str], MirVar]) -> None:
        self._module_session.global_var_map = value

    @property
    @override
    def _global_init_stack(self) -> list[tuple[MirVar, HirType | None]]:
        return self._module_session.global_init_stack

    @_global_init_stack.setter
    def _global_init_stack(self, value: list[tuple[MirVar, HirType | None]]) -> None:
        self._module_session.global_init_stack = value

    @property
    @override
    def _by_ref_capture_names(self) -> set[str]:
        return self._function_context.by_ref_capture_names

    @_by_ref_capture_names.setter
    def _by_ref_capture_names(self, value: set[str]) -> None:
        self._function_context.by_ref_capture_names = value

    @property
    @override
    def _capture_parameter_modes(self) -> FunctionCaptureParameterModes:
        return self._function_context.capture_parameter_modes

    @_capture_parameter_modes.setter
    def _capture_parameter_modes(self, value: FunctionCaptureParameterModes) -> None:
        self._function_context.capture_parameter_modes = value

    @property
    @override
    def _current_function_origin_module(self) -> str | None:
        return self._function_context.current_origin_module

    @_current_function_origin_module.setter
    def _current_function_origin_module(self, value: str | None) -> None:
        self._function_context.current_origin_module = value

    @property
    @override
    def _current_hir_func(self) -> HirFunction | None:
        return self._function_context.current_hir_function

    @_current_hir_func.setter
    def _current_hir_func(self, value: HirFunction | None) -> None:
        self._function_context.current_hir_function = value

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]:
        return self._function_context.match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(
        self, value: list[dict[str, MirVar | None]]
    ) -> None:
        self._function_context.match_narrowing_stack = value

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        return self._function_context.grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._function_context.grounding = value

    @property
    @override
    def _current_func(self) -> MirFunction:
        return cast(MirFunction, self._function_context.current_function)

    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None:
        self._function_context.current_function = value

    @property
    @override
    def _current_block(self) -> MirBasicBlock:
        """返回当前函数 block 的受控非空视图。"""

        return cast(MirBasicBlock, self._function_context.current_block)

    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None:
        self._function_context.current_block = value

    @property
    @override
    def _var_map(self) -> dict[str, MirVar]:
        """返回当前函数变量表的受控视图。"""

        return self._function_context.variables

    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None:
        self._function_context.variables = value

    @property
    @override
    def _cleanup_vars(self) -> list[CleanupEntry]:
        """返回当前函数 cleanup ownership 的受控视图。"""

        return self._function_context.cleanup_entries

    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None:
        self._function_context.cleanup_entries = value

    @override
    def _set_current_block(self, block: MirBasicBlock) -> None:
        """为 feature fragment 提供受控的当前 block 切换边界。"""

        self._current_block = block

    @override
    def capture_function_execution_state(self) -> FunctionExecutionState:
        """返回完整函数执行状态快照。"""

        return FunctionExecutionState(
            current_function=cast(MirFunction | None, self._current_func),
            current_block=cast(MirBasicBlock | None, self._current_block),
            variables=self._var_map,
            cleanup_entries=self._cleanup_vars,
            by_ref_capture_names=self._by_ref_capture_names,
            capture_parameter_modes=self._capture_parameter_modes,
            current_origin_module=self._current_function_origin_module,
            current_hir_function=self._current_hir_func,
            match_narrowing_stack=self._match_narrowing_stack,
            zero_cost_regions=self._zero_cost_eh_region_stack,
            grounding=self._grounding,
        )

    @override
    def apply_function_execution_state(self, state: FunctionExecutionState) -> None:
        """原子安装一份函数执行状态。"""

        self._current_func = cast(MirFunction, state.current_function)
        self._current_block = cast(MirBasicBlock, state.current_block)
        self._var_map = state.variables
        self._cleanup_vars = state.cleanup_entries
        self._by_ref_capture_names = state.by_ref_capture_names
        self._capture_parameter_modes = state.capture_parameter_modes
        self._current_function_origin_module = state.current_origin_module
        self._current_hir_func = state.current_hir_function
        self._match_narrowing_stack = state.match_narrowing_stack
        self._zero_cost_eh_region_stack = state.zero_cost_regions
        self._grounding = state.grounding

    def set_probe_function_state(
        self,
        current_func: MirFunction | None,
        current_block: MirBasicBlock | None,
        variables: dict[str, MirVar] | None = None,
    ) -> None:
        """为结构/ABI probe 安装最小函数执行状态。"""

        self._current_func = cast(MirFunction, current_func)
        self._current_block = cast(MirBasicBlock, current_block)
        if variables is not None:
            self._var_map = variables

    @override
    def capture_function_module_state(self) -> FunctionModuleState:
        """返回模块函数 lowering 状态快照。"""

        return FunctionModuleState(
            module_name=self._module_name,
            classes=self._classes,
            protocols=self._protocols,
            lowered_class_ids=self._lowered_class_ids,
            lowered_class_keys=self._lowered_class_keys,
            external_value_type_origins=self._external_dependency_value_type_origins,
            external_value_type_names=self._external_dependency_value_type_names,
            nested_functions=self._nested_functions,
            nested_function_names=self._nested_function_names,
            nested_function_counter=self._nested_function_counter,
            lowered_protocol_default_names=self._lowered_protocol_default_names,
            module_global_declarations=self._module_global_decls,
            lifecycle_zero_cost_enabled=self._module_lifecycle_zero_cost_enabled,
            legacy_callable_storage_target_names=(
                self._legacy_callable_storage_target_names
            ),
            static_witness_tables=self._type_object_static_witness_tables,
            constructor_tables=self._type_object_constructor_tables,
            static_witness_table_counter=self._type_object_static_witness_table_counter,
            constructor_table_counter=self._type_object_constructor_table_counter,
            external_function_declaration_names=(
                self._external_function_declaration_names
            ),
            vref_clean_callable_param_indices=(self._vref_clean_callable_param_indices),
            zero_cost_support_stack=self._zero_cost_support_stack,
            runtime_vref_method_names=self.function_runtime_vref_method_names,
            runtime_vref_reachable_method_names=(
                self.function_runtime_vref_reachable_method_names
            ),
            class_callable_storage=self.function_class_callable_storage,
        )

    @override
    def apply_function_module_state(self, state: FunctionModuleState) -> None:
        """原子安装一份模块函数 lowering 状态。"""

        self._module_name = state.module_name
        self._classes = state.classes
        self._protocols = state.protocols
        self._lowered_class_ids = state.lowered_class_ids
        self._lowered_class_keys = state.lowered_class_keys
        self._external_dependency_value_type_origins = state.external_value_type_origins
        self._external_dependency_value_type_names = state.external_value_type_names
        self._nested_functions = state.nested_functions
        self._nested_function_names = state.nested_function_names
        self._nested_function_counter = state.nested_function_counter
        self._lowered_protocol_default_names = state.lowered_protocol_default_names
        self._module_global_decls = state.module_global_declarations
        self._module_lifecycle_zero_cost_enabled = state.lifecycle_zero_cost_enabled
        self._legacy_callable_storage_target_names = (
            state.legacy_callable_storage_target_names
        )
        self._type_object_static_witness_tables = state.static_witness_tables
        self._type_object_constructor_tables = state.constructor_tables
        self._type_object_static_witness_table_counter = (
            state.static_witness_table_counter
        )
        self._type_object_constructor_table_counter = state.constructor_table_counter
        self._external_function_declaration_names = (
            state.external_function_declaration_names
        )
        self._vref_clean_callable_param_indices = (
            state.vref_clean_callable_param_indices
        )
        self._zero_cost_support_stack = state.zero_cost_support_stack
        self.function_runtime_vref_method_names = state.runtime_vref_method_names
        self.function_runtime_vref_reachable_method_names = (
            state.runtime_vref_reachable_method_names
        )
        self.function_class_callable_storage = state.class_callable_storage

    @override
    def save_internal_module_execution_state(self) -> None:
        """保存进入内部模块函数前的执行状态。"""

        if self._saved_internal_module_state is not None:
            raise RuntimeError("internal module lowering state is already active")
        self._saved_internal_module_state = self.capture_function_execution_state()

    @override
    def restore_internal_module_execution_state(self) -> None:
        """恢复进入内部模块函数前的执行状态。"""

        saved = self._saved_internal_module_state
        if saved is None:
            raise RuntimeError("internal module lowering state is not active")
        self.apply_function_execution_state(saved)
        self._saved_internal_module_state = None
