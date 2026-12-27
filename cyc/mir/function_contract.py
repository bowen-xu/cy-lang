"""Neutral data contracts for function lowering."""

from __future__ import annotations

from collections.abc import Container
from dataclasses import dataclass, field

from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirNode,
    HirProtocol,
    HirType,
    HirVarDecl,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    CallableStorageAbiResolver,
)
from cyc.mir.cleanup_contract import CleanupEntry, CleanupLoopInfo
from cyc.mir.cleanup_landing_pads import CleanupLandingPad
from cyc.mir.eh import MirEHRegion
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
    MirVar,
)
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata
from cyc.mir.runtime_vref_targets import RuntimeVrefTargetResolver

__all__: list[str] = [
    "MODULE_FINI_FUNCTION_NAME",
    "MODULE_INIT_FUNCTION_NAME",
    "ClassCallableFieldStorageMetadata",
    "ClassTableMemo",
    "FunctionCaptureParameterModes",
    "FunctionExecutionState",
    "FunctionModuleState",
    "LegacyCallableScanContext",
    "LegacyCallableStorageTargetCollection",
    "MirCallableStorageState",
    "MirFunctionContextState",
    "MirLoopState",
    "MirLoweringAnalysisState",
    "ZeroCostAnalysisCache",
]

MODULE_INIT_FUNCTION_NAME = "__cy_module_init"
MODULE_FINI_FUNCTION_NAME = "__cy_module_fini"


@dataclass(frozen=True, slots=True)
class FunctionCaptureParameterModes:
    """Ownership mode of synthesized capture parameters for the current function."""

    by_ref_ids: frozenset[int] = frozenset()
    by_value_ids: frozenset[int] = frozenset()


@dataclass(slots=True)
class MirFunctionContextState:
    """Own blocks, variables, captures, and HIR context for MIR function lowering."""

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
        """Create an empty function lowering context."""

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
class ZeroCostAnalysisCache:
    """Remember the results of the zero-cost exception analyses of the query in progress.

    A result is kept only when no function was assumed to support zero-cost exception
    lowering while it was computed, because such a result depends on the functions that
    were being checked. Everything is forgotten when the outermost analysis returns.
    """

    eligibility: dict[int, bool] = field(default_factory=dict)
    analyses: dict[tuple[object, ...], object] = field(default_factory=dict)
    assumptions: int = 0
    depth: int = 0
    # The keys name HIR nodes by identity. These nodes have to outlive the results, because
    # a node that is freed may hand its identity to the next one created.
    nodes: list[HirNode] = field(default_factory=list)

    def clear(self) -> None:
        """Forget every result of the query that ended."""

        self.eligibility.clear()
        self.analyses.clear()
        self.nodes.clear()


@dataclass(slots=True)
class ClassTableMemo[ValueT]:
    """A value read from the class table and the class fields of a module lowering.

    Both tables are replaced when another module is lowered and can grow while one is, so
    the value is used again only while both are the same objects and have the sizes they
    had when the value was read.

    Attributes:
        classes: Class table the value was read from; ``None`` before the first reading.
        class_fields: Class fields the value was read from; ``None`` before then.
        class_count: Size of the class table when the value was read.
        field_count: Size of the class fields when the value was read.
        value: The value; ``None`` before the first reading.
    """

    classes: dict[str, HirClass] | None = None
    class_fields: dict[str, dict[str, int]] | None = None
    class_count: int = 0
    field_count: int = 0
    value: ValueT | None = None

    def value_for(
        self,
        classes: dict[str, HirClass],
        class_fields: dict[str, dict[str, int]],
    ) -> ValueT | None:
        """Return the value when it was read from these tables and neither grew since."""

        if (
            self.value is None
            or self.classes is not classes
            or self.class_fields is not class_fields
            or self.class_count != len(classes)
            or self.field_count != len(class_fields)
        ):
            return None
        return self.value

    def read(
        self,
        classes: dict[str, HirClass],
        class_fields: dict[str, dict[str, int]],
        value: ValueT,
    ) -> None:
        """Keep ``value`` as read from these tables."""

        self.classes = classes
        self.class_fields = class_fields
        self.class_count = len(classes)
        self.field_count = len(class_fields)
        self.value = value


@dataclass(slots=True)
class MirLoweringAnalysisState:
    """Own the cross-feature effect-analysis cache for MIR lowering."""

    exception_effect_summary_cache: dict[int, ExceptionEffectSummary]
    control_flow_effect_summary_cache: dict[int, ExceptionEffectSummary]
    zero_cost_support_stack: set[int]
    zero_cost_analysis: ZeroCostAnalysisCache = field(
        default_factory=ZeroCostAnalysisCache
    )
    # Created on first use and re-created whenever the module class table is replaced,
    # because every entry was resolved against that table.
    callable_storage_abi_resolver: CallableStorageAbiResolver | None = None
    runtime_vref_target_resolver: RuntimeVrefTargetResolver | None = None
    module_exception_type_names: ClassTableMemo[tuple[tuple[int, str], ...]] = field(
        default_factory=ClassTableMemo
    )
    type_contains_callable_storage: ClassTableMemo[dict[tuple[object, ...], bool]] = (
        field(default_factory=ClassTableMemo)
    )

    @classmethod
    def create(cls) -> MirLoweringAnalysisState:
        """Create an empty effect-analysis cache."""

        return cls(
            exception_effect_summary_cache={},
            control_flow_effect_summary_cache={},
            zero_cost_support_stack=set(),
        )


@dataclass(slots=True)
class MirCallableStorageState:
    """Own the context stack for clean/legacy callable storage lowering."""

    expected_clean_callable_type_stack: list[HirType | None]
    expected_clean_container_type_stack: list[HirType]
    force_legacy_callable_value_stack: list[bool]

    @classmethod
    def create(cls) -> MirCallableStorageState:
        """Create an empty callable storage context."""

        return cls(
            expected_clean_callable_type_stack=[],
            expected_clean_container_type_stack=[],
            force_legacy_callable_value_stack=[],
        )


@dataclass(slots=True)
class MirLoopState:
    """Own the cleanup stack and nesting depth for MIR loop lowering."""

    loop_stack: list[CleanupLoopInfo]
    for_depth: int

    @classmethod
    def create(cls) -> MirLoopState:
        """Create an empty loop lowering state."""

        return cls(loop_stack=[], for_depth=0)


@dataclass(slots=True)
class FunctionExecutionState:
    """Execution state uniformly maintained by the composition root during function lowering."""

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
    cleanup_landing_pads: list[CleanupLandingPad] = field(default_factory=list)


@dataclass(slots=True)
class FunctionModuleState:
    """Indices, tables, and analysis caches for module function lowering."""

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


class LegacyCallableStorageTargetCollection:
    """Collect the legacy callable storage targets of one module scan.

    Which targets a scan finds depends only on the set of ``(expression, expected
    type, allow clean callable ABI)`` combinations it reaches: a combination adds a
    target when its expected type is a callable type, and the rule of a call, a
    constructor, or a container derives the combinations of its children from it.
    Each combination is therefore scanned once, however many rules and walks reach
    it; scanning it again would only add the same names.

    The collection also remembers which subtrees a walk reached. A walk scans every
    expression below the one it starts at, so a later walk stays out of such a subtree,
    and an expression that a walk reached does not start a walk of its own.
    """

    __slots__: tuple[str, ...] = (
        "_names",
        "_scanned",
        "_walked_subtrees",
    )

    def __init__(self) -> None:
        self._names: set[str] = set()
        # Both keys hold identities, so the values keep the objects alive: the identity
        # of a freed object can be reused by a later one.
        self._scanned: dict[
            tuple[int, int, bool], tuple[HirExpression, HirType | None]
        ] = {}
        self._walked_subtrees: dict[int, HirExpression] = {}

    @property
    def names(self) -> set[str]:
        """Return the lowered names of the targets found so far."""

        return self._names

    def start_scan(
        self,
        expr: HirExpression,
        expected_type: HirType | None,
        *,
        allow_clean_callable: bool,
    ) -> bool:
        """Remember a combination and report whether it still has to be scanned."""

        key = (id(expr), id(expected_type), allow_clean_callable)
        if key in self._scanned:
            return False
        self._scanned[key] = (expr, expected_type)
        return True

    @property
    def walked_subtrees(self) -> Container[int]:
        """Return the identities of the expressions a walk reached with everything below."""

        return self._walked_subtrees

    def cover_descendants(self, expr: HirExpression) -> None:
        """Record that a walk reaches ``expr`` and, after scanning it, everything below it."""

        self._walked_subtrees[id(expr)] = expr


@dataclass(frozen=True, slots=True)
class LegacyCallableScanContext:
    """Storage boundary contract for legacy callable target scanning."""

    expected_type: HirType | None
    storage_abi: CallableStorageAbi | None
    is_callable_boundary: bool

    def child_abi(self, kind: str, index: int) -> CallableStorageAbi | None:
        """Return the child ABI for the given kind and position."""

        if self.storage_abi is None or self.storage_abi.kind != kind:
            return None
        return self.storage_abi.child_at(kind, index)

    def child_allows_clean_callable(self, kind: str, index: int) -> bool:
        """Report whether the child ABI is proven to permit clean callable storage."""

        child = self.child_abi(kind, index)
        return child is not None and child.has_clean_callable()

    def field_pointer_allows_clean_callable(self, field_name: str) -> bool:
        """Report whether a class storage pointer field permits clean callable elements."""

        if self.storage_abi is None or self.storage_abi.kind != "fields":
            return False
        field_abi = self.storage_abi.field(field_name)
        if field_abi is None:
            return False
        pointee_abi = field_abi.child("ref")
        return pointee_abi is not None and pointee_abi.has_clean_callable()
