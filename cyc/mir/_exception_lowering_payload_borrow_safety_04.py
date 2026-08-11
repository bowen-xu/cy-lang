"""Exception lowering 的 payload_borrow_safety 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirDel,
    HirExprStmt,
    HirExpression,
    HirNameRef,
    HirRefExpr,
    HirSubscript,
    HirVarDecl,
)
from cyc.mir.exception_contract import RECORD_ONLY_BINDING_FIELDS

class _ExceptionLoweringPayloadBorrowSafety04:
    """封装 payload_borrow_safety 相关的 zero-cost EH 行为。"""

    def _stmt_uses_user_exception_payload_ref_lifetime_unsafely(
        self,
        stmt,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        visiting = visiting or set()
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
                and self._payload_ref_mutated_container_name(stmt.target.obj) in container_alias_names
                and (
                    self._expr_yields_payload_ref_alias(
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
            if (
                not isinstance(stmt.target, HirSubscript)
                and self._expr_references_names(stmt.target, container_alias_names)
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
                if self._expr_references_names(receiver, ref_alias_names):
                    if (
                        caught_name is not None
                        and self._payload_ref_method_receiver_is_safe_read_only(
                            node,
                            caught_name,
                            visiting=visiting,
                        )
                    ):
                        continue
                    return True
                if self._expr_references_names(receiver, container_alias_names):
                    if isinstance(receiver, HirNameRef) and callee.name in {"append", "add"}:
                        continue
                    return True
        return False

    def _assign_targets_user_exception_record_field_shadow(
        self,
        target,
        ref_alias_names: set[str],
        caught_name: str | None,
    ) -> bool:
        if caught_name is None or not isinstance(target, HirAttr):
            return False
        if target.name not in RECORD_ONLY_BINDING_FIELDS:
            return False
        if target.name not in getattr(self, "_class_fields", {}).get(caught_name, {}):
            return False
        return self._expr_references_names(target.obj, ref_alias_names)

    def _expr_targets_global_storage(self, expr) -> bool:
        if isinstance(expr, HirNameRef):
            return bool(getattr(getattr(expr, "resolved_def", None), "is_global", False))
        if isinstance(expr, HirSubscript):
            return self._expr_targets_global_storage(expr.obj)
        if isinstance(expr, HirAttr):
            return self._expr_targets_global_storage(expr.obj)
        return False

    def _expr_targets_persistent_storage(self, expr, aliases: set[str]) -> bool:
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
        body,
        payload_ref_names: set[str],
        caught_name: str,
        *,
        until_stmt=None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> tuple[set[str], set[str]]:
        container_names: set[str] = set()
        if not payload_ref_names:
            return set(), set()
        known_ref_names = set(payload_ref_names)
        local_alias_groups: dict[str, set[str]] = {}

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
                    local_alias_groups.pop(other, None)
            local_alias_groups.pop(name, None)

        def link_local_alias(lhs: str, rhs: str) -> None:
            linked = set(local_alias_groups.get(lhs, {lhs})) | set(local_alias_groups.get(rhs, {rhs}))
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
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirSubscript):
                target_name = self._payload_ref_mutated_container_name(stmt.target.obj)
                value = stmt.value
                target_is_container_mutation = True
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirAttr):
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
            value_is_payload_container = self._expr_is_payload_ref_container_alias(
                value,
                container_names,
            ) or self._expr_yields_payload_ref_container_alias(
                value,
                container_names,
            ) or self._expr_is_payload_ref_container_literal(
                value,
                known_ref_names | container_names,
            ) or self._expr_is_direct_borrowed_payload_ref_container_return(
                value,
                known_ref_names,
                container_names,
                caught_name,
                visiting=visiting or set(),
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

    def _payload_ref_mutated_container_name(self, expr) -> str | None:
        if isinstance(expr, HirNameRef):
            return expr.name
        return None

    def _payload_ref_container_mutation(self, expr) -> tuple[str, HirExpression] | None:
        if not isinstance(expr, HirCall):
            return None
        callee = expr.callee
        if (
            isinstance(callee, HirAttr)
            and callee.name in {"append", "add"}
            and len(expr.args) == 1
            and not expr.kwargs
            and not getattr(expr, "kw_unpack_args", None)
        ):
            target_name = self._payload_ref_mutated_container_name(callee.obj)
            if target_name is not None:
                return target_name, expr.args[0]
        return None

    def _expr_is_payload_ref_alias(self, expr, payload_ref_names: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in payload_ref_names

    def _expr_is_payload_ref_container_alias(self, expr, container_names: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in container_names

    def _expr_yields_payload_ref_container_alias(self, expr, container_names: set[str]) -> bool:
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
        expr,
        payload_ref_names: set[str],
        container_names: set[str],
        caught_name: str,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return False
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(expr.target, payload_ref_names | container_names)
        if not self._expr_references_names(expr, payload_ref_names | container_names):
            return False
        return self._type_contains_ref_to_user_exception_class(
            getattr(expr, "resolved_type", None),
            caught_name,
        )
