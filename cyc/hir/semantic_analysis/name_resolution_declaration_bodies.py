"""解析函数、类、协议和模块变量的声明体。"""

from __future__ import annotations

from collections.abc import Callable
from typing import cast, override

import cyc.hir.decorators as hir_decorators
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirFunction,
    HirNode,
    HirProtocol,
    HirScope,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.semantic_analysis.name_resolution_body_host import (
    BodyNameResolutionMixinBase,
)

__all__: list[str] = ["DeclarationBodyNameResolutionMixin"]


_marks_overload = cast(
    Callable[[object], bool],
    hir_decorators.decorators_mark_overload,
)


class DeclarationBodyNameResolutionMixin(BodyNameResolutionMixinBase):
    """解析声明体并为函数与类建立局部作用域。"""

    @override
    def _resolve_decl_body(self, node: HirNode) -> None:
        if isinstance(node, HirFunction):
            if node.provenance.imported_dependency:
                return
            if node.lambda_resolved_in_enclosing_scope:
                return
            self._resolve_function_body(node)
        elif isinstance(node, HirClass):
            if node.provenance.imported_dependency:
                return
            self._resolve_class_body(node)
        elif isinstance(node, HirProtocol):
            self._resolve_protocol_body(node)
        elif isinstance(node, HirTypeAlias):
            self._resolve_type_exprs(node.target_type)
        elif isinstance(node, HirVarDecl):
            self._resolve_type_exprs(node.type_annotation)
            if node.initializer is not None:
                self._resolve_expr(node.initializer)
                self._record_function_alias_initializer(node)

    @override
    def _resolve_function_body(self, function: HirFunction) -> None:
        previous_scope = self._current_scope
        previous_function = self._current_function
        function_scope = HirScope(parent=previous_scope)
        function.scope = cast(
            "SemanticScopeView[HirNode, HirFunction]", cast(object, function_scope)
        )
        # 声明解析流程暂存当前函数的 scope 与 function context。
        # scope 属于组合根的受控流程状态。
        self._current_scope = function_scope  # pyright: ignore[reportUnannotatedClassAttribute]
        # function 属于组合根的受控流程状态。
        self._current_function = function  # pyright: ignore[reportUnannotatedClassAttribute]

        for parameter in function.params:
            self._resolve_type_exprs(parameter.type_annotation)
            if parameter.default is not None:
                self._resolve_expr(parameter.default)

        for parameter in function.params:
            declaration = HirVarDecl(
                name=parameter.name,
                type_annotation=parameter.type_annotation,
            )
            declaration.resolved_type = parameter.type_annotation
            declaration.parameter_declaration = parameter
            parameter.declaration = declaration
            self._current_scope.define(parameter.name, declaration)
        self._resolve_type_exprs(function.return_type)

        if _marks_overload(function.decorator_calls):
            function.is_overload = True

        _ = self._resolve_body_with_outer_read_marker(function.body, set())
        self._collect_captures(function)

        self._current_function = previous_function
        self._current_scope = previous_scope

    @override
    def _resolve_class_body(self, cls: HirClass) -> None:
        self._validate_class_decorators(cls)
        self._validate_class_interface_overloads(cls)
        previous_scope = self._current_scope
        class_scope = HirScope(parent=previous_scope)
        cls.scope = cast(
            "SemanticScopeView[HirNode, HirFunction]", cast(object, class_scope)
        )
        self._current_scope = class_scope

        self._prepare_class_field_initializers(cls)

        for member in cls.members:
            if isinstance(member, HirFunction):
                # owner 是符号身份，不能由后续阶段按方法名猜测。
                if member.symbol_identity.owner_name is None:
                    member.symbol_identity.owner_name = cls.name
                self._register_function_binding(
                    class_scope,
                    member,
                    context="class method",
                )
            elif isinstance(member, (HirAssociatedTypeDecl, HirVarDecl)):
                self._resolve_type_exprs(member.type_annotation)

        for member in cls.members:
            if isinstance(member, HirFunction):
                self._resolve_function_body(member)

        self._current_scope = previous_scope
