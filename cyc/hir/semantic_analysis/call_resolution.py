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
    error_type: type[Exception] = ValueError,
) -> HirFunction:
    """解析调用参数并选择唯一匹配的重载函数。"""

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
    """返回调用的位置参数与关键字参数类型。"""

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
    """按类线性化顺序收集满足条件的方法重载。"""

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
    """返回从基类到当前类的稳定线性化序列。"""

    if cls is None:
        return []
    return list(reversed(class_linearization(cls, classes)))


def lookup_module_decl(module: HirModule, name: str) -> HirNode | None:
    """按公开源码名称查找模块顶层声明。"""

    for decl in module.declarations:
        if decl_public_name(decl) == name:
            return decl
    return None
