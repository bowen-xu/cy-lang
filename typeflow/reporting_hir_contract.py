"""Semantic HIR contracts consumed by the TypeFlow reporting adapters."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, cast

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.functions import FunctionParam, ModuleDef
from typeflow.model import Stmt

__all__ = [
    "HIRAdapterContract",
    "HIRAnnotationTargetContract",
    "HIRClassContract",
    "HIRFunctionContract",
    "HIRIfContract",
    "HIRLoopContract",
    "HIRMatchCaseContract",
    "HIRMatchContract",
    "HIRMetadataContract",
    "HIRModuleContract",
    "HIRProvenanceContract",
    "HIRResolvedValueContract",
    "HIRReturnContract",
    "HIRTryContract",
    "HIRVarDeclContract",
    "has_resolved_type",
]


class HIRProvenanceContract(Protocol):
    """Describe source-order metadata for HIR nodes."""

    module_order: int | None
    class_member_order: int | None


class HIRMetadataContract(Protocol):
    """Describe metadata provided by an HIR module to TypeFlow."""

    typeflow_report_modules: tuple[object, ...]


class HIRModuleContract(Protocol):
    """Describe HIR module fields required by reporting."""

    name: str
    declarations: Iterable[object]
    body: Iterable[object]
    module_metadata: HIRMetadataContract


class HIRFunctionContract(Protocol):
    """Describe HIR function fields required by reporting."""

    name: str
    source_name: str
    body: Iterable[object]
    params: Iterable[object]
    captured_vars: Iterable[object]
    is_interface_abi: bool
    is_ellipsis_body: bool
    provenance: HIRProvenanceContract


class HIRClassContract(Protocol):
    """Describe HIR class fields required by reporting."""

    name: str
    members: Iterable[object]
    provenance: HIRProvenanceContract
    is_generic_class_instance: bool


class HIRReturnContract(Protocol):
    """Describe the value field of an HIR return statement."""

    value: object | None


class HIRResolvedValueContract(Protocol):
    """Describe an HIR expression capable of carrying a resolved type."""

    resolved_type: object | None


class HIRIfContract(Protocol):
    """Describe the branch bodies of an HIR conditional statement."""

    then_body: Iterable[object]
    elif_clauses: Iterable[tuple[object, Iterable[object]]]
    else_body: Iterable[object] | None


class HIRLoopContract(Protocol):
    """Describe the loop body of an HIR loop statement."""

    body: Iterable[object]


class HIRMatchContract(Protocol):
    """Describe the case collection of an HIR match statement."""

    cases: Iterable[object]


class HIRMatchCaseContract(Protocol):
    """Describe the statement body of an HIR match case."""

    body: Iterable[object]


class HIRTryContract(Protocol):
    """Describe the body, except, and finally blocks of an HIR try statement."""

    body: Iterable[object]
    except_clauses: Iterable[tuple[str, str | None, Iterable[object]]]
    finally_body: Iterable[object]


class HIRVarDeclContract(Protocol):
    """Describe the filter fields of an HIR local variable declaration."""

    type_annotation: object | None
    initializer: object | None


class HIRAdapterContract(Protocol):
    """Describe the HIR-to-TypeFlow adaptation capabilities for reporting calls."""

    def adapt_param(self, node: object) -> FunctionParam:
        """Convert an HIR parameter into a TypeFlow parameter."""
        ...

    def adapt_stmts(self, nodes: Iterable[object]) -> list[Stmt]:
        """Convert an HIR statement into a TypeFlow statement."""
        ...

    def adapt_module(self, node: object) -> ModuleDef:
        """Convert an HIR module into a TypeFlow module."""
        ...

    def adapt_classes(self, node: object) -> Iterable[ClassDef]:
        """Return the TypeFlow class definitions in the module."""
        ...

    def adapt_protocols(self, node: object) -> Iterable[InterfaceDef]:
        """Return the TypeFlow protocol definitions in the module."""
        ...


class HIRAnnotationTargetContract(Protocol):
    """Describe the HIR annotation fields writable by TypeFlow enforcement."""

    resolved_type: object | None
    return_type: object | None
    type_annotation: object | None


def has_resolved_type(value: object | None) -> bool:
    """Return whether an external HIR expression provides a non-empty resolved type."""
    if value is None:
        return False
    try:
        return cast(HIRResolvedValueContract, value).resolved_type is not None
    except AttributeError:
        return False
