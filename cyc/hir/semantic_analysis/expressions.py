"""Expression inference helpers for HIR type analysis."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.call_expressions import BUILTIN_CALL_NAMES
from cyc.mir.exception_abi import is_exception_record_type


class ExpressionInferenceMixin:
    """Infer types for HIR expressions and expression-local helper forms."""

    def _infer_expr(self, expr: HirExpression):
        if expr.resolved_type is not None:
            return

        narrowed_type = self._match_narrowed_expr_type(expr)
        if narrowed_type is not None:
            expr.resolved_type = narrowed_type
            return
        
        if isinstance(expr, HirNameRef):
            if expr.resolved_def and isinstance(expr.resolved_def, HirVarDecl):
                if expr.name not in self._assigned:
                    raise self._type_error_cls(f"Variable used before assignment: {expr.name}")
                expr.resolved_type = expr.resolved_def.resolved_type
                if expr.resolved_type is None and expr.name == 'self' and self._current_class is not None:
                    expr.resolved_type = HirUnresolvedType(name=self._current_class.name)
            elif expr.resolved_def and isinstance(expr.resolved_def, (HirFunction, HirClass, HirProtocol, HirModule)):
                if isinstance(expr.resolved_def, HirFunction):
                    func = expr.resolved_def
                    self._ensure_function_inferred(func)
                    expr.resolved_type = HirFuncType(
                        params=[param.type_annotation or HirUnresolvedType(name="?") for param in func.params],
                        return_type=func.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
                    )
                elif isinstance(expr.resolved_def, (HirClass, HirProtocol)):
                    expr.resolved_type = HirTypeObjectType(inner=HirUnresolvedType(name=expr.resolved_def.name))
            elif expr.name in BUILTIN_CALL_NAMES or expr.name in BUILTIN_EXCEPTIONS or self._grounding.is_function(expr.name):
                pass
            else:
                raise self._type_error_cls(f"Undefined name: {expr.name}")
        elif isinstance(expr, HirLiteral):
            expr.resolved_type = self._literal_type(expr)
        elif isinstance(expr, HirBinOp):
            self._infer_expr(expr.left)
            self._infer_expr(expr.right)
            original_right = expr.right
            expr.left = self._coerce_cref_rvalue(expr.left)
            expr.right = self._coerce_cref_rvalue(expr.right)
            if expr.op in ('in', 'notin', 'not in') and expr.right is not original_right:
                expr._cref_membership_receiver = original_right
            expr.resolved_type = self._binop_type(expr)
        elif isinstance(expr, HirUnaryOp):
            self._infer_expr(expr.operand)
            expr.resolved_type = expr.operand.resolved_type
        elif isinstance(expr, HirCall):
            self._infer_call_expr(expr)
        elif isinstance(expr, HirGenericClassConsExpr):
            self._infer_generic_class_cons_expr(expr)
        elif isinstance(expr, HirTernary):
            self._infer_expr(expr.cond)
            self._infer_expr(expr.true_val)
            self._infer_expr(expr.false_val)
            expr.resolved_type = expr.true_val.resolved_type
            if expr.true_val.resolved_type and expr.false_val.resolved_type:
                self._check_assignable(expr.true_val.resolved_type, expr.false_val.resolved_type)
        elif isinstance(expr, HirIsinstance):
            self._infer_expr(expr.expr)
            if self._is_except_exception_binding_expr(expr.expr):
                expr._except_exception_runtime_check = True
            elif self._is_exception_record_type(self._resolve_type(expr.expr.resolved_type)):
                expr._exception_record_runtime_check = True
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif isinstance(expr, HirTypeExpr):
            self._infer_expr(expr.expr)
            if self._is_except_exception_binding_expr(expr.expr):
                expr._except_exception_runtime_type = True
            elif self._is_exception_record_type(self._resolve_type(expr.expr.resolved_type)):
                expr._exception_record_runtime_type = True
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        elif isinstance(expr, HirHasattr):
            self._infer_expr(expr.obj)
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif isinstance(expr, HirRefExpr):
            self._infer_ref_expr(expr)
        elif isinstance(expr, HirCrefExpr):
            self._infer_cref_expr(expr)
        elif isinstance(expr, HirCrefLoadExpr):
            self._infer_cref_load_expr(expr)
        elif isinstance(expr, HirVrefExpr):
            self._infer_vref_expr(expr)
        elif isinstance(expr, HirUnsafeCastExpr):
            self._infer_unsafe_cast_expr(expr)
        elif isinstance(expr, HirNewExpr):
            self._infer_new_expr(expr)
        elif isinstance(expr, HirAttr):
            self._infer_attr_expr(expr)
        elif isinstance(expr, HirSubscript):
            self._infer_subscript_expr(expr)
        elif isinstance(expr, HirSlice):
            self._infer_slice(expr)
        elif isinstance(expr, HirArrayConsExpr):
            self._infer_array_cons_expr(expr)
        elif isinstance(expr, HirVariantConsExpr):
            self._infer_variant_cons_expr(expr)
        elif isinstance(expr, HirListLiteral):
            self._infer_list_literal(expr)
        elif isinstance(expr, HirTupleLiteral):
            self._infer_tuple_literal(expr)
        elif isinstance(expr, HirDictLiteral):
            self._infer_dict_literal(expr)
        elif isinstance(expr, HirSetLiteral):
            self._infer_set_literal(expr)
        elif isinstance(expr, HirVarDecl):
            self._infer_var_decl(expr)
    
    def _literal_type(self, lit: HirLiteral) -> HirType:
        if lit.kind == 'int':
            return HirPrimitiveType(kind=PrimitiveKind.INT64)
        elif lit.kind == 'float':
            return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        elif lit.kind == 'str':
            return HirPrimitiveType(kind=PrimitiveKind.STR)
        elif lit.kind == 'bool':
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif lit.kind == 'none':
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return HirPrimitiveType(kind=PrimitiveKind.INT64)
    
    def _binop_type(self, expr: HirBinOp) -> HirType:
        lt = expr.left.resolved_type
        rt = expr.right.resolved_type
        
        if lt is None or rt is None:
            return HirPrimitiveType(kind=PrimitiveKind.INT64)

        if self._is_exception_record_type(self._resolve_type(lt)) or self._is_exception_record_type(self._resolve_type(rt)):
            raise self._type_error_cls("ExceptionRecord does not implicitly convert to str; use e.message")

        lk = self._kind_name(lt)
        rk = self._kind_name(rt)
        
        operator_func = self._resolve_operator_overload(expr)
        if operator_func is not None:
            return self._resolve_type(operator_func.return_type) if operator_func.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

        # Comparison and membership operators → bool
        if expr.op in ('==', '!=', '<', '>', '<=', '>=', 'in', 'notin', 'not in'):
            if expr.op in ('in', 'notin', 'not in'):
                container = self._resolve_type(rt)
                if isinstance(container, HirDictType):
                    self._check_hashable_runtime_type(container.key, "dict key")
                    expr.left = self._coerce_storage_value(expr.left, container.key)
                    lt = expr.left.resolved_type
                    self._check_assignable(container.key, lt)
                elif isinstance(container, HirArrayType):
                    self._check_assignable(container.inner, lt)
                elif isinstance(container, HirListType):
                    self._check_assignable(container.inner, lt)
                elif isinstance(container, HirSetType):
                    self._check_hashable_runtime_type(container.inner, "set element")
                    expr.left = self._coerce_storage_value(expr.left, container.inner)
                    lt = expr.left.resolved_type
                    self._check_assignable(container.inner, lt)
                elif isinstance(container, HirTupleType):
                    self._check_tuple_membership_comparable(lt, container)
                elif self._is_dict_view_type(container):
                    if container.name == "dict.values":
                        self._check_assignable(getattr(container, "value", HirUnresolvedType(name="?")), lt)
                    else:
                        item_type = HirTupleType(elements=[
                            getattr(container, "key", HirUnresolvedType(name="?")),
                            getattr(container, "value", HirUnresolvedType(name="?")),
                        ])
                        self._check_assignable(item_type, lt)
                else:
                    sequence_methods = self._sequence_protocol_methods(container)
                    if sequence_methods is None:
                        raise self._type_error_cls(f"Membership is not supported for {rt}")
                    len_method, getitem = sequence_methods
                    item_type = self._resolve_type(getitem.return_type) if getitem.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                    self._check_assignable(item_type, lt)
                    expr._sequence_len_func = len_method
                    expr._sequence_getitem_func = getitem
            elif isinstance(self._resolve_type(lt), HirTupleType) or isinstance(self._resolve_type(rt), HirTupleType):
                self._check_tuple_comparable(self._resolve_type(lt), self._resolve_type(rt))
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        
        # Logical operators → bool
        if expr.op in ('and', 'or'):
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)

        if isinstance(lt, HirRefType) or isinstance(rt, HirRefType):
            if isinstance(lt, HirRefType) and isinstance(rt, HirPrimitiveType) and rt.kind == PrimitiveKind.INT64 and expr.op in ('+', '-'):
                return lt
            if isinstance(lt, HirRefType) and isinstance(rt, HirRefType) and expr.op == '-':
                if self._resolve_type(lt.inner) != self._resolve_type(rt.inner):
                    raise self._type_error_cls(f"Cannot subtract refs with different element types: {lt} - {rt}")
                return HirPrimitiveType(kind=PrimitiveKind.INT64)
            raise self._type_error_cls(f"Unsupported ref pointer operator {lt} {expr.op} {rt}")
        if isinstance(lt, (HirCrefType, HirVrefType)) or isinstance(rt, (HirCrefType, HirVrefType)):
            raise self._type_error_cls(f"Unsupported pointer operator {lt} {expr.op} {rt}")

        method_name = self._operator_method_name(expr.op)
        if method_name and isinstance(lt, HirPrimitiveType) and isinstance(rt, HirPrimitiveType):
            target = self._grounding.primitive_method_function(lk, method_name, (rk,))
            if target is False or target is None:
                raise self._type_error_cls(f"Unsupported primitive operator {lk} {expr.op} {rk}")
            return self._resolve_type(HirUnresolvedType(name=target.return_type))
        
        # Arithmetic → promote to wider type
        key = (lk, rk)
        if key in self._BINOP_RESULT:
            return HirPrimitiveType(kind=self._BINOP_RESULT[key])
        
        # Fallback: return left type
        return lt

    def _is_exception_record_type(self, typ) -> bool:
        return is_exception_record_type(typ)

    def _is_except_exception_binding_expr(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirNameRef)
            and isinstance(getattr(expr, "resolved_def", None), HirVarDecl)
            and getattr(expr.resolved_def, "_except_exception_binding", False)
        )

    def _check_tuple_comparable(self, left: HirType, right: HirType) -> None:
        if not isinstance(left, HirTupleType) or not isinstance(right, HirTupleType):
            raise self._type_error_cls(f"Cannot compare tuple with non-tuple: {left} and {right}")
        if len(left.elements) != len(right.elements):
            raise self._type_error_cls(f"Cannot compare tuples with different arity: {left} and {right}")
        for left_elem, right_elem in zip(left.elements, right.elements):
            try:
                self._check_assignable(left_elem, right_elem)
            except Exception:
                self._check_assignable(right_elem, left_elem)

    def _check_tuple_membership_comparable(self, value_type: HirType, tuple_type: HirTupleType) -> None:
        if not tuple_type.elements:
            return
        for elem_type in tuple_type.elements:
            try:
                self._check_assignable(elem_type, value_type)
                return
            except Exception:
                try:
                    self._check_assignable(value_type, elem_type)
                    return
                except Exception:
                    pass
        raise self._type_error_cls(f"Cannot compare {value_type} with any element of {tuple_type}")

    def _kind_name(self, t: HirType) -> str:
        if isinstance(t, HirPrimitiveType):
            return t.kind.name.lower()
        return 'int64'

    def _infer_slice(self, expr: HirSlice):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for part in (expr.start, expr.stop, expr.step):
            if part is None:
                continue
            self._infer_expr(part)
            if part.resolved_type is not None:
                self._check_assignable(int64_type, part.resolved_type)
        expr.resolved_type = HirUnresolvedType(name='slice')

    def _check_simple_slice_assignment(self, expr: HirSlice):
        return
    
