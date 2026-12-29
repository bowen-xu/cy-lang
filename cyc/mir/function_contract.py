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
    "ModuleZeroCostEligibilityMemo",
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


class ModuleZeroCostEligibilityMemo:
    """Remember unconditional function zero-cost eligibility across queries in one module.

    A function's zero-cost eligibility answer that was computed without any open
    co-inductive cycle assumption depends only on the function header/body and the
    module-level ABI tables prepared for lowering. Keeping those proven answers across
    top-level queries avoids re-walking transitive call chains ``O(d^2)`` times when
    lowering deeply nested local functions, while any change to the underlying module
    tables or per-function lowered signature automatically invalidates stale entries.
    """

    __slots__: tuple[str, ...] = (
        "_class_callable_storage",
        "_class_callable_storage_len",
        "_class_fields",
        "_class_fields_len",
        "_classes",
        "_classes_len",
        "_entries",
        "_external_names_len",
        "_external_origins_len",
        "_external_value_type_names",
        "_external_value_type_origins",
        "_externalize_imported",
        "_initialized",
        "_legacy_callable_targets",
        "_legacy_targets_snapshot",
        "_lifecycle_zero_cost_enabled",
        "_module_global_declarations",
        "_module_globals_len",
        "_module_name",
        "_nested_function_names",
        "_nested_names_len",
        "_protocols",
        "_protocols_len",
        "_runtime_vref_methods",
        "_runtime_vref_reachable_methods",
        "_vref_clean_param_indices",
        "_vref_clean_params_len",
        "_vref_methods_snapshot",
        "_vref_reachable_len",
    )

    def __init__(self) -> None:
        self._entries: dict[
            tuple[int, str, int, str | None], tuple[HirFunction, bool]
        ] = {}
        self._initialized: bool = False
        self._module_name: str | None = None
        self._externalize_imported: bool = False
        self._lifecycle_zero_cost_enabled: bool = False
        self._classes: dict[str, HirClass] | None = None
        self._classes_len: int = 0
        self._class_fields: dict[str, dict[str, int]] | None = None
        self._class_fields_len: int = 0
        self._protocols: dict[str, HirProtocol] | None = None
        self._protocols_len: int = 0
        self._external_value_type_origins: dict[str, str] | None = None
        self._external_origins_len: int = 0
        self._external_value_type_names: set[str] | None = None
        self._external_names_len: int = 0
        self._module_global_declarations: list[HirVarDecl] | None = None
        self._module_globals_len: int = 0
        self._legacy_callable_targets: set[str] | None = None
        self._legacy_targets_snapshot: frozenset[str] = frozenset()
        self._vref_clean_param_indices: dict[int, frozenset[int]] | None = None
        self._vref_clean_params_len: int = 0
        self._runtime_vref_methods: set[str] | None = None
        self._vref_methods_snapshot: frozenset[str] = frozenset()
        self._runtime_vref_reachable_methods: set[str] | None = None
        self._vref_reachable_len: int = 0
        self._class_callable_storage: (
            dict[str, ClassCallableFieldStorageMetadata] | None
        ) = None
        self._class_callable_storage_len: int = 0
        self._nested_function_names: dict[int, str] | None = None
        self._nested_names_len: int = 0

    def clear(self) -> None:
        """Drop all cached eligibility entries and release held module references."""

        self._entries.clear()
        self._initialized = False
        self._classes = None
        self._class_fields = None
        self._protocols = None
        self._external_value_type_origins = None
        self._external_value_type_names = None
        self._module_global_declarations = None
        self._legacy_callable_targets = None
        self._legacy_targets_snapshot = frozenset()
        self._vref_clean_param_indices = None
        self._runtime_vref_methods = None
        self._vref_methods_snapshot = frozenset()
        self._runtime_vref_reachable_methods = None
        self._class_callable_storage = None
        self._nested_function_names = None

    def _matches_state(
        self,
        module_state: FunctionModuleState,
        class_fields: dict[str, dict[str, int]],
        *,
        externalize_imported: bool,
    ) -> bool:
        if not self._initialized:
            return False
        legacy_targets = module_state.legacy_callable_storage_target_names
        vref_methods = module_state.runtime_vref_method_names
        if (
            self._module_name != module_state.module_name
            or self._externalize_imported != externalize_imported
            or self._lifecycle_zero_cost_enabled
            != module_state.lifecycle_zero_cost_enabled
            or self._classes is not module_state.classes
            or self._classes_len != len(module_state.classes)
            or self._class_fields is not class_fields
            or self._class_fields_len != len(class_fields)
            or self._protocols is not module_state.protocols
            or self._protocols_len != len(module_state.protocols)
            or self._external_value_type_origins
            is not module_state.external_value_type_origins
            or self._external_origins_len != len(module_state.external_value_type_origins)
            or self._external_value_type_names
            is not module_state.external_value_type_names
            or self._external_names_len != len(module_state.external_value_type_names)
            or self._module_global_declarations
            is not module_state.module_global_declarations
            or self._module_globals_len != len(module_state.module_global_declarations)
            or self._vref_clean_param_indices
            is not module_state.vref_clean_callable_param_indices
            or self._vref_clean_params_len
            != len(module_state.vref_clean_callable_param_indices)
            or self._runtime_vref_reachable_methods
            is not module_state.runtime_vref_reachable_method_names
            or self._vref_reachable_len
            != len(module_state.runtime_vref_reachable_method_names)
            or self._class_callable_storage is not module_state.class_callable_storage
            or self._class_callable_storage_len
            != len(module_state.class_callable_storage)
        ):
            return False
        if (
            self._legacy_callable_targets is not legacy_targets
            or len(self._legacy_targets_snapshot) != len(legacy_targets)
            or (
                bool(legacy_targets)
                and not legacy_targets.issubset(self._legacy_targets_snapshot)
            )
        ):
            return False
        if (
            self._runtime_vref_methods is not vref_methods
            or len(self._vref_methods_snapshot) != len(vref_methods)
            or (
                bool(vref_methods)
                and not vref_methods.issubset(self._vref_methods_snapshot)
            )
        ):
            return False
        return not (
            bool(legacy_targets or vref_methods)
            and (
                self._nested_function_names is not module_state.nested_function_names
                or self._nested_names_len != len(module_state.nested_function_names)
            )
        )

    def _install_state(
        self,
        module_state: FunctionModuleState,
        class_fields: dict[str, dict[str, int]],
        *,
        externalize_imported: bool,
    ) -> None:
        self._entries.clear()
        self._initialized = True
        self._module_name = module_state.module_name
        self._externalize_imported = externalize_imported
        self._lifecycle_zero_cost_enabled = module_state.lifecycle_zero_cost_enabled
        self._classes = module_state.classes
        self._classes_len = len(module_state.classes)
        self._class_fields = class_fields
        self._class_fields_len = len(class_fields)
        self._protocols = module_state.protocols
        self._protocols_len = len(module_state.protocols)
        self._external_value_type_origins = module_state.external_value_type_origins
        self._external_origins_len = len(module_state.external_value_type_origins)
        self._external_value_type_names = module_state.external_value_type_names
        self._external_names_len = len(module_state.external_value_type_names)
        self._module_global_declarations = module_state.module_global_declarations
        self._module_globals_len = len(module_state.module_global_declarations)
        legacy_targets = module_state.legacy_callable_storage_target_names
        self._legacy_callable_targets = legacy_targets
        self._legacy_targets_snapshot = (
            frozenset(legacy_targets) if legacy_targets else frozenset()
        )
        self._vref_clean_param_indices = module_state.vref_clean_callable_param_indices
        self._vref_clean_params_len = len(module_state.vref_clean_callable_param_indices)
        vref_methods = module_state.runtime_vref_method_names
        self._runtime_vref_methods = vref_methods
        self._vref_methods_snapshot = (
            frozenset(vref_methods) if vref_methods else frozenset()
        )
        self._runtime_vref_reachable_methods = (
            module_state.runtime_vref_reachable_method_names
        )
        self._vref_reachable_len = len(module_state.runtime_vref_reachable_method_names)
        self._class_callable_storage = module_state.class_callable_storage
        self._class_callable_storage_len = len(module_state.class_callable_storage)
        if legacy_targets or vref_methods:
            self._nested_function_names = module_state.nested_function_names
            self._nested_names_len = len(module_state.nested_function_names)
        else:
            self._nested_function_names = None
            self._nested_names_len = 0

    def get(
        self,
        func: HirFunction,
        *,
        lowered_name: str,
        module_state: FunctionModuleState,
        class_fields: dict[str, dict[str, int]],
        externalize_imported: bool,
    ) -> bool | None:
        """Return the cached unconditional eligibility answer when module state matches."""

        if not self._matches_state(
            module_state,
            class_fields,
            externalize_imported=externalize_imported,
        ):
            if self._initialized:
                self.clear()
            return None
        key = (
            id(func),
            lowered_name,
            len(func.params),
            func.symbol_identity.owner_name,
        )
        entry = self._entries.get(key)
        if entry is None or entry[0] is not func:
            return None
        return entry[1]

    def put(
        self,
        func: HirFunction,
        eligible: bool,
        *,
        lowered_name: str,
        module_state: FunctionModuleState,
        class_fields: dict[str, dict[str, int]],
        externalize_imported: bool,
    ) -> None:
        """Store an unconditional eligibility answer and retain ``func`` while cached."""

        if not self._matches_state(
            module_state,
            class_fields,
            externalize_imported=externalize_imported,
        ):
            self._install_state(
                module_state,
                class_fields,
                externalize_imported=externalize_imported,
            )
        key = (
            id(func),
            lowered_name,
            len(func.params),
            func.symbol_identity.owner_name,
        )
        self._entries[key] = (func, eligible)


@dataclass(slots=True)
class ZeroCostAnalysisCache:
    """Remember the results of the zero-cost exception analyses of the query in progress.

    A result is kept only when no function was assumed to support zero-cost exception
    lowering while it was computed, because such a result depends on the functions that
    were being checked. Per-query statement analyses are forgotten when the outermost
    analysis returns, while unconditional function eligibility answers remain valid across
    queries until module-level lowering tables change or module lowering finishes.
    """

    eligibility: dict[int, bool] = field(default_factory=dict)
    analyses: dict[tuple[object, ...], object] = field(default_factory=dict)
    assumptions: int = 0
    depth: int = 0
    function_depth: int = 0
    # The keys name HIR nodes by identity. These nodes have to outlive the results, because
    # a node that is freed may hand its identity to the next one created.
    nodes: list[HirNode] = field(default_factory=list)
    module_eligibility: ModuleZeroCostEligibilityMemo = field(
        default_factory=ModuleZeroCostEligibilityMemo
    )

    def clear(self) -> None:
        """Forget every transient result of the query that ended."""

        self.eligibility.clear()
        self.analyses.clear()
        self.nodes.clear()

    def clear_module_eligibility(self) -> None:
        """Forget module-scoped function eligibility results and release held HIR nodes."""

        self.module_eligibility.clear()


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
