"""Track local alias propagation for payload borrow references and containers."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirExpression,
    HirExprStmt,
    HirNameRef,
    HirStatement,
    HirSubscript,
    HirVarDecl,
)
from cyc.mir.exception_payload_borrow_contract import PayloadAliasState, PayloadVisitKey
from cyc.mir.exception_payload_borrow_host import PayloadAliasQueryHost

__all__: list[str] = ["PayloadBorrowAliasAnalysisMixin"]


class PayloadBorrowAliasAnalysisMixin:
    """Encapsulate sequential propagation analysis for payload ref/container aliases."""

    if TYPE_CHECKING:

        queries: PayloadAliasQueryHost = cast(PayloadAliasQueryHost, object())
        state: PayloadAliasState = cast(PayloadAliasState, object())

        def _expr_is_direct_borrowed_payload_ref_container_return(
            self,
            expr: HirExpression | None,
            ref_alias_names: set[str],
            container_alias_names: set[str],
            caught_name: str,
            *,
            visiting: set[PayloadVisitKey],
        ) -> bool:
            """Determine whether an expression directly returns a payload-ref container."""
            _ = (expr, ref_alias_names, container_alias_names, caught_name, visiting)
            raise NotImplementedError

    def payload_ref_escape_alias_info(
        self,
        body: list[HirStatement],
        payload_ref_names: set[str],
        caught_name: str,
        *,
        until_stmt: HirStatement | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> tuple[set[str], set[str]]:
        """Collect propagation state for payload references and their container aliases."""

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
