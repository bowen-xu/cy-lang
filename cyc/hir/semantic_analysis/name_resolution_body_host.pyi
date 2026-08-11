"""声明 body 名称解析职责依赖的静态宿主能力。"""

from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirNode,
    HirProtocol,
    HirScope,
    HirStatement,
    HirType,
    HirVarDecl,
)

__all__: list[str] = ["BodyNameResolutionMixinBase"]

class BodyNameResolutionMixinBase:
    """声明职责模块消费的宿主能力，不提供运行时实现。"""

    _classes: dict[str, HirClass]
    _current_function: HirFunction | None
    _current_scope: HirScope
    _protocols: dict[str, HirProtocol]

    def _check_implicit_local_write_after_outer_read(self, name: str) -> None: ...
    def _collect_captures(self, function: HirFunction) -> None: ...
    def _find_outer_refs(
        self,
        nested: HirFunction,
        enclosing: HirFunction | None,
    ) -> None: ...
    def _name_error(self, message: str) -> Exception: ...
    def _resolve_decl_body(self, node: HirNode) -> None: ...
    def _prepare_class_field_initializers(self, cls: HirClass) -> None: ...
    def _record_function_alias_initializer(self, declaration: HirVarDecl) -> None: ...
    def _register_function_binding(
        self,
        scope: HirScope,
        function: HirFunction,
        *,
        context: str,
    ) -> None: ...
    def _resolve_body_with_outer_read_marker(
        self,
        body: list[HirStatement],
        incoming: set[str],
    ) -> tuple[set[str], bool]: ...
    def _resolve_class_body(self, cls: HirClass) -> None: ...
    def _resolve_expr(self, expression: HirExpression) -> None: ...
    def _resolve_function_body(self, function: HirFunction) -> None: ...
    def _resolve_protocol_body(self, protocol: HirProtocol) -> None: ...
    def _resolve_var_decl(self, declaration: HirVarDecl) -> None: ...
    def _resolve_type_exprs(self, typ: HirType | None) -> None: ...
    def _static_expr_type(self, expression: HirExpression) -> HirType | None: ...
    def _validate_class_decorators(self, cls: HirClass) -> None: ...
    def _validate_class_interface_overloads(self, cls: HirClass) -> None: ...
    def _validate_function_decorators(
        self,
        function: HirFunction,
        *,
        context: str,
    ) -> None: ...
    def _validate_interface_function_signature(
        self,
        function: HirFunction,
        *,
        context: str,
    ) -> None: ...
    def _validate_non_module_function(
        self,
        function: HirFunction,
        *,
        context: str,
    ) -> None: ...
