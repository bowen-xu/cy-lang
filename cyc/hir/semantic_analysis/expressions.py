"""Expression inference helpers for HIR type analysis."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads, resolve_call_overload

BUILTIN_CALL_NAMES = {'range', 'len', 'enumerate', 'iter'}


class ExpressionInferenceMixin:
    """Infer types for HIR expressions and expression-local helper forms."""

    def _infer_expr(self, expr: HirExpression):
        if expr.resolved_type is not None:
            return
        
        if isinstance(expr, HirNameRef):
            if expr.resolved_def and isinstance(expr.resolved_def, HirVarDecl):
                if expr.name not in self._assigned:
                    raise self._type_error_cls(f"Variable used before assignment: {expr.name}")
                expr.resolved_type = expr.resolved_def.resolved_type
                if expr.resolved_type is None and expr.name == 'self' and self._current_class is not None:
                    expr.resolved_type = HirUnresolvedType(name=self._current_class.name)
            elif expr.resolved_def and isinstance(expr.resolved_def, (HirFunction, HirClass, HirModule)):
                pass
            elif expr.name in BUILTIN_CALL_NAMES or expr.name in BUILTIN_EXCEPTIONS or self._grounding.is_function(expr.name):
                pass
            else:
                raise self._type_error_cls(f"Undefined name: {expr.name}")
        elif isinstance(expr, HirLiteral):
            expr.resolved_type = self._literal_type(expr)
        elif isinstance(expr, HirBinOp):
            self._infer_expr(expr.left)
            self._infer_expr(expr.right)
            expr.left = self._coerce_cref_rvalue(expr.left)
            expr.right = self._coerce_cref_rvalue(expr.right)
            expr.resolved_type = self._binop_type(expr)
        elif isinstance(expr, HirUnaryOp):
            self._infer_expr(expr.operand)
            expr.resolved_type = expr.operand.resolved_type
        elif isinstance(expr, HirCall):
            self._infer_expr(expr.callee)
            for arg in expr.args:
                self._infer_expr(arg)
            for arg in expr.kwargs.values():
                self._infer_expr(arg)
            if not expr.args and not expr.kwargs:
                callee_type = self._resolve_type(expr.callee.resolved_type)
                if isinstance(callee_type, (HirRefType, HirCrefType)):
                    expr.resolved_type = callee_type.inner
                    if isinstance(callee_type, HirCrefType):
                        expr._readonly = True
                    return
            if isinstance(expr.callee, HirAttr):
                if self._resolve_module_attr_call(expr):
                    return
                if self._infer_builtin_attr_call(expr):
                    return
                obj_type = expr.callee.obj.resolved_type
                if isinstance(self._resolve_type(obj_type), HirCrefType):
                    original_obj = expr.callee.obj
                    expr.callee.obj = self._coerce_cref_rvalue(expr.callee.obj)
                    expr._cref_method_receiver = original_obj
                    obj_type = expr.callee.obj.resolved_type
                variant_method = self._resolve_variant_method_call(expr, obj_type)
                if variant_method:
                    expr._variant_method_cases = variant_method
                    first_method = variant_method[0][2]
                    expr.resolved_type = self._resolve_type(first_method.return_type) if first_method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                    return
                if isinstance(obj_type, (HirUnresolvedType, HirVrefType, HirRefType)):
                    method_owner_type = obj_type.inner if isinstance(obj_type, (HirVrefType, HirRefType)) else obj_type
                    cls = self._classes.get(method_owner_type.name) if isinstance(method_owner_type, HirUnresolvedType) else None
                    method = None
                    const_receiver = getattr(expr, "_cref_method_receiver", None) is not None
                    method_overloads = lookup_method_overloads(
                        cls,
                        expr.callee.name,
                        self._classes,
                        predicate=(lambda func: "const" in getattr(func, "decorators", [])) if const_receiver else None,
                    ) if cls else None
                    if method_overloads:
                        method = resolve_call_overload(
                            method_overloads,
                            f"{method_owner_type.name}.{expr.callee.name}",
                            expr,
                            resolve_type=self._resolve_type,
                            check_assignable=self._check_assignable,
                            skip_self=True,
                            error_type=self._type_error_cls,
                        )
                    if method is None:
                        method = getattr(cls, '_method_defs', {}).get(expr.callee.name) if cls else None
                    if method:
                        if const_receiver and "const" not in getattr(method, "decorators", []):
                            raise self._type_error_cls("Cannot call non-const method through cref")
                        expr.resolved_func = method
                        params = method.params[1:] if method.params and method.params[0].name == 'self' else method.params
                        for arg_index, (param, arg) in enumerate(zip(params, expr.args)):
                            if param.type_annotation and arg.resolved_type:
                                param_type = self._resolve_type(param.type_annotation)
                                arg = self._coerce_argument_expr(arg, param_type)
                                expr.args[arg_index] = arg
                                self._check_assignable(param_type, arg.resolved_type)
                        expr.resolved_type = self._resolve_type(method.return_type) if method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            elif isinstance(expr.callee, HirNameRef):
                target = expr.callee.resolved_def
                if self._infer_builtin_name_call(expr):
                    return
                if isinstance(target, HirVarDecl) and getattr(target, "_function_alias", None) is not None:
                    target = target._function_alias
                if isinstance(target, HirFunction):
                    selected = target if getattr(target, '_local_function', False) else self._resolve_function_call(expr) or target
                    # Monomorphize if generic
                    if selected.generic_params:
                        type_args = self._infer_generic_args(selected, expr.args)
                        if type_args and not hasattr(selected, '_monomorphized'):
                            mono = self._monomorphize(selected, type_args)
                            if mono:
                                self._mono_instances.append(mono)
                                selected = mono
                    expr.resolved_func = selected
                    expr.callee.resolved_def = selected
                    self._complete_and_coerce_call_args(expr, selected)
                    expr.resolved_type = self._resolve_type(selected.return_type) if selected.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                elif isinstance(target, HirClass):
                    ctor = self._resolve_constructor(target, target.name, expr)
                    if ctor:
                        expr.resolved_ctor = ctor
                    elif expr.args or expr.kwargs:
                        raise self._type_error_cls(f"{target.name} has no __init__ accepting arguments")
                    expr.resolved_type = HirUnresolvedType(name=target.name)
                    expr.resolved_type._field_types = getattr(target, '_field_types', {})
                elif target is None and expr.callee.name not in BUILTIN_CALL_NAMES and expr.callee.name not in BUILTIN_EXCEPTIONS and not self._grounding.is_function(expr.callee.name):
                    raise self._type_error_cls(f"Undefined function: {expr.callee.name}")
            if expr.resolved_type is None:
                expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        elif isinstance(expr, HirTernary):
            self._infer_expr(expr.cond)
            self._infer_expr(expr.true_val)
            self._infer_expr(expr.false_val)
            expr.resolved_type = expr.true_val.resolved_type
            if expr.true_val.resolved_type and expr.false_val.resolved_type:
                self._check_assignable(expr.true_val.resolved_type, expr.false_val.resolved_type)
        elif isinstance(expr, HirIsinstance):
            self._infer_expr(expr.expr)
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif isinstance(expr, HirTypeExpr):
            self._infer_expr(expr.expr)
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
        
        lk = self._kind_name(lt)
        rk = self._kind_name(rt)
        
        # Comparison and membership operators → bool
        if expr.op in ('==', '!=', '<', '>', '<=', '>=', 'in', 'notin', 'not in'):
            if expr.op in ('in', 'notin', 'not in'):
                container = self._resolve_type(rt)
                if isinstance(container, HirDictType):
                    self._check_hashable_runtime_type(container.key, "dict key")
                    self._check_assignable(container.key, lt)
                elif isinstance(container, HirArrayType):
                    self._check_assignable(container.inner, lt)
                elif isinstance(container, HirListType):
                    self._check_assignable(container.inner, lt)
                elif isinstance(container, HirSetType):
                    self._check_hashable_runtime_type(container.inner, "set element")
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
                    raise self._type_error_cls(f"Membership is not supported for {rt}")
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

    def _operator_method_name(self, op: str) -> str | None:
        return {
            '+': '__add__',
            '-': '__sub__',
            '*': '__mul__',
            '//': '__truncdiv__',
            '/': '__div__',
        }.get(op)
    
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
    
