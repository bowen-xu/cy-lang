"""模板函数与静态 varargs 的按需单态化。"""

import copy

from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFunction,
    HirGenericClassType,
    HirIListType,
    HirIf,
    HirListType,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirParam,
    HirPrimitiveType,
    HirRefType,
    HirReturn,
    HirSetType,
    HirStatement,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)

__all__: list[str] = ["Monomorphizer"]


def _named_declarations(module: HirModule) -> set[str]:
    """返回模块中具有稳定名称的顶层声明集合。"""

    return {
        name
        for declaration in module.declarations
        if isinstance(name := getattr(declaration, "name", None), str)
    }


def _queue_instance(
    instance: HirFunction,
    pending: list[HirFunction],
    existing_names: set[str],
    pending_names: set[str],
) -> None:
    """按首次发现顺序登记尚未进入模块的 specialization。"""

    if instance.name in existing_names or instance.name in pending_names:
        return
    pending_names.add(instance.name)
    pending.append(instance)


def _bind_call_to_instance(
    expression: HirCall,
    callee: HirNameRef,
    instance: HirFunction,
    *,
    consume_kwargs: bool,
) -> None:
    """让调用点的名称与解析结果共同指向生成实例。"""

    expression.resolved_func = instance
    callee.resolved_def = instance
    callee.name = instance.name
    if consume_kwargs:
        expression.kwargs = {}


class Monomorphizer:
    """扫描静态调用点，并为实际使用的类型生成具体函数。"""

    def __init__(self) -> None:
        self._instances: dict[str, HirFunction] = {}

    def process(self, module: HirModule) -> HirModule:
        """在模块内生成并附加首次出现的 specialization。

        Args:
            module: 已完成初次名称解析和类型推导的 HIR 模块。

        Returns:
            附加生成函数后的同一个模块对象。
        """

        existing_names = _named_declarations(module)
        pending_names: set[str] = set()
        pending: list[HirFunction] = []
        for decl in module.declarations:
            if isinstance(decl, HirFunction):
                self._find_and_monomorphize(
                    decl,
                    pending,
                    existing_names,
                    pending_names,
                )

        module.declarations.extend(pending)
        return module

    def _find_and_monomorphize(
        self,
        func: HirFunction,
        pending: list[HirFunction],
        existing_names: set[str],
        pending_names: set[str],
    ) -> None:
        for stmt in func.body:
            self._scan_stmt(stmt, pending, existing_names, pending_names)

    def _scan_stmt(
        self,
        stmt: HirStatement,
        pending: list[HirFunction],
        existing_names: set[str],
        pending_names: set[str],
    ) -> None:
        if isinstance(stmt, HirExprStmt):
            self._scan_expr(stmt.expr, pending, existing_names, pending_names)
        elif isinstance(stmt, HirReturn):
            if stmt.value is not None:
                self._scan_expr(stmt.value, pending, existing_names, pending_names)
        elif isinstance(stmt, HirVarDecl):
            if stmt.initializer is not None:
                self._scan_expr(stmt.initializer, pending, existing_names, pending_names)
        elif isinstance(stmt, HirAssign):
            self._scan_expr(stmt.value, pending, existing_names, pending_names)
        elif isinstance(stmt, HirIf):
            self._scan_expr(stmt.cond, pending, existing_names, pending_names)
            for nested in stmt.then_body:
                self._scan_stmt(nested, pending, existing_names, pending_names)
            for _, body in stmt.elif_clauses:
                for nested in body:
                    self._scan_stmt(nested, pending, existing_names, pending_names)
            for nested in stmt.else_body or ():
                self._scan_stmt(nested, pending, existing_names, pending_names)
        elif isinstance(stmt, HirMatch):
            self._scan_expr(stmt.subject, pending, existing_names, pending_names)
            for case in stmt.cases:
                if case.pattern_expr is not None:
                    self._scan_expr(case.pattern_expr, pending, existing_names, pending_names)
                if case.guard is not None:
                    self._scan_expr(case.guard, pending, existing_names, pending_names)
                for nested in case.body:
                    self._scan_stmt(nested, pending, existing_names, pending_names)
        elif isinstance(stmt, HirWhile):
            self._scan_expr(stmt.cond, pending, existing_names, pending_names)
            for nested in stmt.body:
                self._scan_stmt(nested, pending, existing_names, pending_names)
        elif isinstance(stmt, HirFor):
            self._scan_expr(stmt.iterable, pending, existing_names, pending_names)
            for nested in stmt.body:
                self._scan_stmt(nested, pending, existing_names, pending_names)

    def _scan_expr(
        self,
        expr: HirExpression,
        pending: list[HirFunction],
        existing_names: set[str],
        pending_names: set[str],
    ) -> None:
        if isinstance(expr, HirCall):
            if isinstance(expr.callee, HirNameRef):
                target = expr.resolved_func or expr.callee.resolved_def
                if isinstance(target, HirFunction) and any(p.is_args for p in target.params):
                    instance = self._get_or_create_varargs_instance(target, expr.args, expr.kwargs)
                    if instance is not None:
                        _queue_instance(instance, pending, existing_names, pending_names)
                        _bind_call_to_instance(
                            expr,
                            expr.callee,
                            instance,
                            consume_kwargs=True,
                        )
                elif isinstance(target, HirFunction) and target.generic_params:
                    type_args = self._infer_type_args(target, expr.args)
                    if type_args:
                        instance = self._get_or_create_instance(target, type_args)
                        if instance.name not in existing_names:
                            _queue_instance(instance, pending, existing_names, pending_names)
                            _bind_call_to_instance(
                                expr,
                                expr.callee,
                                instance,
                                consume_kwargs=False,
                            )
            for arg in expr.args:
                self._scan_expr(arg, pending, existing_names, pending_names)
            for arg in expr.kwargs.values():
                self._scan_expr(arg, pending, existing_names, pending_names)
        elif isinstance(expr, HirBinOp):
            self._scan_expr(expr.left, pending, existing_names, pending_names)
            self._scan_expr(expr.right, pending, existing_names, pending_names)
        elif isinstance(expr, HirUnaryOp):
            self._scan_expr(expr.operand, pending, existing_names, pending_names)

    def _infer_type_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
    ) -> dict[str, HirType] | None:
        if not func.generic_params:
            return None
        type_args: dict[str, HirType] = {}
        for i, gp in enumerate(func.generic_params):
            if i < len(args):
                arg = args[i]
                if isinstance(arg, HirLiteral):
                    k = arg.kind
                    if k == "int":
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.INT64)
                    elif k == "float":
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
                    elif k == "bool":
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    elif k == "str":
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(arg, HirNameRef) and arg.resolved_def:
                    if isinstance(arg.resolved_def, HirVarDecl) and arg.resolved_def.resolved_type:
                        type_args[gp.name] = arg.resolved_def.resolved_type
        return type_args if len(type_args) == len(func.generic_params) else None
    
    def _get_or_create_instance(
        self,
        func: HirFunction,
        type_args: dict[str, HirType],
    ) -> HirFunction:
        type_key = "_".join(str(value).replace(" ", "") for value in type_args.values())
        key = f"{func.name}_{type_key}"
        if key in self._instances:
            return self._instances[key]

        instance = copy.deepcopy(func)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = (
            self._substitute_type_args(instance.return_type, type_args)
            if instance.return_type is not None
            else None
        )
        for param in instance.params:
            if param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
        self._instances[key] = instance
        return instance

    def _substitute_type_args(self, typ: HirType, type_args: dict[str, HirType]) -> HirType:
        typ = copy.deepcopy(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self._substitute_type_args(type_arg, type_args)
                for type_arg in typ.type_args
            ]
            return typ
        if isinstance(
            typ,
            (
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirConstType,
                HirTypeObjectType,
                HirListType,
                HirIListType,
                HirSetType,
            ),
        ):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._substitute_type_args(typ.key, type_args)
            typ.value = self._substitute_type_args(typ.value, type_args)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [
                self._substitute_type_args(element, type_args)
                for element in typ.elements
            ]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._substitute_type_args(member, type_args) for member in typ.members]
            return typ
        return typ

    def _get_or_create_varargs_instance(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs or {}
        vararg_index = next((i for i, p in enumerate(func.params) if p.is_args), None)
        if vararg_index is None:
            return None
        fixed_prefix = func.params[:vararg_index]
        vararg_args = args[vararg_index:]
        type_key = "_".join(
            self._type_key(getattr(arg, "resolved_type", None))
            for arg in vararg_args
        ) or "empty"
        kw_key = "_".join(
            f"{name}_{self._expr_key(value)}"
            for name, value in sorted(kwargs.items())
        )
        key = (
            f"{func.name}__va_{len(vararg_args)}_{type_key}"
            f"{'__kw_' + kw_key if kw_key else ''}"
        )
        if key in self._instances:
            return self._instances[key]

        instance = copy.deepcopy(func)
        vararg_name = func.params[vararg_index].name
        generated_params = [
            HirParam(
                name=f"_{vararg_name}_{i}",
                type_annotation=getattr(arg, "resolved_type", None),
            )
            for i, arg in enumerate(vararg_args)
        ]
        post_defaults = {
            param.name: copy.deepcopy(param.default)
            for param in func.params[vararg_index + 1 :]
            if param.default is not None
        }
        for name, value in kwargs.items():
            if name in post_defaults:
                post_defaults[name] = copy.deepcopy(value)
            elif not any(p.name == name for p in fixed_prefix):
                raise ValueError(f"Unknown keyword argument {name} for {func.name}")
        instance.name = key
        instance.params = copy.deepcopy(fixed_prefix) + generated_params
        instance.generic_params = []
        instance.is_template = False
        instance._varargs_instance = True
        instance._varargs_template = func
        instance.body = self._rewrite_varargs_body(
            instance.body,
            vararg_name,
            generated_params,
            post_defaults,
            func.name,
        )
        for stmt in instance.body:
            self._clear_inferred(stmt)
        self._instances[key] = instance
        return instance

    def _rewrite_varargs_body(
        self,
        body: list[HirStatement],
        vararg_name: str,
        generated_params: list[HirParam],
        defaults: dict[str, HirExpression],
        func_name: str,
    ) -> list[HirStatement]:
        """展开静态 varargs 循环，并替换调用点已消费的默认参数。"""

        rewritten: list[HirStatement] = []
        for stmt in body:
            if (
                isinstance(stmt, HirFor)
                and isinstance(stmt.iterable, HirNameRef)
                and stmt.iterable.name == vararg_name
            ):
                for i, param in enumerate(generated_params):
                    loop_body = copy.deepcopy(stmt.body)
                    if func_name == "print":
                        loop_body = self._without_print_sep(loop_body)
                        if i > 0 and "sep" in defaults:
                            rewritten.append(
                                HirExprStmt(
                                    expr=HirCall(
                                        callee=HirNameRef(name="_print"),
                                        args=[copy.deepcopy(defaults["sep"])],
                                    )
                                )
                            )
                    replacement = HirNameRef(name=param.name)
                    replacement.resolved_type = param.type_annotation
                    for inner in loop_body:
                        rewritten.append(
                            self._substitute_names(
                                inner,
                                {stmt.target: replacement, **defaults},
                            )
                        )
            else:
                rewritten.append(self._substitute_names(copy.deepcopy(stmt), defaults))
        return rewritten

    def _without_print_sep(self, body: list[HirStatement]) -> list[HirStatement]:
        result: list[HirStatement] = []
        for stmt in body:
            if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
                call = stmt.expr
                if (
                    isinstance(call.callee, HirNameRef)
                    and call.callee.name == "_print"
                    and len(call.args) == 1
                ):
                    arg = call.args[0]
                    if isinstance(arg, HirNameRef) and arg.name == "sep":
                        continue
            result.append(stmt)
        return result

    def _substitute_names(
        self,
        node: HirNode,
        replacements: dict[str, HirExpression],
    ) -> HirNode:
        if isinstance(node, HirNameRef) and node.name in replacements:
            return copy.deepcopy(replacements[node.name])
        if isinstance(node, HirVarDecl):
            if node.initializer:
                node.initializer = self._substitute_names(node.initializer, replacements)
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_names(node.target, replacements)
            node.value = self._substitute_names(node.value, replacements)
            return node
        if isinstance(node, HirReturn):
            if node.value:
                node.value = self._substitute_names(node.value, replacements)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_names(node.expr, replacements)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_names(node.callee, replacements)
            node.args = [self._substitute_names(arg, replacements) for arg in node.args]
            node.kwargs = {
                name: self._substitute_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            return node
        if isinstance(node, HirNewExpr):
            if node.placement is not None:
                node.placement = self._substitute_names(node.placement, replacements)
            node.args = [self._substitute_names(arg, replacements) for arg in node.args]
            node.kwargs = {
                name: self._substitute_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_names(node.obj, replacements)
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_names(node.left, replacements)
            node.right = self._substitute_names(node.right, replacements)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_names(node.operand, replacements)
            return node
        if isinstance(node, HirIf):
            node.cond = self._substitute_names(node.cond, replacements)
            node.then_body = [self._substitute_names(s, replacements) for s in node.then_body]
            node.elif_clauses = [
                (
                    self._substitute_names(condition, replacements),
                    [self._substitute_names(stmt, replacements) for stmt in body],
                )
                for condition, body in node.elif_clauses
            ]
            if node.else_body:
                node.else_body = [
                    self._substitute_names(stmt, replacements)
                    for stmt in node.else_body
                ]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_names(node.subject, replacements)
            for case in node.cases:
                self._substitute_match_pattern_names(case, replacements)
                if case.guard is not None:
                    case.guard = self._substitute_names(case.guard, replacements)
                case.body = [
                    self._substitute_names(stmt, replacements)
                    for stmt in case.body
                ]
            return node
        return node

    def _substitute_match_pattern_names(
        self,
        case: HirMatchCase,
        replacements: dict[str, HirExpression],
    ) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_names(case.pattern_expr, replacements)
        for element in getattr(case, "pattern_elements", []):
            self._substitute_match_pattern_names(element, replacements)
        for pattern_field in getattr(case, "pattern_fields", []):
            self._substitute_match_pattern_names(pattern_field, replacements)

    def _type_key(self, typ: HirType | None) -> str:
        if typ is None:
            return "unknown"
        return (
            str(typ)
            .replace(" ", "")
            .replace("[", "")
            .replace("]", "")
            .replace(",", "_")
        )

    def _expr_key(self, expr: HirExpression) -> str:
        if isinstance(expr, HirLiteral):
            return (
                f"{expr.kind}_{expr.value!r}"
                .replace(" ", "")
                .replace("/", "_")
                .replace("\\", "bs")
            )
        return self._type_key(getattr(expr, "resolved_type", None))

    def _clear_inferred(self, node: HirNode) -> None:
        if isinstance(node, HirExpression):
            node.resolved_type = None
        if isinstance(node, HirNameRef):
            node.resolved_def = None
        for value in getattr(node, "__dict__", {}).values():
            if isinstance(value, HirNode):
                self._clear_inferred(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, HirNode):
                        self._clear_inferred(item)
                    elif isinstance(item, tuple):
                        for part in item:
                            if isinstance(part, HirNode):
                                self._clear_inferred(part)
                            elif isinstance(part, list):
                                for nested in part:
                                    if isinstance(nested, HirNode):
                                        self._clear_inferred(nested)
