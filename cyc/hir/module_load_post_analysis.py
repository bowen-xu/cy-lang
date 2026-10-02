"""HIR 模块加载完成后的跨模块检查与 TypeFlow bootstrap。"""

from __future__ import annotations

from cyc.hir.module_dependencies import loading_module_refs
from cyc.hir.module_load_errors import ModuleLoadError
from cyc.hir.nodes import HirModule, HirVarDecl

__all__: list[str] = [
    "apply_typeflow_return_bootstrap",
    "attach_typeflow_bootstrap_report_modules",
    "check_global_initialization_cycles",
]


def apply_typeflow_return_bootstrap(
    hir_module: HirModule,
    *,
    strict: bool = False,
) -> None:
    """在正式类型推导前应用 TypeFlow 缺失返回类型 bootstrap。"""
    from typeflow.cy_bridge import apply_cy_typeflow_missing_return_type_bootstrap

    attach_typeflow_bootstrap_report_modules(hir_module)
    result = apply_cy_typeflow_missing_return_type_bootstrap(hir_module)
    hir_module.module_metadata.typeflow_return_bootstrap_result = result
    if strict and result.failed_count:
        details = "; ".join(
            f"{decision.label}: {decision.reason}"
            for decision in result.decisions
            if decision.status == "failed"
        )
        raise ModuleLoadError(
            f"TypeFlow return bootstrap failed for module {hir_module.name}: {details}"
        )


def attach_typeflow_bootstrap_report_modules(hir_module: HirModule) -> None:
    """把 import 闭包挂到每个模块的 TypeFlow 报告元数据上。"""
    modules: list[HirModule] = []
    seen: set[int] = set()

    def visit(module: HirModule) -> None:
        marker = id(module)
        if marker in seen:
            return
        seen.add(marker)
        modules.append(module)
        for imported in module.module_metadata.resolved_import_modules:
            if isinstance(imported, HirModule):
                visit(imported)

    visit(hir_module)
    report_modules = tuple(modules)
    for module in report_modules:
        module.module_metadata.typeflow_report_modules = report_modules


def check_global_initialization_cycles(hir_module: HirModule) -> None:
    """拒绝依赖仍在加载模块的全局初始化表达式。"""
    for decl in hir_module.declarations:
        if decl.provenance.builtin_module is not None:
            continue
        if decl.provenance.imported_dependency:
            continue
        if not isinstance(decl, HirVarDecl) or decl.initializer is None:
            continue
        for module_name in loading_module_refs(decl.initializer):
            raise ModuleLoadError(
                f"Initialization cycle: global variable {decl.name} depends on "
                + f"module {module_name} while it is still loading"
            )
