"""Helpers for resolving HIR call targets."""

from __future__ import annotations

from collections.abc import Callable

from cyc.hir.class_layout import class_linearization
from cyc.hir.module_imports import decl_public_name
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirModule,
    HirNode,
    HirType,
)
from cyc.hir.overloader import Overloads

TypeResolver = Callable[[HirType], HirType]
AssignableChecker = Callable[[HirType, HirType], None]

__all__: list[str] = [
    "AssignableChecker",
    "TypeResolver",
    "call_arg_types",
    "class_hierarchy",
    "lookup_method_overloads",
    "lookup_module_decl",
    "resolve_call_overload",
]


def resolve_call_overload(
    overloads: Overloads,
    display_name: str,
    expr: HirCall,
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
    skip_self: bool = False,
    prefer_mutable_method: bool = False,
    error_type: type[Exception] = ValueError,
) -> HirFunction:
    """Resolve call arguments and select the uniquely matching overload function."""

    arg_types, kwarg_types = call_arg_types(expr)
    selected = overloads.resolve(
        arg_types,
        kwarg_types,
        resolve_type=resolve_type,
        check_assignable=check_assignable,
        skip_self=skip_self,
        arg_exprs=expr.args,
        kwarg_exprs=expr.kwargs,
        prefer_mutable_method=prefer_mutable_method,
    )
    if selected is None:
        raise error_type(f"No overload of {display_name} matches call")
    return selected


def call_arg_types(expr: HirCall) -> tuple[list[HirType], dict[str, HirType]]:
    """Return positional and keyword argument types for the call."""

    return (
        [_resolved_arg_type(arg) for arg in expr.args],
        {kw: _resolved_arg_type(arg) for kw, arg in expr.kwargs.items()},
    )


def _resolved_arg_type(arg: HirExpression) -> HirType:
    resolved_type = arg.resolved_type
    if resolved_type is None:
        raise TypeError(f"call argument type was not inferred: {arg!r}")
    return resolved_type


def lookup_method_overloads(
    cls: HirClass | None,
    name: str,
    classes: dict[str, HirClass],
    predicate: Callable[[HirFunction], bool] | None = None,
) -> Overloads | None:
    """Collect matching method overloads in class linearization order."""

    funcs: list[HirFunction] = []
    for current in reversed(class_hierarchy(cls, classes)):
        if not current.scope:
            continue
        local = current.scope.overloads.get(name)
        if local is not None:
            funcs.extend(
                func for func in local.funcs if predicate is None or predicate(func)
            )
    if not funcs:
        return None

    overloads = Overloads(name)
    overloads.funcs = funcs
    overloads.kind = "overload"
    return overloads


def class_hierarchy(
    cls: HirClass | None, classes: dict[str, HirClass]
) -> list[HirClass]:
    """Return a stable linearization sequence from base classes to the current class."""

    if cls is None:
        return []
    return list(reversed(class_linearization(cls, classes)))


def lookup_module_decl(module: HirModule, name: str) -> HirNode | None:
    """Look up a module top-level declaration by its public source name."""

    for decl in module.declarations:
        if decl_public_name(decl) == name:
            return decl
    return None
