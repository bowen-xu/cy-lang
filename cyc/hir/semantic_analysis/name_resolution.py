"""Name resolution entry point."""

from cyc.hir.nodes import HirClass, HirModule, HirProtocol, HirScope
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
        """
        import 解析完成后，`load_semantic_hir` 才运行完整的 `NameResolver().resolve(hir_module)`。

        这个阶段会做更完整的绑定工作，包括：
        - 构建模块、类、函数、块级作用域。
        - 把 import 解析结果注册到当前模块 scope。
        - 把 `HirNameRef` 绑定到实际定义。
        - 处理函数重载/重写的最终可见集合。
        - 解析类型名、类名、全局变量、函数调用等语义引用。

        import 绑定进入作用域的关键逻辑在 `name_resolution_bindings.py`：
        - namespace import 会把 `HirModule` 放入当前作用域。
        - `from module import name` 会根据 `HirResolvedImport.mode` 走 replace 或 append。
        - 函数 import 会生成延迟 materialize 的 import binding，真正 lookup overload 时再 clone/export overload set。

        这个设计让“普通 import 覆盖当前可见函数集”和“`@overload import` 追加候选”走同一套 binding 机制。
        """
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
