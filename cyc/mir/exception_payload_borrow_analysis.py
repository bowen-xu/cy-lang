"""分析 zero-cost catch 中用户异常 payload 引用的借用安全性。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDel,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirExprStmt,
    HirFunction,
    HirIListType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirParam,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVarDecl,
)
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_contract import RECORD_ONLY_BINDING_FIELDS
from cyc.mir.exception_record_queries import expression_references_names

__all__: list[str] = [
    "ExceptionPayloadBorrowAnalysisMixin",
    "PayloadAliasState",
    "PayloadBorrowAnalyzer",
]

PayloadVisitKey = tuple[int, str, str]


@dataclass(slots=True)
class PayloadAliasState:
    """维护一条 payload 借用分析路径上的别名与递归状态。"""

    reference_names: set[str] = field(default_factory=set)
    container_names: set[str] = field(default_factory=set)
    local_alias_groups: dict[str, set[str]] = field(default_factory=dict)
    visiting: set[PayloadVisitKey] = field(default_factory=set)


@dataclass(slots=True)
class PayloadBorrowAnalyzer:
    """通过显式宿主能力分析 payload 引用是否安全地停留在 catch 生命周期内。"""

    host: ExceptionAnalysisHost
    state: PayloadAliasState = field(default_factory=PayloadAliasState)

    @property
    def _class_fields(self) -> dict[str, dict[str, int]]:
        """返回当前模块已解析的类字段布局。"""

        return self.host._class_fields

    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        """委托宿主规范化 HIR 类型。"""

        return self.host._canonical_type(typ)

    def _call_target_functions(self, call: HirCall) -> list[HirFunction]:
        """返回调用表达式的全部静态候选。"""

        return self.host._call_target_functions(call)

    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]:
        """委托宿主补齐静态调用参数。"""

        return self.host._complete_call_args(
            func,
            args,
            kwargs,
            skip_self=skip_self,
        )

    def _expr_is_payload_ref_container_literal(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
    ) -> bool:
        """委托宿主识别直接承载 payload 引用的容器 literal。"""

        return self.host._expr_is_payload_ref_container_literal(
            expr,
            payload_ref_names,
        )

    def _expr_references_names(
        self,
        expr: HirExpression | None,
        names: set[str],
    ) -> bool:
        """查询表达式是否引用目标名称集合。"""

        return expression_references_names(self.host, expr, names)

    def _stmt_expressions(self, stmt: HirStatement) -> list[HirExpression]:
        """返回语句直接拥有的表达式。"""

        return self.host._stmt_expressions(stmt)

    def _type_contains_ref_to_user_exception_class(
        self,
        typ: HirType | None,
        class_name: str,
        visiting: set[int] | None = None,
    ) -> bool:
        """委托宿主检查类型是否递归承载异常对象引用。"""

        return self.host._type_contains_ref_to_user_exception_class(
            typ,
            class_name,
            visiting,
        )

    def _walk_expressions(self, expr: HirExpression) -> Iterator[HirExpression]:
        """遍历表达式树。"""

        return self.host._walk_expressions(expr)

    def _walk_statements(
        self,
        body: list[HirStatement],
    ) -> Iterator[HirStatement]:
        """遍历语句树。"""

        return self.host._walk_statements(body)

    def _zero_cost_catch_binding_needs_dynamic_payload(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool:
        """委托 catch policy 判断 binding 是否需要动态 payload。"""

        return self.host._zero_cost_catch_binding_needs_dynamic_payload(
            caught_name,
            as_name,
            body,
            thrown_names,
        )

    def _zero_cost_catch_payload_class_name(
        self,
        caught_name: str | None,
    ) -> str | None:
        """返回静态可知的 catch payload 类名。"""

        return self.host._zero_cost_catch_payload_class_name(caught_name)

    def catch_return_is_supported(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement] | None = None,
        thrown_names: set[str] | None = None,
    ) -> bool:
        """判断 catch return 是否能维持静态 payload 借用。

        Args:
            caught_name: 被捕获的异常类型名。
            as_name: catch 绑定名。
            body: catch 语句列表。
            thrown_names: 当前路径上可能抛出的异常类型名。

        Returns:
            return 无需动态 payload 时返回 ``True``。
        """

        if self._zero_cost_catch_payload_class_name(caught_name) is not None:
            return True
        if caught_name not in BUILTIN_EXCEPTIONS:
            return False
        if not as_name:
            return True
        return (
            body is not None
            and not self._zero_cost_catch_binding_needs_dynamic_payload(
                caught_name,
                as_name,
                body,
                thrown_names,
            )
        )

    def return_escapes_payload_ref(
        self,
        stmt: HirReturn,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool:
        """判断 return 是否让 payload 引用逃逸。

        Args:
            stmt: 待检查的 return 语句。
            caught_name: 被捕获的异常类型名。
            as_name: catch 绑定名。
            aliases: 额外已知的绑定别名。
            body: 所属 catch 语句列表。

        Returns:
            payload 引用离开 catch 生命周期时返回 ``True``。
        """

        if not caught_name or not as_name or caught_name not in self._class_fields:
            return False
        value = stmt.value
        if value is None:
            return False
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, payload_ref_container_names = (
            self._payload_ref_escape_alias_info(
                body or [],
                payload_ref_names,
                caught_name,
                until_stmt=stmt,
            )
        )
        if self._return_syntactically_escapes_user_exception_payload_ref(
            value,
            ref_alias_names,
            payload_ref_container_names,
            caught_name,
        ):
            return True
        if not self._type_contains_ref_to_user_exception_class(
            value.resolved_type,
            caught_name,
        ):
            return False
        if self._expr_references_names(value, ref_alias_names):
            return True
        return self._expr_references_names(value, payload_ref_container_names)

    def statement_mutates_payload_ref(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """判断语句是否以不安全方式修改 payload 引用。

        Args:
            stmt: 待检查语句。
            caught_name: 被捕获的异常类型名。
            as_name: catch 绑定名。
            aliases: 额外已知的绑定别名。
            body: 所属 catch 语句列表。
            visiting: 当前递归调用访问集合。

        Returns:
            语句破坏 payload 借用安全时返回 ``True``。
        """

        if not caught_name or not as_name or caught_name not in self._class_fields:
            return False
        active_visiting = self.state.visiting if visiting is None else visiting
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        return self._stmt_uses_user_exception_payload_ref_lifetime_unsafely(
            stmt,
            ref_alias_names,
            container_alias_names,
            caught_name,
            visiting=active_visiting,
        )

    def statement_stores_payload_ref(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool:
        """判断语句是否把 payload 引用写入持久存储。

        Args:
            stmt: 待检查语句。
            caught_name: 被捕获的异常类型名。
            as_name: catch 绑定名。
            aliases: 额外已知的绑定别名。
            body: 所属 catch 语句列表。

        Returns:
            payload 引用可能越过 catch 生命周期时返回 ``True``。
        """

        if not caught_name or not as_name or caught_name not in self._class_fields:
            return False
        target_is_persistent_storage = False
        value = None
        if isinstance(stmt, HirVarDecl):
            target = stmt.redefined_target
            target_is_persistent_storage = target is not None and target.is_global
            value = stmt.initializer
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target = stmt.target.resolved_def
            target_is_persistent_storage = (
                isinstance(target, HirVarDecl) and target.is_global
            )
            value = stmt.value
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirAttr):
            value = stmt.value
            persistent_alias_names = self._persistent_storage_alias_names(
                body or [], until_stmt=stmt
            )
            target_is_persistent_storage = self._expr_targets_persistent_storage(
                stmt.target.obj,
                persistent_alias_names,
            )
        if not target_is_persistent_storage or value is None:
            persistent_alias_names = self._persistent_storage_alias_names(
                body or [], until_stmt=stmt
            )
            mutation_value = self._global_payload_ref_mutation_value(
                stmt,
                persistent_alias_names=persistent_alias_names,
            )
            if mutation_value is None:
                return False
            value = mutation_value
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        if self._return_syntactically_escapes_user_exception_payload_ref(
            value,
            ref_alias_names,
            container_alias_names,
            caught_name,
        ):
            return True
        return self._expr_yields_payload_ref_alias(
            value,
            ref_alias_names,
            container_alias_names,
            caught_name,
        )

    def _global_payload_ref_mutation_value(
        self,
        stmt: HirStatement,
        *,
        persistent_alias_names: set[str] | None = None,
    ) -> HirExpression | None:
        persistent_alias_names = persistent_alias_names or set()
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirSubscript)
            and self._expr_targets_persistent_storage(
                stmt.target.obj,
                persistent_alias_names,
            )
        ):
            return stmt.value
        if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
            call = stmt.expr
            callee = call.callee
            if (
                isinstance(callee, HirAttr)
                and callee.name in {"append", "add"}
                and self._expr_targets_persistent_storage(
                    callee.obj, persistent_alias_names
                )
                and len(call.args) == 1
            ):
                return call.args[0]
        return None

    def _persistent_storage_alias_names(
        self,
        body: list[HirStatement],
        *,
        until_stmt: HirStatement | None = None,
    ) -> set[str]:
        aliases: set[str] = set()
        for stmt in self._walk_statements(body):
            if until_stmt is not None and stmt is until_stmt:
                break
            target_name = None
            value = None
            if isinstance(stmt, HirVarDecl):
                target_name = stmt.name
                value = stmt.initializer
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
                target_name = stmt.target.name
                value = stmt.value
            if target_name is None:
                continue
            if self._expr_targets_persistent_storage(value, aliases):
                aliases.add(target_name)
            else:
                aliases.discard(target_name)
        return aliases

    def statement_passes_payload_ref_to_call(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """判断语句是否把 payload 引用传给不安全调用。

        Args:
            stmt: 待检查语句。
            caught_name: 被捕获的异常类型名。
            as_name: catch 绑定名。
            aliases: 额外已知的绑定别名。
            body: 所属 catch 语句列表。
            visiting: 当前递归调用访问集合。

        Returns:
            调用可能让 payload 引用逃逸或被修改时返回 ``True``。
        """

        if not caught_name or not as_name or caught_name not in self._class_fields:
            return False
        active_visiting = self.state.visiting if visiting is None else visiting
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                if self._payload_ref_container_mutation(node) is not None:
                    continue
                receiver = self._payload_ref_method_receiver(node)
                if (
                    receiver is not None
                    and self._expr_yields_payload_ref_alias(
                        receiver,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    )
                    and not self._payload_ref_method_receiver_is_safe_read_only(
                        node,
                        caught_name,
                        visiting=active_visiting,
                    )
                ):
                    return True
                for unpack_temp in node.unpack_temporaries:
                    if not isinstance(unpack_temp, HirVarDecl):
                        continue
                    if self._expr_yields_payload_ref_alias(
                        unpack_temp.initializer,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    ):
                        return True
                call_args = [
                    *node.args,
                    *(node.kwargs or {}).values(),
                    *(kw_arg.value for kw_arg in node.kw_unpack_args),
                ]
                for arg in call_args:
                    arg_is_payload_ref_or_container = (
                        self._expr_yields_payload_ref_alias(
                            arg,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                        )
                        or self._return_syntactically_escapes_user_exception_payload_ref(
                            arg,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                        )
                    )
                    if not arg_is_payload_ref_or_container:
                        continue
                    if not self._payload_ref_call_arg_is_safe_read_only(
                        node,
                        arg,
                        caught_name,
                        visiting=active_visiting,
                    ):
                        return True
        return False

    def _payload_ref_call_arg_is_safe_read_only(
        self,
        call: HirCall,
        arg: HirExpression,
        caught_name: str,
        *,
        visiting: set[PayloadVisitKey],
    ) -> bool:
        if self._payload_ref_call_arg_is_safe_builtin_container_len(
            call, arg, caught_name
        ):
            return True
        targets = self._call_target_functions(call)
        if not targets:
            return False
        for target in targets:
            param = self._payload_ref_call_param_for_arg(call, target, arg)
            if param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                param.name,
                caught_name,
                visiting=visiting,
            ):
                return False
        return True

    def _payload_ref_method_receiver(self, call: HirCall) -> HirExpression | None:
        callee = call.callee
        if not isinstance(callee, HirAttr):
            return None
        receiver = call.runtime_dispatch.cref_method_receiver or callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            return receiver.source
        return receiver

    def _payload_ref_method_receiver_is_safe_read_only(
        self,
        call: HirCall,
        caught_name: str,
        *,
        visiting: set[PayloadVisitKey],
    ) -> bool:
        if self._payload_ref_method_receiver(call) is None:
            return False
        targets = self._call_target_functions(call)
        if not targets:
            return False
        for target in targets:
            if target.symbol_identity.owner_name != caught_name:
                return False
            if not decorators_mark_const_method(target.decorator_calls):
                return False
            params = target.params
            if not params or params[0].name != "self":
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                params[0].name,
                caught_name,
                visiting=visiting,
                require_param_ref_type=False,
            ):
                return False
        return True

    def _payload_ref_call_arg_is_safe_builtin_container_len(
        self,
        call: HirCall,
        arg: HirExpression,
        caught_name: str,
    ) -> bool:
        if not isinstance(call.callee, HirNameRef) or call.callee.name != "len":
            return False
        if call.kwargs or call.kw_unpack_args:
            return False
        raw_args = call.args
        if len(raw_args) != 1 or raw_args[0] is not arg:
            return False
        typ = self._canonical_type(arg.resolved_type)
        if not isinstance(
            typ,
            (
                HirListType,
                HirIListType,
                HirDictType,
                HirTupleType,
                HirSetType,
                HirArrayType,
            ),
        ):
            return False
        return self._type_contains_ref_to_user_exception_class(typ, caught_name)

    def _payload_ref_call_param_for_arg(
        self,
        call: HirCall,
        target: HirFunction,
        arg: HirExpression,
    ) -> HirParam | None:
        raw_args = call.args
        kwargs = call.kwargs
        if call.kw_unpack_args:
            return None
        params = [
            param
            for param in target.params
            if not param.is_args and not param.is_kwargs
        ]
        skip_self = (
            bool(params)
            and params[0].name == "self"
            and len(params) == len(raw_args) + 1
        )
        completed_args = self._complete_call_args(
            target,
            raw_args,
            kwargs,
            skip_self=skip_self,
        )
        if arg in raw_args:
            raw_index = raw_args.index(arg)
            param_index = raw_index + (1 if skip_self else 0)
            if param_index < len(params):
                return params[param_index]
        if arg in kwargs.values():
            for name, value in kwargs.items():
                if value is not arg:
                    continue
                return next((param for param in params if param.name == name), None)
        if arg in completed_args:
            index = completed_args.index(arg)
            if skip_self:
                index += 1
            if index < len(params):
                return params[index]
        return None

    def _function_uses_user_exception_payload_ref_param_read_only(
        self,
        func: HirFunction,
        param_name: str,
        caught_name: str,
        *,
        visiting: set[PayloadVisitKey],
        require_param_ref_type: bool = True,
        allow_direct_borrowed_return: bool = False,
        allow_direct_borrowed_container_return: bool = False,
    ) -> bool:
        key = (id(func), param_name, caught_name)
        if key in visiting:
            return False
        param = next((param for param in func.params if param.name == param_name), None)
        if param is None:
            return False
        if (
            require_param_ref_type
            and not self._type_contains_ref_to_user_exception_class(
                param.type_annotation or param.resolved_type,
                caught_name,
            )
        ):
            return False
        body = func.body
        visiting.add(key)
        try:
            for nested in self._walk_statements(body):
                ref_alias_names, container_alias_names = (
                    self._payload_ref_escape_alias_info(
                        body,
                        {param_name},
                        caught_name,
                        until_stmt=nested,
                        visiting=visiting,
                    )
                )
                if self._stmt_uses_user_exception_payload_ref_mutably(
                    nested,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                    visiting=visiting,
                ):
                    return False
                if self.statement_stores_payload_ref(
                    nested,
                    caught_name,
                    param_name,
                    body=body,
                ):
                    return False
                if self.statement_passes_payload_ref_to_call(
                    nested,
                    caught_name,
                    param_name,
                    body=body,
                    visiting=visiting,
                ):
                    return False
                if isinstance(nested, HirReturn):
                    returns_payload_ref = self.return_escapes_payload_ref(
                        nested,
                        caught_name,
                        param_name,
                        body=body,
                    )
                    direct_borrowed_ref_return = (
                        allow_direct_borrowed_return
                        and self._expr_is_direct_borrowed_payload_ref_return(
                            nested.value,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                            visiting=visiting,
                        )
                    )
                    direct_borrowed_container_return = (
                        allow_direct_borrowed_container_return
                        and self._expr_is_direct_borrowed_payload_ref_container_return(
                            nested.value,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                            visiting=visiting,
                        )
                    )
                    if (
                        returns_payload_ref
                        and not direct_borrowed_ref_return
                        and not direct_borrowed_container_return
                    ):
                        return False
                if isinstance(nested, HirRaise) and self._expr_yields_payload_ref_alias(
                    nested.expr,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                ):
                    return False
            return True
        finally:
            visiting.remove(key)

    def _expr_is_direct_borrowed_payload_ref_return(
        self,
        expr: HirExpression | None,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
        *,
        visiting: set[PayloadVisitKey],
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in ref_alias_names
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(expr.target, ref_alias_names)
        if not isinstance(expr, HirCall):
            return False
        if not self._type_contains_ref_to_user_exception_class(
            expr.resolved_type,
            caught_name,
        ):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        raw_args = expr.args
        kwargs = expr.kwargs
        if expr.kw_unpack_args:
            return False
        receiver = self._payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self._expr_is_payload_ref_alias(receiver, ref_alias_names)
            or self._expr_yields_payload_ref_alias(
                receiver,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
        )
        if receiver_is_payload_ref:
            for target in targets:
                if target.symbol_identity.owner_name != caught_name:
                    return False
                if not decorators_mark_const_method(target.decorator_calls):
                    return False
                params = target.params
                if not params or params[0].name != "self":
                    return False
                if not self._function_uses_user_exception_payload_ref_param_read_only(
                    target,
                    params[0].name,
                    caught_name,
                    visiting=visiting,
                    require_param_ref_type=False,
                    allow_direct_borrowed_return=True,
                    allow_direct_borrowed_container_return=True,
                ):
                    return False
            return True
        candidate_args = [
            arg
            for arg in [*raw_args, *kwargs.values()]
            if self._expr_yields_payload_ref_alias(
                arg,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
            and not self._expr_yields_payload_ref_container_alias(
                arg,
                container_alias_names,
            )
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self._payload_ref_call_param_for_arg(expr, target, arg)
                if param is not None:
                    target_param = param
                    break
            if target_param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                target_param.name,
                caught_name,
                visiting=visiting,
                allow_direct_borrowed_return=True,
            ):
                return False
        return True

    def _expr_is_direct_borrowed_payload_ref_container_return(
        self,
        expr: HirExpression | None,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
        *,
        visiting: set[PayloadVisitKey],
    ) -> bool:
        if self._expr_is_payload_ref_container_literal(
            expr, ref_alias_names | container_alias_names
        ):
            return True
        typ = self._canonical_type(expr.resolved_type if expr is not None else None)
        has_payload_ref_container_type = (
            self._type_is_user_exception_payload_ref_container(
                typ,
                caught_name,
            )
        )
        if (
            has_payload_ref_container_type
            and self._expr_yields_payload_ref_container_alias(
                expr, container_alias_names
            )
        ):
            return True
        if not isinstance(expr, HirCall):
            return has_payload_ref_container_type
        if expr.kw_unpack_args:
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        if not has_payload_ref_container_type and not all(
            self._type_is_user_exception_payload_ref_container(
                target.return_type,
                caught_name,
            )
            for target in targets
        ):
            return False
        raw_args = expr.args
        kwargs = expr.kwargs
        receiver = self._payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self._expr_is_payload_ref_alias(receiver, ref_alias_names)
            or self._expr_yields_payload_ref_alias(
                receiver,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
        )
        if receiver_is_payload_ref:
            for target in targets:
                if target.symbol_identity.owner_name != caught_name:
                    return False
                if not decorators_mark_const_method(target.decorator_calls):
                    return False
                params = target.params
                if not params or params[0].name != "self":
                    return False
                if not self._function_uses_user_exception_payload_ref_param_read_only(
                    target,
                    params[0].name,
                    caught_name,
                    visiting=visiting,
                    require_param_ref_type=False,
                    allow_direct_borrowed_container_return=True,
                ):
                    return False
            return True
        candidate_args = [
            arg
            for arg in [*raw_args, *kwargs.values()]
            if self._expr_yields_payload_ref_alias(
                arg,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
            or self._expr_yields_payload_ref_container_alias(arg, container_alias_names)
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self._payload_ref_call_param_for_arg(expr, target, arg)
                if param is not None:
                    target_param = param
                    break
            if target_param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                target_param.name,
                caught_name,
                visiting=visiting,
                allow_direct_borrowed_return=True,
                allow_direct_borrowed_container_return=True,
            ):
                return False
        return True

    def _type_is_user_exception_payload_ref_container(
        self,
        typ: HirType | None,
        caught_name: str,
    ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(
            typ,
            (
                HirListType,
                HirIListType,
                HirDictType,
                HirTupleType,
                HirSetType,
                HirArrayType,
            ),
        ) and self._type_contains_ref_to_user_exception_class(typ, caught_name)

    def _return_syntactically_escapes_user_exception_payload_ref(
        self,
        expr: HirExpression | None,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
    ) -> bool:
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            return expr.name in ref_alias_names or expr.name in container_alias_names
        if isinstance(expr, HirAttr):
            if self._expr_references_names(expr.obj, container_alias_names):
                return self._expr_yields_payload_ref_alias(
                    expr,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                ) or self._expr_yields_payload_ref_container_alias(
                    expr, container_alias_names
                )
            return False
        if self._expr_yields_payload_ref_container_alias(expr, container_alias_names):
            return True
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(
                expr.target, ref_alias_names | container_alias_names
            )
        if self._expr_yields_payload_ref_alias(
            expr,
            ref_alias_names,
            container_alias_names,
            caught_name,
        ):
            return True
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    element,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirArrayConsExpr):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    element,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for element in (expr.elements or [])
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    key,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                or self._return_syntactically_escapes_user_exception_payload_ref(
                    value,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for key, value in expr.entries
            )
        return False

    def _stmt_uses_user_exception_payload_ref_mutably(
        self,
        stmt: HirStatement,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        active_visiting = self.state.visiting if visiting is None else visiting
        tracked_names = ref_alias_names | container_alias_names
        if not tracked_names:
            return False
        if isinstance(stmt, HirDel) and self._expr_references_names(
            stmt.target, tracked_names
        ):
            return True
        if (
            isinstance(stmt, HirAssign)
            and not isinstance(stmt.target, HirNameRef)
            and self._expr_references_names(stmt.target, tracked_names)
        ):
            return True
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                callee = node.callee
                if not isinstance(callee, HirAttr):
                    continue
                receiver = self._payload_ref_method_receiver(node)
                if receiver is None:
                    receiver = callee.obj
                if self._expr_references_names(receiver, tracked_names):
                    if (
                        caught_name is not None
                        and self._payload_ref_method_receiver_is_safe_read_only(
                            node,
                            caught_name,
                            visiting=active_visiting,
                        )
                    ):
                        continue
                    return True
        return False

    def _stmt_uses_user_exception_payload_ref_lifetime_unsafely(
        self,
        stmt: HirStatement,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        active_visiting = self.state.visiting if visiting is None else visiting
        if not ref_alias_names and not container_alias_names:
            return False
        if isinstance(stmt, HirDel):
            return self._expr_references_names(
                stmt.target,
                ref_alias_names | container_alias_names,
            )
        if isinstance(stmt, HirAssign) and not isinstance(stmt.target, HirNameRef):
            if (
                isinstance(stmt.target, HirAttr)
                and self._payload_ref_mutated_container_name(stmt.target.obj)
                in container_alias_names
                and (
                    caught_name is not None
                    and self._expr_yields_payload_ref_alias(
                        stmt.value,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    )
                    or self._expr_yields_payload_ref_container_alias(
                        stmt.value,
                        container_alias_names,
                    )
                )
            ):
                return False
            if self._assign_targets_user_exception_record_field_shadow(
                stmt.target,
                ref_alias_names,
                caught_name,
            ):
                return False
            if self._expr_references_names(stmt.target, ref_alias_names):
                return True
            if not isinstance(
                stmt.target, HirSubscript
            ) and self._expr_references_names(stmt.target, container_alias_names):
                return True
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                callee = node.callee
                if not isinstance(callee, HirAttr):
                    continue
                receiver = self._payload_ref_method_receiver(node)
                if receiver is None:
                    receiver = callee.obj
                if self._expr_references_names(receiver, ref_alias_names):
                    if (
                        caught_name is not None
                        and self._payload_ref_method_receiver_is_safe_read_only(
                            node,
                            caught_name,
                            visiting=active_visiting,
                        )
                    ):
                        continue
                    return True
                if self._expr_references_names(receiver, container_alias_names):
                    if isinstance(receiver, HirNameRef) and callee.name in {
                        "append",
                        "add",
                    }:
                        continue
                    return True
        return False

    def _assign_targets_user_exception_record_field_shadow(
        self,
        target: HirExpression,
        ref_alias_names: set[str],
        caught_name: str | None,
    ) -> bool:
        if caught_name is None or not isinstance(target, HirAttr):
            return False
        if target.name not in RECORD_ONLY_BINDING_FIELDS:
            return False
        if target.name not in self._class_fields.get(caught_name, {}):
            return False
        return self._expr_references_names(target.obj, ref_alias_names)

    def _expr_targets_global_storage(self, expr: HirExpression | None) -> bool:
        if isinstance(expr, HirNameRef):
            declaration = expr.resolved_def
            return isinstance(declaration, HirVarDecl) and declaration.is_global
        if isinstance(expr, HirSubscript):
            return self._expr_targets_global_storage(expr.obj)
        if isinstance(expr, HirAttr):
            return self._expr_targets_global_storage(expr.obj)
        return False

    def _expr_targets_persistent_storage(
        self,
        expr: HirExpression | None,
        aliases: set[str],
    ) -> bool:
        if self._expr_targets_global_storage(expr):
            return True
        if isinstance(expr, HirNameRef):
            return expr.name in aliases
        if isinstance(expr, HirSubscript):
            return self._expr_targets_persistent_storage(expr.obj, aliases)
        if isinstance(expr, HirAttr):
            return self._expr_targets_persistent_storage(expr.obj, aliases)
        return False

    def _payload_ref_escape_alias_info(
        self,
        body: list[HirStatement],
        payload_ref_names: set[str],
        caught_name: str,
        *,
        until_stmt: HirStatement | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> tuple[set[str], set[str]]:
        if not payload_ref_names:
            return set(), set()
        alias_state = PayloadAliasState(
            reference_names=set(payload_ref_names),
            visiting=self.state.visiting if visiting is None else visiting,
        )
        known_ref_names = alias_state.reference_names
        container_names = alias_state.container_names
        local_alias_groups = alias_state.local_alias_groups

        def reset_local_alias(name: str) -> None:
            linked = set(local_alias_groups.get(name, {name}))
            for other in linked:
                if other == name:
                    continue
                other_group = set(local_alias_groups.get(other, {other}))
                other_group.discard(name)
                if len(other_group) > 1:
                    for member in other_group:
                        local_alias_groups[member] = set(other_group)
                else:
                    _ = local_alias_groups.pop(other, None)
            _ = local_alias_groups.pop(name, None)

        def link_local_alias(lhs: str, rhs: str) -> None:
            linked = set(local_alias_groups.get(lhs, {lhs})) | set(
                local_alias_groups.get(rhs, {rhs})
            )
            for name in linked:
                local_alias_groups[name] = set(linked)

        def local_alias_group(name: str) -> set[str]:
            return set(local_alias_groups.get(name, {name}))

        for stmt in self._walk_statements(body):
            if until_stmt is not None and stmt is until_stmt:
                break
            target_name = None
            value = None
            target_is_container_mutation = False
            if isinstance(stmt, HirVarDecl):
                target_name = stmt.name
                value = stmt.initializer
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
                target_name = stmt.target.name
                value = stmt.value
            elif isinstance(stmt, HirAssign) and isinstance(
                stmt.target,
                (HirSubscript, HirAttr),
            ):
                target_name = self._payload_ref_mutated_container_name(stmt.target.obj)
                value = stmt.value
                target_is_container_mutation = True
            elif isinstance(stmt, HirExprStmt):
                mutation = self._payload_ref_container_mutation(stmt.expr)
                if mutation is not None:
                    target_name, value = mutation
                    target_is_container_mutation = True
            if target_name is None:
                continue
            value_is_payload_ref = self._expr_is_payload_ref_alias(
                value,
                known_ref_names,
            ) or self._expr_yields_payload_ref_alias(
                value,
                known_ref_names,
                container_names,
                caught_name,
            )
            value_is_payload_container = (
                self._expr_is_payload_ref_container_alias(
                    value,
                    container_names,
                )
                or self._expr_yields_payload_ref_container_alias(
                    value,
                    container_names,
                )
                or self._expr_is_payload_ref_container_literal(
                    value,
                    known_ref_names | container_names,
                )
                or self._expr_is_direct_borrowed_payload_ref_container_return(
                    value,
                    known_ref_names,
                    container_names,
                    caught_name,
                    visiting=alias_state.visiting,
                )
            )
            if target_is_container_mutation:
                for name in local_alias_group(target_name):
                    if value_is_payload_ref or value_is_payload_container:
                        container_names.add(name)
                        known_ref_names.discard(name)
                    else:
                        container_names.discard(name)
                        known_ref_names.discard(name)
                continue
            reset_local_alias(target_name)
            if value_is_payload_ref:
                known_ref_names.add(target_name)
                container_names.discard(target_name)
            elif value_is_payload_container:
                container_names.add(target_name)
                known_ref_names.discard(target_name)
            else:
                container_names.discard(target_name)
                known_ref_names.discard(target_name)
                if isinstance(value, HirNameRef):
                    link_local_alias(target_name, value.name)
        return known_ref_names, container_names

    def _payload_ref_mutated_container_name(
        self,
        expr: HirExpression | None,
    ) -> str | None:
        if isinstance(expr, HirNameRef):
            return expr.name
        return None

    def _payload_ref_container_mutation(
        self,
        expr: HirExpression | None,
    ) -> tuple[str, HirExpression] | None:
        if not isinstance(expr, HirCall):
            return None
        callee = expr.callee
        if (
            isinstance(callee, HirAttr)
            and callee.name in {"append", "add"}
            and len(expr.args) == 1
            and not expr.kwargs
            and not expr.kw_unpack_args
        ):
            target_name = self._payload_ref_mutated_container_name(callee.obj)
            if target_name is not None:
                return target_name, expr.args[0]
        return None

    def _expr_is_payload_ref_alias(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
    ) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in payload_ref_names

    def _expr_is_payload_ref_container_alias(
        self,
        expr: HirExpression | None,
        container_names: set[str],
    ) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in container_names

    def _expr_yields_payload_ref_container_alias(
        self,
        expr: HirExpression | None,
        container_names: set[str],
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return False
        if isinstance(expr, HirNameRef):
            return expr.name in container_names
        if isinstance(expr, HirAttr):
            return self._expr_references_names(expr.obj, container_names)
        if isinstance(expr, HirSubscript):
            return self._expr_references_names(expr.obj, container_names)
        return False

    def _expr_yields_payload_ref_alias(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
        container_names: set[str],
        caught_name: str,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return False
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(
                expr.target, payload_ref_names | container_names
            )
        if not self._expr_references_names(expr, payload_ref_names | container_names):
            return False
        return self._type_contains_ref_to_user_exception_class(
            expr.resolved_type,
            caught_name,
        )


def _payload_borrow_analyzer(
    host: ExceptionAnalysisHost,
    visiting: set[PayloadVisitKey] | None = None,
) -> PayloadBorrowAnalyzer:
    """建立共享当前递归访问集合的分析器。"""

    state = PayloadAliasState(
        visiting=set() if visiting is None else visiting,
    )
    return PayloadBorrowAnalyzer(host, state)


class ExceptionPayloadBorrowAnalysisMixin:
    """向 exception lowering facade 提供 payload 借用安全分析入口。"""

    def _zero_cost_catch_return_is_supported(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool:
        """判断 catch 中的 return 是否保持 payload 借用安全。"""

        return _payload_borrow_analyzer(self).catch_return_is_supported(
            caught_name,
            as_name,
            body,
            thrown_names,
        )

    def _return_escapes_user_exception_payload_ref(
        self: ExceptionAnalysisHost,
        stmt: HirReturn,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool:
        """判断 return 是否让 payload 引用越过 catch 生命周期。"""

        return _payload_borrow_analyzer(self).return_escapes_payload_ref(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
        )

    def _stmt_mutates_user_exception_payload_ref(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """判断语句是否以不安全方式修改 payload 引用。"""

        return _payload_borrow_analyzer(
            self,
            visiting,
        ).statement_mutates_payload_ref(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
        )

    def _stmt_stores_user_exception_payload_ref_to_persistent_storage(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool:
        """判断语句是否把 payload 引用写入持久存储。"""

        analyzer = _payload_borrow_analyzer(self)
        return analyzer.statement_stores_payload_ref(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
        )

    def _stmt_passes_user_exception_payload_ref_to_call(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """判断语句是否把 payload 引用传入不安全调用。"""

        return _payload_borrow_analyzer(
            self,
            visiting,
        ).statement_passes_payload_ref_to_call(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
        )
