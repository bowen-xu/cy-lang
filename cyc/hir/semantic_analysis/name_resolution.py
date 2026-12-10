"""Name resolution entry point."""

from abc import ABC
from typing import override

from cyc.hir.diagnostics import DiagnosticSink, SemanticDiagnosticError
from cyc.hir.nodes import HirClass, HirFunction, HirModule, HirProtocol, HirScope
from cyc.hir.semantic_analysis.name_resolution_bindings import TopLevelNameBindingMixin
from cyc.hir.semantic_analysis.name_resolution_bodies import BodyNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_captures import (
    CaptureNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_exprs import (
    ExpressionNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_flow import FlowNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_statements import (
    StatementNameResolutionMixin,
)
from cyc.hir.source_location import SourceSpan

__all__: list[str] = ["NameResolutionError", "NameResolver"]


class NameResolutionError(SemanticDiagnosticError):
    """表示 HIR 名称绑定失败。"""

    def __init__(
        self,
        msg: str,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        super().__init__(
            f"Name resolution error: {msg}",
            span=span,
            source_path=source_path,
        )


class NameResolver(
    BodyNameResolutionMixin,
    CaptureNameResolutionMixin,
    ExpressionNameResolutionMixin,
    FlowNameResolutionMixin,
    StatementNameResolutionMixin,
    TopLevelNameBindingMixin,
    ABC,
):
    """Resolves name references to their definitions.

    Walks the HIR tree, building scope chains and linking
    HirNameRef nodes to their corresponding declarations.
    """

    _classes_value: dict[str, HirClass]
    _current_function_value: HirFunction | None = None
    _current_scope_value: HirScope
    _module_scope: HirScope
    _protocols_value: dict[str, HirProtocol]
    _diagnostic_sink: DiagnosticSink | None
    _module_source_path: str | None

    def __init__(self, *, diagnostic_sink: DiagnosticSink | None = None) -> None:
        self._classes_value = {}
        self._current_scope_value = HirScope(parent=None)
        self._module_scope = self._current_scope_value
        self._protocols_value = {}
        self._exception_region_functions: list[HirFunction | None] = []
        self._diagnostic_sink = diagnostic_sink
        self._module_source_path = None

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._classes_value

    @_classes.setter
    @override
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._classes_value = value

    @property
    @override
    def _current_scope(self) -> HirScope:
        return self._current_scope_value

    @_current_scope.setter
    @override
    def _current_scope(self, value: HirScope) -> None:
        self._current_scope_value = value

    @property
    @override
    def _protocols(self) -> dict[str, HirProtocol]:
        return self._protocols_value

    @_protocols.setter
    @override
    def _protocols(self, value: dict[str, HirProtocol]) -> None:
        self._protocols_value = value

    @property
    @override
    def _current_function(self) -> HirFunction | None:
        return self._current_function_value

    @_current_function.setter
    @override
    def _current_function(self, value: HirFunction | None) -> None:
        self._current_function_value = value

    def prepare_signature_scope(self, module: HirModule) -> None:
        """预处理 import 解析所需的函数重载签名。"""

        self._prepare_overload_metadata(module)

    def resolve(self, module: HirModule) -> HirModule:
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
        - 函数 import 会生成延迟 materialize 的 import binding，真正 lookup overload
          时再 clone/export overload set。

        这个设计让“普通 import 覆盖当前可见函数集”和“`@overload import` 追加候选”走同一套 binding 机制。
        """
        self._prepare_overload_metadata(module)
        global_scope = module.global_scope
        if global_scope is None:
            global_scope = self._build_global_scope()
            module.global_scope = global_scope
        module.scope = HirScope(parent=global_scope)
        self._current_scope = module.scope
        self._module_scope = module.scope
        self._current_function = None
        self._classes = {
            decl.name: decl
            for decl in module.declarations
            if isinstance(decl, HirClass)
        }
        self._protocols = {
            decl.name: decl
            for decl in module.declarations
            if isinstance(decl, HirProtocol)
        }

        self._module_source_path = module.source_path
        # Pass 1: declare top-level imports and declarations in source order.
        for decl in module.body or module.declarations:
            if self._diagnostic_sink is None:
                self._declare_top_level(decl)
            else:
                with self._diagnostic_sink.push_span(decl.span):
                    try:
                        self._declare_top_level(decl)
                    except NameResolutionError as err:
                        self._diagnostic_sink.record_exception(
                            err,
                            stage="name_resolution",
                            source_path=self._module_source_path,
                            fallback_span=decl.name_span or decl.span,
                        )

        # Pass 2: resolve function/class bodies
        for decl in module.declarations:
            if self._diagnostic_sink is None:
                self._resolve_decl_body(decl)
            else:
                with self._diagnostic_sink.push_span(decl.span):
                    try:
                        self._resolve_decl_body(decl)
                    except NameResolutionError as err:
                        self._diagnostic_sink.record_exception(
                            err,
                            stage="name_resolution",
                            source_path=self._module_source_path,
                            fallback_span=decl.name_span or decl.span,
                        )

        return module

    @override
    def _name_error(self, message: str) -> NameResolutionError:
        active_span = (
            self._diagnostic_sink.current_span
            if self._diagnostic_sink is not None
            else None
        )
        return NameResolutionError(
            message,
            span=active_span,
            source_path=self._module_source_path,
        )
