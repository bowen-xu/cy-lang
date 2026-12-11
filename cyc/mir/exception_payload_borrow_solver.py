"""Solve recursive safety relations for exception payload borrows across the call graph."""

from __future__ import annotations

from dataclasses import dataclass
from typing import override

from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirDel,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirStatement,
    HirVarDecl,
)
from cyc.mir.exception_payload_borrow_aliases import PayloadBorrowAliasAnalysisMixin
from cyc.mir.exception_payload_borrow_contract import PayloadAliasState, PayloadVisitKey
from cyc.mir.exception_payload_borrow_host import PayloadAliasQueryHost
from cyc.mir.exception_payload_borrow_returns import PayloadBorrowReturnAnalysisMixin

__all__: list[str] = ["PayloadBorrowSolver"]


@dataclass(slots=True)
class PayloadBorrowSolver(
    PayloadBorrowAliasAnalysisMixin,
    PayloadBorrowReturnAnalysisMixin,
):
    """Solve recursive safety relations among payload borrows, calls, and returns."""

    # dataclass injects the actual query host.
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
        """Determine whether a return statement causes a payload reference to escape.

        Args:
            stmt: The return statement to inspect.
            caught_name: Caught exception type name.
            as_name: Catch binding name.
            aliases: Additional known binding aliases.
            body: Enclosing catch statement list.

        Returns:
            ``True`` if the payload reference outlives the catch lifetime.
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
        """Determine whether a statement writes a payload reference into persistent storage.

        Args:
            stmt: Statement to inspect.
            caught_name: Caught exception type name.
            as_name: Catch binding name.
            aliases: Additional known binding aliases.
            body: Enclosing catch statement list.

        Returns:
            ``True`` if the payload reference may outlive the catch lifetime.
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
        """Determine whether a statement passes a payload reference to an unsafe call.

        Args:
            stmt: Statement to inspect.
            caught_name: Caught exception type name.
            as_name: Catch binding name.
            aliases: Additional known binding aliases.
            body: Enclosing catch statement list.
            visiting: Set of currently visited recursive calls.

        Returns:
            ``True`` if the call may cause the payload reference to escape or be mutated.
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
        """Determine whether a payload method receiver is used only in read-only calls."""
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

    @override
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
