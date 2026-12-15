"""Generic class calls, instantiation, and type substitution."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast, override

from cyc.hir.generic_binding import ResolvedGenericBindings
from cyc.hir.generic_subscript_fallback import (
    dotted_name_fallback_expr,
    generic_subscript_fallback_index,
)
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirGenericParam,
    HirNameRef,
    HirNode,
    HirScope,
    HirSubscript,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)
from cyc.hir.semantic_analysis.ptr_generic_intrinsics import (
    infer_ptr_generic_cons_expr,
    infer_ptr_generic_type_object_expr,
)
from cyc.hir.traversal import clone_hir_subtree
from cyc.hir.type_identity import semantic_type_key, semantic_type_spelling

__all__: list[str] = ["CallGenericClassResolutionMixin"]


class CallGenericClassResolutionMixin(CallExpressionInferenceMixinBase):
    """Instantiate a generic class and substitute its HIR types."""

    def _infer_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        if infer_ptr_generic_cons_expr(self, expr):
            return
        target = expr.resolved_def
        if (
            isinstance(target, HirClass)
            and target.is_generic_class_instance
            and target.generic_class_template is not None
        ):
            target = target.generic_class_template
            expr.resolved_def = target
        if not isinstance(target, HirClass):
            scope = expr.scope
            index = self._generic_bracket_subscript_fallback_index(
                expr.class_name, expr.type_args, scope=scope
            )
            obj = dotted_name_fallback_expr(
                expr.class_name, scope, resolved_def=target
            )
            callee = HirSubscript(
                obj=obj,
                index=index,
            )
            callee.scope = scope
            fallback = HirCall(
                callee=callee,
                args=expr.args,
                kwargs=expr.kwargs,
                kw_unpack_args=expr.kw_unpack_args,
                source_entries=list(expr.source_entries),
            )
            fallback.scope = scope
            expr.call_metadata.fallback = fallback
            self._infer_expr(fallback)
            expr.resolved_type = fallback.resolved_type
            return
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)
        for arg in expr.kw_unpack_args:
            self._infer_expr(arg)
        self._expand_kw_star_call_args(expr)
        concrete = self._generic_class_instance_for_type(
            HirGenericClassType(name=expr.class_name, type_args=expr.type_args),
            target=target,
        )
        call = HirCall(
            callee=HirNameRef(name=concrete.name, resolved_def=concrete),
            args=expr.args,
            kwargs=expr.kwargs,
            kw_unpack_args=expr.kw_unpack_args,
            source_entries=list(expr.source_entries),
        )
        call.scope = expr.scope
        self._infer_constructor_call_expr(call, concrete)
        expr.resolved_call = call
        expr.args = call.args
        expr.kwargs = call.kwargs
        expr.resolved_type = call.resolved_type

    def _infer_generic_class_type_object_expr(
        self, expr: HirGenericClassTypeObjectExpr
    ) -> None:
        if infer_ptr_generic_type_object_expr(self, expr):
            return
        target = expr.resolved_def
        if (
            isinstance(target, HirClass)
            and target.is_generic_class_instance
            and target.generic_class_template is not None
        ):
            target = target.generic_class_template
            expr.resolved_def = target
        if not isinstance(target, HirClass):
            scope = expr.scope
            index = self._generic_bracket_subscript_fallback_index(
                expr.class_name, expr.type_args, scope=scope
            )
            obj = dotted_name_fallback_expr(
                expr.class_name, scope, resolved_def=target
            )
            expr.subscript_fallback = HirSubscript(
                obj=obj,
                index=index,
            )
            expr.subscript_fallback.scope = scope
            self._infer_expr(expr.subscript_fallback)
            expr.resolved_type = expr.subscript_fallback.resolved_type
            return
        concrete = self._generic_class_instance_for_type(
            HirGenericClassType(name=expr.class_name, type_args=expr.type_args),
            target=target,
        )
        expr.resolved_class = concrete
        expr.resolved_type = HirTypeObjectType(
            inner=HirUnresolvedType(name=concrete.name)
        )

    @override
    def _generic_bracket_subscript_fallback_index(
        self,
        class_name: str,
        type_args: list[HirType],
        *,
        scope: SemanticScopeView[HirNode, HirNode] | None = None,
    ) -> HirExpression:
        if len(type_args) != 1:
            raise self._type_error_cls(
                f"{class_name}[...] is not a generic class form or single-index subscript"
            )
        index = generic_subscript_fallback_index(type_args[0], scope)
        if index is not None:
            return index
        raise self._type_error_cls(
            f"{class_name}[...] is not a generic class form or expression subscript"
        )

    def _resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        concrete = self._generic_class_instance_for_type(typ)
        return HirUnresolvedType(name=concrete.name)

    @override
    def _generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        if target is None:
            target = self._classes.get(typ.name)
        if (
            isinstance(target, HirClass)
            and target.is_generic_class_instance
            and target.generic_class_template is not None
        ):
            target = target.generic_class_template
        if not isinstance(target, HirClass):
            raise self._type_error_cls(f"Undefined generic class: {typ.name}")
        if not target.generic_params:
            raise self._type_error_cls(f"class {target.name} is not generic")
        type_arg_values = self._complete_generic_class_type_args(target, typ.type_args)
        if len(type_arg_values) != len(target.generic_params):
            raise self._type_error_cls(
                f"class {target.name} expects {len(target.generic_params)} type "
                + f"arguments, got {len(typ.type_args)}"
            )
        type_args = {
            param.name: self._resolve_type(type_arg)
            for param, type_arg in zip(target.generic_params, type_arg_values)
        }
        self._check_generic_class_type_args(target, type_args)
        return self._generic_class_instance(target, type_args)

    def _complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        if len(type_args) > len(target.generic_params):
            return list(type_args)
        completed = list(type_args)
        bindings = {
            param.name: self._resolve_type(type_arg)
            for param, type_arg in zip(target.generic_params, completed)
        }
        for param in target.generic_params[len(completed) :]:
            if param.default is None:
                break
            default = self._substitute_type_args(param.default, bindings)
            completed.append(default)
            bindings[param.name] = self._resolve_type(default)
        return completed

    def _check_generic_class_type_args(
        self, target: HirClass, type_args: Mapping[str, HirType]
    ) -> None:
        for param in target.generic_params:
            constraint = param.constraint
            if constraint is None:
                continue
            actual = type_args[param.name]
            constraint = self._substitute_type_args(constraint, type_args)
            if self._is_builtin_hashable_constraint(constraint):
                role = self._hashable_constraint_role(target, param)
                self._check_hashable_runtime_type(actual, role)
                continue
            try:
                self._check_assignable(constraint, actual)
            except self._type_error_cls as exc:
                raise self._type_error_cls(
                    f"class {target.name} type argument {param.name}={actual} does "
                    + f"not satisfy constraint {constraint}"
                ) from exc

    def _is_builtin_hashable_constraint(self, constraint: HirType) -> bool:
        return (
            isinstance(constraint, HirUnresolvedType)
            and constraint.name == "Hashable"
            and "Hashable" not in self._classes
            and "Hashable" not in self._protocols
            and "Hashable" not in self._type_aliases
        )

    def _hashable_constraint_role(
        self, target: HirClass, param: HirGenericParam
    ) -> str:
        if target.name == "dict" and param.name == "K":
            return "dict key"
        if target.name == "set" and param.name == "T":
            return "set element"
        return f"class {target.name} type argument {param.name}"

    def _generic_class_instance(
        self, template: HirClass, type_args: Mapping[str, HirType]
    ) -> HirClass:
        key = (
            template.name,
            tuple(
                (name, semantic_type_key(self._resolve_type(typ)))
                for name, typ in sorted(type_args.items())
            ),
        )
        instances = self._generic_class_instances
        if key in instances:
            cached = instances[key]
            _ = self._classes.setdefault(cached.name, cached)
            return cached

        suffix = "_".join(
            self._generic_class_type_key(type_args[param.name])
            for param in template.generic_params
        )
        concrete_name = f"{template.name}__{suffix}"
        existing = self._existing_generic_class_instance(concrete_name)
        if existing is not None:
            instances[key] = existing
            self._infer_class(existing)
            return existing

        concrete = clone_hir_subtree(
            template, module=self._module, classes=self._classes
        )
        type_args = ResolvedGenericBindings(
            type_args, concrete.generic_params
        ).new_session()
        concrete.name = concrete_name
        concrete.generic_params = []
        concrete.is_template = False
        concrete.is_generic_class_instance = True
        concrete.generic_class_template = template
        concrete.generic_type_args = tuple(
            self._resolve_type(type_args[param.name])
            for param in template.generic_params
        )
        self._substitute_generic_class_types(concrete, type_args)
        self._rebuild_generic_class_scope(concrete, template)

        instances[key] = concrete
        self._classes[concrete.name] = concrete
        if self._module is not None and not any(
            decl is concrete for decl in self._module.declarations
        ):
            self._module.declarations.append(concrete)
        self._infer_class(concrete)
        return concrete

    def _existing_generic_class_instance(self, name: str) -> HirClass | None:
        existing = self._classes.get(name)
        if isinstance(existing, HirClass) and existing.is_generic_class_instance:
            return existing
        if self._module is None:
            return None
        for decl in self._module.declarations:
            if (
                isinstance(decl, HirClass)
                and decl.name == name
                and decl.is_generic_class_instance
            ):
                self._classes[name] = decl
                return decl
        return None

    def _rebuild_generic_class_scope(self, cls: HirClass, template: HirClass) -> None:
        parent = (
            cast(HirScope | None, cast(object, template.scope.parent))
            if template.scope is not None
            else None
        )
        class_scope = HirScope(parent=parent)
        cls.scope = cast(
            "SemanticScopeView[HirNode, HirFunction]", cast(object, class_scope)
        )
        for member in cls.members:
            if isinstance(member, HirFunction):
                # Different generic instances encode method symbols using their own class names.
                if member.symbol_identity.owner_name == template.name:
                    member.symbol_identity.owner_name = cls.name
                source_name = member.source_name or member.name
                class_scope.define(source_name, member)
                _ = class_scope.add_definition(member)
            elif isinstance(member, HirAssociatedTypeDecl):
                class_scope.define(member.name, member)

    def _generic_class_type_key(self, typ: HirType) -> str:
        text = semantic_type_spelling(self._resolve_type(typ))
        return "".join(ch if ch.isalnum() else "_" for ch in text).strip("_") or "T"

    def _substitute_generic_class_types(
        self, cls: HirClass, type_args: Mapping[str, HirType]
    ) -> None:
        cls.base_types = [
            self._substitute_type_args(base, type_args) for base in cls.base_types
        ]
        cls.base_type = cls.base_types[0] if cls.base_types else None
        self._substitute_generic_class_type_metadata(cls, type_args)
        for member in cls.members:
            self._substitute_generic_class_node(member, type_args)

    def _substitute_generic_class_type_metadata(
        self, cls: HirClass, type_args: Mapping[str, HirType]
    ) -> None:
        cls.declared_field_types = {
            name: self._substitute_type_args(typ, type_args)
            for name, typ in cls.declared_field_types.items()
        }
        cls.direct_field_types = {
            name: self._substitute_type_args(typ, type_args)
            for name, typ in cls.direct_field_types.items()
        }
        cls.field_types = {
            name: self._substitute_type_args(typ, type_args)
            for name, typ in cls.field_types.items()
        }

    def _substitute_generic_class_node(
        self,
        node: HirNode,
        type_args: Mapping[str, HirType],
    ) -> None:
        if isinstance(node, HirExpression) and node.resolved_type is not None:
            node.resolved_type = self._substitute_type_args(
                node.resolved_type, type_args
            )
        if isinstance(node, HirAssociatedTypeDecl) and node.type_annotation is not None:
            node.type_annotation = self._substitute_type_args(
                node.type_annotation, type_args
            )
            return
        if isinstance(node, HirVarDecl):
            if node.type_annotation is not None:
                node.type_annotation = self._substitute_type_args(
                    node.type_annotation, type_args
                )
                node.resolved_type = None
            if node.initializer is not None:
                node.initializer = self._substitute_type_object_exprs(
                    node.initializer, type_args
                )
            return
        if isinstance(node, HirFunction):
            for param in node.params:
                if param.default is not None:
                    param.default = self._substitute_type_object_exprs(
                        param.default, type_args
                    )
                if param.type_annotation is not None:
                    param.type_annotation = self._substitute_type_args(
                        param.type_annotation, type_args
                    )
                    if param.declaration is not None:
                        param.declaration.type_annotation = param.type_annotation
                        param.declaration.resolved_type = param.type_annotation
            if node.return_type is not None:
                node.return_type = self._substitute_type_args(
                    node.return_type, type_args
                )
            node.body = [
                self._substitute_type_object_exprs(stmt, type_args)
                for stmt in node.body
            ]
            return
