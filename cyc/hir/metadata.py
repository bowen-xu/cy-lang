"""Stable cross-stage HIR metadata models."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from cyc.hir.provenance import HirProvenance
from cyc.hir.type_nodes import HirNode, HirType, HirVariantType

__all__: list[str] = [
    "HirImportMetadata",
    "HirLoopDispatchMetadata",
    "HirMembershipDispatchMetadata",
    "HirModuleMetadata",
    "HirProvenance",
    "HirRaiseMetadata",
    "HirResolvedCallMetadata",
    "HirRuntimeDispatchMetadata",
    "HirTypeObjectConstructorCase",
    "HirVariantMethodCase",
    "TypeFlowReturnBootstrapDecisionView",
    "TypeFlowReturnBootstrapResultView",
]


class TypeFlowReturnBootstrapDecisionView(Protocol):
    """Minimal read-only contract for HIR modules to record TypeFlow decisions."""

    @property
    def label(self) -> str:
        """Return the stable label of the decision."""

        ...


class TypeFlowReturnBootstrapResultView(Protocol):
    """Read-only contract required for HIR modules to preserve TypeFlow results across stages."""

    @property
    def decisions(self) -> Sequence[TypeFlowReturnBootstrapDecisionView]:
        """Return the per-function bootstrap decisions."""

        ...

    @property
    def failed_count(self) -> int:
        """Return the count of failed decisions."""

        ...

    def counts(self) -> dict[str, int]:
        """Count decisions by decision status."""

        ...


@dataclass(slots=True)
class HirImportMetadata[ModuleT: HirNode, ResolvedImportT]:
    """Module and name binding produced by a single import during resolution."""

    resolved_modules: tuple[ModuleT, ...] = ()
    resolved_imports: tuple[ResolvedImportT, ...] = ()


@dataclass(slots=True)
class HirModuleMetadata[ModuleT: HirNode]:
    """Cross-stage result of the module graph and optional TypeFlow bridge."""

    resolved_import_modules: tuple[ModuleT, ...] = ()
    typeflow_report_modules: tuple[ModuleT, ...] = ()
    typeflow_return_bootstrap_result: TypeFlowReturnBootstrapResultView | None = field(
        default=None,
        repr=False,
    )


@dataclass(slots=True)
class HirResolvedCallMetadata[CallT: HirNode]:
    """Replacement call resolved for an expression during the semantic phase."""

    fallback: CallT | None = None


@dataclass(slots=True)
class HirRaiseMetadata:
    """Exception value form resolved for a raise statement during the semantic phase."""

    is_exception_record: bool = False
    object_class_name: str | None = None
    object_mode: Literal["ref", "cref", "value"] | None = None


@dataclass(slots=True)
class HirLoopDispatchMetadata[
    FunctionT: HirNode,
    ExpressionT: HirNode,
]:
    """Protocol dispatch result resolved for a for loop during the semantic phase."""

    sequence_len_function: FunctionT | None = None
    sequence_getitem_function: FunctionT | None = None
    iterator_iter_function: FunctionT | None = None
    iterator_next_function: FunctionT | None = None
    iterator_next_opt_function: FunctionT | None = None
    cref_receiver: ExpressionT | None = None


@dataclass(slots=True)
class HirMembershipDispatchMetadata[
    FunctionT: HirNode,
    ExpressionT: HirNode,
]:
    """Protocol dispatch result resolved for a membership operation during the semantic phase."""

    contains_function: FunctionT | None = None
    contains_argument: ExpressionT | None = None
    sequence_len_function: FunctionT | None = None
    sequence_getitem_function: FunctionT | None = None
    cref_receiver: ExpressionT | None = None


@dataclass(frozen=True, slots=True)
class HirVariantMethodCase[FunctionT: HirNode]:
    """A resolved tag/method branch for variant method dispatch."""

    member_index: int
    member_type: HirType
    method: FunctionT


@dataclass(frozen=True, slots=True)
class HirTypeObjectConstructorCase[
    DefinitionT: HirNode,
    FunctionT: HirNode,
    ExpressionT: HirNode,
]:
    """A resolved branch for a runtime type-object constructor."""

    class_definition: DefinitionT
    constructor: FunctionT | None
    arguments: tuple[ExpressionT, ...]
    keyword_arguments: dict[str, ExpressionT]
    result_index: int
    result_variant_type: HirVariantType
    actual_type: HirType | None = None
    type_object_index: int | None = None


@dataclass(slots=True)
class HirRuntimeDispatchMetadata[
    FunctionT: HirNode,
    DefinitionT: HirNode,
    ExpressionT: HirNode,
]:
    """Runtime dispatch result of a call expression for MIR consumption."""

    variant_method_cases: tuple[HirVariantMethodCase[FunctionT], ...] = ()
    class_static_method_call: bool = False
    type_object_static_method_cases: tuple[tuple[HirType, FunctionT], ...] = ()
    type_object_static_requirement: FunctionT | None = None
    type_object_static_target_name: str | None = None
    type_object_static_witness_table_symbol: str | None = None
    cref_method_receiver: ExpressionT | None = None
    interface_type_object_constructor_cases: tuple[
        HirTypeObjectConstructorCase[DefinitionT, FunctionT, ExpressionT], ...
    ] = ()
    variant_type_object_constructor_cases: tuple[
        HirTypeObjectConstructorCase[DefinitionT, FunctionT, ExpressionT], ...
    ] = ()
    type_object_constructor_target_name: str | None = None
    type_object_constructor_table_symbol: str | None = None
    type_object_constructor_result_kind: Literal["owned"] | None = None
