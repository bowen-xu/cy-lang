"""Exception record identity-call flow helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirAssign,
    HirCall,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirStatement,
    HirVarDecl,
)
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import (
    ExceptionRecordIdentityState,
    RecordIdentityVisitKey,
)
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries

__all__: list[str] = ["ExceptionRecordIdentityCallsMixin"]


class ExceptionRecordIdentityCallsMixin:
    """Resolve identity-preserving exception-record calls and aliases."""

    host: ExceptionAnalysisHost = cast(ExceptionAnalysisHost, object())
    queries: ExceptionRecordBaseQueries = cast(ExceptionRecordBaseQueries, object())

    if TYPE_CHECKING:

        def statements_return_exception_record_identity(
            self,
            # Protocol seam preserves full recursion parameters to match the runtime implementation.
            # The body parameter is consumed by the recursive implementation.
            body: list[HirStatement],  # pyright: ignore[reportUnusedParameter]
            # The record_names parameter is consumed by the recursive implementation.
            record_names: set[str],  # pyright: ignore[reportUnusedParameter]
            # The visiting parameter is consumed by the recursive implementation.
            visiting: set[RecordIdentityVisitKey],  # pyright: ignore[reportUnusedParameter]
        ) -> bool:
            """Determine whether a function body returns an exception record in an identity-preserving manner."""
            ...

    def except_binding_alias_pair(
        self, stmt: HirStatement
    ) -> tuple[str | None, str | None]:
        """Return alias pairs directly bound in the catch body."""

        if (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
        ):
            if isinstance(stmt.initializer, HirNameRef):
                return (stmt.name, stmt.initializer.name)
            source_name = self.exception_record_identity_call_source_name(
                stmt.initializer
            )
            if source_name is not None:
                return (stmt.name, source_name)
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            if isinstance(stmt.value, HirNameRef):
                return (stmt.target.name, stmt.value.name)
            source_name = self.exception_record_identity_call_source_name(stmt.value)
            if source_name is not None:
                return (stmt.target.name, source_name)
        return (None, None)

    def exception_record_identity_call_source_name(
        self,
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> str | None:
        """Return the source variable name for an identity-preserving call."""

        if not isinstance(expr, HirCall):
            return None
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
            return None
        if len(expr.args) + len(expr.kwargs or {}) != 1:
            return None
        if visiting is None:
            visiting = set()
        targets = self.host._call_target_functions(expr)
        if not targets:
            return None
        source_name: str | None = None
        for resolved in targets:
            candidate = self.exception_record_identity_call_target_source_name(
                expr, resolved, visiting=visiting
            )
            if candidate is None:
                return None
            if source_name is None:
                source_name = candidate
            elif source_name != candidate:
                return None
        return source_name

    def exception_record_identity_call_target_source_name(
        self,
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[RecordIdentityVisitKey],
    ) -> str | None:
        """Resolve the argument source for a single identity call target."""

        params = [
            param
            for param in resolved.params
            if not param.is_args and (not param.is_kwargs)
        ]
        receiver_offset = (
            1
            if params
            and params[0].name == "self"
            and (len(params) == len(expr.args) + 1)
            else 0
        )
        if len(expr.args) == 1 and (not expr.kwargs):
            param_index = receiver_offset
            if param_index >= len(params):
                return None
            param = params[param_index]
            source_name = self.exception_record_identity_arg_source_name(
                expr.args[0], visiting
            )
            if source_name is None:
                return None
        elif not expr.args and len(expr.kwargs or {}) == 1:
            arg_name, arg_expr = next(iter((expr.kwargs or {}).items()))
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return None
            source_name = self.exception_record_identity_arg_source_name(
                arg_expr, visiting
            )
            if source_name is None:
                return None
        else:
            return None
        if not self.function_is_exception_record_identity_return(
            resolved, param.name, visiting=visiting
        ):
            return None
        return source_name

    def exception_record_identity_arg_source_name(
        self,
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey],
    ) -> str | None:
        """Resolve the direct source of an identity call argument."""

        if isinstance(expr, HirNameRef):
            return expr.name
        return self.exception_record_identity_call_source_name(expr, visiting=visiting)

    def function_is_exception_record_identity_return(
        self,
        func: HirFunction,
        param_name: str,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> bool:
        """Determine whether a function returns only the target parameter in an identity-preserving manner."""

        if not self.queries.is_exception_record_type(func.return_type):
            return False
        param = next((param for param in func.params if param.name == param_name), None)
        if param is None or not self.queries.is_exception_record_type(
            param.type_annotation or param.resolved_type
        ):
            return False
        state = ExceptionRecordIdentityState(
            record_names={param_name}, visiting=set() if visiting is None else visiting
        )
        key = (id(func), param_name)
        if key in state.visiting:
            return True
        state.visiting.add(key)
        try:
            return self.statements_return_exception_record_identity(
                list(func.body), state.record_names, visiting=state.visiting
            )
        finally:
            state.visiting.remove(key)
