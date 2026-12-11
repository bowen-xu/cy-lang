"""HIR overload ABI metadata preparation shared by module loading and binding."""

from __future__ import annotations

from cyc.hir.decorators import decorators_mark_overload
from cyc.hir.nodes import HirClass, HirFunction, HirModule, HirNode
from cyc.hir.symbol_identity import set_function_source_name

__all__: list[str] = ["prepare_overload_metadata"]


def _is_generated_function_instance(func: HirFunction) -> bool:
    """Return whether the function is a generated generic instance."""

    return func.specialization.is_generated_instance()


def _mangle_duplicate_functions(nodes: list[HirNode]) -> None:
    """Assign stable overload ABI names for same-named functions."""

    groups: dict[str, list[HirFunction]] = {}
    for node in nodes:
        if not isinstance(node, HirFunction):
            continue
        # Imported dependencies already have ABI names from their source module and must not join current-module overload numbering.
        if _is_generated_function_instance(node) or node.provenance.imported_dependency:
            continue
        set_function_source_name(node, node.source_name or node.name)
        groups.setdefault(node.source_name, []).append(node)
    for source_name, funcs in groups.items():
        if len(funcs) == 1 and not decorators_mark_overload(funcs[0].decorator_calls):
            continue
        for index, func in enumerate(funcs, start=1):
            func.name = f"{source_name}__ov{index}"


def prepare_overload_metadata(module: HirModule) -> None:
    """Prepare stable overload metadata for module and class members."""

    _mangle_duplicate_functions(module.declarations)
    for decl in module.declarations:
        # Methods of imported classes may lack individual import flags; protect the entire group by class ownership.
        if isinstance(decl, HirClass) and not decl.provenance.imported_dependency:
            _mangle_duplicate_functions(decl.members)
