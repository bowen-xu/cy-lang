"""Exception lowering 的 catch_binding_analysis 职责分片 5。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirCall,
    HirExprStmt,
    HirFunction,
    HirGlobal,
    HirIf,
    HirMatch,
    HirNameRef,
    HirNonlocal,
    HirPass,
    HirReturn,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.mir.exception_contract import ExceptBindingUseKind

class _ExceptionLoweringCatchBindingAnalysis05:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _exception_record_identity_call_target_source_name(
        self,
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
    ) -> str | None:
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
            else 0
        )
        if len(expr.args) == 1 and not expr.kwargs:
            param_index = receiver_offset
            if param_index >= len(params):
                return None
            param = params[param_index]
            source_name = self._exception_record_identity_arg_source_name(expr.args[0], visiting)
            if source_name is None:
                return None
        elif not expr.args and len(expr.kwargs or {}) == 1:
            arg_name, arg_expr = next(iter((expr.kwargs or {}).items()))
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return None
            source_name = self._exception_record_identity_arg_source_name(arg_expr, visiting)
            if source_name is None:
                return None
        else:
            return None
        if not self._function_is_exception_record_identity_return(
            resolved,
            param.name,
            visiting=visiting,
        ):
            return None
        return source_name

    def _exception_record_identity_arg_source_name(
        self,
        expr,
        visiting: set[tuple[int, str]],
    ) -> str | None:
        if isinstance(expr, HirNameRef):
            return expr.name
        return self._exception_record_identity_call_source_name(expr, visiting=visiting)

    def _function_is_exception_record_identity_return(
        self,
        func: HirFunction,
        param_name: str,
        visiting: set[tuple[int, str]] | None = None,
    ) -> bool:
        if not self._is_exception_record_type(getattr(func, "return_type", None)):
            return False
        param = next((param for param in getattr(func, "params", []) if param.name == param_name), None)
        if param is None or not self._is_exception_record_type(param.type_annotation or getattr(param, "resolved_type", None)):
            return False
        if visiting is None:
            visiting = set()
        key = (id(func), param_name)
        if key in visiting:
            # Recursive identity edges do not consume or escape the record by
            # themselves. Treat the back edge as the optimistic fixed point;
            # any non-identity branch in the same SCC will still fail below.
            return True
        visiting.add(key)
        try:
            return self._statements_return_exception_record_identity(
                list(getattr(func, "body", []) or []),
                {param_name},
                visiting=visiting,
            )
        finally:
            visiting.remove(key)

    def _statements_return_exception_record_identity(
        self,
        body,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        all_return, _ = self._statements_exception_record_identity_flow(
            body,
            record_names,
            visiting=visiting,
        )
        return all_return

    def _statements_exception_record_identity_flow(
        self,
        body,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        current_names = set(record_names)
        for stmt in body:
            all_return, fallthrough_names = self._stmt_exception_record_identity_flow(
                stmt,
                current_names,
                visiting=visiting,
            )
            if all_return and fallthrough_names is None:
                return True, None
            if fallthrough_names is None:
                return False, None
            current_names = fallthrough_names
        return False, current_names

    def _stmt_exception_record_identity_flow(
        self,
        stmt,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        if alias_name is not None and source_name in record_names:
            updated_names = set(record_names)
            updated_names.add(alias_name)
            return False, updated_names
        if isinstance(stmt, HirReturn):
            if self._return_value_is_exception_record_identity(
                stmt.value,
                record_names,
                visiting=visiting,
            ):
                return True, None
            return False, None
        if isinstance(stmt, HirIf):
            return self._if_exception_record_identity_flow(
                stmt,
                record_names,
                visiting=visiting,
            )
        if isinstance(stmt, HirMatch):
            return self._match_exception_record_identity_flow(
                stmt,
                record_names,
                visiting=visiting,
            )
        if self._stmt_is_exception_record_identity_view_only(stmt, record_names, visiting):
            return False, set(record_names)
        return False, None

    def _statements_update_exception_record_identity_aliases(
        self,
        body,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> set[str] | None:
        _, fallthrough_names = self._statements_exception_record_identity_flow(
            body,
            record_names,
            visiting=visiting,
        )
        return fallthrough_names

    def _stmt_is_exception_record_identity_view_only(
        self,
        stmt,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        if isinstance(stmt, (HirTypeAlias, HirFunction, HirPass, HirGlobal, HirNonlocal)):
            return True
        if not isinstance(stmt, (HirVarDecl, HirAssign, HirExprStmt)):
            return False
        for name in record_names:
            if self._stmt_redefines_name(stmt, name):
                return False
        for expr in self._stmt_expressions(stmt):
            use_kind = self._expr_exception_record_param_use_kind(
                record_names,
                expr,
                visiting=visiting,
            )
            if use_kind not in {
                ExceptBindingUseKind.UNUSED,
                ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
            }:
                return False
        return True

    def _return_value_is_exception_record_identity(
        self,
        value,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        if isinstance(value, HirNameRef):
            return value.name in record_names
        source_name = self._exception_record_identity_call_source_name(
            value,
            visiting=visiting,
        )
        return source_name in record_names

    def _if_returns_exception_record_identity(
        self,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        all_return, fallthrough_names = self._if_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return all_return and fallthrough_names is None

    def _if_exception_record_identity_flow(
        self,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        if not self._expr_is_exception_record_identity_view_condition(stmt.cond, record_names, visiting):
            return False, None
        branch_flows = [
            self._statements_exception_record_identity_flow(
                stmt.then_body,
                record_names,
                visiting=visiting,
            )
        ]
        for cond, body in stmt.elif_clauses:
            if not self._expr_is_exception_record_identity_view_condition(cond, record_names, visiting):
                return False, None
            branch_flows.append(
                self._statements_exception_record_identity_flow(
                    body,
                    record_names,
                    visiting=visiting,
                )
            )
        branch_flows.append(
            self._statements_exception_record_identity_flow(
                stmt.else_body or [],
                record_names,
                visiting=visiting,
            )
        )
        return self._merge_exception_record_identity_branch_flows(branch_flows)

    def _if_updates_exception_record_identity_aliases(
        self,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> set[str] | None:
        _, fallthrough_names = self._if_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return fallthrough_names

    def _match_returns_exception_record_identity(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        all_return, fallthrough_names = self._match_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return all_return and fallthrough_names is None
