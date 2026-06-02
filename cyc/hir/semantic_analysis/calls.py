"""Call resolution helpers for HIR type inference."""

from __future__ import annotations

import copy

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefType,
    HirDel,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericParam,
    HirIf,
    HirListLiteral,
    HirListType,
    HirModule,
    HirLiteral,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnaryOp,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
    HirAssign,
    HirArrayConsExpr,
    HirUnionType,
    HirConstType,
)
from cyc.hir.semantic_analysis.call_resolution import (
    lookup_method_overloads,
    lookup_module_decl,
    resolve_call_overload,
)


class CallInferenceMixin:
    """Resolve calls, complete arguments, and build monomorphized instances."""

    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        scope = getattr(expr, 'scope', None) or getattr(expr.callee, 'scope', None)
        if scope is None:
            return None
        name = expr.callee.name
        overloads = scope.lookup_overloads(name)
        if overloads is None:
            return None
        return resolve_call_overload(
            overloads,
            name,
            expr,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            error_type=self._type_error_cls,
        )

    def _clear_inference_state(self, node):
        if isinstance(node, list):
            for item in node:
                self._clear_inference_state(item)
            return
        if isinstance(node, HirExpression):
            node.resolved_type = None
        if isinstance(node, HirCall):
            node.resolved_func = None
            node.concrete_types = None
            self._clear_inference_state(node.callee)
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
        elif isinstance(node, HirVarDecl):
            node.resolved_type = None
            if node.initializer:
                self._clear_inference_state(node.initializer)
        elif isinstance(node, HirDel):
            self._clear_inference_state(node.target)
        elif isinstance(node, HirReturn):
            if node.value:
                self._clear_inference_state(node.value)
        elif isinstance(node, HirExprStmt):
            self._clear_inference_state(node.expr)
        elif isinstance(node, HirAssign):
            self._clear_inference_state(node.target)
            self._clear_inference_state(node.value)
        elif isinstance(node, HirIf):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.then_body)
            for cond, body in node.elif_clauses:
                self._clear_inference_state(cond)
                self._clear_inference_state(body)
            if node.else_body:
                self._clear_inference_state(node.else_body)
        elif isinstance(node, HirWhile):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.body)
        elif isinstance(node, HirFor):
            self._clear_inference_state(node.iterable)
            self._clear_inference_state(node.body)
        elif isinstance(node, HirTry):
            self._clear_inference_state(node.body)
            for _, _, body in node.catch_clauses:
                self._clear_inference_state(body)
        elif isinstance(node, HirRaise):
            if node.expr:
                self._clear_inference_state(node.expr)
        elif isinstance(node, HirFunction):
            self._clear_inference_state(node.body)
        elif isinstance(node, HirBinOp):
            self._clear_inference_state(node.left)
            self._clear_inference_state(node.right)
        elif isinstance(node, HirUnaryOp):
            self._clear_inference_state(node.operand)
        elif isinstance(node, HirAttr):
            self._clear_inference_state(node.obj)
        elif isinstance(node, HirSubscript):
            self._clear_inference_state(node.obj)
            self._clear_inference_state(node.index)
        elif isinstance(node, HirSlice):
            if node.start:
                self._clear_inference_state(node.start)
            if node.stop:
                self._clear_inference_state(node.stop)
            if node.step:
                self._clear_inference_state(node.step)
        elif isinstance(node, HirArrayConsExpr):
            self._clear_inference_state(node.elements)
        elif isinstance(node, HirVariantConsExpr):
            self._clear_inference_state(node.value)
        elif isinstance(node, HirNewExpr):
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
        elif isinstance(node, HirTernary):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.true_val)
            self._clear_inference_state(node.false_val)
        elif isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
            self._clear_inference_state(node.elements)
        elif isinstance(node, HirDictLiteral):
            for key, value in node.entries:
                self._clear_inference_state(key)
                self._clear_inference_state(value)

    def _resolve_module_attr_call(self, expr: HirCall) -> bool:
        if not isinstance(expr.callee, HirAttr):
            return False
        obj = expr.callee.obj
        if not isinstance(obj, HirNameRef) or not isinstance(obj.resolved_def, HirModule):
            return False
        target = lookup_module_decl(obj.resolved_def, expr.callee.name)
        if not isinstance(target, HirFunction):
            raise self._type_error_cls(f"Undefined function: {obj.name}.{expr.callee.name}")

        selected = self._resolve_module_function_call(obj.resolved_def, expr, target)
        expr.resolved_func = selected
        expr.resolved_type = self._resolve_type(selected.return_type) if selected.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        self._check_call_kwargs(selected, expr)
        return True

    def _resolve_module_function_call(self, module, expr: HirCall, fallback: HirFunction) -> HirFunction:
        scope = getattr(module, 'scope', None)
        if scope is None:
            return fallback
        overloads = scope.lookup_overloads(expr.callee.name)
        if overloads is None:
            return fallback
        return resolve_call_overload(
            overloads,
            f"{module.name}.{expr.callee.name}",
            expr,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            error_type=self._type_error_cls,
        )

    def _sequence_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._sequence_protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        len_method = self._resolve_method_by_call(cls, "__len__", HirCall(callee=HirNameRef(name="__len__"), args=[]))
        getitem_call = HirCall(
            callee=HirNameRef(name="__getitem__"),
            args=[HirLiteral(value=0, kind="int")],
        )
        getitem_call.args[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        getitem = self._resolve_method_by_call(cls, "__getitem__", getitem_call)
        if len_method is None or getitem is None:
            return None
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), self._resolve_type(len_method.return_type))
        return len_method, getitem

    def _resolve_sequence_getitem(self, obj_type: HirType, expr: HirSubscript) -> HirFunction | None:
        owner_type = self._sequence_protocol_owner_type(obj_type)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), expr.index.resolved_type)
        call = HirCall(callee=HirNameRef(name="__getitem__"), args=[expr.index])
        return self._resolve_method_by_call(cls, "__getitem__", call)

    def _sequence_protocol_owner_type(self, typ: HirType) -> HirType | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            typ = self._resolve_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._classes:
            return typ
        return None

    def _iterator_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._sequence_protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        iter_method = self._resolve_method_by_call(cls, "__iter__", HirCall(callee=HirNameRef(name="__iter__"), args=[]))
        next_method = self._resolve_method_by_call(cls, "__next__", HirCall(callee=HirNameRef(name="__next__"), args=[]))
        if iter_method is None or next_method is None:
            return None
        iter_return = self._resolve_type(iter_method.return_type) if iter_method.return_type else None
        if iter_return is None:
            raise self._type_error_cls(f"{cls.name}.__iter__ must return an iterator value")
        return iter_method, next_method

    def _resolve_method_by_call(self, cls: HirClass, method_name: str, call: HirCall) -> HirFunction | None:
        overloads = lookup_method_overloads(cls, method_name, self._classes)
        if overloads:
            return resolve_call_overload(
                overloads,
                f"{cls.name}.{method_name}",
                call,
                resolve_type=self._resolve_type,
                check_assignable=self._check_assignable,
                skip_self=True,
                error_type=self._type_error_cls,
            )
        return getattr(cls, '_method_defs', {}).get(method_name)

    def _check_call_kwargs(self, func: HirFunction, call: HirCall):
        if not call.kwargs:
            return
        params = {p.name: p for p in self._callable_params(func) if not p.is_args and not p.is_kwargs}
        for name, value in call.kwargs.items():
            param = params.get(name)
            if param is None:
                raise self._type_error_cls(f"Unknown keyword argument {name} for {func.name}")
            if param.type_annotation and value.resolved_type:
                param_type = self._resolve_type(param.type_annotation)
                coerced = self._coerce_argument_expr(value, param_type)
                call.kwargs[name] = coerced
                self._check_assignable(param_type, coerced.resolved_type)

    def _coerce_call_args(self, call: HirCall, func: HirFunction, *, skip_self: bool = False):
        param_offset = 1 if skip_self and func.params and func.params[0].name == 'self' else 0
        params = [p for p in self._callable_params(func, param_offset=param_offset) if not p.is_args and not p.is_kwargs]
        for index, (param, arg) in enumerate(zip(params, call.args)):
            if param.type_annotation and arg.resolved_type:
                param_type = self._resolve_type(param.type_annotation)
                call.args[index] = self._coerce_argument_expr(arg, param_type)

    def _complete_and_coerce_call_args(self, call: HirCall, func: HirFunction, *, skip_self: bool = False):
        param_offset = 1 if skip_self and func.params and func.params[0].name == 'self' else 0
        params = [p for p in self._callable_params(func, param_offset=param_offset) if not p.is_args and not p.is_kwargs]
        generic_params = func.generic_params
        if len(call.args) > len(params):
            return

        completed: list[HirExpression] = []
        used_kwargs: set[str] = set()
        for index, arg in enumerate(call.args):
            param = params[index]
            if param.name in call.kwargs:
                raise self._type_error_cls(f"Argument {param.name} passed both positionally and by keyword")
            completed.append(self._coerce_argument_for_param(arg, param, generic_params=generic_params))

        for param in params[len(call.args):]:
            if param.name in call.kwargs:
                completed.append(self._coerce_argument_for_param(call.kwargs[param.name], param, generic_params=generic_params))
                used_kwargs.add(param.name)
            elif param.default is not None:
                completed.append(self._coerce_argument_for_param(param.default, param, generic_params=generic_params))
            else:
                break

        unexpected = set(call.kwargs) - used_kwargs
        if unexpected:
            name = sorted(unexpected)[0]
            if name not in {param.name for param in params}:
                raise self._type_error_cls(f"Unknown keyword argument {name} for {func.name}")

        call.args = completed
        call.kwargs = {}

    def _callable_params(self, func: HirFunction, *, param_offset: int = 0) -> list[HirParam]:
        params = func.params[param_offset:]
        captured_names = [captured.name for captured in getattr(func, "captured_vars", [])]
        strip_count = 0
        while (
            strip_count < len(params)
            and strip_count < len(captured_names)
            and params[-1 - strip_count].name == captured_names[-1 - strip_count]
        ):
            strip_count += 1
        if strip_count:
            return params[:-strip_count]
        return params

    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        if param.type_annotation and arg.resolved_type:
            param_type = self._resolve_type(param.type_annotation)
            generic_params = generic_params if generic_params is not None else self._current_generic_params
            if isinstance(param_type, HirUnresolvedType) and any(generic.name == param_type.name for generic in generic_params):
                return arg
            arg = self._coerce_argument_expr(arg, param_type)
            self._check_assignable(param_type, arg.resolved_type)
        return arg

    def _coerce_argument_expr(self, expr: HirExpression, expected_type: HirType) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if isinstance(expected_type, HirCrefType):
            return self._bind_cref_argument(expr, expected_type)
        expr = self._coerce_cref_rvalue(expr, expected_type)
        if self._is_variant_target(expected_type) and not isinstance(expr, HirVariantConsExpr):
            return self._box_variant_expr(expected_type, expr)
        return expr

    def _infer_generic_args(self, func: HirFunction, args: list) -> dict[str, HirType] | None:
        """Infer concrete types for generic params from call arguments."""
        if len(func.generic_params) == 0:
            return None
        type_args = {}
        for i, gp in enumerate(func.generic_params):
            if i < len(args):
                arg = args[i]
                if isinstance(arg, HirLiteral):
                    k = arg.kind
                    if k == 'int':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.INT64)
                    elif k == 'float':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
                    elif k == 'bool':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    elif k == 'str':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(arg, HirNameRef) and arg.resolved_def:
                    if isinstance(arg.resolved_def, HirVarDecl) and arg.resolved_def.resolved_type:
                        type_args[gp.name] = arg.resolved_def.resolved_type
        return type_args if len(type_args) == len(func.generic_params) else None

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
        instance._monomorphized = True
        return instance

    def _substitute_type_args(self, typ: HirType, type_args: dict[str, HirType]) -> HirType:
        typ = copy.deepcopy(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType, HirConstType, HirListType, HirSetType)):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._substitute_type_args(typ.key, type_args)
            typ.value = self._substitute_type_args(typ.value, type_args)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self._substitute_type_args(element, type_args) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._substitute_type_args(member, type_args) for member in typ.members]
            return typ
        return typ
