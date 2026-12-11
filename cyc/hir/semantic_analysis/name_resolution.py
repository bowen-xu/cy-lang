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
    """Represent an HIR name binding failure."""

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
        """Preprocess function overload signatures required for import resolution."""

        self._prepare_overload_metadata(module)

    def resolve(self, module: HirModule) -> HirModule:
        """Only after import resolution finishes does `load_semantic_hir` run the full `NameResolver().resolve(hir_module)`.

        This phase performs more complete binding work, including:
        - Building module, class, function, and block-level scopes.
        - Registering resolved imports into the current module scope.
        - Binding `HirNameRef` to actual definitions.
        - Resolving the final visible set for function overloads/overrides.
        - Resolving semantic references such as type names, class names, globals, and function calls.

        Key logic for binding imports into scope lives in `name_resolution_bindings.py`:
        - Namespace imports place `HirModule` into the current scope.
        - `from module import name` performs replace or append based on `HirResolvedImport.mode`.
        - Function imports create lazily materialized import bindings that clone/export the
          overload set only upon actual overload lookup.

        This design lets regular imports override the visible function set and `@overload import` append candidates through the same binding mechanism.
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
