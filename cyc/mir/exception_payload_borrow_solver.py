"""求解 exception payload 借用在调用图中的递归安全关系。"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirDel,
    HirExpression,
    HirExprStmt,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirStatement,
    HirSubscript,
    HirVarDecl,
)
from cyc.mir.exception_payload_borrow_contract import PayloadAliasState, PayloadVisitKey
from cyc.mir.exception_payload_borrow_host import PayloadAliasQueryHost

__all__: list[str] = ["PayloadBorrowSolver"]


@dataclass(slots=True)
class PayloadBorrowSolver:
    """求解 payload 借用、调用与返回之间的递归安全关系。"""

    queries: PayloadAliasQueryHost
    state: PayloadAliasState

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
        if (
            not caught_name
            or not as_name
            or caught_name not in self.queries.class_fields
        ):
            return False
        value = stmt.value
        if value is None:
            return False
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, payload_ref_container_names = (
            self.payload_ref_escape_alias_info(
                body or [], payload_ref_names, caught_name, until_stmt=stmt
            )
        )
        if self.queries.return_syntactically_escapes_user_exception_payload_ref(
            value, ref_alias_names, payload_ref_container_names, caught_name
        ):
            return True
        if not self.queries.type_contains_ref_to_user_exception_class(
            value.resolved_type, caught_name
        ):
            return False
        if self.queries.expression_references_names(value, ref_alias_names):
            return True
        return self.queries.expression_references_names(
            value, payload_ref_container_names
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
        if (
            not caught_name
            or not as_name
            or caught_name not in self.queries.class_fields
        ):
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
            persistent_alias_names = self.queries.persistent_storage_alias_names(
                body or [], until_stmt=stmt
            )
            target_is_persistent_storage = (
                self.queries.expression_targets_persistent_storage(
                    stmt.target.obj, persistent_alias_names
                )
            )
        if not target_is_persistent_storage or value is None:
            persistent_alias_names = self.queries.persistent_storage_alias_names(
                body or [], until_stmt=stmt
            )
            mutation_value = self.queries.global_payload_ref_mutation_value(
                stmt, persistent_alias_names=persistent_alias_names
            )
            if mutation_value is None:
                return False
            value = mutation_value
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self.payload_ref_escape_alias_info(
            body or [], payload_ref_names, caught_name, until_stmt=stmt
        )
        if self.queries.return_syntactically_escapes_user_exception_payload_ref(
            value, ref_alias_names, container_alias_names, caught_name
        ):
            return True
        return self.queries.expression_yields_payload_ref_alias(
            value, ref_alias_names, container_alias_names, caught_name
        )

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
        if (
            not caught_name
            or not as_name
            or caught_name not in self.queries.class_fields
        ):
            return False
        active_visiting = self.state.visiting if visiting is None else visiting
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self.payload_ref_escape_alias_info(
            body or [], payload_ref_names, caught_name, until_stmt=stmt
        )
        for expr in self.queries.statement_expressions(stmt):
            for node in self.queries.walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                if self.queries.payload_ref_container_mutation(node) is not None:
                    continue
                receiver = self.queries.payload_ref_method_receiver(node)
                if (
                    receiver is not None
                    and self.queries.expression_yields_payload_ref_alias(
                        receiver, ref_alias_names, container_alias_names, caught_name
                    )
                    and (
                        not self.payload_ref_method_receiver_is_safe_read_only(
                            node, caught_name, visiting=active_visiting
                        )
                    )
                ):
                    return True
                for unpack_temp in node.unpack_temporaries:
                    if not isinstance(unpack_temp, HirVarDecl):
                        continue
                    if self.queries.expression_yields_payload_ref_alias(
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
                        self.queries.expression_yields_payload_ref_alias(
                            arg, ref_alias_names, container_alias_names, caught_name
                        )
                        or self.queries.return_syntactically_escapes_user_exception_payload_ref(
                            arg, ref_alias_names, container_alias_names, caught_name
                        )
                    )
                    if not arg_is_payload_ref_or_container:
                        continue
                    if not self._payload_ref_call_arg_is_safe_read_only(
                        node, arg, caught_name, visiting=active_visiting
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
        if self.queries.payload_ref_call_arg_is_safe_builtin_container_len(
            call, arg, caught_name
        ):
            return True
        targets = self.queries.call_target_functions(call)
        if not targets:
            return False
        for target in targets:
            param = self.queries.payload_ref_call_param_for_arg(call, target, arg)
            if param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target, param.name, caught_name, visiting=visiting
            ):
                return False
        return True

    def payload_ref_method_receiver_is_safe_read_only(
        self, call: HirCall, caught_name: str, *, visiting: set[PayloadVisitKey]
    ) -> bool:
        """判断 payload 方法接收者是否只经过只读调用。"""
        if self.queries.payload_ref_method_receiver(call) is None:
            return False
        targets = self.queries.call_target_functions(call)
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
        if require_param_ref_type and (
            not self.queries.type_contains_ref_to_user_exception_class(
                param.type_annotation or param.resolved_type, caught_name
            )
        ):
            return False
        body = func.body
        visiting.add(key)
        try:
            for nested in self.queries.walk_statements(body):
                ref_alias_names, container_alias_names = (
                    self.payload_ref_escape_alias_info(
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
                    nested, caught_name, param_name, body=body
                ):
                    return False
                if self.statement_passes_payload_ref_to_call(
                    nested, caught_name, param_name, body=body, visiting=visiting
                ):
                    return False
                if isinstance(nested, HirReturn):
                    returns_payload_ref = self.return_escapes_payload_ref(
                        nested, caught_name, param_name, body=body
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
                        and (not direct_borrowed_ref_return)
                        and (not direct_borrowed_container_return)
                    ):
                        return False
                if isinstance(
                    nested, HirRaise
                ) and self.queries.expression_yields_payload_ref_alias(
                    nested.expr, ref_alias_names, container_alias_names, caught_name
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
            return self.queries.expression_references_names(
                expr.target, ref_alias_names
            )
        if not isinstance(expr, HirCall):
            return False
        if not self.queries.type_contains_ref_to_user_exception_class(
            expr.resolved_type, caught_name
        ):
            return False
        targets = self.queries.call_target_functions(expr)
        if not targets:
            return False
        raw_args = expr.args
        kwargs = expr.kwargs
        if expr.kw_unpack_args:
            return False
        receiver = self.queries.payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self.queries.expression_is_payload_ref_alias(receiver, ref_alias_names)
            or self.queries.expression_yields_payload_ref_alias(
                receiver, ref_alias_names, container_alias_names, caught_name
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
            if self.queries.expression_yields_payload_ref_alias(
                arg, ref_alias_names, container_alias_names, caught_name
            )
            and (
                not self.queries.expression_yields_payload_ref_container_alias(
                    arg, container_alias_names
                )
            )
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self.queries.payload_ref_call_param_for_arg(expr, target, arg)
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
        if self.queries.expression_is_payload_ref_container_literal(
            expr, ref_alias_names | container_alias_names
        ):
            return True
        typ = self.queries.canonical_type(
            expr.resolved_type if expr is not None else None
        )
        has_payload_ref_container_type = (
            self.queries.type_is_user_exception_payload_ref_container(typ, caught_name)
        )
        if (
            has_payload_ref_container_type
            and self.queries.expression_yields_payload_ref_container_alias(
                expr, container_alias_names
            )
        ):
            return True
        if not isinstance(expr, HirCall):
            return has_payload_ref_container_type
        if expr.kw_unpack_args:
            return False
        targets = self.queries.call_target_functions(expr)
        if not targets:
            return False
        if not has_payload_ref_container_type and (
            not all(
                self.queries.type_is_user_exception_payload_ref_container(
                    target.return_type, caught_name
                )
                for target in targets
            )
        ):
            return False
        raw_args = expr.args
        kwargs = expr.kwargs
        receiver = self.queries.payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self.queries.expression_is_payload_ref_alias(receiver, ref_alias_names)
            or self.queries.expression_yields_payload_ref_alias(
                receiver, ref_alias_names, container_alias_names, caught_name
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
            if self.queries.expression_yields_payload_ref_alias(
                arg, ref_alias_names, container_alias_names, caught_name
            )
            or self.queries.expression_yields_payload_ref_container_alias(
                arg, container_alias_names
            )
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self.queries.payload_ref_call_param_for_arg(expr, target, arg)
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
        if isinstance(stmt, HirDel) and self.queries.expression_references_names(
            stmt.target, tracked_names
        ):
            return True
        if (
            isinstance(stmt, HirAssign)
            and (not isinstance(stmt.target, HirNameRef))
            and self.queries.expression_references_names(stmt.target, tracked_names)
        ):
            return True
        for expr in self.queries.statement_expressions(stmt):
            for node in self.queries.walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                callee = node.callee
                if not isinstance(callee, HirAttr):
                    continue
                receiver = self.queries.payload_ref_method_receiver(node)
                if receiver is None:
                    receiver = callee.obj
                if self.queries.expression_references_names(receiver, tracked_names):
                    if (
                        caught_name is not None
                        and self.payload_ref_method_receiver_is_safe_read_only(
                            node, caught_name, visiting=active_visiting
                        )
                    ):
                        continue
                    return True
        return False

    def payload_ref_escape_alias_info(
        self,
        body: list[HirStatement],
        payload_ref_names: set[str],
        caught_name: str,
        *,
        until_stmt: HirStatement | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> tuple[set[str], set[str]]:
        """收集 payload 引用及其容器别名的传播状态。"""
        if not payload_ref_names:
            return (set(), set())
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

        for stmt in self.queries.walk_statements(body):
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
                stmt.target, (HirSubscript, HirAttr)
            ):
                target_name = self.queries.payload_ref_mutated_container_name(
                    stmt.target.obj
                )
                value = stmt.value
                target_is_container_mutation = True
            elif isinstance(stmt, HirExprStmt):
                mutation = self.queries.payload_ref_container_mutation(stmt.expr)
                if mutation is not None:
                    target_name, value = mutation
                    target_is_container_mutation = True
            if target_name is None:
                continue
            value_is_payload_ref = self.queries.expression_is_payload_ref_alias(
                value, known_ref_names
            ) or self.queries.expression_yields_payload_ref_alias(
                value, known_ref_names, container_names, caught_name
            )
            value_is_payload_container = (
                self.queries.expression_is_payload_ref_container_alias(
                    value, container_names
                )
                or self.queries.expression_yields_payload_ref_container_alias(
                    value, container_names
                )
                or self.queries.expression_is_payload_ref_container_literal(
                    value, known_ref_names | container_names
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
        return (known_ref_names, container_names)
