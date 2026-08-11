"""Generic call inference 的 generic_substitution 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.type_identity import semantic_type_spelling

from cyc.hir.semantic_analysis.generic_calls import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirIf,
    HirKwStarArg,
    HirListLiteral,
    HirListType,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
    HirVrefType,
    HirWhile,
    copy,
)

class _GenericCallInferenceGenericSubstitution01:
    """封装 generic_substitution 阶段的特化与替换规则。"""

    def _clear_inferred_function(self, func: HirFunction) -> None:
        for param in func.params:
            if getattr(param, "_var_decl", None) is not None:
                param._var_decl.resolved_type = param.type_annotation
        self._clear_inference_state(func.body)

    def _infer_function_with_owner_class(self, func: HirFunction, owner_class: HirClass | None = None) -> None:
        if owner_class is None:
            self._infer_function(func)
            return
        prev_class = getattr(self, "_current_class", None)
        self._current_class = owner_class
        try:
            self._infer_function(func)
        finally:
            self._current_class = prev_class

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
        args: list,
        kwargs: dict | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """Infer concrete types for generic params from call arguments."""
        if len(func.generic_params) == 0:
            return None
        kwargs = kwargs or {}
        generic_names = {gp.name for gp in func.generic_params}
        type_args: dict[str, HirType] = {}
        raw_params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
        params = [param for param in raw_params if not param.is_args and not param.is_kwargs]
        for param, arg in zip(params, args):
            if param.type_annotation is None:
                continue
            arg_type = getattr(arg, "resolved_type", None)
            if arg_type is None:
                continue
            self._bind_generic_arg_types(param.type_annotation, arg_type, generic_names, type_args)
        for param in params[len(args):]:
            arg = kwargs.get(param.name)
            if arg is None:
                continue
            if param.type_annotation is None:
                continue
            arg_type = getattr(arg, "resolved_type", None)
            if arg_type is None:
                continue
            self._bind_generic_arg_types(param.type_annotation, arg_type, generic_names, type_args)
        return type_args if len(type_args) == len(func.generic_params) else None

    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        annotation = self._resolve_type(annotation)
        actual = self._resolve_type(actual)
        if isinstance(annotation, HirUnresolvedType) and annotation.name in generic_names:
            existing = type_args.get(annotation.name)
            if existing is not None:
                self._check_assignable(existing, actual)
                self._check_assignable(actual, existing)
            else:
                type_args[annotation.name] = actual
            return
        if isinstance(annotation, HirListType) and isinstance(actual, HirListType):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return
        if isinstance(annotation, HirSetType) and isinstance(actual, HirSetType):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return
        if isinstance(annotation, HirDictType) and isinstance(actual, HirDictType):
            self._bind_generic_arg_types(annotation.key, actual.key, generic_names, type_args)
            self._bind_generic_arg_types(annotation.value, actual.value, generic_names, type_args)
            return
        if isinstance(annotation, HirTupleType) and isinstance(actual, HirTupleType):
            for ann_elem, actual_elem in zip(annotation.elements, actual.elements):
                self._bind_generic_arg_types(ann_elem, actual_elem, generic_names, type_args)
            return
        if isinstance(annotation, HirArrayType) and isinstance(actual, HirArrayType):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return
        if isinstance(annotation, (HirRefType, HirCrefType, HirVrefType)) and isinstance(actual, type(annotation)):
            self._bind_generic_arg_types(annotation.inner, actual.inner, generic_names, type_args)
            return

    def _monomorphize(self, func: HirFunction, type_args: dict[str, HirType]) -> HirFunction | None:
        """Create a monomorphized copy of a generic function."""
        key = func.name + "_" + "_".join(str(v).replace(' ', '') for v in type_args.values())
        instance = copy.deepcopy(func)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = self._substitute_type_args(instance.return_type, type_args) if instance.return_type else None
        for param in instance.params:
            if param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
        instance.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in instance.body]
        instance.specialization.mark_instance(
            FunctionSpecializationKind.GENERIC,
            template=func,
        )
        self._clear_inferred_function(instance)
        return instance

    def _substitute_type_object_exprs(self, node, type_args: dict[str, HirType]):
        if hasattr(node, "resolved_type"):
            node.resolved_type = self._substitute_type_args(node.resolved_type, type_args)
        if hasattr(node, "_declared_target_type"):
            node._declared_target_type = self._substitute_type_args(node._declared_target_type, type_args)
        if isinstance(node, HirNameRef) and node.name in type_args:
            node._generic_type_object_type = copy.deepcopy(type_args[node.name])
            node.resolved_def = None
            node.resolved_type = HirTypeObjectType(inner=copy.deepcopy(type_args[node.name]))
            return node
        if isinstance(node, HirVarDecl):
            if node.type_annotation is not None:
                node.type_annotation = self._substitute_type_args(node.type_annotation, type_args)
                node.resolved_type = None
            if node.initializer is not None:
                node.initializer = self._substitute_type_object_exprs(node.initializer, type_args)
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_type_object_exprs(node.target, type_args)
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirReturn):
            if node.value is not None:
                node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_type_object_exprs(node.expr, type_args)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_type_object_exprs(node.callee, type_args)
            node.args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.args]
            node.kwargs = {name: self._substitute_type_object_exprs(arg, type_args) for name, arg in node.kwargs.items()}
            node.kw_unpack_args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.kw_unpack_args]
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
            node.false_val = self._substitute_type_object_exprs(node.false_val, type_args)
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
                node.placement = self._substitute_type_object_exprs(node.placement, type_args)
            node.args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.args]
            node.kwargs = {name: self._substitute_type_object_exprs(arg, type_args) for name, arg in node.kwargs.items()}
            node.kw_unpack_args = [self._substitute_type_object_exprs(arg, type_args) for arg in node.kw_unpack_args]
            return node
        if isinstance(node, HirVariantConsExpr):
            node.variant_type = self._substitute_type_args(node.variant_type, type_args)
            node.value = self._substitute_type_object_exprs(node.value, type_args)
            return node
        if isinstance(node, HirArrayConsExpr):
            node.element_type = self._substitute_type_args(node.element_type, type_args)
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
            return node
        if isinstance(node, HirListLiteral):
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
            return node
        if isinstance(node, HirTupleLiteral):
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
            return node
        if isinstance(node, HirSetLiteral):
            node.elements = [self._substitute_type_object_exprs(element, type_args) for element in node.elements]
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
        if isinstance(node, HirIf):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.then_body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.then_body]
            node.elif_clauses = [
                (
                    self._substitute_type_object_exprs(cond, type_args),
                    [self._substitute_type_object_exprs(stmt, type_args) for stmt in body],
                )
                for cond, body in node.elif_clauses
            ]
            if node.else_body is not None:
                node.else_body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.else_body]
            return node
        if isinstance(node, HirWhile):
            node.cond = self._substitute_type_object_exprs(node.cond, type_args)
            node.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.body]
            return node
        if isinstance(node, HirFor):
            node.iterable = self._substitute_type_object_exprs(node.iterable, type_args)
            node.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.body]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_type_object_exprs(node.subject, type_args)
            for case in node.cases:
                self._substitute_type_object_match_case(case, type_args)
            return node
        return node

    def _substitute_type_object_match_case(self, case, type_args: dict[str, HirType]) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_type_object_exprs(case.pattern_expr, type_args)
        if case.guard is not None:
            case.guard = self._substitute_type_object_exprs(case.guard, type_args)
        case.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in case.body]
        for element in getattr(case, "pattern_elements", []):
            self._substitute_type_object_match_case(element, type_args)
        for field in getattr(case, "pattern_fields", []):
            self._substitute_type_object_match_case(field, type_args)
