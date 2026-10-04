"""HIR overload ABI metadata preparation shared by module loading and binding."""

from __future__ import annotations

from cyc.hir.decorators import decorators_mark_overload
from cyc.hir.nodes import HirClass, HirFunction, HirModule, HirNode
from cyc.hir.symbol_identity import set_function_source_name

__all__: list[str] = ["prepare_overload_metadata"]


def _is_generated_function_instance(func: HirFunction) -> bool:
    """判断函数是否为生成的泛型实例。"""

    return func.specialization.is_generated_instance()


def _mangle_duplicate_functions(nodes: list[HirNode]) -> None:
    """为同名函数建立稳定的 overload ABI 名称。"""

    groups: dict[str, list[HirFunction]] = {}
    for node in nodes:
        if not isinstance(node, HirFunction):
            continue
        if _is_generated_function_instance(node):
            continue
        set_function_source_name(node, node.source_name or node.name)
        groups.setdefault(node.source_name, []).append(node)
    for source_name, funcs in groups.items():
        if len(funcs) == 1 and not decorators_mark_overload(funcs[0].decorator_calls):
            continue
        for index, func in enumerate(funcs, start=1):
            func.name = f"{source_name}__ov{index}"


def prepare_overload_metadata(module: HirModule) -> None:
    """准备模块及类成员的稳定 overload 元数据。"""

    _mangle_duplicate_functions(module.declarations)
    for decl in module.declarations:
        if isinstance(decl, HirClass):
            _mangle_duplicate_functions(decl.members)
