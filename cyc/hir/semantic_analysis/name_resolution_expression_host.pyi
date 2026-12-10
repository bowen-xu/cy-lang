"""声明表达式名称解析职责消费的静态宿主能力。"""

from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.nodes import HirExpression, HirScope, HirVarDecl

__all__: list[str] = ["ExpressionNameResolutionHost"]


class ExpressionNameResolutionHost:
    """汇总表达式名称解析对 NameResolver 的窄能力需求。"""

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
