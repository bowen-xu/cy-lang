"""Cross-module checks and TypeFlow bootstrap after HIR module loading completes."""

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
    """Apply TypeFlow missing-return-type bootstrap before formal type inference."""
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
    """Attach the import closure to each module's TypeFlow report metadata."""
    modules: list[HirModule] = []
    seen: set[int] = set()

    def visit(module: HirModule) -> None:
        marker = id(module)
        if marker in seen:
            return
        seen.add(marker)
        modules.append(module)
        for imported in module.module_metadata.resolved_import_modules:
            visit(imported)

    visit(hir_module)
    report_modules = tuple(modules)
    for module in report_modules:
        module.module_metadata.typeflow_report_modules = report_modules


def check_global_initialization_cycles(hir_module: HirModule) -> None:
    """Reject global initializer expressions that depend on modules still being loaded."""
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
