"""Resolved HIR metadata contract for class value assignment."""

from __future__ import annotations

from typing import TypeAlias

from cyc.hir.nodes import HirAssign, HirCall, HirFunction, HirParam, HirVarDecl

__all__: list[str] = [
    "ClassAssignmentOwner",
    "clear_resolved_class_assignment",
    "resolved_class_assign_function",
]


ClassAssignmentOwner: TypeAlias = HirAssign | HirCall | HirParam | HirVarDecl


def clear_resolved_class_assignment(owner: ClassAssignmentOwner) -> None:
    """Clear class assignment calls and arguments produced during type inference.

    Args:
        owner: Parameter, declaration, or assignment node about to be re-inferred with a new type.
    """

    owner.class_assign_function = None
    owner.class_assign_arguments = []


def resolved_class_assign_function(
    owner: ClassAssignmentOwner,
) -> HirFunction | None:
    """Narrow the resolved ``__assign__`` function on an HIR node.

    Args:
        owner: Declaration or assignment node that may carry class assignment metadata.

    Returns:
        HIR function resolved by the frontend, or ``None`` if the node has no class assignment.
    """

    function = owner.class_assign_function
    return function if isinstance(function, HirFunction) else None
