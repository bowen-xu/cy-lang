"""函数 lowering 的中性数据契约。"""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirProtocol,
    HirType,
    HirVarDecl,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupEntry, CleanupLoopInfo
from cyc.mir.eh import MirEHRegion
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
    MirVar,
)
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata

__all__: list[str] = [
    "MODULE_FINI_FUNCTION_NAME",
    "MODULE_INIT_FUNCTION_NAME",
    "ClassCallableFieldStorageMetadata",
    "FunctionCaptureParameterModes",
    "FunctionExecutionState",
    "FunctionModuleState",
    "LegacyCallableScanContext",
    "MirCallableStorageState",
    "MirFunctionContextState",
    "MirLoopState",
    "MirLoweringAnalysisState",
]

MODULE_INIT_FUNCTION_NAME = "__cy_module_init"
MODULE_FINI_FUNCTION_NAME = "__cy_module_fini"


@dataclass(frozen=True, slots=True)
class FunctionCaptureParameterModes:
    """当前函数合成 capture 参数的所有权模式。"""

    by_ref_ids: frozenset[int] = frozenset()
    by_value_ids: frozenset[int] = frozenset()


@dataclass(slots=True)
class MirFunctionContextState:
    """拥有 MIR 函数 lowering 的 block、变量、capture 与 HIR 上下文。"""

    current_function: MirFunction | None
    current_block: MirBasicBlock | None
    variables: dict[str, MirVar]
    by_ref_capture_names: set[str]
    capture_parameter_modes: FunctionCaptureParameterModes
    current_origin_module: str | None
    current_hir_function: HirFunction | None
    match_narrowing_stack: list[dict[str, MirVar | None]]
    zero_cost_regions: list[MirEHRegion]
    grounding: GroundingSpace

    @classmethod
    def create(cls) -> MirFunctionContextState:
        """创建空的函数 lowering context。"""

        return cls(
            current_function=None,
            current_block=None,
            variables={},
            by_ref_capture_names=set(),
            capture_parameter_modes=FunctionCaptureParameterModes(),
            current_origin_module=None,
            current_hir_function=None,
            match_narrowing_stack=[],
            zero_cost_regions=[],
            grounding=grounding_for_module(None),
        )


@dataclass(slots=True)
class MirLoweringAnalysisState:
    """拥有 MIR lowering 的跨 feature effect-analysis cache。"""

    exception_effect_summary_cache: dict[int, ExceptionEffectSummary]
    control_flow_effect_summary_cache: dict[int, ExceptionEffectSummary]
    zero_cost_support_stack: set[int]

    @classmethod
    def create(cls) -> MirLoweringAnalysisState:
        """创建空的 effect-analysis cache。"""

        return cls(
            exception_effect_summary_cache={},
            control_flow_effect_summary_cache={},
            zero_cost_support_stack=set(),
        )


@dataclass(slots=True)
class MirCallableStorageState:
    """拥有 clean/legacy callable storage lowering 的上下文栈。"""

    expected_clean_callable_type_stack: list[HirType | None]
    expected_clean_container_type_stack: list[HirType]
    expected_tuple_elem_callable_abis_stack: list[tuple[str | None, ...]]
    force_legacy_callable_value_stack: list[bool]

    @classmethod
    def create(cls) -> MirCallableStorageState:
        """创建空的 callable storage 上下文。"""

        return cls(
            expected_clean_callable_type_stack=[],
            expected_clean_container_type_stack=[],
            expected_tuple_elem_callable_abis_stack=[],
            force_legacy_callable_value_stack=[],
        )


@dataclass(slots=True)
class MirLoopState:
    """拥有 MIR loop lowering 的 cleanup stack 与嵌套深度。"""

    loop_stack: list[CleanupLoopInfo]
    for_depth: int

    @classmethod
    def create(cls) -> MirLoopState:
        """创建空的 loop lowering 状态。"""

        return cls(loop_stack=[], for_depth=0)


@dataclass(slots=True)
class FunctionExecutionState:
    """函数 lowering 期间由 composition root 统一维护的执行状态。"""

    current_function: MirFunction | None
    current_block: MirBasicBlock | None
    variables: dict[str, MirVar]
    cleanup_entries: list[CleanupEntry]
    by_ref_capture_names: set[str]
    capture_parameter_modes: FunctionCaptureParameterModes
    current_origin_module: str | None
    current_hir_function: HirFunction | None
    match_narrowing_stack: list[dict[str, MirVar | None]]
    zero_cost_regions: list[MirEHRegion]
    grounding: GroundingSpace
    dynamic_cleanup_stack: MirVar | None = None
    dynamic_slot_vars: dict[str, MirVar] = field(default_factory=dict)
    dynamic_scope_marks: list[MirVar] = field(default_factory=list)
    dynamic_region_marks: dict[str, MirVar] = field(default_factory=dict)
    dynamic_temp_region_depth: int = 0
    subscript_assigned_names: frozenset[str] = field(default_factory=frozenset)
    array_elem_guard_state: dict[str, tuple[MirVar, MirVar]] = field(
        default_factory=dict
    )
    field_assigned_names: frozenset[str] = field(default_factory=frozenset)
    has_ref_deref_assignment: bool = False
    class_field_guard_state: dict[str, tuple[MirVar, MirVar, str]] = field(
        default_factory=dict
    )
    ref_owner_state: dict[str, tuple[MirVar, MirVar, MirVar]] = field(
        default_factory=dict
    )
    ref_expr_owners: dict[str, tuple[int, MirVar, MirVar]] = field(
        default_factory=dict
    )


@dataclass(slots=True)
class FunctionModuleState:
    """模块函数 lowering 的索引、表与分析缓存。"""

    module_name: str | None
    classes: dict[str, HirClass]
    protocols: dict[str, HirProtocol]
    lowered_class_ids: set[int]
    lowered_class_keys: set[tuple[str | None, str]]
    external_value_type_origins: dict[str, str]
    external_value_type_names: set[str]
    nested_functions: list[MirFunction]
    nested_function_names: dict[int, str]
    nested_function_counter: int
    lowered_protocol_default_names: set[str]
    module_global_declarations: list[HirVarDecl]
    lifecycle_zero_cost_enabled: bool
    legacy_callable_storage_target_names: set[str]
    static_witness_tables: list[MirTypeObjectStaticWitnessTable]
    constructor_tables: list[MirTypeObjectConstructorTable]
    static_witness_table_counter: int
    constructor_table_counter: int
    external_function_declaration_names: set[str]
    vref_clean_callable_param_indices: dict[int, frozenset[int]]
    zero_cost_support_stack: set[int]
    runtime_vref_method_names: set[str]
    runtime_vref_reachable_method_names: set[str]
    class_callable_storage: dict[str, ClassCallableFieldStorageMetadata]


@dataclass(frozen=True, slots=True)
class LegacyCallableScanContext:
    """legacy callable target 扫描的 storage 边界契约。"""

    expected_type: HirType | None
    storage_abi: CallableStorageAbi | None
    is_callable_boundary: bool

    def child_abi(self, kind: str, index: int) -> CallableStorageAbi | None:
        """返回指定种类和位置的子 ABI。"""

        if self.storage_abi is None or self.storage_abi.kind != kind:
            return None
        return self.storage_abi.child_at(kind, index)

    def child_allows_clean_callable(self, kind: str, index: int) -> bool:
        """报告子 ABI 是否已证明允许 clean callable storage。"""

        child = self.child_abi(kind, index)
        return child is not None and child.has_clean_callable()
