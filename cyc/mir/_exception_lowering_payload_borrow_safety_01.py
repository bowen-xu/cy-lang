"""Exception lowering 的 payload_borrow_safety 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    BUILTIN_EXCEPTIONS,
    HirAssign,
    HirAttr,
    HirCall,
    HirExprStmt,
    HirNameRef,
    HirReturn,
    HirSubscript,
    HirVarDecl,
)

class _ExceptionLoweringPayloadBorrowSafety01:
    """封装 payload_borrow_safety 相关的 zero-cost EH 行为。"""

    def _zero_cost_catch_return_is_supported(
        self,
        caught_name: str | None,
        as_name: str | None,
        body=None,
        thrown_names: set[str] | None = None,
    ) -> bool:
        if self._zero_cost_catch_payload_class_name(caught_name) is not None:
            return True
        if caught_name not in BUILTIN_EXCEPTIONS:
            return False
        if not as_name:
            return True
        return body is not None and not self._zero_cost_catch_binding_needs_dynamic_payload(
            caught_name,
            as_name,
            body,
            thrown_names,
        )

    def _return_escapes_user_exception_payload_ref(
        self,
        stmt: HirReturn,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        value = stmt.value
        if value is None:
            return False
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, payload_ref_container_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        if self._return_syntactically_escapes_user_exception_payload_ref(
            value,
            ref_alias_names,
            payload_ref_container_names,
            caught_name,
        ):
            return True
        if not self._type_contains_ref_to_user_exception_class(
            getattr(value, "resolved_type", None),
            caught_name,
        ):
            return False
        if self._expr_references_names(value, ref_alias_names):
            return True
        return self._expr_references_names(value, payload_ref_container_names)

    def _stmt_mutates_user_exception_payload_ref(
        self,
        stmt,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        if visiting is None:
            visiting = set()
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
            visiting=visiting,
        )

    def _stmt_stores_user_exception_payload_ref_to_persistent_storage(
        self,
        stmt,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        target_is_persistent_storage = False
        value = None
        if isinstance(stmt, HirVarDecl):
            target = getattr(stmt, "_redefined_target", None)
            target_is_persistent_storage = bool(getattr(target, "is_global", False))
            value = stmt.initializer
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target = getattr(stmt.target, "resolved_def", None)
            target_is_persistent_storage = bool(getattr(target, "is_global", False))
            value = stmt.value
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirAttr):
            value = stmt.value
            persistent_alias_names = self._persistent_storage_alias_names(body or [], until_stmt=stmt)
            target_is_persistent_storage = self._expr_targets_persistent_storage(
                stmt.target.obj,
                persistent_alias_names,
            )
        if not target_is_persistent_storage or value is None:
            persistent_alias_names = self._persistent_storage_alias_names(body or [], until_stmt=stmt)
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
        stmt,
        *,
        persistent_alias_names: set[str] | None = None,
    ):
        persistent_alias_names = persistent_alias_names or set()
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirSubscript):
            if self._expr_targets_persistent_storage(stmt.target.obj, persistent_alias_names):
                return stmt.value
        if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
            call = stmt.expr
            callee = call.callee
            if (
                isinstance(callee, HirAttr)
                and callee.name in {"append", "add"}
                and self._expr_targets_persistent_storage(callee.obj, persistent_alias_names)
                and len(call.args) == 1
            ):
                return call.args[0]
        return None

    def _persistent_storage_alias_names(self, body, *, until_stmt=None) -> set[str]:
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

    def _stmt_passes_user_exception_payload_ref_to_call(
        self,
        stmt,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        if visiting is None:
            visiting = set()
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
                if receiver is not None and self._expr_yields_payload_ref_alias(
                    receiver,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                ):
                    if not self._payload_ref_method_receiver_is_safe_read_only(
                        node,
                        caught_name,
                        visiting=visiting,
                    ):
                        return True
                for unpack_temp in getattr(node, "_unpack_temps", []) or []:
                    if self._expr_yields_payload_ref_alias(
                        getattr(unpack_temp, "initializer", None),
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    ):
                        return True
                call_args = [
                    *node.args,
                    *(node.kwargs or {}).values(),
                    *(kw_arg.value for kw_arg in getattr(node, "kw_unpack_args", []) or []),
                ]
                for arg in call_args:
                    arg_is_payload_ref_or_container = self._expr_yields_payload_ref_alias(
                        arg,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    ) or self._return_syntactically_escapes_user_exception_payload_ref(
                        arg,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    )
                    if not arg_is_payload_ref_or_container:
                        continue
                    if not self._payload_ref_call_arg_is_safe_read_only(
                        node,
                        arg,
                        caught_name,
                        visiting=visiting,
                    ):
                        return True
        return False

    def _payload_ref_call_arg_is_safe_read_only(
        self,
        call: HirCall,
        arg,
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if self._payload_ref_call_arg_is_safe_builtin_container_len(call, arg, caught_name):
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
                allow_direct_borrowed_return=True,
                allow_direct_borrowed_container_return=True,
            ):
                return False
        return True
