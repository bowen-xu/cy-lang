"""Call-expression inference helpers."""

import copy
from dataclasses import field

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.class_layout import class_linearization, is_interface_only_class
from cyc.hir.decorators import decorators_mark_const_method, decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAssociatedTypeDecl,
    HirAssociatedTypeRef,
    HirAttr,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFuncType,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirGlobal,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNonlocal,
    HirPass,
    HirPrimitiveType,
    HirProtocol,
    HirRaise,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirScope,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeExpr,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads, resolve_call_overload

BUILTIN_CALL_NAMES = {"range", "len", "enumerate", "iter", "alloc", "dealloc"}


class CallExpressionInferenceMixin:
    """Infer function, method, constructor, and pointer-load call expressions."""

    def _infer_call_expr(self, expr: HirCall) -> None:
        alias_constructor_class = self._type_alias_call_constructor_class(expr)
        if alias_constructor_class is not None:
            for arg in expr.args:
                self._infer_expr(arg)
            for arg in expr.kwargs.values():
                self._infer_expr(arg)
            for arg in expr.kw_unpack_args:
                self._infer_expr(arg)
            self._expand_star_call_args(expr)
            self._expand_kw_star_call_args(expr)
            expr._type_alias_constructor_class = alias_constructor_class
            expr.callee.resolved_def = alias_constructor_class
            self._infer_constructor_call_expr(expr, alias_constructor_class)
            return

        if isinstance(expr.callee, HirAttr):
            self._infer_expr(expr.callee.obj)
        else:
            self._infer_expr(expr.callee)
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)
        for arg in expr.kw_unpack_args:
            self._infer_expr(arg)
        self._expand_star_call_args(expr)
        self._expand_kw_star_call_args(expr)

        if self._infer_nullary_ref_load(expr):
            return

        imported_class = self._class_name_call_target(expr)
        if imported_class is not None:
            if imported_class.generic_params:
                imported_class = self._generic_class_instance_for_type(
                    HirGenericClassType(name=imported_class.name, type_args=[]),
                    target=imported_class,
                )
                expr.callee.resolved_def = imported_class
            self._infer_constructor_call_expr(expr, imported_class)
            return

        interface_type_object_cases = self._interface_type_object_constructor_cases(expr)
        if interface_type_object_cases:
            expr._interface_type_object_constructor_cases = interface_type_object_cases
            expr.resolved_type = interface_type_object_cases[0]["result_variant_type"]
            return
        type_object_class = self._type_object_expr_constructor_class(expr.callee)
        if type_object_class is not None:
            if type_object_class.generic_params:
                type_object_class = self._generic_class_instance_for_type(
                    HirGenericClassType(name=type_object_class.name, type_args=[]),
                    target=type_object_class,
                )
            expr._type_object_constructor_class = type_object_class
            self._infer_constructor_call_expr(expr, type_object_class)
            return

        variant_type_object_cases = self._variant_type_object_constructor_cases(expr)
        if variant_type_object_cases:
            expr._variant_type_object_constructor_cases = variant_type_object_cases
            expr.resolved_type = variant_type_object_cases[0]["result_variant_type"]
            return

        if self._infer_type_object_zero_call(expr):
            return

        if isinstance(expr.callee, HirAttr):
            self._infer_attr_call_expr(expr)
        elif isinstance(expr.callee, HirNameRef):
            self._infer_name_call_expr(expr)

        if expr.resolved_type is None and self._infer_builtin_exception_constructor_call(expr):
            return

        if expr.resolved_type is None:
            callee_type = self._resolve_type(getattr(expr.callee, "resolved_type", None))
            if isinstance(callee_type, HirFuncType):
                self._infer_function_value_call_expr(expr, callee_type)

        if expr.resolved_type is None:
            self._raise_unresolved_call(expr)

    def _raise_unresolved_call(self, expr: HirCall) -> None:
        if isinstance(expr.callee, HirAttr):
            receiver_type = self._resolve_type(getattr(expr.callee.obj, "resolved_type", None))
            if isinstance(receiver_type, HirVrefType):
                raise self._type_error_cls(f"{self._call_type_display(receiver_type)} has no method {expr.callee.name}")
            if isinstance(receiver_type, HirRefType):
                receiver_type = self._resolve_type(receiver_type.inner)
            if isinstance(receiver_type, HirUnresolvedType):
                raise self._type_error_cls(f"{receiver_type.name} has no method {expr.callee.name}")
            raise self._type_error_cls(f"{self._call_type_display(receiver_type)} has no method {expr.callee.name}")
        callee_type = self._resolve_type(getattr(expr.callee, "resolved_type", None))
        if callee_type is not None:
            raise self._type_error_cls(f"{self._call_type_display(callee_type)} is not callable")
        raise self._type_error_cls("unresolved call expression")

    def _infer_builtin_exception_constructor_call(self, expr: HirCall) -> bool:
        if not isinstance(expr.callee, HirNameRef) or expr.callee.name not in BUILTIN_EXCEPTIONS:
            return False
        if not getattr(self, "_allow_builtin_exception_constructor_call", False):
            raise self._type_error_cls("built-in exception constructor calls are only valid in raise statements")
        if expr.kwargs:
            raise self._type_error_cls("built-in exception messages must be positional")
        if len(expr.args) > 1:
            raise self._type_error_cls("built-in exception constructor accepts at most one message")
        if expr.args:
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.STR),
                expr.args[0].resolved_type,
            )
        expr.resolved_type = HirUnresolvedType(name=expr.callee.name)
        return True

    def _call_type_display(self, typ: HirType | None) -> str:
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirRefType):
            return f"ref[{self._call_type_display(typ.inner)}]"
        if isinstance(typ, HirCrefType):
            return f"cref[{self._call_type_display(typ.inner)}]"
        if isinstance(typ, HirVrefType):
            return f"vref[{self._call_type_display(typ.inner)}]"
        if isinstance(typ, HirTypeObjectType):
            return f"type[{self._call_type_display(typ.inner)}]"
        return repr(typ)

    def _type_alias_call_constructor_class(self, expr: HirCall) -> HirClass | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        alias_decl = None
        target = getattr(expr.callee, "resolved_def", None)
        if isinstance(target, HirTypeAlias):
            alias_decl = target
        elif isinstance(target, HirVarDecl):
            alias = getattr(target, "_type_alias", None)
            if isinstance(alias, HirTypeAlias):
                alias_decl = alias
        if alias_decl is None:
            return None
        declared_type = getattr(alias_decl, "_declared_target_type", alias_decl.target_type)
        template = getattr(alias_decl, "_generic_class_template", None)
        if isinstance(declared_type, HirGenericClassType) and isinstance(template, HirClass):
            return self._generic_class_instance_for_type(copy.deepcopy(declared_type), target=template)
        target_type = alias_decl.target_type
        resolved = self._resolve_type(target_type)
        if isinstance(resolved, HirUnresolvedType):
            return self._classes.get(resolved.name)
        return None

    def _class_name_call_target(self, expr: HirCall) -> HirClass | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        target = getattr(expr.callee, "resolved_def", None)
        if isinstance(target, HirClass):
            return target
        if isinstance(target, HirVarDecl) and isinstance(getattr(target, "_class_alias", None), HirClass):
            target = target._class_alias
            expr.callee.resolved_def = target
            return target
        return None

    def _expand_star_call_args(self, expr: HirCall) -> None:
        if not any(isinstance(arg, HirStarArg) for arg in expr.args):
            return
        expanded: list[HirExpression] = []
        unpack_temps: list[HirVarDecl] = []
        for arg in expr.args:
            if not isinstance(arg, HirStarArg):
                expanded.append(arg)
                continue
            tuple_type = self._resolve_type(getattr(arg.value, "resolved_type", None))
            if not isinstance(tuple_type, HirTupleType):
                raise self._type_error_cls("call argument unpacking with * requires a tuple value")
            if isinstance(arg.value, HirTupleLiteral):
                expanded.extend(arg.value.elements)
                continue
            if isinstance(arg.value, HirNameRef):
                for index in range(len(tuple_type.elements)):
                    item = HirSubscript(
                        obj=copy.deepcopy(arg.value),
                        index=HirLiteral(value=index, kind="int"),
                    )
                    item.scope = getattr(arg.value, "scope", None)
                    self._infer_expr(item)
                    expanded.append(item)
                continue
            temp = self._make_call_unpack_temp(arg.value, tuple_type)
            unpack_temps.append(temp)
            for index in range(len(tuple_type.elements)):
                item = HirSubscript(
                    obj=HirNameRef(name=temp.name, resolved_def=temp),
                    index=HirLiteral(value=index, kind="int"),
                )
                item.scope = getattr(arg.value, "scope", None)
                self._infer_expr(item)
                expanded.append(item)
        expr.args = expanded
        if unpack_temps:
            expr._unpack_temps = [*getattr(expr, "_unpack_temps", []), *unpack_temps]

    def _make_call_unpack_temp(self, value: HirExpression, tuple_type: HirTupleType) -> HirVarDecl:
        counter = getattr(self, "_unpack_temp_counter", 0)
        self._unpack_temp_counter = counter + 1
        name = f"__cy_unpack_tmp_{counter}"
        temp = HirVarDecl(
            name=name,
            type_annotation=copy.deepcopy(tuple_type),
            initializer=value,
        )
        temp.resolved_type = copy.deepcopy(tuple_type)
        temp.scope = getattr(value, "scope", None)
        temp._synthetic_call_unpack_temp = True
        temp._hidden = True
        self._assigned.add(name)
        return temp

    def _expand_kw_star_call_args(self, expr: HirCall) -> None:
        if not expr.kw_unpack_args:
            return
        pending: list[HirKwStarArg] = []
        for unpack in expr.kw_unpack_args:
            source = unpack.value
            literal = self._static_keyword_unpack_literal(source)
            if literal is None:
                pending.append(unpack)
                continue
            for key_expr, value_expr in literal.entries:
                if not isinstance(key_expr, HirLiteral) or key_expr.kind != "str":
                    raise self._type_error_cls("call keyword unpacking with ** requires string literal keys")
                if key_expr.value in expr.kwargs:
                    raise self._type_error_cls(f"Keyword argument {key_expr.value} passed multiple times")
                self._infer_expr(value_expr)
                expr.kwargs[key_expr.value] = value_expr
        expr.kw_unpack_args = pending

    def _expand_runtime_kw_star_call_args_for_function(
        self,
        expr: HirCall,
        target: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        if not expr.kw_unpack_args:
            return
        params = target.params[1:] if skip_self and target.params and target.params[0].name == "self" else target.params
        positional_params = [param for param in params if not param.is_args and not param.is_kwargs]
        assigned = {param.name for param in positional_params[:len(expr.args)]}
        kwarg_template = next((param for param in params if param.is_kwargs), None)
        for unpack in expr.kw_unpack_args:
            source = unpack.value
            literal = self._static_keyword_unpack_literal(source)
            if literal is not None:
                for key_expr, value_expr in literal.entries:
                    if not isinstance(key_expr, HirLiteral) or key_expr.kind != "str":
                        raise self._type_error_cls("call keyword unpacking with ** requires string literal keys")
                    if key_expr.value in expr.kwargs:
                        raise self._type_error_cls(f"Keyword argument {key_expr.value} passed multiple times")
                    self._infer_expr(value_expr)
                    expr.kwargs[key_expr.value] = value_expr
                continue
            source_type = self._resolve_type(getattr(source, "resolved_type", None))
            if not (
                isinstance(source_type, HirDictType)
                and isinstance(self._resolve_type(source_type.key), HirPrimitiveType)
                and self._resolve_type(source_type.key).kind == PrimitiveKind.STR
            ):
                raise self._type_error_cls("call keyword unpacking with ** currently requires a dict literal, a name bound to a dict literal, or a dict[str, T] value for a statically known callee")
            for param in positional_params:
                if param.name in assigned or param.name in expr.kwargs:
                    continue
                if param.default is not None:
                    continue
                item = HirSubscript(
                    obj=copy.deepcopy(source),
                    index=HirLiteral(value=param.name, kind="str"),
                )
                item.scope = getattr(source, "scope", None)
                self._infer_expr(item)
                expr.kwargs[param.name] = item
            if kwarg_template is not None:
                if kwarg_template.type_annotation is None:
                    raise self._type_error_cls(f"**{kwarg_template.name} requires a value type annotation")
                value_type = self._resolve_type(kwarg_template.type_annotation)
                self._check_assignable(value_type, source_type.value)
                runtime_sources = getattr(expr, "_runtime_kwarg_sources", [])
                if runtime_sources:
                    raise self._type_error_cls("runtime **dict unpacking into **kwargs currently supports one runtime dict source")
                expr._runtime_kwarg_sources = [source]
        expr.kw_unpack_args = []

    def _runtime_kw_unpack_overload_target(self, expr: HirCall, overloads, display_name: str) -> HirFunction | None:
        if not expr.kw_unpack_args or overloads is None:
            return None
        funcs = list(getattr(overloads, "funcs", []) or [])
        if len(funcs) == 1:
            return funcs[0]
        if len(funcs) > 1:
            raise self._type_error_cls(
                f"runtime **dict unpacking for {display_name} requires a single overload candidate"
            )
        return None

    def _runtime_kw_unpack_name_call_target(self, expr: HirCall, fallback: HirFunction) -> HirFunction:
        if not expr.kw_unpack_args or not isinstance(expr.callee, HirNameRef):
            return fallback
        scope = getattr(expr, "scope", None) or getattr(expr.callee, "scope", None)
        overloads = scope.lookup_overloads(expr.callee.name) if scope is not None else None
        return self._runtime_kw_unpack_overload_target(expr, overloads, expr.callee.name) or fallback

    def _static_keyword_unpack_literal(self, source: HirExpression) -> HirDictLiteral | None:
        if isinstance(source, HirDictLiteral):
            return source
        if isinstance(source, HirNameRef) and isinstance(source.resolved_def, HirVarDecl):
            initializer = source.resolved_def.initializer
            if isinstance(initializer, HirDictLiteral):
                return initializer
        return None

    def _infer_nullary_ref_load(self, expr: HirCall) -> bool:
        if expr.args or expr.kwargs:
            return False
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        expr.resolved_type = callee_type.inner
        if isinstance(callee_type, HirCrefType):
            expr._readonly = True
        return True

    def _infer_type_object_zero_call(self, expr: HirCall) -> bool:
        callee_type = self._resolve_type(getattr(expr.callee, "resolved_type", None))
        if not isinstance(callee_type, HirTypeObjectType):
            return False
        if expr.args or expr.kwargs:
            raise self._type_error_cls("type object zero/default construction does not accept arguments")
        expr._type_object_zero_call = True
        expr.resolved_type = self._resolve_type(callee_type.inner)
        return True

    def _infer_attr_call_expr(self, expr: HirCall) -> None:
        if self._resolve_module_attr_call(expr):
            return
        if self._infer_builtin_attr_call(expr):
            return
        if self._infer_interface_type_object_staticmethod_call(expr):
            return
        if self._infer_class_staticmethod_call(expr):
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
            expr.resolved_type = (
                self._resolve_type(first_method.return_type)
                if first_method.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            return

        if isinstance(obj_type, (HirUnresolvedType, HirVrefType, HirRefType)):
            self._infer_class_method_call(expr, obj_type)
            if expr.resolved_type is not None:
                return
            if self._infer_callable_attr_value_call_expr(expr, obj_type):
                return

    def _infer_callable_attr_value_call_expr(self, expr: HirCall, obj_type: HirType) -> bool:
        owner_type = obj_type.inner if isinstance(obj_type, (HirRefType, HirCrefType)) else obj_type
        owner_type = self._resolve_type(owner_type)
        if not isinstance(owner_type, HirUnresolvedType):
            return False
        field_type = self._class_field_types_for_attr_object(owner_type).get(expr.callee.name)
        field_type = self._resolve_type(field_type)
        if not isinstance(field_type, HirFuncType):
            return False
        self._infer_attr_expr(expr.callee)
        self._infer_function_value_call_expr(expr, field_type)
        return True

    def _infer_class_method_call(self, expr: HirCall, obj_type: HirType) -> None:
        method_owner_type = obj_type.inner if isinstance(obj_type, (HirVrefType, HirRefType)) else obj_type
        if isinstance(obj_type, HirVrefType) and self._is_protocol_type(method_owner_type):
            self._infer_protocol_vref_method_call(expr, method_owner_type)
            return
        if isinstance(obj_type, HirVrefType) and self._is_class_interface_type(method_owner_type):
            if self._infer_class_vref_method_call(expr, method_owner_type):
                return
        cls = self._classes.get(method_owner_type.name) if isinstance(method_owner_type, HirUnresolvedType) else None
        if cls is None:
            return

        const_receiver = (
            getattr(expr, "_cref_method_receiver", None) is not None
            or self._is_readonly_expr(expr.callee.obj)
        )
        method_overloads = lookup_method_overloads(
            cls,
            expr.callee.name,
            self._classes,
            predicate=(
                lambda func: (
                    decorators_mark_const_method(getattr(func, "decorator_calls", []))
                    or decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
                )
            ) if const_receiver else None,
        )
        runtime_kw_target = self._runtime_kw_unpack_overload_target(
            expr,
            method_overloads,
            f"{method_owner_type.name}.{expr.callee.name}",
        )
        if runtime_kw_target is not None:
            self._expand_runtime_kw_star_call_args_for_function(
                expr,
                runtime_kw_target,
                skip_self=self._method_binds_receiver(runtime_kw_target),
            )
        method = None
        if method_overloads:
            method = resolve_call_overload(
                method_overloads,
                f"{method_owner_type.name}.{expr.callee.name}",
                expr,
                resolve_type=self._resolve_type,
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                skip_self=True,
                error_type=self._type_error_cls,
            )
        if method is None:
            method = getattr(cls, "_method_defs", {}).get(expr.callee.name)
        if method is None:
            return
        if isinstance(obj_type, HirVrefType) and (
            not getattr(method, "is_interface_abi", False)
            or decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
        ):
            raise self._type_error_cls(
                f"vref[{method_owner_type.name}] has no instance interface method {expr.callee.name}"
            )
        if (
            not isinstance(obj_type, HirVrefType)
            and getattr(method, "is_interface_abi", False)
            and getattr(method, "is_ellipsis_body", False)
        ):
            owner_name = getattr(method, "_owner_class_name", None) or method_owner_type.name
            raise self._type_error_cls(
                f"Interface method {owner_name}.{expr.callee.name} is signature-only and has no direct implementation"
            )
        binds_receiver = self._method_binds_receiver(method)
        if expr.kw_unpack_args:
            self._expand_runtime_kw_star_call_args_for_function(expr, method, skip_self=binds_receiver)

        if (
            const_receiver
            and binds_receiver
            and not decorators_mark_const_method(getattr(method, "decorator_calls", []))
        ):
            raise self._type_error_cls("Cannot call non-const method through cref")
        method = self._monomorphize_generic_method_call(method, expr, cls, skip_self=binds_receiver)
        if self._function_has_varargs(method, skip_self=binds_receiver):
            method = self._monomorphize_varargs(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_kwargs(method, skip_self=binds_receiver):
            method = self._monomorphize_kwargs(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls, call_expr=expr) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_class_constraint_params(method, skip_self=binds_receiver):
            method = self._monomorphize_class_constraint_params(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_duck_params(method, skip_self=binds_receiver):
            method = self._monomorphize_duck_params(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_union_params(method, skip_self=binds_receiver):
            method = self._monomorphize_union_params(method, expr.args, expr.kwargs, skip_self=binds_receiver, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        expr.resolved_func = method
        is_interface_call = getattr(method, "is_interface_abi", False)
        self._complete_and_coerce_call_args(
            expr,
            method,
            skip_self=binds_receiver,
            closed_interface=is_interface_call,
        )
        if is_interface_call:
            self._check_interface_call_args_closed_abi(expr, method, skip_self=binds_receiver)
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(
            method,
            allow_self_method=self._destructor_call_uses_self_receiver(expr, method),
            allow_self_field_method=self._destructor_call_uses_self_field_receiver(expr, method),
            allow_local_constructor_method=self._destructor_call_uses_local_constructor_receiver(expr, method),
        )

    def _method_binds_receiver(self, method: HirFunction | None) -> bool:
        return method is not None and not decorators_mark_staticmethod(getattr(method, "decorator_calls", []))

    def _infer_class_staticmethod_call(self, expr: HirCall) -> bool:
        cls = self._class_staticmethod_owner(expr.callee.obj)
        if cls is None:
            return False
        method_overloads = lookup_method_overloads(
            cls,
            expr.callee.name,
            self._classes,
            predicate=lambda func: (
                decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
                and not getattr(func, "is_ellipsis_body", False)
            ),
        )
        if method_overloads is None:
            method = getattr(cls, "_method_defs", {}).get(expr.callee.name)
            if (
                method is None
                or not decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
                or getattr(method, "is_ellipsis_body", False)
            ):
                raise self._type_error_cls(
                    f"{cls.name}.{expr.callee.name} is not a staticmethod"
                )
        else:
            runtime_kw_target = self._runtime_kw_unpack_overload_target(
                expr,
                method_overloads,
                f"{cls.name}.{expr.callee.name}",
            )
            if runtime_kw_target is not None:
                self._expand_runtime_kw_star_call_args_for_function(expr, runtime_kw_target)
            method = resolve_call_overload(
                method_overloads,
                f"{cls.name}.{expr.callee.name}",
                expr,
                resolve_type=self._resolve_type,
                check_assignable=self._check_explicit_numeric_conversion_assignable,
                error_type=self._type_error_cls,
            )
        if expr.kw_unpack_args:
            self._expand_runtime_kw_star_call_args_for_function(expr, method)

        method = self._monomorphize_generic_method_call(method, expr, cls)
        if self._function_has_varargs(method):
            method = self._monomorphize_varargs(method, expr.args, expr.kwargs, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_kwargs(method):
            method = self._monomorphize_kwargs(method, expr.args, expr.kwargs, owner_class=cls, call_expr=expr) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_duck_params(method):
            method = self._monomorphize_duck_params(method, expr.args, expr.kwargs, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        if self._function_has_union_params(method):
            method = self._monomorphize_union_params(method, expr.args, expr.kwargs, owner_class=cls) or method
            self._infer_function_with_owner_class(method, cls)
        expr.resolved_func = method
        expr._class_staticmethod_call = True
        is_interface_call = getattr(method, "is_interface_abi", False)
        self._complete_and_coerce_call_args(expr, method, closed_interface=is_interface_call)
        if is_interface_call:
            self._check_interface_call_args_closed_abi(expr, method)
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)
        return True

    def _infer_interface_type_object_staticmethod_call(self, expr: HirCall) -> bool:
        obj_type = self._resolve_type(getattr(expr.callee.obj, "resolved_type", None))
        if not isinstance(obj_type, HirTypeObjectType):
            return False
        if isinstance(expr.callee.obj, HirNameRef):
            resolved = getattr(expr.callee.obj, "resolved_def", None)
            if isinstance(resolved, (HirClass, HirProtocol)):
                return False
            if isinstance(getattr(resolved, "_class_alias", None), HirClass):
                return False
        target_type = self._resolve_type(obj_type.inner)
        target_name = self._class_interface_type_name(target_type)
        witness_classes = self._type_object_static_witness_class_bindings()
        target_cls = witness_classes.get(target_name) if target_name is not None else None
        if target_cls is None or not self._class_type_object_needs_witness_table(target_cls):
            return False

        original_classes = self._classes
        self._classes = witness_classes
        try:
            requirement = self._select_interface_type_object_static_requirement(expr, target_type, target_cls)
            if requirement is None:
                return False

            cases: list[tuple[HirType, HirFunction]] = []
            return_type = self._resolve_type(requirement.return_type) if requirement.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            expected_type_object = HirTypeObjectType(inner=target_type)
            for class_name, actual_cls in sorted(witness_classes.items()):
                actual_type = HirUnresolvedType(name=class_name)
                try:
                    self._check_assignable(expected_type_object, HirTypeObjectType(inner=actual_type))
                except Exception:
                    continue
                actual_method = self._class_concrete_method_for_requirement(actual_cls, requirement)
                if actual_method is None:
                    continue
                cases.append((actual_type, actual_method))
        finally:
            self._classes = original_classes

        if not cases:
            raise self._type_error_cls(f"type[{target_name}] has no runtime static method cases for {expr.callee.name}")
        expr._type_object_static_method_cases = cases
        expr._type_object_static_requirement = requirement
        expr._type_object_static_target_name = target_name
        expr.resolved_type = return_type
        return True

    def _type_object_static_witness_class_bindings(self) -> dict[str, HirClass]:
        bindings = dict(getattr(self, "_classes", {}))
        for module in self._type_object_static_witness_modules():
            for decl in getattr(module, "declarations", []) or []:
                if isinstance(decl, HirClass):
                    bindings.setdefault(decl.name, decl)
        return bindings

    def _type_object_static_witness_modules(self) -> list[HirModule]:
        root = getattr(self, "_module", None)
        if root is None:
            return []
        modules: list[HirModule] = []
        seen: set[int] = set()

        def add(module: HirModule) -> None:
            if id(module) in seen:
                return
            seen.add(id(module))
            modules.append(module)

        for decl in list(getattr(root, "body", []) or []) + list(getattr(root, "declarations", []) or []):
            if isinstance(decl, HirModule):
                add(decl)
            for namespace in getattr(decl, "_resolved_modules", []) or []:
                if isinstance(namespace, HirModule):
                    add(namespace)
            for import_info in getattr(decl, "_resolved_imports", []) or []:
                imported = getattr(import_info, "imported_module", None)
                if isinstance(imported, HirModule):
                    add(imported)
        return modules

    def _select_interface_type_object_static_requirement(
        self,
        expr: HirCall,
        target_type: HirType,
        target_cls: HirClass,
    ) -> HirFunction | None:
        if getattr(target_cls, "_is_hard_protocol", False):
            requirements = self._class_hard_requirement_methods_for_type(target_type)
        else:
            requirements = [
                method for method in self._class_static_interface_methods_for_type(target_type)
                if getattr(method, "is_ellipsis_body", False)
            ]
        requirements = [
            method for method in requirements
            if (
                (method.source_name or method.name) == expr.callee.name
                and decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
            )
        ]
        last_error = None
        for candidate in reversed(requirements):
            fake_call = HirCall(
                callee=HirNameRef(name=expr.callee.name),
                args=list(expr.args),
                kwargs=dict(expr.kwargs),
            )
            try:
                self._complete_and_coerce_call_args(fake_call, candidate, closed_interface=True)
                self._check_interface_call_args_closed_abi(fake_call, candidate)
                self._check_call_kwargs(candidate, fake_call)
            except Exception as exc:
                last_error = exc
                continue
            return candidate
        if last_error is not None:
            raise last_error
        return None

    def _class_static_interface_methods_for_type(self, interface_type: HirType) -> list[HirFunction]:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        if cls is None:
            return []
        self._infer_class(cls)
        bindings = self._class_interface_runtime_bindings(interface_type)
        interface_key = self._protocol_runtime_key(interface_type)
        methods: list[HirFunction] = []
        index_by_key: dict[tuple, int] = {}
        for current in class_linearization(cls, self._classes):
            for member in getattr(current, "members", []):
                if (
                    isinstance(member, HirFunction)
                    and getattr(member, "is_interface_abi", False)
                    and decorators_mark_staticmethod(getattr(member, "decorator_calls", []))
                ):
                    method = self._class_runtime_interface_method(member, bindings, interface_key)
                    key = self._class_requirement_key(method)
                    if key in index_by_key:
                        methods[index_by_key[key]] = method
                    else:
                        index_by_key[key] = len(methods)
                        methods.append(method)
        return methods

    def _monomorphize_generic_method_call(
        self,
        method: HirFunction,
        expr: HirCall,
        cls: HirClass,
        *,
        skip_self: bool = False,
    ) -> HirFunction:
        if not method.generic_params:
            return method
        type_args = self._infer_generic_args(method, expr.args, expr.kwargs, skip_self=skip_self)
        if not type_args or getattr(method, "_monomorphized", False):
            return method
        mono = self._monomorphize(method, type_args)
        if mono is None:
            return method
        existing = next(
            (item for item in cls.members if isinstance(item, HirFunction) and item.name == mono.name),
            None,
        )
        if existing is not None:
            return existing
        cls.members.append(mono)
        self._infer_function_with_owner_class(mono, cls)
        return mono

    def _class_staticmethod_owner(self, obj: HirExpression) -> HirClass | None:
        if isinstance(obj, HirNameRef):
            target = getattr(obj, "resolved_def", None)
            if isinstance(target, HirClass):
                return target
            if isinstance(target, HirVarDecl):
                alias = getattr(target, "_class_alias", None)
                if isinstance(alias, HirClass):
                    return alias
        obj_type = self._resolve_type(getattr(obj, "resolved_type", None))
        if isinstance(obj_type, HirTypeObjectType):
            inner = self._resolve_type(obj_type.inner)
            if isinstance(inner, HirUnresolvedType):
                return self._classes.get(inner.name)
        return None

    def _infer_protocol_vref_method_call(self, expr: HirCall, protocol_type: HirUnresolvedType) -> None:
        methods = [
            method for method in self._protocol_interface_methods(protocol_type)
            if (method.source_name or method.name) == expr.callee.name
        ]
        method = None
        for candidate in reversed(methods):
            try:
                self._complete_and_coerce_call_args(expr, candidate, skip_self=True, closed_interface=True)
            except Exception:
                continue
            self._check_interface_call_args_closed_abi(expr, candidate, skip_self=True)
            method = candidate
            break
        if method is None:
            return
        expr.resolved_func = method
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)

    def _infer_class_vref_method_call(self, expr: HirCall, interface_type: HirType) -> bool:
        methods = [
            method for method in self._class_interface_methods_for_type(interface_type)
            if (method.source_name or method.name) == expr.callee.name
        ]
        method = None
        for candidate in reversed(methods):
            try:
                self._complete_and_coerce_call_args(expr, candidate, skip_self=True, closed_interface=True)
            except Exception:
                continue
            self._check_interface_call_args_closed_abi(expr, candidate, skip_self=True)
            method = candidate
            break
        if method is None:
            return False
        expr.resolved_func = method
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)
        return True

    def _infer_name_call_expr(self, expr: HirCall) -> None:
        target = expr.callee.resolved_def
        if self._infer_builtin_name_call(expr):
            return
        if (
            isinstance(target, HirVarDecl)
            and getattr(target, "_function_alias", None) is not None
            and not (
                target.type_annotation is not None
                and isinstance(self._resolve_type(target.type_annotation), HirFuncType)
            )
        ):
            target = target._function_alias
        if isinstance(target, HirVarDecl) and getattr(target, "_class_alias", None) is not None:
            target = target._class_alias
            expr.callee.resolved_def = target
        if isinstance(target, HirFunction):
            self._infer_function_call_expr(expr, target)
        elif isinstance(target, HirClass):
            if target.generic_params:
                target = self._generic_class_instance_for_type(
                    HirGenericClassType(name=target.name, type_args=[]),
                    target=target,
                )
                expr.callee.resolved_def = target
            self._infer_constructor_call_expr(expr, target)
        elif isinstance(target, HirVarDecl):
            type_object_class = self._type_object_constructor_class(target)
            if type_object_class is not None:
                expr._type_object_constructor_class = type_object_class
                self._infer_constructor_call_expr(expr, type_object_class)
            elif isinstance(self._resolve_type(target.resolved_type), HirFuncType):
                self._infer_function_value_call_expr(expr, self._resolve_type(target.resolved_type))
        elif (
            target is None
            and expr.callee.name not in BUILTIN_CALL_NAMES
            and expr.callee.name not in BUILTIN_EXCEPTIONS
            and not self._grounding.is_function(expr.callee.name)
        ):
            raise self._type_error_cls(f"Undefined function: {expr.callee.name}")

    def _type_object_constructor_class(self, target: HirVarDecl) -> HirClass | None:
        target_type = self._resolve_type(target.resolved_type)
        return self._type_object_type_constructor_class(target_type)

    def _type_object_expr_constructor_class(self, expr: HirExpression) -> HirClass | None:
        target_type = self._resolve_type(getattr(expr, "resolved_type", None))
        return self._type_object_type_constructor_class(target_type)

    def _type_object_type_constructor_class(self, target_type: HirType | None) -> HirClass | None:
        if not isinstance(target_type, HirTypeObjectType):
            return None
        inner = self._resolve_type(target_type.inner)
        if isinstance(inner, HirUnresolvedType):
            return self._classes.get(inner.name)
        return None

    def _type_object_expr_interface_class(self, expr: HirExpression) -> HirClass | None:
        if isinstance(expr, HirNameRef):
            resolved = getattr(expr, "resolved_def", None)
            if isinstance(resolved, (HirClass, HirProtocol)):
                return None
            if isinstance(getattr(resolved, "_class_alias", None), HirClass):
                return None
        target_type = self._resolve_type(getattr(expr, "resolved_type", None))
        if not isinstance(target_type, HirTypeObjectType):
            return None
        inner = self._resolve_type(target_type.inner)
        if not isinstance(inner, HirUnresolvedType):
            return None
        cls = self._classes.get(inner.name)
        if cls is not None and self._class_type_object_needs_witness_table(cls):
            return cls
        return None

    def _class_type_object_needs_witness_table(self, cls: HirClass) -> bool:
        if getattr(cls, "_is_hard_protocol", False):
            return True
        for member in getattr(cls, "members", []):
            if isinstance(member, HirAssociatedTypeDecl):
                return True
            if isinstance(member, HirFunction) and getattr(member, "is_interface_abi", False):
                return True
        return False

    def _variant_type_object_constructor_cases(self, expr: HirCall) -> list[dict] | None:
        callee_type = self._resolve_type(getattr(expr.callee, "resolved_type", None))
        if not isinstance(callee_type, HirVariantType):
            return None

        result_members: list[HirType] = []
        cases: list[dict] = []
        for type_object_index, member in enumerate(callee_type.members):
            member = self._resolve_type(member)
            target_class = self._type_object_type_constructor_class(member)
            if target_class is None:
                return None
            fake_call = HirCall(
                callee=HirNameRef(name=target_class.name, resolved_def=target_class),
                args=list(expr.args),
                kwargs=dict(expr.kwargs),
            )
            ctor = self._resolve_constructor(target_class, target_class.name, fake_call)
            if ctor:
                self._check_destructor_call_boundary(ctor)
            elif fake_call.args or fake_call.kwargs:
                raise self._type_error_cls(f"{target_class.name} has no __init__ accepting arguments")
            result_type = HirUnresolvedType(name=target_class.name)
            result_members.append(result_type)
            cases.append({
                "type_object_index": type_object_index,
                "class": target_class,
                "ctor": ctor,
                "args": fake_call.args,
                "kwargs": fake_call.kwargs,
            })

        if not cases:
            return None

        result_variant_type = HirVariantType(members=result_members)
        for case, result_type in zip(cases, result_members):
            result_index = self._select_variant_member(result_variant_type, result_type)
            if result_index is None:
                raise self._type_error_cls(f"Cannot construct {result_variant_type} from {result_type}")
            case["result_index"] = result_index
            case["result_variant_type"] = result_variant_type
        return cases

    def _interface_type_object_constructor_cases(self, expr: HirCall) -> list[dict] | None:
        callee_type = self._resolve_type(getattr(expr.callee, "resolved_type", None))
        if not isinstance(callee_type, HirTypeObjectType):
            return None
        if isinstance(expr.callee, HirNameRef):
            resolved = getattr(expr.callee, "resolved_def", None)
            if isinstance(resolved, (HirClass, HirProtocol)):
                return None
            if isinstance(getattr(resolved, "_class_alias", None), HirClass):
                return None
        target_type = self._resolve_type(callee_type.inner)
        target_name = self._class_interface_type_name(target_type)
        if target_name is None:
            return None
        witness_classes = self._type_object_static_witness_class_bindings()
        target_cls = witness_classes.get(target_name)
        if target_cls is None or not self._class_type_object_needs_witness_table(target_cls):
            return None

        original_classes = self._classes
        self._classes = witness_classes
        try:
            expected_type_object = HirTypeObjectType(inner=target_type)
            result_members: list[HirType] = []
            cases: list[dict] = []
            for class_name, actual_cls in sorted(witness_classes.items()):
                if getattr(actual_cls, "_is_hard_protocol", False):
                    continue
                if is_interface_only_class(actual_cls, witness_classes):
                    continue
                actual_type = HirUnresolvedType(name=class_name)
                try:
                    self._check_assignable(expected_type_object, HirTypeObjectType(inner=actual_type))
                except Exception:
                    continue
                fake_call = HirCall(
                    callee=HirNameRef(name=actual_cls.name, resolved_def=actual_cls),
                    args=list(expr.args),
                    kwargs=dict(expr.kwargs),
                )
                ctor = self._resolve_constructor(actual_cls, actual_cls.name, fake_call)
                if ctor:
                    self._check_destructor_call_boundary(ctor)
                elif fake_call.args or fake_call.kwargs:
                    raise self._type_error_cls(f"{actual_cls.name} has no __init__ accepting arguments")
                result_type = HirUnresolvedType(name=actual_cls.name)
                result_members.append(result_type)
                cases.append({
                    "actual_type": actual_type,
                    "class": actual_cls,
                    "ctor": ctor,
                    "args": fake_call.args,
                    "kwargs": fake_call.kwargs,
                })
        finally:
            self._classes = original_classes

        if not cases:
            raise self._type_error_cls(f"type[{target_name}] has no runtime constructor cases")
        expr._interface_type_object_constructor_target_name = target_name

        for case in cases:
            actual_cls = case.get("class")
            if isinstance(actual_cls, HirClass):
                self._classes.setdefault(actual_cls.name, actual_cls)

        result_variant_type = HirVariantType(members=result_members)
        for case, result_type in zip(cases, result_members):
            result_index = self._select_variant_member(result_variant_type, result_type)
            if result_index is None:
                raise self._type_error_cls(f"Cannot construct {result_variant_type} from {result_type}")
            case["result_index"] = result_index
            case["result_variant_type"] = result_variant_type
        return cases

    def _infer_function_value_call_expr(self, expr: HirCall, func_type: HirFuncType) -> None:
        if self._current_function_is_destructor():
            raise self._type_error_cls("__del__ cannot call runtime function values in the current exception ABI")
        if expr.kwargs:
            raise self._type_error_cls("function value calls do not support keyword arguments")
        if len(expr.args) != len(func_type.params):
            raise self._type_error_cls(f"function value expects {len(func_type.params)} arguments, got {len(expr.args)}")
        coerced_args = []
        for arg, param_type in zip(expr.args, func_type.params):
            self._infer_expr(arg)
            runtime_param_type = self._callable_runtime_param_type(param_type)
            arg = self._coerce_argument_expr(arg, runtime_param_type)
            self._check_explicit_numeric_conversion_assignable(runtime_param_type, arg.resolved_type)
            coerced_args.append(arg)
        expr.args = coerced_args
        expr.resolved_type = self._resolve_type(func_type.return_type) if func_type.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _infer_function_call_expr(self, expr: HirCall, target: HirFunction) -> None:
        if not getattr(target, "_local_function", False):
            target = self._runtime_kw_unpack_name_call_target(expr, target)
            self._expand_runtime_kw_star_call_args_for_function(expr, target)
        selected = target if getattr(target, "_local_function", False) else self._resolve_function_call(expr) or target
        self._expand_runtime_kw_star_call_args_for_function(expr, selected)
        if self._function_has_varargs(selected):
            selected = self._monomorphize_varargs(selected, expr.args, expr.kwargs) or selected
            self._infer_function(selected)
        if self._function_has_kwargs(selected):
            selected = self._monomorphize_kwargs(selected, expr.args, expr.kwargs, call_expr=expr) or selected
            self._infer_function(selected)
        if selected.generic_params:
            type_args = self._infer_generic_args(selected, expr.args, expr.kwargs)
            if type_args and not hasattr(selected, "_monomorphized"):
                mono = self._monomorphize(selected, type_args)
                if mono:
                    self._mono_instances.append(mono)
                    selected = mono
        if getattr(selected, "_monomorphized", False):
            self._infer_function(selected)
        if self._function_has_class_constraint_params(selected):
            selected = self._monomorphize_class_constraint_params(selected, expr.args, expr.kwargs) or selected
            self._infer_function(selected)
        if self._function_has_duck_params(selected):
            selected = self._monomorphize_duck_params(selected, expr.args, expr.kwargs) or selected
            self._infer_function(selected)
        if self._function_has_union_params(selected):
            selected = self._monomorphize_union_params(selected, expr.args, expr.kwargs) or selected
            self._infer_function(selected)
        expr.resolved_func = selected
        expr.callee.resolved_def = selected
        is_interface_call = getattr(selected, "is_interface_abi", False)
        self._complete_and_coerce_call_args(expr, selected, closed_interface=is_interface_call)
        if is_interface_call:
            self._check_interface_call_args_closed_abi(expr, selected)
        return_type = self._function_effective_return_type(selected)
        expr.resolved_type = (
            self._resolve_type(return_type)
            if return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(selected)

    def _infer_constructor_call_expr(self, expr: HirCall, target: HirClass) -> None:
        self._ensure_concrete_class(target, "constructor call")
        try:
            ctor = self._resolve_constructor(target, target.name, expr)
        except Exception:
            ctor = None
            if not expr.kw_unpack_args:
                raise
            ctor = self._single_constructor_candidate(target)
        if ctor is not None:
            self._expand_runtime_kw_star_call_args_for_function(expr, ctor, skip_self=True)
            ctor = self._resolve_constructor(target, target.name, expr)
        elif expr.kw_unpack_args:
            raise self._type_error_cls("constructor keyword unpacking with ** requires a constructor signature")
        if ctor:
            expr.resolved_ctor = ctor
            if (
                not self._destructor_constructor_call_is_raise_exception_payload(target)
                and not self._destructor_constructor_call_is_static_no_unwind(target, ctor)
            ):
                self._check_destructor_call_boundary(ctor)
        elif expr.args or expr.kwargs:
            raise self._type_error_cls(f"{target.name} has no __init__ accepting arguments")
        elif self._current_function_is_destructor() and self._destructor_class_has_cleanup_risk(target, set()):
            raise self._type_error_cls("__del__ cannot construct cleanup-owning values in the current exception ABI")
        expr.resolved_type = HirUnresolvedType(name=target.name)
        expr.resolved_type._field_types = getattr(target, "_field_types", {})

    def _destructor_constructor_call_is_raise_exception_payload(self, target: HirClass) -> bool:
        return (
            self._current_function_is_destructor()
            and getattr(self, "_allow_destructor_exception_constructor_call", False)
            and self._is_exception_class(target)
        )

    def _destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        if ctor is None:
            return False
        if require_current_destructor and not self._current_function_is_destructor():
            return False
        if self._destructor_class_has_cleanup_risk(target, set()):
            return False
        return self._destructor_target_is_static_no_unwind(ctor, set(), allow_constructor=True)

    def _single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        overloads = lookup_method_overloads(target, "__init__", self._classes)
        candidates = list(getattr(overloads, "funcs", []) or []) if overloads is not None else []
        if not candidates:
            method = getattr(target, "_method_defs", {}).get("__init__")
            return method
        if len(candidates) == 1:
            return candidates[0]
        raise self._type_error_cls(f"constructor keyword unpacking with ** for {target.name} requires an unambiguous __init__ overload")

    def _infer_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        target = getattr(expr, "resolved_def", None)
        if not isinstance(target, HirClass):
            scope = getattr(expr, "scope", None)
            index = self._generic_bracket_subscript_fallback_index(expr.class_name, expr.type_args, scope=scope)
            obj = HirNameRef(name=expr.class_name, resolved_def=target)
            obj.scope = scope
            callee = HirSubscript(
                obj=obj,
                index=index,
            )
            callee.scope = scope
            expr._call_fallback = HirCall(
                callee=callee,
                args=expr.args,
                kwargs=expr.kwargs,
                kw_unpack_args=expr.kw_unpack_args,
            )
            expr._call_fallback.scope = scope
            self._infer_expr(expr._call_fallback)
            expr.resolved_type = expr._call_fallback.resolved_type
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
        )
        call.scope = getattr(expr, "scope", None)
        self._infer_constructor_call_expr(call, concrete)
        expr.resolved_call = call
        expr.args = call.args
        expr.kwargs = call.kwargs
        expr.resolved_type = call.resolved_type

    def _infer_generic_class_type_object_expr(self, expr: HirGenericClassTypeObjectExpr) -> None:
        target = getattr(expr, "resolved_def", None)
        if not isinstance(target, HirClass):
            scope = getattr(expr, "scope", None)
            index = self._generic_bracket_subscript_fallback_index(expr.class_name, expr.type_args, scope=scope)
            obj = HirNameRef(name=expr.class_name, resolved_def=target)
            obj.scope = scope
            expr._subscript_fallback = HirSubscript(
                obj=obj,
                index=index,
            )
            expr._subscript_fallback.scope = scope
            self._infer_expr(expr._subscript_fallback)
            expr.resolved_type = expr._subscript_fallback.resolved_type
            return
        concrete = self._generic_class_instance_for_type(
            HirGenericClassType(name=expr.class_name, type_args=expr.type_args),
            target=target,
        )
        expr.resolved_class = concrete
        expr.resolved_type = HirTypeObjectType(inner=HirUnresolvedType(name=concrete.name))

    def _generic_bracket_subscript_fallback_index(
        self,
        class_name: str,
        type_args: list[HirType],
        *,
        scope=None,
    ) -> HirExpression:
        if len(type_args) != 1:
            raise self._type_error_cls(f"{class_name}[...] is not a generic class form or single-index subscript")
        index = type_args[0]
        if isinstance(index, HirAssociatedTypeRef):
            index_scope = getattr(index, "scope", None) or scope
            resolved = index_scope.lookup(index.protocol_name) if index_scope is not None else None
            if not isinstance(resolved, HirClass):
                obj = HirNameRef(name=index.protocol_name, resolved_def=resolved)
                obj.scope = index_scope
                attr = HirAttr(obj=obj, name=index.name)
                attr.scope = index_scope
                return attr
        if isinstance(index, HirUnresolvedType):
            resolved = None
            index_scope = getattr(index, "scope", None) or scope
            if index_scope is not None:
                resolved = index_scope.lookup(index.name)
            name_ref = HirNameRef(name=index.name, resolved_def=resolved)
            name_ref.scope = index_scope
            return name_ref
        if isinstance(index, HirExpression):
            if getattr(index, "scope", None) is None:
                index.scope = scope
            return index
        raise self._type_error_cls(f"{class_name}[...] is not a generic class form or expression subscript")

    def _resolve_generic_class_type(self, typ: HirGenericClassType) -> HirUnresolvedType:
        concrete = self._generic_class_instance_for_type(typ)
        return HirUnresolvedType(name=concrete.name)

    def _generic_class_instance_for_type(self, typ: HirGenericClassType, target=None) -> HirClass:
        if target is None:
            target = self._classes.get(typ.name)
        if not isinstance(target, HirClass):
            raise self._type_error_cls(f"Undefined generic class: {typ.name}")
        if not target.generic_params:
            raise self._type_error_cls(f"class {target.name} is not generic")
        type_arg_values = self._complete_generic_class_type_args(target, typ.type_args)
        if len(type_arg_values) != len(target.generic_params):
            raise self._type_error_cls(
                f"class {target.name} expects {len(target.generic_params)} type arguments, got {len(typ.type_args)}"
            )
        type_args = {
            param.name: self._resolve_type(type_arg)
            for param, type_arg in zip(target.generic_params, type_arg_values)
        }
        self._check_generic_class_type_args(target, type_args)
        return self._generic_class_instance(target, type_args)

    def _complete_generic_class_type_args(self, target: HirClass, type_args: list[HirType]) -> list[HirType]:
        if len(type_args) > len(target.generic_params):
            return list(type_args)
        completed = list(type_args)
        bindings = {
            param.name: self._resolve_type(type_arg)
            for param, type_arg in zip(target.generic_params, completed)
        }
        for param in target.generic_params[len(completed):]:
            if param.default is None:
                break
            default = self._substitute_type_args(param.default, bindings)
            completed.append(default)
            bindings[param.name] = self._resolve_type(default)
        return completed

    def _check_generic_class_type_args(self, target: HirClass, type_args: dict[str, HirType]) -> None:
        for param in target.generic_params:
            constraint = getattr(param, "constraint", None)
            if constraint is None:
                continue
            actual = type_args[param.name]
            constraint = self._substitute_type_args(constraint, type_args)
            try:
                self._check_assignable(constraint, actual)
            except Exception as exc:
                raise self._type_error_cls(
                    f"class {target.name} type argument {param.name}={actual} does not satisfy constraint {constraint}"
                ) from exc

    def _generic_class_instance(self, template: HirClass, type_args: dict[str, HirType]) -> HirClass:
        key = (template.name, tuple((name, repr(self._resolve_type(typ))) for name, typ in sorted(type_args.items())))
        instances = getattr(self, "_generic_class_instances", {})
        if key in instances:
            return instances[key]

        suffix = "_".join(self._generic_class_type_key(type_args[param.name]) for param in template.generic_params)
        concrete_name = f"{template.name}__{suffix}"
        existing = self._existing_generic_class_instance(concrete_name)
        if existing is not None:
            instances[key] = existing
            self._generic_class_instances = instances
            self._infer_class(existing)
            return existing

        concrete = copy.deepcopy(template)
        concrete.name = concrete_name
        concrete.generic_params = []
        concrete.is_template = False
        concrete._generic_class_instance = True
        concrete._generic_class_template = template
        self._substitute_generic_class_types(concrete, type_args)
        self._rebuild_generic_class_scope(concrete, template)

        instances[key] = concrete
        self._generic_class_instances = instances
        self._classes[concrete.name] = concrete
        if self._module is not None and not any(decl is concrete for decl in self._module.declarations):
            self._module.declarations.append(concrete)
        self._infer_class(concrete)
        return concrete

    def _existing_generic_class_instance(self, name: str) -> HirClass | None:
        existing = self._classes.get(name)
        if isinstance(existing, HirClass) and getattr(existing, "_generic_class_instance", False):
            return existing
        if self._module is None:
            return None
        for decl in self._module.declarations:
            if (
                isinstance(decl, HirClass)
                and decl.name == name
                and getattr(decl, "_generic_class_instance", False)
            ):
                self._classes[name] = decl
                return decl
        return None

    def _rebuild_generic_class_scope(self, cls: HirClass, template: HirClass) -> None:
        parent = getattr(getattr(template, "scope", None), "parent", None)
        cls.scope = HirScope(parent=parent)
        for member in cls.members:
            if isinstance(member, HirFunction):
                source_name = member.source_name or member.name
                cls.scope.define(source_name, member)
                cls.scope.add_definition(member)
            elif isinstance(member, HirAssociatedTypeDecl):
                cls.scope.define(member.name, member)

    def _generic_class_type_key(self, typ: HirType) -> str:
        text = repr(self._resolve_type(typ))
        return "".join(ch if ch.isalnum() else "_" for ch in text).strip("_") or "T"

    def _substitute_generic_class_types(self, cls: HirClass, type_args: dict[str, HirType]) -> None:
        cls.base_types = [self._substitute_type_args(base, type_args) for base in getattr(cls, "base_types", [])]
        cls.base_type = cls.base_types[0] if cls.base_types else None
        self._substitute_generic_class_type_metadata(cls, type_args)
        for member in cls.members:
            self._substitute_generic_class_node(member, type_args)

    def _substitute_generic_class_type_metadata(self, cls: HirClass, type_args: dict[str, HirType]) -> None:
        for attr_name in ("_declared_field_types", "_direct_field_types", "_field_types"):
            values = getattr(cls, attr_name, None)
            if isinstance(values, dict):
                setattr(
                    cls,
                    attr_name,
                    {name: self._substitute_type_args(typ, type_args) for name, typ in values.items()},
                )

    def _substitute_generic_class_node(self, node, type_args: dict[str, HirType]) -> None:
        if hasattr(node, "resolved_type"):
            node.resolved_type = self._substitute_type_args(node.resolved_type, type_args)
        if isinstance(node, HirAssociatedTypeDecl) and node.type_annotation is not None:
            node.type_annotation = self._substitute_type_args(node.type_annotation, type_args)
            return
        if isinstance(node, HirVarDecl):
            if node.type_annotation is not None:
                node.type_annotation = self._substitute_type_args(node.type_annotation, type_args)
                node.resolved_type = None
            if node.initializer is not None:
                node.initializer = self._substitute_type_object_exprs(node.initializer, type_args)
            return
        if isinstance(node, HirFunction):
            if hasattr(node, "resolved_type"):
                node.resolved_type = None
            node.generic_params = []
            for param in node.params:
                if param.type_annotation is not None:
                    param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
                    if getattr(param, "_var_decl", None) is not None:
                        param._var_decl.type_annotation = param.type_annotation
                        param._var_decl.resolved_type = param.type_annotation
            if node.return_type is not None:
                node.return_type = self._substitute_type_args(node.return_type, type_args)
            node.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in node.body]
            return
        for child in getattr(node, "body", []) or []:
            self._substitute_generic_class_node(child, type_args)

    def _check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        if target is None or not self._current_function_is_destructor():
            return
        if self._destructor_call_crosses_restricted_boundary(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        ):
            public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
            raise self._type_error_cls(f"__del__ cannot call exception-propagating function {public_name}")

    def _destructor_call_crosses_restricted_boundary(
        self,
        target: HirFunction,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool:
        if self._destructor_allows_exception_propagating_call(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        ):
            return False
        public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
        if public_name == "__del__" or getattr(target, "name", None) == "main":
            return False
        return not self._destructor_target_is_static_no_unwind(target, set())

    def _destructor_allows_exception_propagating_call(
        self,
        target: HirFunction,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool:
        return self._destructor_exception_propagating_target_is_supported(
            target,
            set(),
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        )

    def _destructor_exception_propagating_target_is_supported(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool:
        target_id = id(target)
        if target_id in visiting:
            return False
        public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
        if public_name in {"__init__", "__del__"} or getattr(target, "name", None) == "main":
            return False
        if getattr(target, "_owner_class_name", None) and not decorators_mark_staticmethod(
            getattr(target, "decorator_calls", [])
        ):
            if not (allow_self_method or allow_self_field_method or allow_local_constructor_method):
                return False
        if target.params and target.params[0].name == "self" and not (
            allow_self_method or allow_self_field_method or allow_local_constructor_method
        ):
            return False
        if getattr(target, "is_interface_abi", False) or getattr(target, "_interface_slot_instance", False):
            return False
        if getattr(target, "is_external", False) or getattr(target, "is_runtime", False):
            return False
        body = getattr(target, "body", None)
        if body is None:
            return False
        visiting.add(target_id)
        try:
            return not self._destructor_body_uses_restricted_exception_boundary(body, visiting)
        finally:
            visiting.remove(target_id)

    def _destructor_body_uses_restricted_exception_boundary(
        self,
        body,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool:
        local_receivers = set(local_receivers or set())
        self_ref_receivers = set(self_ref_receivers or set())
        for stmt in body:
            if self._destructor_stmt_uses_restricted_exception_boundary(
                stmt,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
        return False

    def _destructor_stmt_uses_restricted_exception_boundary(
        self,
        stmt,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool:
        if isinstance(stmt, HirRaise):
            return self._destructor_raise_expr_uses_restricted_exception_boundary(
                stmt.expr,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(stmt, HirVarDecl):
            if stmt.initializer is not None and self._destructor_expr_uses_restricted_exception_boundary(
                stmt.initializer,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            self._destructor_update_scanned_local_constructor_receiver(
                stmt.name,
                stmt.initializer,
                local_receivers,
            )
            self._destructor_update_scanned_self_ref_receiver(
                stmt.name,
                stmt.initializer,
                self_ref_receivers,
            )
            return False
        if isinstance(stmt, HirAssign):
            if (
                self._destructor_expr_uses_restricted_exception_boundary(
                    stmt.target,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    stmt.value,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
            ):
                return True
            if isinstance(stmt.target, HirNameRef):
                self._destructor_update_scanned_local_constructor_receiver(
                    stmt.target.name,
                    stmt.value,
                    local_receivers,
                )
                self._destructor_update_scanned_self_ref_receiver(
                    stmt.target.name,
                    stmt.value,
                    self_ref_receivers,
                )
            return False
        if isinstance(stmt, HirReturn):
            return stmt.value is not None and self._destructor_expr_uses_restricted_exception_boundary(
                stmt.value,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(stmt, HirExprStmt):
            return self._destructor_expr_uses_restricted_exception_boundary(
                stmt.expr,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(stmt, HirIf):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.cond,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            assigned_names = self._destructor_assigned_names_in_body(stmt.then_body)
            if self._destructor_body_uses_restricted_exception_boundary(
                stmt.then_body,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            for cond, body in stmt.elif_clauses:
                assigned_names.update(self._destructor_assigned_names_in_body(body))
                if (
                    self._destructor_expr_uses_restricted_exception_boundary(
                        cond,
                        visiting,
                        local_receivers,
                        self_ref_receivers,
                    )
                    or self._destructor_body_uses_restricted_exception_boundary(
                        body,
                        visiting,
                        local_receivers,
                        self_ref_receivers,
                    )
                ):
                    return True
            if stmt.else_body:
                assigned_names.update(self._destructor_assigned_names_in_body(stmt.else_body))
                if self._destructor_body_uses_restricted_exception_boundary(
                    stmt.else_body,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                ):
                    return True
            self._destructor_invalidate_receiver_proofs(assigned_names, local_receivers, self_ref_receivers)
            return False
        if isinstance(stmt, HirWhile):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.cond,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            if self._destructor_body_uses_restricted_exception_boundary(
                stmt.body,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            self._destructor_invalidate_receiver_proofs(
                self._destructor_assigned_names_in_body(stmt.body),
                local_receivers,
                self_ref_receivers,
            )
            return False
        if isinstance(stmt, HirFor):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.iterable,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            body_local_receivers = set(local_receivers)
            body_self_ref_receivers = set(self_ref_receivers)
            for_target_names = self._destructor_assigned_names_in_for_target(stmt)
            self._destructor_invalidate_receiver_proofs(
                for_target_names,
                body_local_receivers,
                body_self_ref_receivers,
            )
            prev_flow_local_receivers = set(getattr(self, "_destructor_local_constructor_receivers", set()))
            prev_flow_self_ref_receivers = set(getattr(self, "_destructor_self_ref_receivers", set()))
            self._destructor_local_constructor_receivers = prev_flow_local_receivers - for_target_names
            self._destructor_self_ref_receivers = prev_flow_self_ref_receivers - for_target_names
            try:
                if self._destructor_body_uses_restricted_exception_boundary(
                    stmt.body,
                    visiting,
                    body_local_receivers,
                    body_self_ref_receivers,
                ):
                    return True
            finally:
                self._destructor_local_constructor_receivers = prev_flow_local_receivers
                self._destructor_self_ref_receivers = prev_flow_self_ref_receivers
            assigned_names = self._destructor_assigned_names_in_body(stmt.body)
            self._destructor_invalidate_receiver_proofs(assigned_names, local_receivers, self_ref_receivers)
            return False
        if isinstance(stmt, HirMatch):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.subject,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            assigned_names: set[str] = set()
            for case in stmt.cases:
                case_local_receivers = set(local_receivers)
                case_self_ref_receivers = set(self_ref_receivers)
                case_bind_names = self._destructor_bound_names_in_match_case(case)
                assigned_names.update(case_bind_names)
                self._destructor_invalidate_receiver_proofs(
                    case_bind_names,
                    case_local_receivers,
                    case_self_ref_receivers,
                )
                assigned_names.update(self._destructor_assigned_names_in_body(case.body))
                if case.guard is not None and self._destructor_expr_uses_restricted_exception_boundary(
                    case.guard,
                    visiting,
                    case_local_receivers,
                    case_self_ref_receivers,
                ):
                    return True
                if self._destructor_body_uses_restricted_exception_boundary(
                    case.body,
                    visiting,
                    case_local_receivers,
                    case_self_ref_receivers,
                ):
                    return True
            self._destructor_invalidate_receiver_proofs(assigned_names, local_receivers, self_ref_receivers)
            return False
        if isinstance(stmt, (HirBreak, HirContinue, HirPass, HirNonlocal, HirGlobal)):
            return False
        return True

    def _destructor_invalidate_receiver_proofs(
        self,
        names: set[str],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> None:
        if not names:
            return
        local_receivers.difference_update(names)
        self_ref_receivers.difference_update(names)

    def _destructor_assigned_names_in_body(self, body) -> set[str]:
        names: set[str] = set()
        for stmt in body or []:
            names.update(self._destructor_assigned_names_in_stmt(stmt))
        return names

    def _destructor_assigned_names_in_stmt(self, stmt) -> set[str]:
        if isinstance(stmt, HirVarDecl):
            return {stmt.name}
        if isinstance(stmt, HirAssign):
            return self._destructor_assigned_names_in_target(stmt.target)
        if isinstance(stmt, HirIf):
            names = self._destructor_assigned_names_in_body(stmt.then_body)
            for _, body in stmt.elif_clauses:
                names.update(self._destructor_assigned_names_in_body(body))
            names.update(self._destructor_assigned_names_in_body(stmt.else_body))
            return names
        if isinstance(stmt, (HirWhile, HirFor)):
            names = self._destructor_assigned_names_in_body(stmt.body)
            if isinstance(stmt, HirFor):
                names.update(self._destructor_assigned_names_in_for_target(stmt))
            return names
        if isinstance(stmt, HirMatch):
            names: set[str] = set()
            for case in stmt.cases:
                names.update(self._destructor_bound_names_in_match_case(case))
                names.update(self._destructor_assigned_names_in_body(case.body))
            return names
        return set()

    def _destructor_bound_names_in_match_case(self, case) -> set[str]:
        names: set[str] = set()
        bind_name = getattr(case, "bind_name", None)
        if bind_name:
            names.add(bind_name)
        for element in getattr(case, "pattern_elements", []) or []:
            names.update(self._destructor_bound_names_in_match_case(element))
        for field in getattr(case, "pattern_fields", []) or []:
            names.update(self._destructor_bound_names_in_match_case(field))
        return names

    def _destructor_assigned_names_in_for_target(self, stmt: HirFor) -> set[str]:
        names = set(getattr(stmt, "targets", []) or [])
        names.update(self._destructor_assigned_names_in_target(getattr(stmt, "target", None)))
        return names

    def _destructor_assigned_names_in_target(self, target) -> set[str]:
        if isinstance(target, str):
            return {target}
        if isinstance(target, HirNameRef):
            return {target.name}
        if isinstance(target, (HirTupleLiteral, HirListLiteral)):
            names: set[str] = set()
            for element in target.elements:
                names.update(self._destructor_assigned_names_in_target(element))
            return names
        return set()

    def _destructor_raise_expr_uses_restricted_exception_boundary(
        self,
        expr,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        local_receivers = local_receivers or set()
        self_ref_receivers = self_ref_receivers or set()
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
        ):
            return any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.args
            ) or any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.kwargs.values()
            ) or bool(expr.kw_unpack_args)
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(getattr(expr.callee, "resolved_def", None), HirClass)
            and self._is_exception_class(expr.callee.resolved_def)
        ):
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.args
            ):
                return True
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.kwargs.values()
            ):
                return True
            if expr.kw_unpack_args:
                return True
            return self._destructor_user_exception_constructor_uses_restricted_boundary(
                getattr(expr, "resolved_ctor", None),
                visiting,
            )
        return self._destructor_expr_uses_restricted_exception_boundary(
            expr,
            visiting,
            local_receivers,
            self_ref_receivers,
        )

    def _destructor_user_exception_constructor_uses_restricted_boundary(
        self,
        ctor: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        if ctor is None:
            return False
        ctor_id = id(ctor)
        if ctor_id in visiting:
            return True
        body = getattr(ctor, "body", None)
        if body is None:
            return True
        visiting.add(ctor_id)
        try:
            return self._destructor_body_uses_restricted_exception_boundary(body, visiting)
        finally:
            visiting.remove(ctor_id)

    def _destructor_expr_uses_restricted_exception_boundary(
        self,
        expr,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool:
        if expr is None or isinstance(expr, (HirLiteral, HirNameRef)):
            return False
        local_receivers = local_receivers or set()
        self_ref_receivers = self_ref_receivers or set()
        if isinstance(expr, HirCall):
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.args
            ):
                return True
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.kwargs.values()
            ):
                return True
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.kw_unpack_args
            ):
                return True
            ctor = getattr(expr, "resolved_ctor", None)
            if ctor is not None:
                target_class = self._destructor_constructor_expr_class(expr)
                if target_class is None or not self._destructor_constructor_call_is_static_no_unwind(
                    target_class,
                    ctor,
                    require_current_destructor=False,
                ):
                    return True
                return any(
                    self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                    for arg in expr.args
                ) or any(
                    self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                    for arg in expr.kwargs.values()
                ) or any(
                    self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                    for arg in expr.kw_unpack_args
                )
            else:
                target_class = self._destructor_constructor_expr_class(expr)
                if target_class is not None:
                    return bool(expr.args or expr.kwargs or expr.kw_unpack_args) or self._destructor_class_has_cleanup_risk(
                        target_class,
                        set(),
                    )
            if (
                getattr(expr, "_type_object_constructor_class", None) is not None
                or getattr(expr, "_interface_type_object_constructor_cases", None)
                or getattr(expr, "_variant_type_object_constructor_cases", None)
            ):
                return True
            staticmethod_target = self._destructor_staticmethod_call_target(expr)
            if staticmethod_target is not None:
                return not self._destructor_exception_propagating_target_is_supported(
                    staticmethod_target,
                    visiting,
                )
            method_target = self._destructor_instance_method_call_target(expr, local_receivers, self_ref_receivers)
            if method_target is not None:
                target, allow_self_method, allow_self_field_method, allow_local_constructor_method = method_target
                return not self._destructor_exception_propagating_target_is_supported(
                    target,
                    visiting,
                    allow_self_method=allow_self_method,
                    allow_self_field_method=allow_self_field_method,
                    allow_local_constructor_method=allow_local_constructor_method,
                )
            if not isinstance(expr.callee, HirNameRef):
                return True
            target = getattr(expr, "resolved_func", None)
            if target is None and isinstance(getattr(expr.callee, "resolved_def", None), HirFunction):
                target = expr.callee.resolved_def
            if not isinstance(target, HirFunction):
                return True
            return not self._destructor_exception_propagating_target_is_supported(target, visiting)
        if isinstance(expr, (HirNewExpr, HirGenericClassConsExpr, HirArrayConsExpr)):
            return True
        if isinstance(expr, HirBinOp):
            return (
                self._destructor_expr_uses_restricted_exception_boundary(
                    expr.left,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    expr.right,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
            )
        if isinstance(expr, HirUnaryOp):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.operand,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, HirTernary):
            return (
                self._destructor_expr_uses_restricted_exception_boundary(
                    expr.cond,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    expr.true_val,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    expr.false_val,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
            )
        if isinstance(expr, HirSubscript):
            return (
                self._destructor_expr_uses_restricted_exception_boundary(
                    expr.obj,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    expr.index,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
            )
        if isinstance(expr, HirAttr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.obj,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, HirSlice):
            return any(
                part is not None
                and self._destructor_expr_uses_restricted_exception_boundary(
                    part,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                for part in (expr.start, expr.stop, expr.step)
            )
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(
                self._destructor_expr_uses_restricted_exception_boundary(
                    element,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                self._destructor_expr_uses_restricted_exception_boundary(
                    key,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    value,
                    visiting,
                    local_receivers
,
                    self_ref_receivers
,
                )
                for key, value in expr.entries
            )
        if isinstance(expr, (HirRefExpr, HirCrefExpr, HirCrefLoadExpr)):
            return self._destructor_expr_uses_restricted_exception_boundary(
                getattr(expr, "target", None) or getattr(expr, "source", None),
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, HirUnsafeCastExpr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, (HirIsinstance, HirTypeExpr)):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.expr,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, HirHasattr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.obj,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, HirVariantConsExpr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, HirStarArg):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        if isinstance(expr, HirKwStarArg):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers
,
                self_ref_receivers
,
            )
        return True

    def _destructor_call_uses_self_receiver(self, expr: HirCall, target: HirFunction | None) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return (
            (isinstance(receiver, HirNameRef) and receiver.name == "self")
            or self._destructor_receiver_is_self_ref_receiver(receiver)
        )

    def _destructor_call_uses_self_field_receiver(self, expr: HirCall, target: HirFunction | None) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return self._destructor_receiver_is_self_field_chain(receiver)

    def _destructor_call_uses_local_constructor_receiver(self, expr: HirCall, target: HirFunction | None) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return self._destructor_receiver_is_local_constructor_chain(receiver)

    def _destructor_receiver_is_self_field_chain(self, expr) -> bool:
        saw_field = False
        current = expr
        while isinstance(current, HirAttr):
            saw_field = True
            current = current.obj
        return saw_field and isinstance(current, HirNameRef) and current.name == "self"

    def _destructor_receiver_is_local_constructor_chain(self, expr) -> bool:
        current = expr
        while isinstance(current, HirAttr):
            current = current.obj
        return (
            isinstance(current, HirNameRef)
            and current.name in getattr(self, "_destructor_local_constructor_receivers", set())
        )

    def _destructor_receiver_is_self_ref_receiver(self, expr) -> bool:
        return (
            isinstance(expr, HirNameRef)
            and expr.name in getattr(self, "_destructor_self_ref_receivers", set())
        )

    def _destructor_receiver_is_scanned_local_constructor_chain(self, expr, local_receivers: set[str]) -> bool:
        current = expr
        while isinstance(current, HirAttr):
            current = current.obj
        return isinstance(current, HirNameRef) and current.name in local_receivers

    def _destructor_receiver_is_scanned_self_ref_receiver(self, expr, self_ref_receivers: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in self_ref_receivers

    def _destructor_expr_is_safe_local_constructor_field_receiver(
        self,
        expr,
        local_receivers: set[str],
    ) -> bool:
        current = expr
        saw_field = False
        while isinstance(current, HirAttr):
            saw_field = True
            current = current.obj
        if not saw_field:
            return False
        if not isinstance(current, HirNameRef) or current.name not in local_receivers:
            return False
        typ = self._resolve_type(getattr(expr, "resolved_type", None))
        if not isinstance(typ, HirUnresolvedType):
            return False
        cls = self._classes.get(typ.name)
        return cls is not None and not self._destructor_class_has_cleanup_risk(cls, set())

    def _destructor_update_scanned_local_constructor_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        local_receivers: set[str],
    ) -> None:
        local_receivers.discard(name)
        if isinstance(initializer, HirNameRef):
            if initializer.name in local_receivers:
                local_receivers.add(name)
                return
        if self._destructor_expr_is_safe_local_constructor_field_receiver(initializer, local_receivers):
            local_receivers.add(name)
            return
        if not isinstance(initializer, HirCall):
            return
        ctor = getattr(initializer, "resolved_ctor", None)
        target_class = self._destructor_constructor_expr_class(initializer)
        if target_class is None:
            return
        if ctor is None:
            if (
                not initializer.args
                and not initializer.kwargs
                and not initializer.kw_unpack_args
                and not self._destructor_class_has_cleanup_risk(target_class, set())
            ):
                local_receivers.add(name)
            return
        if self._destructor_constructor_call_is_static_no_unwind(
            target_class,
            ctor,
            require_current_destructor=False,
        ):
            local_receivers.add(name)

    def _destructor_update_scanned_self_ref_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        self_ref_receivers: set[str],
    ) -> None:
        self_ref_receivers.discard(name)
        if isinstance(initializer, HirNameRef) and initializer.name in self_ref_receivers:
            self_ref_receivers.add(name)
            return
        if (
            isinstance(initializer, (HirRefExpr, HirCrefExpr))
            and isinstance(initializer.target, HirNameRef)
            and initializer.target.name == "self"
        ):
            self_ref_receivers.add(name)

    def _destructor_staticmethod_call_target(self, expr: HirCall) -> HirFunction | None:
        if not getattr(expr, "_class_staticmethod_call", False):
            return None
        target = getattr(expr, "resolved_func", None)
        if not isinstance(target, HirFunction):
            return None
        if not decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return None
        return target

    def _destructor_instance_method_call_target(
        self,
        expr: HirCall,
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> tuple[HirFunction, bool, bool, bool] | None:
        target = getattr(expr, "resolved_func", None)
        if not isinstance(target, HirFunction):
            return None
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return None
        if not target.params or target.params[0].name != "self":
            return None
        if not isinstance(expr.callee, HirAttr):
            return None
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        if (
            isinstance(receiver, HirNameRef)
            and receiver.name == "self"
        ):
            return target, True, False, False
        if self._destructor_receiver_is_self_ref_receiver(receiver):
            return target, True, False, False
        if self_ref_receivers is not None and self._destructor_receiver_is_scanned_self_ref_receiver(
            receiver,
            self_ref_receivers,
        ):
            return target, True, False, False
        if self._destructor_receiver_is_self_field_chain(receiver):
            return target, False, True, False
        if local_receivers is not None and self._destructor_receiver_is_scanned_local_constructor_chain(receiver, local_receivers):
            return target, False, False, True
        return None

    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        if isinstance(expr.callee, HirNameRef) and isinstance(getattr(expr.callee, "resolved_def", None), HirClass):
            return expr.callee.resolved_def
        return None

    def _destructor_class_has_cleanup_risk(self, cls: HirClass, visiting: set[int]) -> bool:
        cls_id = id(cls)
        if cls_id in visiting:
            return True
        if "__del__" in getattr(cls, "_method_defs", {}):
            return True
        visiting.add(cls_id)
        try:
            for field_type in getattr(cls, "_field_types", {}).values():
                if not self._destructor_type_is_trivial_cleanup(field_type, visiting):
                    return True
            return False
        finally:
            visiting.remove(cls_id)

    def _destructor_type_is_trivial_cleanup(self, typ, visiting: set[int]) -> bool:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirPrimitiveType):
            return typ.kind != PrimitiveKind.STR
        if isinstance(typ, HirUnresolvedType):
            if typ.name == "NoneType":
                return True
            field_class = self._classes.get(typ.name)
            return field_class is not None and not self._destructor_class_has_cleanup_risk(field_class, visiting)
        return False

    def _destructor_target_is_static_no_unwind(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        allow_constructor: bool = False,
    ) -> bool:
        target_id = id(target)
        if target_id in visiting:
            return False
        public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
        if public_name == "__del__" or getattr(target, "name", None) == "main":
            return True
        if public_name == "__init__" and not allow_constructor:
            return False
        if getattr(target, "is_interface_abi", False) or getattr(target, "_interface_slot_instance", False):
            return False
        if getattr(target, "is_external", False) or getattr(target, "is_runtime", False):
            return False
        body = getattr(target, "body", None)
        if body is None:
            return False
        visiting.add(target_id)
        try:
            return not self._destructor_body_may_unwind(body, visiting)
        finally:
            visiting.remove(target_id)

    def _destructor_body_may_unwind(self, body, visiting: set[int]) -> bool:
        return any(self._destructor_stmt_may_unwind(stmt, visiting) for stmt in body)

    def _destructor_stmt_may_unwind(self, stmt, visiting: set[int]) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirVarDecl):
            return stmt.initializer is not None and self._destructor_expr_may_unwind(stmt.initializer, visiting)
        if isinstance(stmt, HirAssign):
            return self._destructor_expr_may_unwind(stmt.target, visiting) or self._destructor_expr_may_unwind(stmt.value, visiting)
        if isinstance(stmt, HirReturn):
            return stmt.value is not None and self._destructor_expr_may_unwind(stmt.value, visiting)
        if isinstance(stmt, HirExprStmt):
            return self._destructor_expr_may_unwind(stmt.expr, visiting)
        if isinstance(stmt, HirIf):
            if self._destructor_expr_may_unwind(stmt.cond, visiting):
                return True
            if self._destructor_body_may_unwind(stmt.then_body, visiting):
                return True
            for cond, body in stmt.elif_clauses:
                if self._destructor_expr_may_unwind(cond, visiting) or self._destructor_body_may_unwind(body, visiting):
                    return True
            return bool(stmt.else_body) and self._destructor_body_may_unwind(stmt.else_body, visiting)
        if isinstance(stmt, HirWhile):
            return self._destructor_expr_may_unwind(stmt.cond, visiting) or self._destructor_body_may_unwind(stmt.body, visiting)
        if isinstance(stmt, HirFor):
            return self._destructor_expr_may_unwind(stmt.iterable, visiting) or self._destructor_body_may_unwind(stmt.body, visiting)
        if isinstance(stmt, HirMatch):
            if self._destructor_expr_may_unwind(stmt.subject, visiting):
                return True
            for case in stmt.cases:
                if case.guard is not None and self._destructor_expr_may_unwind(case.guard, visiting):
                    return True
                if self._destructor_body_may_unwind(case.body, visiting):
                    return True
            return False
        if isinstance(stmt, (HirBreak, HirContinue, HirPass, HirNonlocal, HirGlobal)):
            return False
        # Manual del and try/finally require destructor-unwind policy; keep them outside
        # this no-unwind helper fast path.
        return True

    def _destructor_expr_may_unwind(self, expr, visiting: set[int]) -> bool:
        if expr is None or isinstance(expr, (HirLiteral, HirNameRef)):
            return False
        if isinstance(expr, HirCall):
            ctor = getattr(expr, "resolved_ctor", None)
            if ctor is not None:
                target_class = self._destructor_constructor_expr_class(expr)
                if target_class is None or not self._destructor_constructor_call_is_static_no_unwind(
                    target_class,
                    ctor,
                    require_current_destructor=False,
                ):
                    return True
                return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                    self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
                ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
            target_class = self._destructor_constructor_expr_class(expr)
            if target_class is not None:
                return bool(expr.args or expr.kwargs or expr.kw_unpack_args) or self._destructor_class_has_cleanup_risk(
                    target_class,
                    set(),
                )
            staticmethod_target = self._destructor_staticmethod_call_target(expr)
            if staticmethod_target is not None:
                if not self._destructor_target_is_static_no_unwind(staticmethod_target, visiting):
                    return True
                return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                    self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
            ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
            method_target = self._destructor_instance_method_call_target(expr)
            if method_target is not None:
                target = method_target[0]
                if not self._destructor_target_is_static_no_unwind(target, visiting):
                    return True
                return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                    self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
                ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
            if not isinstance(expr.callee, HirNameRef):
                return True
            target = getattr(expr, "resolved_func", None)
            if target is None and isinstance(getattr(expr.callee, "resolved_def", None), HirFunction):
                target = expr.callee.resolved_def
            if not isinstance(target, HirFunction) or not self._destructor_target_is_static_no_unwind(target, visiting):
                return True
            return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
            ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
        if isinstance(expr, HirBinOp):
            return self._destructor_expr_may_unwind(expr.left, visiting) or self._destructor_expr_may_unwind(expr.right, visiting)
        if isinstance(expr, HirUnaryOp):
            return self._destructor_expr_may_unwind(expr.operand, visiting)
        if isinstance(expr, HirTernary):
            return (
                self._destructor_expr_may_unwind(expr.cond, visiting)
                or self._destructor_expr_may_unwind(expr.true_val, visiting)
                or self._destructor_expr_may_unwind(expr.false_val, visiting)
            )
        if isinstance(expr, HirSubscript):
            return self._destructor_expr_may_unwind(expr.obj, visiting) or self._destructor_expr_may_unwind(expr.index, visiting)
        if isinstance(expr, HirAttr):
            return self._destructor_expr_may_unwind(expr.obj, visiting)
        if isinstance(expr, HirSlice):
            return any(
                part is not None and self._destructor_expr_may_unwind(part, visiting)
                for part in (expr.start, expr.stop, expr.step)
            )
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(self._destructor_expr_may_unwind(element, visiting) for element in expr.elements)
        if isinstance(expr, HirDictLiteral):
            return any(
                self._destructor_expr_may_unwind(key, visiting) or self._destructor_expr_may_unwind(value, visiting)
                for key, value in expr.entries
            )
        if isinstance(expr, (HirRefExpr, HirCrefExpr, HirCrefLoadExpr)):
            return self._destructor_expr_may_unwind(getattr(expr, "target", None) or getattr(expr, "source", None), visiting)
        if isinstance(expr, HirUnsafeCastExpr):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        if isinstance(expr, (HirIsinstance, HirTypeExpr)):
            return self._destructor_expr_may_unwind(expr.expr, visiting)
        if isinstance(expr, HirHasattr):
            return self._destructor_expr_may_unwind(expr.obj, visiting)
        if isinstance(expr, HirVariantConsExpr):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        if isinstance(expr, HirStarArg):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        if isinstance(expr, HirKwStarArg):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        return True
