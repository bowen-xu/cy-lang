"""Function, class, and variable body resolution helpers."""

from cyc.hir.nodes import *
from cyc.hir.protocol_defaults import protocol_default_function


class BodyNameResolutionMixin:
    """Resolve declaration bodies after module-level bindings are prepared."""

    def _resolve_decl_body(self, node: HirNode):
        if isinstance(node, HirFunction):
            if getattr(node, "_imported_dependency", False):
                return
            if getattr(node, "_lambda_resolved_in_enclosing_scope", False):
                return
            self._resolve_function_body(node)
        elif isinstance(node, HirClass):
            self._resolve_class_body(node)
        elif isinstance(node, HirProtocol):
            self._resolve_protocol_body(node)
        elif isinstance(node, HirTypeAlias):
            self._resolve_type_exprs(node.target_type)
        elif isinstance(node, HirVarDecl):
            self._resolve_type_exprs(node.type_annotation)
            if node.initializer:
                self._resolve_expr(node.initializer)
                self._record_function_alias_initializer(node)

    def _resolve_function_body(self, func: HirFunction):
        prev_scope = self._current_scope
        prev_function = self._current_function
        func.scope = HirScope(parent=prev_scope)
        self._current_scope = func.scope
        self._current_function = func

        for param in func.params:
            self._resolve_type_exprs(param.type_annotation)
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            param._var_decl = decl
            self._current_scope.define(param.name, decl)
        self._resolve_type_exprs(func.return_type)

        if "overload" in func.decorators:
            func._is_overload = True

        for stmt in func.body:
            self._resolve_stmt(stmt)

        self._collect_captures(func)

        self._current_function = prev_function
        self._current_scope = prev_scope

    def _resolve_class_body(self, cls: HirClass):
        prev_scope = self._current_scope
        cls.scope = HirScope(parent=prev_scope)
        self._current_scope = cls.scope

        for member in cls.members:
            if isinstance(member, HirFunction):
                self._register_function_binding(cls.scope, member)
            elif isinstance(member, HirAssociatedTypeDecl):
                self._resolve_type_exprs(member.type_annotation)

        for member in cls.members:
            if isinstance(member, HirFunction):
                self._resolve_function_body(member)

        self._current_scope = prev_scope

    def _resolve_protocol_body(self, protocol: HirProtocol):
        for associated_type in getattr(protocol, "associated_types", []):
            self._resolve_type_exprs(associated_type.type_annotation)
        for method in protocol.methods:
            method._declaring_protocol_name = protocol.name
            default_func = protocol_default_function(protocol, method)
            if default_func is not None:
                self._resolve_function_body(default_func)

    def _validate_non_module_function(self, func: HirFunction, *, context: str):
        source_name = func.source_name or func.name
        if context != "local function":
            return
        if "overload" in func.decorators:
            raise self._name_error(f"@overload function {source_name} must be defined at module or class level")
        if func.generic_params:
            raise self._name_error(f"Generic function {source_name} must be defined at module or class level")
        if func.return_type is None:
            raise self._name_error(f"Local function {source_name} must have an explicit return type")
        for param in func.params:
            if param.type_annotation is None:
                raise self._name_error(f"Local function {source_name} parameter {param.name} must have an explicit type")
        existing = self._current_scope.lookup_local(source_name)
        if isinstance(existing, HirFunction):
            raise self._name_error(f"Local function {source_name} cannot redefine another local function")

    def _resolve_var_decl(self, decl: HirVarDecl):
        self._resolve_type_exprs(decl.type_annotation)
        existing = self._current_scope.lookup(decl.name)
        if existing and existing is not decl:
            decl._is_redefinition = True
            decl._redefined_target = existing
        else:
            self._current_scope.define(decl.name, decl)
        if decl.initializer:
            self._resolve_expr(decl.initializer)
            self._record_function_alias_initializer(decl)
            self._resolve_lambda_alias_initializer(decl.initializer)

    def _record_function_alias_initializer(self, decl: HirVarDecl) -> None:
        if not isinstance(decl.initializer, HirNameRef):
            return
        if isinstance(decl.initializer.resolved_def, HirFunction):
            decl._function_alias = decl.initializer.resolved_def

    def _resolve_lambda_alias_initializer(self, initializer: HirExpression) -> None:
        if not isinstance(initializer, HirNameRef):
            return
        func = initializer.resolved_def
        if not isinstance(func, HirFunction):
            return
        if not getattr(func, "_lambda_function", False):
            return
        if getattr(func, "_lambda_resolved_in_enclosing_scope", False):
            return

        func._lambda_resolved_in_enclosing_scope = True
        func._lambda_enclosing_function = self._current_function
        func._lambda_enclosing_scope = self._current_scope
        self._resolve_function_body(func)
        self._find_outer_refs(func, self._current_function)
