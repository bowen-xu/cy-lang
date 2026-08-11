"""HIR declarations node definitions。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cyc.hir._nodes_expressions import (
    HirExpression,
)
from cyc.hir._nodes_statements import (
    HirStatement,
    HirVarDecl,
)
from cyc.hir._nodes_types import (
    HirNode,
    HirType,
)
from cyc.hir.callable_dispatch import CallableUnionDispatch
from cyc.hir.function_specialization import FunctionSpecializationMetadata
from cyc.hir.symbol_identity import (
    FunctionCapability,
    FunctionSymbolIdentity,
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
    """函数形参及其名称绑定声明。"""

    name: str
    type_annotation: HirType | None = None
    default: HirExpression | None = None
    is_args: bool = False  # *args
    is_kwargs: bool = False  # **kwargs
    declaration: HirVarDecl | None = field(default=None, repr=False)
    class_assign_function: HirFunction | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_assign_arguments: list[HirExpression] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )

    def __repr__(self) -> str:
        prefix = "*" if self.is_args else "**" if self.is_kwargs else ""
        return f"Param({prefix}{self.name})"


@dataclass
class HirGenericParam(HirNode):
    """Generic type parameter."""

    name: str
    constraint: HirType | None = None
    default: HirType | None = None

    def __repr__(self):
        return f"Generic({self.name})"


@dataclass
class HirFunction(HirNode):
    """表示源码函数及其 HIR 阶段显式元数据。"""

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
    scope: Any = None  # HirScope
    is_ellipsis_body: bool = False
    is_interface_abi: bool = False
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
    callable_union_dispatches: dict[
        str,
        CallableUnionDispatch[HirFunction, HirType],
    ] = field(
        default_factory=dict,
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

    def __repr__(self) -> str:
        return f"Function({self.name})"


@dataclass
class HirDecorator(HirNode):
    """Parsed decorator call metadata."""

    name: str
    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    called: bool = False

    def has_arguments(self) -> bool:
        return bool(self.args or self.kwargs)


@dataclass
class HirClass(HirNode):
    """Class definition."""

    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    base_type: HirType | None = None
    base_types: list[HirType] = field(default_factory=list)
    protocol_impls: list[HirType] = field(default_factory=list)
    members: list[HirNode] = field(default_factory=list)  # methods & field decls
    decorators: list[str] = field(default_factory=list)
    decorator_calls: list[HirDecorator] = field(default_factory=list)
    scope: Any = None
    is_hard_protocol: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )

    def __repr__(self):
        return f"Class({self.name})"


@dataclass
class HirAssociatedTypeDecl(HirNode):
    """Associated type requirement or class binding."""

    name: str
    type_annotation: HirType | None = None

    def __repr__(self):
        return f"AssociatedType({self.name})"


@dataclass
class HirTypeAlias(HirStatement):
    """Compile-time type alias."""

    name: str
    target_type: HirType
    declared_target_type: HirType | None = None

    def __repr__(self):
        return f"TypeAlias({self.name})"


@dataclass
class HirProtocolMethod(HirNode):
    """One method signature required by a structural protocol."""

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


@dataclass
class HirProtocol(HirNode):
    """Compile-time structural protocol declaration."""

    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    base_types: list[HirType] = field(default_factory=list)
    associated_types: list[HirAssociatedTypeDecl] = field(default_factory=list)
    methods: list[HirProtocolMethod] = field(default_factory=list)

    def __repr__(self):
        return f"Protocol({self.name})"
