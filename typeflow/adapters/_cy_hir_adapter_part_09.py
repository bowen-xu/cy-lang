"""CyHIRAdapter 的第 9 个有界职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow.adapters.cy_hir import (
    cy,
    replace,
    Call,
    Deref,
    Expr,
    FieldAccess,
    Invoke,
    LocalFunctionExpr,
    MethodCall,
    Name,
    NewObject,
    StarArg,
    TypeLiteral,
    TypeOf,
    UnsupportedHIRNode,
)

class _CyHIRAdapterPart09:
    """保留原协作类方法契约的内部实现分片。"""

    def _adapt_call(self, node: object) -> Expr:
        args = self._adapt_call_args_for_call(node)
        kwargs = self._adapt_call_kwargs(node.kwargs)
        kwarg_unpacks = self._adapt_kwarg_unpacks(node.kw_unpack_args)
        if self._is_ref_like_load_call(node):
            return Deref(self.adapt_expr(node.callee))
        if isinstance(node.callee, cy.HirNameRef):
            class_name = self._class_alias_name(node.callee)
            if class_name is not None:
                return NewObject(class_name, args, kwargs, kwarg_unpacks)
            if node.callee.name == "type" and len(args) == 1 and not kwargs and not kwarg_unpacks:
                return TypeOf(args[0])
            type_object_name = self._type_object_name_ref_target(node.callee)
            if type_object_name is not None:
                return Invoke(TypeLiteral(type_object_name), args, kwargs, kwarg_unpacks)
            if self._is_captured_function_alias_call(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            if self._is_local_function_name(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            resolved_call_name = self._resolved_call_function_name(node)
            if resolved_call_name is not None:
                return Call(resolved_call_name, args, kwargs, kwarg_unpacks)
            if self._is_callable_value_name(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            return Call(self._call_function_name(node.callee), args, kwargs, kwarg_unpacks)
        if isinstance(node.callee, cy.HirAttr):
            module_call_name = self._module_attr_call_name(node.callee)
            if module_call_name is not None:
                return Call(module_call_name, args, kwargs, kwarg_unpacks)
            if isinstance(getattr(node.callee, "resolved_type", None), cy.HirFuncType):
                return Invoke(
                    FieldAccess(self.adapt_expr(node.callee.obj), node.callee.name),
                    args,
                    kwargs,
                    kwarg_unpacks,
                )
            return MethodCall(self.adapt_expr(node.callee.obj), node.callee.name, args, kwargs, kwarg_unpacks)
        if isinstance(getattr(node.callee, "resolved_type", None), cy.HirFuncType):
            return Invoke(self.adapt_expr(node.callee), args, kwargs, kwarg_unpacks)
        if args or kwargs or kwarg_unpacks:
            return Invoke(self.adapt_expr(node.callee), args, kwargs, kwarg_unpacks)
        if not kwargs and not kwarg_unpacks:
            return Deref(self.adapt_expr(node.callee))
        raise UnsupportedHIRNode(node)

    def _module_attr_call_name(self, node: object) -> str | None:
        if not isinstance(node, cy.HirAttr):
            return None
        obj = getattr(node, "obj", None)
        resolved = getattr(obj, "resolved_def", None)
        if isinstance(resolved, cy.HirModule):
            return f"{resolved.name}.{node.name}"
        return None

    def _call_function_name(self, node: object) -> str:
        resolved = getattr(node, "resolved_def", None)
        if isinstance(resolved, cy.HirFunction):
            imported_name = self._imported_dependency_function_name(resolved)
            if imported_name is not None:
                return imported_name
            return resolved.name
        return node.name

    def _resolved_call_function_name(self, node: object) -> str | None:
        if not isinstance(node, cy.HirCall) or not isinstance(node.callee, cy.HirNameRef):
            return None
        if not isinstance(getattr(node.callee, "resolved_def", None), cy.HirFunction):
            return None
        resolved = getattr(node, "resolved_func", None)
        if not isinstance(resolved, cy.HirFunction):
            return None
        imported_name = self._imported_dependency_function_name(resolved)
        if imported_name is not None:
            return imported_name
        return resolved.name

    def _imported_dependency_function_name(self, function: object) -> str | None:
        if not isinstance(function, cy.HirFunction):
            return None
        if not getattr(function, "_imported_dependency", False):
            return None
        module_name = getattr(function, "_origin_module_name", None)
        source_name = getattr(function, "source_name", None) or getattr(function, "name", None)
        if module_name is None or source_name is None:
            return None
        actual_name = getattr(function, "name", None)
        module_prefix = f"{module_name.replace('.', '__')}__"
        if isinstance(actual_name, str) and actual_name.startswith(module_prefix):
            return f"{module_name}.{actual_name[len(module_prefix):]}"
        return f"{module_name}.{source_name}"

    def _type_object_name_ref_target(self, node: object) -> str | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        resolved = getattr(node, "resolved_def", None)
        if isinstance(resolved, (cy.HirVarDecl, cy.HirParam)):
            return None
        generic_type_object = getattr(node, "_generic_type_object_type", None)
        if generic_type_object is not None:
            return self.adapt_type(generic_type_object)
        resolved_type = getattr(node, "resolved_type", None)
        if isinstance(resolved_type, cy.HirTypeObjectType):
            return self.adapt_type(resolved_type.inner)
        return None

    def _ref_expr_target_type(self, node: object, ref_type: type[object]) -> str | None:
        resolved_type = getattr(node, "resolved_type", None)
        if isinstance(resolved_type, ref_type):
            return self.adapt_type(resolved_type.inner)
        return None

    def _is_ref_like_load_call(self, node: object) -> bool:
        if not isinstance(node, cy.HirCall) or node.args or node.kwargs or node.kw_unpack_args:
            return False
        return isinstance(
            getattr(node.callee, "resolved_type", None),
            (cy.HirRefType, cy.HirCrefType, cy.HirVrefType, cy.HirUrefType),
        )

    def _is_callable_value_name(self, node: object) -> bool:
        if not isinstance(node, cy.HirNameRef):
            return False
        if self._is_local_function_name(node):
            return True
        resolved = node.resolved_def
        if isinstance(resolved, cy.HirFunction):
            source_name = getattr(resolved, "source_name", None) or resolved.name
            return node.name != source_name
        if isinstance(resolved, cy.HirVarDecl):
            resolved_type = resolved.resolved_type or resolved.type_annotation
            return isinstance(resolved_type, cy.HirFuncType)
        if isinstance(resolved, cy.HirParam):
            return isinstance(getattr(node, "resolved_type", None), cy.HirFuncType)
        return False

    def _is_local_function_name(self, node: object) -> bool:
        return isinstance(node, cy.HirNameRef) and any(node.name in scope for scope in self._local_function_scopes)

    def _is_captured_function_alias_call(self, node: object) -> bool:
        if not isinstance(node, cy.HirNameRef):
            return False
        resolved = getattr(node, "resolved_def", None)
        return (
            isinstance(resolved, cy.HirFunction)
            and bool(getattr(resolved, "captured_vars", ()))
            and node.name != resolved.name
        )

    def _function_value_expr(self, node: object) -> LocalFunctionExpr | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        target = node.resolved_def
        if isinstance(target, cy.HirVarDecl):
            target = getattr(target, "_function_alias", None)
        if not isinstance(target, cy.HirFunction):
            return None
        return self._adapt_local_function_expr(target)

    def _class_alias_name(self, node: object) -> str | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        target = node.resolved_def
        if isinstance(target, cy.HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if isinstance(target, cy.HirClass):
            return self._resolve_local_type_name(target.name)
        for scope in reversed(self._class_alias_scopes):
            alias = scope.get(node.name)
            if alias is not None:
                return alias
        return None

    def _compile_time_alias_kind(self, node: object) -> str | None:
        if not isinstance(node, cy.HirVarDecl):
            return None
        if getattr(node, "_class_alias", None) is not None:
            return "class"
        if getattr(node, "_type_alias", None) is not None:
            return "type"
        return None

    def _is_runtime_metadata_global(self, node: object) -> bool:
        if not isinstance(node, cy.HirVarDecl):
            return False
        if node.name != "__name__":
            return False
        return isinstance(node.initializer, cy.HirLiteral) and node.initializer.kind == "str"

    def _push_alias_scope(self, nodes: list[object]) -> None:
        class_aliases: dict[str, str] = {}
        type_aliases: dict[str, str] = {}
        self._class_alias_scopes.append(class_aliases)
        self._type_alias_scopes.append(type_aliases)
        for node in nodes:
            if isinstance(node, cy.HirTypeAlias):
                type_aliases[node.name] = self.adapt_type(node.target_type) or "unknown"
                continue
            if not isinstance(node, cy.HirVarDecl):
                continue
            class_alias = getattr(node, "_class_alias", None)
            if isinstance(class_alias, cy.HirClass):
                class_aliases[node.name] = self._resolve_local_type_name(class_alias.name)
            type_alias = self._type_alias_target(node)
            if type_alias is not None:
                type_aliases[node.name] = type_alias

    def _pop_alias_scope(self) -> None:
        self._type_alias_scopes.pop()
        self._class_alias_scopes.pop()

    def _type_alias_target(self, node: object) -> str | None:
        if not isinstance(node, cy.HirVarDecl):
            return None
        alias = getattr(node, "_type_alias", None)
        if not isinstance(alias, cy.HirTypeAlias):
            return None
        return self.adapt_type(alias.target_type) or "unknown"

    def _resolve_local_type_name(self, name: str) -> str:
        for scope in reversed(self._type_alias_scopes):
            target = scope.get(name)
            if target is not None:
                return target
        for scope in reversed(self._class_alias_scopes):
            target = scope.get(name)
            if target is not None:
                return target
        return name

    def _adapt_call_args(self, args: list[object]) -> tuple[Expr, ...]:
        adapted: list[Expr] = []
        for arg in args:
            if isinstance(arg, cy.HirStarArg):
                adapted.append(StarArg(self.adapt_expr(arg.value)))
            else:
                adapted.append(self.adapt_expr(arg))
        return tuple(adapted)
