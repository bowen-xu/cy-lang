"""Function-body generic substitution responsibility for generic call inference."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import TypeVar, cast, override

from cyc.hir.declaration_nodes import (
    HirClass,
    HirFunction,
    HirGenericParam,
    HirTypeAlias,
)
from cyc.hir.expression_nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirNameRef,
    HirNewExpr,
    HirRefExpr,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.generic_binding import (
    ResolvedGenericBindings,
    TypeSubstitutionSession,
    resolved_generic_bindings,
)
from cyc.hir.semantic_analysis.generic_call_host import GenericCallInferenceMixinBase
from cyc.hir.statement_nodes import (
    HirAssign,
    HirDel,
    HirExprStmt,
    HirFor,
    HirIf,
    HirMatch,
    HirMatchCase,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.traversal import clone_hir_subtree, direct_hir_children
from cyc.hir.type_identity import semantic_type_spelling, std_container_type_args
from cyc.hir.type_nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirNode,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
)

__all__: list[str] = ["GenericSubstitutionMixin"]

_TransformNodeT = TypeVar("_TransformNodeT", HirExpression, HirStatement)


class GenericSubstitutionMixin(GenericCallInferenceMixinBase):
    """Encapsulate specialization and substitution rules for the generic_substitution phase."""

    @override
    def _clear_inferred_function(
        self,
        func: HirFunction,
    ) -> None:
        for param in func.params:
            if param.declaration is not None:
                param.declaration.resolved_type = param.type_annotation
            self._clear_inference_state(param)
        self._clear_inference_state(func.body)

    def _infer_function_with_owner_class(
        self,
        func: HirFunction,
        owner_class: HirClass | None = None,
    ) -> None:
        if owner_class is None:
            self._infer_function(func)
            return
        prev_class: HirClass | None = self._current_class
        # Composition root temporarily stores the current class during generic substitution.
        self._current_class = owner_class  # pyright: ignore[reportUnannotatedClassAttribute]
        try:
            self._infer_function(func)
        finally:
            self._current_class = prev_class

    @override
    def _type_key(self, typ: HirType | None) -> str:
        if typ is None:
            return "unknown"
        text = semantic_type_spelling(self._resolve_type(typ))
        for old, new in (
            ("Unresolved(", ""),
            ("(", "_"),
            (")", ""),
            ("[", "_"),
            ("]", "_"),
            (", ", "_"),
            (" ", ""),
            ("|", "_or_"),
            (".", "_"),
        ):
            text = text.replace(old, new)
        return text

    def _infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """Infer concrete types for generic type parameters from call arguments."""
        if len(func.generic_params) == 0:
            return None
        kwargs = kwargs or {}
        generic_names = {gp.name for gp in func.generic_params}
        type_args: dict[str, HirType] = {}
        raw_params = (
            func.params[1:]
            if skip_self and func.params and func.params[0].name == "self"
            else func.params
        )
        params = [
            param for param in raw_params if not param.is_args and not param.is_kwargs
        ]
        for param, arg in zip(params, args):
            if param.type_annotation is None:
                continue
            arg_type = arg.resolved_type
            if arg_type is None:
                continue
            self._bind_generic_arg_types(
                param.type_annotation, arg_type, generic_names, type_args
            )
        for param in params[len(args) :]:
            arg = kwargs.get(param.name)
            if arg is None:
                continue
            if param.type_annotation is None:
                continue
            arg_type = arg.resolved_type
            if arg_type is None:
                continue
            self._bind_generic_arg_types(
                param.type_annotation, arg_type, generic_names, type_args
            )
        return type_args if len(type_args) == len(func.generic_params) else None

    @override
    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        actual = self._resolve_type(actual)
        if (
            isinstance(annotation, HirUnresolvedType)
            and annotation.name in generic_names
        ):
            existing = type_args.get(annotation.name)
            if existing is not None:
                self._check_assignable(existing, actual)
                self._check_assignable(actual, existing)
            else:
                type_args[annotation.name] = actual
            return
        if isinstance(annotation, HirGenericClassType):
            if isinstance(actual, HirGenericClassType) and actual.name == annotation.name:
                for ann_arg, actual_arg in zip(annotation.type_args, actual.type_args):
                    self._bind_generic_arg_types(
                        ann_arg, actual_arg, generic_names, type_args
                    )
                return
            if isinstance(actual, HirUnresolvedType):
                actual_cls = self._classes.get(actual.name)
                if (
                    actual_cls is not None
                    and actual_cls.is_generic_class_instance
                    and actual_cls.generic_class_template is not None
                    and actual_cls.generic_class_template.name == annotation.name
                    and len(actual_cls.generic_type_args) == len(annotation.type_args)
                ):
                    for ann_arg, actual_arg in zip(
                        annotation.type_args, actual_cls.generic_type_args
                    ):
                        self._bind_generic_arg_types(
                            ann_arg, actual_arg, generic_names, type_args
                        )
                    return
            if (
                annotation.name == "list"
                and len(annotation.type_args) == 1
                and isinstance(actual, HirListType)
            ):
                self._bind_generic_arg_types(
                    annotation.type_args[0], actual.inner, generic_names, type_args
                )
                return
            if (
                annotation.name == "set"
                and len(annotation.type_args) == 1
                and isinstance(actual, HirSetType)
            ):
                self._bind_generic_arg_types(
                    annotation.type_args[0], actual.inner, generic_names, type_args
                )
                return
            if (
                annotation.name == "dict"
                and len(annotation.type_args) == 2
                and isinstance(actual, HirDictType)
            ):
                self._bind_generic_arg_types(
                    annotation.type_args[0], actual.key, generic_names, type_args
                )
                self._bind_generic_arg_types(
                    annotation.type_args[1], actual.value, generic_names, type_args
                )
                return
            return
        if isinstance(annotation, HirIListType):
            std_list_args = std_container_type_args(actual, self._classes, "list")
            if std_list_args is not None:
                self._bind_generic_arg_types(
                    annotation.inner, std_list_args[0], generic_names, type_args
                )
                return
            if isinstance(actual, HirListType):
                self._bind_generic_arg_types(
                    annotation.inner, actual.inner, generic_names, type_args
                )
                return
            return
        if isinstance(
            annotation, (HirPtrType, HirRefType, HirCrefType, HirVrefType)
        ) and isinstance(actual, type(annotation)):
            self._bind_generic_arg_types(
                annotation.inner, actual.inner, generic_names, type_args
            )
            return
        if isinstance(annotation, HirCrefType):
            self._bind_generic_arg_types(
                annotation.inner, actual, generic_names, type_args
            )
            return
        if isinstance(annotation, HirTupleType) and isinstance(actual, HirTupleType):
            for ann_elem, actual_elem in zip(annotation.elements, actual.elements):
                self._bind_generic_arg_types(
                    ann_elem, actual_elem, generic_names, type_args
                )
            return
        if isinstance(annotation, HirArrayType) and isinstance(actual, HirArrayType):
            self._bind_generic_arg_types(
                annotation.inner, actual.inner, generic_names, type_args
            )
            return
        if isinstance(annotation, HirListType) and isinstance(actual, HirListType):
            self._bind_generic_arg_types(
                annotation.inner, actual.inner, generic_names, type_args
            )
            return
        if isinstance(annotation, HirSetType) and isinstance(actual, HirSetType):
            self._bind_generic_arg_types(
                annotation.inner, actual.inner, generic_names, type_args
            )
            return
        if isinstance(annotation, HirDictType) and isinstance(actual, HirDictType):
            self._bind_generic_arg_types(
                annotation.key, actual.key, generic_names, type_args
            )
            self._bind_generic_arg_types(
                annotation.value, actual.value, generic_names, type_args
            )
            return
        resolved_annotation = self._resolve_type(annotation)
        if resolved_annotation is not annotation:
            self._bind_generic_arg_types(
                resolved_annotation, actual, generic_names, type_args
            )

    def _monomorphize(
        self,
        func: HirFunction,
        type_args: Mapping[str, HirType],
    ) -> HirFunction | None:
        """Create a monomorphized copy of a generic function."""
        key = (
            func.name
            + "_"
            + "_".join(str(value).replace(" ", "") for value in type_args.values())
        )
        instance = clone_hir_subtree(func, classes=self._classes)
        type_args = ResolvedGenericBindings(
            type_args, instance.generic_params
        ).new_session()
        instance.name = key
        if instance.symbol_identity.abi_name_override is not None:
            instance.symbol_identity.abi_name_override = key
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = (
            self._substitute_type_args(instance.return_type, type_args)
            if instance.return_type
            else None
        )
        for param in instance.params:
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
        instance.body = [
            self._substitute_type_object_exprs(stmt, type_args)
            for stmt in instance.body
        ]
        instance.specialization.mark_instance(
            FunctionSpecializationKind.GENERIC,
            template=func,
        )
        self._clear_inferred_function(instance)
        return instance

    @override
    def _substitute_type_object_exprs(
        self,
        node: _TransformNodeT,
        type_args: Mapping[str, HirType],
    ) -> _TransformNodeT:
        if isinstance(type_args, ResolvedGenericBindings):
            type_args = type_args.new_session()
        elif not isinstance(type_args, TypeSubstitutionSession):
            type_args = TypeSubstitutionSession(type_args)
        cached = type_args.rewritten_node(node)
        if cached is not None:
            return cast(_TransformNodeT, cached)
        type_args.remember_rewrite(node, node)
        pending: list[HirNode] = [node]
        while pending:
            current = pending.pop()
            if not type_args.claim_syntax(current):
                continue
            if isinstance(current, HirStatement):
                for declaration in current.predeclared_variant_union_decls:
                    if type_args.claim_storage(declaration):
                        _ = self._substitute_type_object_exprs(declaration, type_args)
            pending.extend(direct_hir_children(current))
        if isinstance(node, HirExpression) and node.resolved_type is not None:
            node.resolved_type = self._substitute_type_args(
                node.resolved_type, type_args
            )
        if isinstance(node, HirExpression) and node.declared_target_type is not None:
            node.declared_target_type = self._substitute_type_args(
                node.declared_target_type,
                type_args,
            )
        if isinstance(node, HirTypeAlias) and node.declared_target_type is not None:
            node.declared_target_type = self._substitute_type_args(
                node.declared_target_type,
                type_args,
            )
        scoped_bindings = resolved_generic_bindings(type_args)
        if (
            isinstance(node, HirNameRef)
            and isinstance(node.resolved_def, HirGenericParam)
            and scoped_bindings is not None
            and scoped_bindings.contains_parameter(node.resolved_def)
        ):
            node.generic_type_object_type = copy.deepcopy(type_args[node.name])
            node.resolved_def = None
            node.resolved_type = HirTypeObjectType(
                inner=copy.deepcopy(type_args[node.name])
            )
            return node
        for handler in (
            self._substitute_type_object_simple,
            self._substitute_type_object_expression,
            self._substitute_type_object_reference,
            self._substitute_type_object_collection,
            self._substitute_type_object_control,
        ):
            result = handler(node, type_args)
            if result is not None:
                type_args.remember_rewrite(node, result)
                return cast(_TransformNodeT, result)
        return node

    def _substitute_type_object_simple(
        self,
        node: _TransformNodeT,
        type_args: Mapping[str, HirType],
    ) -> _TransformNodeT | None:
        if isinstance(node, HirTypeAlias):
            node.target_type = self._substitute_type_args(node.target_type, type_args)
            node.resolved_type = None
            return node
        if isinstance(node, HirFunction):
            for param in node.params:
                if param.type_annotation is not None:
                    param.type_annotation = self._substitute_type_args(
                        param.type_annotation, type_args
                    )
                if param.default is not None:
                    param.default = self._substitute_type_object_exprs(
                        param.default, type_args
                    )
            if node.return_type is not None:
                node.return_type = self._substitute_type_args(
                    node.return_type, type_args
                )
            node.body = [
                self._substitute_type_object_exprs(stmt, type_args)
                for stmt in node.body
            ]
            return node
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
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirDel):
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            return node
        if isinstance(node, HirReturn):
            if node.value is not None:
                node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_type_object_exprs(node.expr, type_args)
            return node
        return None

    def _substitute_type_object_expression(
        self,
        node: _TransformNodeT,
        type_args: Mapping[str, HirType],
    ) -> _TransformNodeT | None:
        if isinstance(node, HirGenericClassConsExpr):
            node.type_args = [
                self._substitute_type_args(typ, type_args) for typ in node.type_args
            ]
            node.args = [
                self._substitute_type_object_exprs(arg, type_args) for arg in node.args
            ]
            node.kwargs = {
                name: self._substitute_type_object_exprs(arg, type_args)
                for name, arg in node.kwargs.items()
            }
            unpack_args: list[HirKwStarArg] = []
            for arg in node.kw_unpack_args:
                rewritten_arg = self._substitute_type_object_exprs(arg, type_args)
                if not isinstance(rewritten_arg, HirKwStarArg):
                    raise TypeError(
                        "generic substitution must preserve ** argument nodes"
                    )
                unpack_args.append(rewritten_arg)
            node.kw_unpack_args = unpack_args
            if node.resolved_call is not None:
                node.resolved_call = self._substitute_type_object_exprs(
                    node.resolved_call, type_args
                )
            return node
        if isinstance(node, HirGenericClassTypeObjectExpr):
            node.type_args = [
                self._substitute_type_args(typ, type_args) for typ in node.type_args
            ]
            if node.subscript_fallback is not None:
                fallback = self._substitute_type_object_exprs(
                    node.subscript_fallback, type_args
                )
                if not isinstance(fallback, HirSubscript):
                    raise TypeError(
                        "generic substitution must preserve subscript fallback"
                    )
                node.subscript_fallback = fallback
            return node
        if isinstance(node, HirIsinstance):
            node.expr = self._substitute_type_object_exprs(node.expr, type_args)
            node.type = self._substitute_type_args(node.type, type_args)
            return node
        if isinstance(node, HirHasattr):
            node.obj = self._substitute_type_object_exprs(node.obj, type_args)
            return node
        if isinstance(node, HirTypeExpr):
            node.expr = self._substitute_type_object_exprs(node.expr, type_args)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_type_object_exprs(node.callee, type_args)
            for temporary in node.unpack_temporaries:
                if isinstance(temporary, HirVarDecl):
                    _ = self._substitute_type_object_exprs(temporary, type_args)
            node.args = [
                self._substitute_type_object_exprs(arg, type_args) for arg in node.args
            ]
            node.kwargs = {
                name: self._substitute_type_object_exprs(arg, type_args)
                for name, arg in node.kwargs.items()
            }
            rewritten_unpack_args: list[HirKwStarArg] = []
            for arg in node.kw_unpack_args:
                rewritten_arg = self._substitute_type_object_exprs(arg, type_args)
                if not isinstance(rewritten_arg, HirKwStarArg):
                    raise TypeError(
                        "generic substitution must preserve ** argument nodes"
                    )
                rewritten_unpack_args.append(rewritten_arg)
            node.kw_unpack_args = rewritten_unpack_args
            node.runtime_kwarg_sources = [
                self._substitute_type_object_exprs(source, type_args)
                for source in node.runtime_kwarg_sources
            ]
            for entry in node.source_entries:
                entry.expr = self._substitute_type_object_exprs(entry.expr, type_args)
                if isinstance(entry.unpack_temp, HirVarDecl):
                    _ = self._substitute_type_object_exprs(
                        entry.unpack_temp, type_args
                    )
            return node
        if isinstance(node, HirStarArg):
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirKwStarArg):
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_type_object_exprs(node.left, type_args)
            node.right = self._substitute_type_object_exprs(node.right, type_args)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_type_object_exprs(node.operand, type_args)
            return node
        if isinstance(node, HirTernary):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.true_val = self._substitute_type_object_exprs(node.true_val, type_args)
            node.false_val = self._substitute_type_object_exprs(
                node.false_val, type_args
            )
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_type_object_exprs(node.obj, type_args)
            return node
        if isinstance(node, HirSubscript):
            node.obj = self._substitute_type_object_exprs(node.obj, type_args)
            node.index = self._substitute_type_object_exprs(node.index, type_args)
            return node
        if isinstance(node, HirSlice):
            if node.start is not None:
                node.start = self._substitute_type_object_exprs(node.start, type_args)
            if node.stop is not None:
                node.stop = self._substitute_type_object_exprs(node.stop, type_args)
            if node.step is not None:
                node.step = self._substitute_type_object_exprs(node.step, type_args)
            return node
        return None

    def _substitute_type_object_reference(
        self,
        node: _TransformNodeT,
        type_args: Mapping[str, HirType],
    ) -> _TransformNodeT | None:
        if isinstance(node, (HirRefExpr, HirCrefExpr)):
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            return node
        if isinstance(node, HirCrefLoadExpr):
            node.source = self._substitute_type_object_exprs(node.source, type_args)
            return node
        if isinstance(node, HirVrefExpr):
            node.target_type = self._substitute_type_args(node.target_type, type_args)
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            return node
        if isinstance(node, HirUnsafeCastExpr):
            node.target_type = self._substitute_type_args(node.target_type, type_args)
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirNewExpr):
            node.target_type = self._substitute_type_args(node.target_type, type_args)
            if node.placement is not None:
                node.placement = self._substitute_type_object_exprs(
                    node.placement, type_args
                )
            node.args = [
                self._substitute_type_object_exprs(arg, type_args) for arg in node.args
            ]
            node.kwargs = {
                name: self._substitute_type_object_exprs(arg, type_args)
                for name, arg in node.kwargs.items()
            }
            node.kw_unpack_args = [
                self._substitute_type_object_exprs(arg, type_args)
                for arg in node.kw_unpack_args
            ]
            return node
        if isinstance(node, HirVariantConsExpr):
            variant_type = self._substitute_type_args(node.variant_type, type_args)
            if not isinstance(variant_type, HirVariantType):
                raise TypeError("generic substitution must preserve variant type nodes")
            node.variant_type = variant_type
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirArrayConsExpr):
            node.element_type = self._substitute_type_args(node.element_type, type_args)
            if isinstance(node.size, (HirExpression, HirStatement)):
                node.size = self._substitute_type_object_exprs(node.size, type_args)
            node.elements = [
                self._substitute_type_object_exprs(element, type_args)
                for element in node.elements
            ]
            return node
        return None

    def _substitute_type_object_collection(
        self,
        node: _TransformNodeT,
        type_args: Mapping[str, HirType],
    ) -> _TransformNodeT | None:
        if isinstance(node, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            node.elements = [
                self._substitute_type_object_exprs(element, type_args)
                for element in node.elements
            ]
            return node
        if isinstance(node, HirDictLiteral):
            node.entries = [
                (
                    self._substitute_type_object_exprs(key, type_args),
                    self._substitute_type_object_exprs(value, type_args),
                )
                for key, value in node.entries
            ]
            return node
        return None

    def _substitute_type_object_control(
        self,
        node: _TransformNodeT,
        type_args: Mapping[str, HirType],
    ) -> _TransformNodeT | None:
        if isinstance(node, HirIf):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.then_body = [
                self._substitute_type_object_exprs(stmt, type_args)
                for stmt in node.then_body
            ]
            node.elif_clauses = [
                (
                    self._substitute_type_object_exprs(cond, type_args),
                    [
                        self._substitute_type_object_exprs(stmt, type_args)
                        for stmt in body
                    ],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [
                    self._substitute_type_object_exprs(stmt, type_args)
                    for stmt in node.else_body
                ]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.body = [
                self._substitute_type_object_exprs(stmt, type_args)
                for stmt in node.body
            ]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_type_object_exprs(node.iterable, type_args)
            node.body = [
                self._substitute_type_object_exprs(stmt, type_args)
                for stmt in node.body
            ]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_type_object_exprs(node.subject, type_args)
            for case in node.cases:
                self._substitute_type_object_match_case(case, type_args)
            return node
        if isinstance(node, HirTry):
            node.body = [
                self._substitute_type_object_exprs(stmt, type_args)
                for stmt in node.body
            ]
            node.except_clauses = [
                (
                    exc_type,
                    name,
                    [
                        self._substitute_type_object_exprs(stmt, type_args)
                        for stmt in body
                    ],
                )
                for exc_type, name, body in node.except_clauses
            ]
            node.finally_body = [
                self._substitute_type_object_exprs(stmt, type_args)
                for stmt in node.finally_body
            ]
            return node
        if isinstance(node, HirRaise):
            if node.expr is not None:
                node.expr = self._substitute_type_object_exprs(node.expr, type_args)
            return node
        return None

    @override
    def _substitute_type_object_match_case(
        self,
        case: HirMatchCase,
        type_args: Mapping[str, HirType],
    ) -> None:
        if isinstance(type_args, ResolvedGenericBindings):
            type_args = type_args.new_session()
        elif not isinstance(type_args, TypeSubstitutionSession):
            type_args = TypeSubstitutionSession(type_args)
        if type_args.rewritten_node(case) is not None:
            return
        type_args.remember_rewrite(case, case)
        if case.pattern_type is not None:
            case.pattern_type = self._substitute_type_args(case.pattern_type, type_args)
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_type_object_exprs(
                case.pattern_expr, type_args
            )
        if case.guard is not None:
            case.guard = self._substitute_type_object_exprs(case.guard, type_args)
        case.body = [
            self._substitute_type_object_exprs(stmt, type_args) for stmt in case.body
        ]
        for element in case.pattern_elements:
            self._substitute_type_object_match_case(element, type_args)
        for field in case.pattern_fields:
            self._substitute_type_object_match_case(field, type_args)
