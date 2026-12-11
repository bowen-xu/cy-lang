"""Compose payload borrow-safety analysis responsibilities for zero-cost catch blocks."""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirDel,
    HirNameRef,
    HirReturn,
    HirStatement,
    HirSubscript,
)
from cyc.mir.exception_payload_alias_queries import PayloadAliasQueries
from cyc.mir.exception_payload_borrow_contract import PayloadAliasState, PayloadVisitKey
from cyc.mir.exception_payload_borrow_host import PayloadBorrowHost
from cyc.mir.exception_payload_borrow_solver import PayloadBorrowSolver

__all__: list[str] = [
    "ExceptionPayloadBorrowAnalysisMixin",
    "PayloadBorrowAnalyzer",
]


@dataclass(slots=True)
class PayloadBorrowAnalyzer:
    """Combine payload alias queries with the recursive borrow solver."""

    host: PayloadBorrowHost
    state: PayloadAliasState = field(default_factory=PayloadAliasState)
    queries: PayloadAliasQueries = field(init=False)
    solver: PayloadBorrowSolver = field(init=False)

    def __post_init__(self) -> None:
        """Share the same host and recursion state between the query and solver."""

        self.queries = PayloadAliasQueries(self.host)
        self.solver = PayloadBorrowSolver(self.queries, self.state)

    def catch_return_is_supported(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement] | None = None,
        thrown_names: set[str] | None = None,
    ) -> bool:
        """Determine whether a catch return preserves static payload borrowing."""

        if self.host._zero_cost_catch_payload_class_name(caught_name) is not None:
            return True
        if caught_name not in BUILTIN_EXCEPTIONS:
            return False
        if not as_name:
            return True
        return (
            body is not None
            and not self.host._zero_cost_catch_binding_needs_dynamic_payload(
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
        """Determine whether a return lets a payload reference outlive the catch lifetime."""

        return self.solver.return_escapes_payload_ref(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
        )

    def statement_mutates_payload_ref(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """Determine whether a statement mutates a payload reference unsafely."""

        if (
            not caught_name
            or not as_name
            or caught_name not in self.queries.class_fields
        ):
            return False
        active_visiting = self.state.visiting if visiting is None else visiting
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = (
            self.solver.payload_ref_escape_alias_info(
                body or [],
                payload_ref_names,
                caught_name,
                until_stmt=stmt,
            )
        )
        return self._statement_uses_payload_ref_lifetime_unsafely(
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
        """Determine whether a statement writes a payload reference to persistent storage."""

        return self.solver.statement_stores_payload_ref(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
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
        """Determine whether a statement passes a payload reference into an unsafe call."""

        return self.solver.statement_passes_payload_ref_to_call(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
            visiting,
        )

    def _statement_uses_payload_ref_lifetime_unsafely(
        self,
        stmt: HirStatement,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """Determine whether a statement outlives the catch lifetime of a payload reference."""

        active_visiting = self.state.visiting if visiting is None else visiting
        if not ref_alias_names and not container_alias_names:
            return False
        if isinstance(stmt, HirDel):
            return self.queries.expression_references_names(
                stmt.target,
                ref_alias_names | container_alias_names,
            )
        if isinstance(stmt, HirAssign) and not isinstance(stmt.target, HirNameRef):
            if (
                isinstance(stmt.target, HirAttr)
                and self.queries.payload_ref_mutated_container_name(stmt.target.obj)
                in container_alias_names
                and (
                    caught_name is not None
                    and self.queries.expression_yields_payload_ref_alias(
                        stmt.value,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    )
                    or self.queries.expression_yields_payload_ref_container_alias(
                        stmt.value,
                        container_alias_names,
                    )
                )
            ):
                return False
            if self.queries.assignment_targets_user_exception_record_field_shadow(
                stmt.target,
                ref_alias_names,
                caught_name,
            ):
                return False
            if self.queries.expression_references_names(stmt.target, ref_alias_names):
                return True
            if not isinstance(
                stmt.target,
                HirSubscript,
            ) and self.queries.expression_references_names(
                stmt.target,
                container_alias_names,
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
                if self.queries.expression_references_names(receiver, ref_alias_names):
                    if (
                        caught_name is not None
                        and self.solver.payload_ref_method_receiver_is_safe_read_only(
                            node,
                            caught_name,
                            visiting=active_visiting,
                        )
                    ):
                        continue
                    return True
                if self.queries.expression_references_names(
                    receiver,
                    container_alias_names,
                ):
                    if isinstance(receiver, HirNameRef) and callee.name in {
                        "append",
                        "add",
                    }:
                        continue
                    return True
        return False


def _payload_borrow_analyzer(
    host: PayloadBorrowHost,
    visiting: set[PayloadVisitKey] | None = None,
) -> PayloadBorrowAnalyzer:
    """Create an analyzer that shares the current recursive visited set."""

    state = PayloadAliasState(
        visiting=set() if visiting is None else visiting,
    )
    return PayloadBorrowAnalyzer(host, state)


class ExceptionPayloadBorrowAnalysisMixin:
    """Provide the payload borrow-safety analysis entry point to the exception lowering facade."""

    def _zero_cost_catch_return_is_supported(
        self: PayloadBorrowHost,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool:
        """Determine whether a return inside a catch block preserves payload borrow safety."""

        return _payload_borrow_analyzer(self).catch_return_is_supported(
            caught_name,
            as_name,
            body,
            thrown_names,
        )

    def _return_escapes_user_exception_payload_ref(
        self: PayloadBorrowHost,
        stmt: HirReturn,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool:
        """Determine whether a return lets a payload reference outlive the catch lifetime."""

        return _payload_borrow_analyzer(self).return_escapes_payload_ref(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
        )

    def _stmt_mutates_user_exception_payload_ref(
        self: PayloadBorrowHost,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """Determine whether a statement mutates a payload reference unsafely."""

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
        self: PayloadBorrowHost,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool:
        """Determine whether a statement writes a payload reference to persistent storage."""

        return _payload_borrow_analyzer(self).statement_stores_payload_ref(
            stmt,
            caught_name,
            as_name,
            aliases,
            body,
        )

    def _stmt_passes_user_exception_payload_ref_to_call(
        self: PayloadBorrowHost,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[PayloadVisitKey] | None = None,
    ) -> bool:
        """Determine whether a statement passes a payload reference into an unsafe call."""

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
