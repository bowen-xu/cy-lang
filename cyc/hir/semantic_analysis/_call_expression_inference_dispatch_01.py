"""Call inference 的 dispatch 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.call_expressions import (
    BUILTIN_EXCEPTIONS,
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFuncType,
    HirGenericClassType,
    HirKwStarArg,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirStarArg,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
    PrimitiveKind,
    copy,
)


class _CallExpressionInferenceDispatch01:
    """封装 dispatch 相关的 HIR 调用语义。"""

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

        interface_type_object_cases = self._interface_type_object_constructor_cases(
            expr
        )
        if interface_type_object_cases:
            expr.runtime_dispatch.interface_type_object_constructor_cases = (
                interface_type_object_cases
            )
            expr.resolved_type = interface_type_object_cases[0].result_variant_type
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
            expr.runtime_dispatch.variant_type_object_constructor_cases = (
                variant_type_object_cases
            )
            expr.resolved_type = variant_type_object_cases[0].result_variant_type
            return

        if self._infer_type_object_zero_call(expr):
            return

        if isinstance(expr.callee, HirAttr):
            self._infer_attr_call_expr(expr)
        elif isinstance(expr.callee, HirNameRef):
            self._infer_name_call_expr(expr)

        if (
            expr.resolved_type is None
            and self._infer_builtin_exception_constructor_call(expr)
        ):
            return

        if expr.resolved_type is None:
            callee_type = self._resolve_type(
                getattr(expr.callee, "resolved_type", None)
            )
            if isinstance(callee_type, HirFuncType):
                self._infer_function_value_call_expr(expr, callee_type)

        if expr.resolved_type is None:
            self._raise_unresolved_call(expr)

    def _raise_unresolved_call(self, expr: HirCall) -> None:
        if isinstance(expr.callee, HirAttr):
            receiver_type = self._resolve_type(
                getattr(expr.callee.obj, "resolved_type", None)
            )
            if isinstance(receiver_type, HirVrefType):
                raise self._type_error_cls(
                    f"{self._call_type_display(receiver_type)} has no method {expr.callee.name}"
                )
            if isinstance(receiver_type, HirRefType):
                receiver_type = self._resolve_type(receiver_type.inner)
            if isinstance(receiver_type, HirUnresolvedType):
                raise self._type_error_cls(
                    f"{receiver_type.name} has no method {expr.callee.name}"
                )
            raise self._type_error_cls(
                f"{self._call_type_display(receiver_type)} has no method {expr.callee.name}"
            )
        callee_type = self._resolve_type(getattr(expr.callee, "resolved_type", None))
        if callee_type is not None:
            raise self._type_error_cls(
                f"{self._call_type_display(callee_type)} is not callable"
            )
        raise self._type_error_cls("unresolved call expression")

    def _infer_builtin_exception_constructor_call(self, expr: HirCall) -> bool:
        if (
            not isinstance(expr.callee, HirNameRef)
            or expr.callee.name not in BUILTIN_EXCEPTIONS
        ):
            return False
        if not getattr(self, "_allow_builtin_exception_constructor_call", False):
            raise self._type_error_cls(
                "built-in exception constructor calls are only valid in raise statements"
            )
        if expr.kwargs:
            raise self._type_error_cls("built-in exception messages must be positional")
        if len(expr.args) > 1:
            raise self._type_error_cls(
                "built-in exception constructor accepts at most one message"
            )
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
            alias = target.type_alias_target
            if isinstance(alias, HirTypeAlias):
                alias_decl = alias
        if alias_decl is None:
            return None
        declared_type = alias_decl.declared_target_type or alias_decl.target_type
        template = getattr(alias_decl, "_generic_class_template", None)
        if isinstance(declared_type, HirGenericClassType) and isinstance(
            template, HirClass
        ):
            return self._generic_class_instance_for_type(
                copy.deepcopy(declared_type), target=template
            )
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
        if isinstance(target, HirVarDecl) and isinstance(
            target.class_alias_target,
            HirClass,
        ):
            target = target.class_alias_target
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
                raise self._type_error_cls(
                    "call argument unpacking with * requires a tuple value"
                )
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

    def _make_call_unpack_temp(
        self, value: HirExpression, tuple_type: HirTupleType
    ) -> HirVarDecl:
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
                    raise self._type_error_cls(
                        "call keyword unpacking with ** requires string literal keys"
                    )
                if key_expr.value in expr.kwargs:
                    raise self._type_error_cls(
                        f"Keyword argument {key_expr.value} passed multiple times"
                    )
                self._infer_expr(value_expr)
                expr.kwargs[key_expr.value] = value_expr
        expr.kw_unpack_args = pending
