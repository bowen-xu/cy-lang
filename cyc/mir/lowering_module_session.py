"""Declaration context and module-boundary state for MIR module lowering."""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.hir.nodes import HirClass, HirProtocol, HirType, HirVarDecl
from cyc.mir.ir import (
    MirFunction,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
    MirVar,
)
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata

__all__: list[str] = ["MirLoweringModuleSession"]


@dataclass(slots=True)
class MirLoweringModuleSession:
    """Centrally own the declaration index for the current MIR module.

    Function-level block, cleanup, and EH state remain owned by ``MirLowerer``'s
    execution-state contract; this object only holds the module declaration view
    shared across feature fragments, avoiding scattered mutable declaration fields
    directly on the composition root.
    """

    classes: dict[str, HirClass] = field(default_factory=dict)
    protocols: dict[str, HirProtocol] = field(default_factory=dict)
    class_fields: dict[str, dict[str, int]] = field(default_factory=dict)
    class_methods: dict[str, set[str]] = field(default_factory=dict)
    module_name: str | None = None
    lowered_class_ids: set[int] = field(default_factory=set)
    lowered_class_keys: set[tuple[str | None, str]] = field(default_factory=set)
    external_value_type_origins: dict[str, str] = field(default_factory=dict)
    external_value_type_names: set[str] = field(default_factory=set)
    nested_functions: list[MirFunction] = field(default_factory=list)
    nested_function_names: dict[int, str] = field(default_factory=dict)
    nested_function_counter: int = 0
    lowered_protocol_default_names: set[str] = field(default_factory=set)
    module_global_declarations: list[HirVarDecl] = field(default_factory=list)
    lifecycle_zero_cost_enabled: bool = False
    legacy_callable_storage_target_names: set[str] = field(default_factory=set)
    static_witness_tables: list[MirTypeObjectStaticWitnessTable] = field(
        default_factory=list
    )
    constructor_tables: list[MirTypeObjectConstructorTable] = field(
        default_factory=list
    )
    static_witness_table_counter: int = 0
    constructor_table_counter: int = 0
    external_function_declaration_names: set[str] = field(default_factory=set)
    vref_clean_callable_param_indices: dict[int, frozenset[int]] = field(
        default_factory=dict
    )
    runtime_vref_method_names: set[str] = field(default_factory=set)
    runtime_vref_reachable_method_names: set[str] = field(default_factory=set)
    class_callable_storage: dict[str, ClassCallableFieldStorageMetadata] = field(
        default_factory=dict
    )
    global_var_map: dict[tuple[str | None, str], MirVar] = field(default_factory=dict)
    global_init_stack: list[tuple[MirVar, HirType | None]] = field(default_factory=list)

    @classmethod
    def create(cls) -> MirLoweringModuleSession:
        """Create an empty module declaration session."""

        return cls()
