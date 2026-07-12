"""Body name resolution 的 declaration_bodies 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.name_resolution_bodies import (
    HirAssociatedTypeDecl,
    HirClass,
    HirFunction,
    HirNode,
    HirProtocol,
    HirScope,
    HirTypeAlias,
    HirVarDecl,
    decorators_mark_overload,
)


class _BodyNameResolutionDeclarationBodies:
    """封装 body 名称解析的 declaration_bodies 阶段。"""

    def _resolve_decl_body(self, node: HirNode):
        if isinstance(node, HirFunction):
            if getattr(node, "_imported_dependency", False):
                return
            if getattr(node, "_lambda_resolved_in_enclosing_scope", False):
                return
            self._resolve_function_body(node)
        elif isinstance(node, HirClass):
            if getattr(node, "_imported_dependency", False):
                return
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
            if param.default is not None:
                self._resolve_expr(param.default)

        for param in func.params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            decl._param_decl = param
            param._var_decl = decl
            self._current_scope.define(param.name, decl)
        self._resolve_type_exprs(func.return_type)

        if decorators_mark_overload(getattr(func, "decorator_calls", [])):
            func._is_overload = True

        self._resolve_body_with_outer_read_marker(func.body, set())

        self._collect_captures(func)

        self._current_function = prev_function
        self._current_scope = prev_scope

    def _resolve_class_body(self, cls: HirClass):
        self._validate_class_decorators(cls)
        self._validate_class_interface_overloads(cls)
        prev_scope = self._current_scope
        cls.scope = HirScope(parent=prev_scope)
        self._current_scope = cls.scope

        self._prepare_class_field_initializers(cls)

        for member in cls.members:
            if isinstance(member, HirFunction):
                self._register_function_binding(cls.scope, member, context="class method")
            elif isinstance(member, HirAssociatedTypeDecl):
                self._resolve_type_exprs(member.type_annotation)
            elif isinstance(member, HirVarDecl):
                self._resolve_type_exprs(member.type_annotation)

        for member in cls.members:
            if isinstance(member, HirFunction):
                self._resolve_function_body(member)

        self._current_scope = prev_scope
