"""HIR declaration node definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import override

from cyc.hir.callable_dispatch import CallableUnionDispatch
from cyc.hir.expression_nodes import (
    HirExpression,
)
from cyc.hir.function_specialization import FunctionSpecializationMetadata
from cyc.hir.provenance import GenericParameterIdentity
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.statement_nodes import (
    HirStatement,
    HirVarDecl,
)
from cyc.hir.symbol_identity import (
    FunctionCapability,
    FunctionSymbolIdentity,
)
from cyc.hir.type_nodes import (
    HirNode,
    HirType,
)

__all__: list[str] = [
    "HirAssociatedTypeDecl",
    "HirClass",
    "HirDecorator",
    "HirFunction",
    "HirGenericParam",
    "HirParam",
    "HirProtocol",
    "HirProtocolMethod",
    "HirTypeAlias",
]


@dataclass
class HirParam(HirNode):
    """Function parameter and its name-binding declaration."""

    name: str
    type_annotation: HirType | None = None
    default: HirExpression | None = None
    is_args: bool = False  # *args
    is_kwargs: bool = False  # **kwargs
    literal_list_only: bool = False
    declaration: HirVarDecl | None = field(default=None, repr=False)
    resolved_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    surface_type_annotation: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    protocol_annotation: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_assign_function: HirFunction | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    # Copy source is provided by the parameter slot; only hook default arguments are stored here.
    class_assign_arguments: list[HirExpression] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        prefix = "*" if self.is_args else "**" if self.is_kwargs else ""
        return f"Param({prefix}{self.name})"


@dataclass
class HirGenericParam(HirNode):
    """Generic type parameter."""

    name: str
    source_identity: GenericParameterIdentity | None = field(
        default=None, init=False, repr=False, compare=False
    )
    constraint: HirType | None = None
    default: HirType | None = None

    @override
    def __repr__(self) -> str:
        return f"Generic({self.name})"


@dataclass
class HirFunction(HirNode):
    """Represent a source function and its explicit HIR-stage metadata."""

    name: str
    source_name: str = field(init=False)
    generic_params: list[HirGenericParam] = field(default_factory=list)
    params: list[HirParam] = field(default_factory=list)
    return_type: HirType | None = None
    body: list[HirStatement] = field(default_factory=list)
    is_template: bool = False
    captured_vars: list[HirVarDecl] = field(default_factory=list)
    captured_by_ref: list[HirVarDecl] = field(default_factory=list)
    decorators: list[str] = field(default_factory=list)  # @decorator names
    decorator_calls: list[HirDecorator] = field(default_factory=list)
    scope: SemanticScopeView[HirNode, HirFunction] | None = None
    is_ellipsis_body: bool = False
    is_interface_abi: bool = False
    interface_context: str | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    protocol_return_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_lambda_function: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    lambda_resolved_in_enclosing_scope: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    lambda_enclosing_function: HirFunction | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    lambda_enclosing_scope: object | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_overload: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    class_field_initializers_prepared: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    is_synthetic_class_init: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    declaring_protocol_name: str | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_local_function: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    surface_return_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    return_constraint_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    callable_union_dispatches: dict[
        str,
        CallableUnionDispatch[HirFunction, HirType],
    ] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    class_interface_signatures: dict[str, HirFunction] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    interface_implementations_by_actual_class: dict[str, HirFunction] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    owner_class_base_name: str | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    owner_protocol_name: str | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    owner_protocol_base_name: str | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_protocol_default_method: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    specialization: FunctionSpecializationMetadata[HirFunction] = field(
        default_factory=lambda: FunctionSpecializationMetadata[HirFunction](),
        repr=False,
    )
    symbol_identity: FunctionSymbolIdentity = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.source_name = self.name
        capabilities: set[FunctionCapability] = set()
        if self.name == "main":
            capabilities.add(FunctionCapability.ENTRYPOINT)
        self.symbol_identity = FunctionSymbolIdentity(
            source_name=self.name,
            capabilities=capabilities,
        )

    @override
    def __repr__(self) -> str:
        return f"Function({self.name})"


@dataclass
class HirDecorator(HirNode):
    """Resolved decorator call metadata."""

    name: str
    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    called: bool = False

    def has_arguments(self) -> bool:
        """Return whether the decorator call carries arguments."""

        return bool(self.args or self.kwargs)


@dataclass
class HirClass(HirNode):
    """Class declaration and its protocol, layout, and runtime surface metadata."""

    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    base_type: HirType | None = None
    base_types: list[HirType] = field(default_factory=list)
    protocol_impls: list[HirType] = field(default_factory=list)
    members: list[HirNode] = field(default_factory=list)  # methods & field decls
    decorators: list[str] = field(default_factory=list)
    decorator_calls: list[HirDecorator] = field(default_factory=list)
    scope: SemanticScopeView[HirNode, HirFunction] | None = None
    declared_field_types: dict[str, HirType] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    direct_field_types: dict[str, HirType] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    field_types: dict[str, HirType] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    external_field_order: list[str] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    method_definitions: dict[str, HirFunction] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    generic_class_template: HirClass | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    generic_type_args: tuple[HirType, ...] = field(
        default=(),
        init=False,
        repr=False,
        compare=False,
    )
    is_generic_class_instance: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    is_template: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    is_hard_protocol: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    protocol_impls_normalized: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    associated_type_bindings: dict[str, HirType] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    vref_interface_methods_by_key: dict[str, list[HirFunction]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    vref_interface_types_by_key: dict[str, HirType] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    hard_requirement_methods_by_key: dict[str, list[HirFunction]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_class_names: list[str] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_class_names_by_key: dict[str, list[str]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"Class({self.name})"


@dataclass
class HirAssociatedTypeDecl(HirNode):
    """Associated type constraint or class binding."""

    name: str
    type_annotation: HirType | None = None
    default_conflict: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"AssociatedType({self.name})"


@dataclass
class HirTypeAlias(HirStatement):
    """Compile-time type alias."""

    name: str
    target_type: HirType
    declared_target_type: HirType | None = None
    generic_class_template: HirClass | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    resolved_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"TypeAlias({self.name})"


@dataclass
class HirProtocolMethod(HirNode):
    """Method signature required by a structural protocol."""

    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    params: list[HirParam] = field(default_factory=list)
    return_type: HirType | None = None
    body: list[HirStatement] = field(default_factory=list)
    declaring_protocol_name: str | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    function_signatures: dict[str, HirFunction] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    default_function: HirFunction | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )


@dataclass
class HirProtocol(HirNode):
    """Compile-time structural protocol declaration and its normalized runtime surface."""

    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    base_types: list[HirType] = field(default_factory=list)
    associated_types: list[HirAssociatedTypeDecl] = field(default_factory=list)
    methods: list[HirProtocolMethod] = field(default_factory=list)
    inference_complete: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    all_associated_types: list[HirAssociatedTypeDecl] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    all_methods: list[HirProtocolMethod] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    vref_interface_methods: list[HirFunction] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    vref_interface_methods_by_key: dict[str, list[HirFunction]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    vref_protocol_types_by_key: dict[str, HirType] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_class_names: list[str] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_class_names_by_key: dict[str, list[str]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"Protocol({self.name})"
