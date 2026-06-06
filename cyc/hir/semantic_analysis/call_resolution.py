"""Helpers for resolving HIR call targets."""

from __future__ import annotations

from typing import Callable

from cyc.hir.class_layout import class_linearization
from cyc.hir.nodes import HirCall, HirClass, HirFunction, HirModule, HirNode, HirType, HirUnresolvedType
from cyc.hir.overloader import Overloads


TypeResolver = Callable[[HirType], HirType]
AssignableChecker = Callable[[HirType, HirType], None]


def resolve_call_overload(
    overloads: Overloads,
    display_name: str,
    expr: HirCall,
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
    skip_self: bool = False,
    error_type: type[Exception] = ValueError,
) -> HirFunction:
    arg_types, kwarg_types = call_arg_types(expr)
    selected = overloads.resolve(
        arg_types,
        kwarg_types,
        resolve_type=resolve_type,
        check_assignable=check_assignable,
        skip_self=skip_self,
        arg_exprs=expr.args,
        kwarg_exprs=expr.kwargs,
    )
    if selected is None:
        raise error_type(f"No overload of {display_name} matches call")
    return selected


def call_arg_types(expr: HirCall) -> tuple[list[HirType], dict[str, HirType]]:
    return (
        [arg.resolved_type for arg in expr.args],
        {kw: arg.resolved_type for kw, arg in expr.kwargs.items()},
    )


def lookup_method_overloads(
    cls: HirClass | None,
    name: str,
    classes: dict[str, HirClass],
    predicate: Callable[[HirFunction], bool] | None = None,
) -> Overloads | None:
    funcs: list[HirFunction] = []
    for current in reversed(class_hierarchy(cls, classes)):
        if not current.scope:
            continue
        local = current.scope.overloads.get(name)
        if local is not None:
            funcs.extend(func for func in local.funcs if predicate is None or predicate(func))
    if not funcs:
        return None

    overloads = Overloads(name)
    overloads.funcs = funcs
    overloads.kind = "overload"
    return overloads


def class_hierarchy(cls: HirClass | None, classes: dict[str, HirClass]) -> list[HirClass]:
    if cls is None:
        return []
    return list(reversed(class_linearization(cls, classes)))


def lookup_module_decl(module: HirModule, name: str) -> HirNode | None:
    for decl in module.declarations:
        public_name = getattr(decl, "source_name", None) or getattr(decl, "name", None)
        if public_name == name:
            return decl
    return None
