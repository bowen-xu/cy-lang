"""Name resolution entry point."""

from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.name_resolution_bodies import BodyNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_bindings import TopLevelNameBindingMixin
from cyc.hir.semantic_analysis.name_resolution_captures import CaptureNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_exprs import ExpressionNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_flow import FlowNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_statements import StatementNameResolutionMixin


class NameResolutionError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"Name resolution error: {msg}")


class NameResolver(
    BodyNameResolutionMixin,
    CaptureNameResolutionMixin,
    ExpressionNameResolutionMixin,
    FlowNameResolutionMixin,
    StatementNameResolutionMixin,
    TopLevelNameBindingMixin,
):
    """Resolves name references to their definitions.
    
    Walks the HIR tree, building scope chains and linking
    HirNameRef nodes to their corresponding declarations.
    """
    
    def resolve(self, module: HirModule):
        self._prepare_overload_metadata(module)
        global_scope = getattr(module, "_global_scope", None)
        if global_scope is None:
            global_scope = self._build_global_scope()
            module._global_scope = global_scope
        module.scope = HirScope(parent=global_scope)
        self._current_scope = module.scope
        self._module_scope = module.scope
        self._current_function = None
        self._classes = {decl.name: decl for decl in module.declarations if isinstance(decl, HirClass)}
        self._protocols = {decl.name: decl for decl in module.declarations if isinstance(decl, HirProtocol)}
        
        # Pass 1: declare top-level imports and declarations in source order.
        for decl in getattr(module, "body", module.declarations):
            self._declare_top_level(module, decl)
        
        # Pass 2: resolve function/class bodies
        for decl in module.declarations:
            self._resolve_decl_body(decl)
        
        return module

    def _name_error(self, msg: str) -> NameResolutionError:
        return NameResolutionError(msg)
