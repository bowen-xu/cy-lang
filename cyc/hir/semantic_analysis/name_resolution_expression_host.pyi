"""Declare static host capabilities consumed by the expression name resolution responsibility."""

from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.nodes import HirExpression, HirScope, HirVarDecl

__all__: list[str] = ["ExpressionNameResolutionHost"]


class ExpressionNameResolutionHost:
    """Aggregate narrow capability requirements of expression name resolution on NameResolver."""

    _diagnostic_sink: DiagnosticSink | None
    @property
    def _current_scope(self) -> HirScope: ...
    @_current_scope.setter
    def _current_scope(self, value: HirScope) -> None: ...

    def _check_implicit_local_write_after_outer_read(self, name: str) -> None: ...
    def _record_outer_read_before_local_write(self, name: str) -> None: ...
    def _resolve_lambda_alias_initializer(
        self, initializer: HirExpression
    ) -> None: ...
    def _resolve_var_decl(self, declaration: HirVarDecl) -> None: ...
