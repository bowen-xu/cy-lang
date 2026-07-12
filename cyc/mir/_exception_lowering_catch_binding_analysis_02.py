"""Exception lowering 的 catch_binding_analysis 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirBinOp,
    HirCall,
    HirExpression,
    HirFunction,
    HirIsinstance,
    HirMatch,
    HirNameRef,
    HirTypeExpr,
    HirUnsafeCastExpr,
    _ExceptBindingUseKind,
    direct_hir_children,
)

class _ExceptionLoweringCatchBindingAnalysis02:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _match_payload_field_uses_are_type_guarded(
        self,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        if self._expr_except_binding_use_kind(name, stmt.subject, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False, False, False

        branch_results: list[tuple[bool, bool, bool]] = []
        has_guard = False
        has_unguarded_wildcard = False
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"} or case.bind_name is not None:
                return False, False, False
            if (
                case.pattern_expr is not None
                and self._expr_except_binding_use_kind(name, case.pattern_expr, aliases)
                is _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False, False, False
            case_guards = set(guarded_classes)
            if case.guard is not None:
                has_guard = True
                if self._expr_except_binding_use_kind(name, case.guard, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return False, False, False
                case_guards |= self._expr_exception_record_type_guard_classes(
                    case.guard,
                    record_names,
                    container_names=container_names,
                )
            elif case.kind == "wildcard":
                has_unguarded_wildcard = True
            branch_results.append(
                self._statements_payload_field_uses_are_type_guarded(
                    case.body,
                    name,
                    aliases,
                    record_names,
                    set(container_names),
                    case_guards,
                )
            )

        if not branch_results:
            return True, False, False
        has_payload = any(result[1] for result in branch_results)
        if any(not result[0] for result in branch_results):
            return False, has_payload, False
        for ok, branch_has_payload, branch_terminates in branch_results:
            if ok and branch_has_payload and not branch_terminates:
                return False, has_payload, False
        all_terminate = (
            (has_unguarded_wildcard and not has_guard)
            or self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
        ) and all(result[2] for result in branch_results)
        return True, has_payload, all_terminate

    def _expr_exception_record_type_guard_classes(
        self,
        expr,
        record_names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> set[str]:
        if not isinstance(expr, HirExpression):
            return set()
        if isinstance(expr, HirIsinstance) and self._expr_is_exception_record_view_expr(
            expr.expr,
            record_names,
            container_names,
        ):
            class_name = self._hir_type_user_exception_class_name(expr.type)
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "==":
            class_name = self._type_expr_equality_record_guard_class(
                expr.left,
                expr.right,
                record_names,
                container_names,
            )
            if class_name is None:
                class_name = self._type_expr_equality_record_guard_class(
                    expr.right,
                    expr.left,
                    record_names,
                    container_names,
                )
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "and":
            return (
                self._expr_exception_record_type_guard_classes(
                    expr.left,
                    record_names,
                    container_names=container_names,
                )
                | self._expr_exception_record_type_guard_classes(
                    expr.right,
                    record_names,
                    container_names=container_names,
                )
            )
        return set()

    def _type_expr_equality_record_guard_class(
        self,
        lhs,
        rhs,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> str | None:
        if not (
            isinstance(lhs, HirTypeExpr)
            and self._expr_is_exception_record_view_expr(lhs.expr, record_names, container_names)
            and isinstance(rhs, HirTypeExpr)
            and isinstance(rhs.expr, HirNameRef)
        ):
            return None
        class_name = rhs.expr.name
        if class_name in getattr(self, "_class_fields", {}):
            return class_name
        return None

    def _expr_payload_field_uses_match_type_guard(
        self,
        expr,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None = None,
        visiting: set[tuple[int, str, tuple[str, ...]]] | None = None,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return True
        if visiting is None:
            visiting = set()
        if isinstance(expr, HirCall) and (
            self._expr_references_names(expr, record_names)
            or (
                container_names is not None
                and self._expr_references_names(expr, container_names)
            )
        ):
            return self._exception_record_call_payload_uses_match_type_guard(
                expr,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
        if isinstance(expr, HirUnsafeCastExpr) and self._expr_is_record_payload_attr(
            record_names,
            expr.value,
            container_names=container_names,
        ):
            class_name = self._hir_type_user_exception_class_name(expr.target_type)
            return class_name in guarded_classes
        if self._expr_is_record_payload_attr(record_names, expr, container_names=container_names):
            return False
        return all(
            self._expr_payload_field_uses_match_type_guard(
                child,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
            for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        )

    def _exception_record_call_payload_uses_match_type_guard(
        self,
        expr: HirCall,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "_runtime_kwarg_sources", None):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self._exception_record_call_target_payload_uses_match_type_guard(
                expr,
                resolved,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            ):
                return False
        return True

    def _exception_record_call_target_payload_uses_match_type_guard(
        self,
        expr: HirCall,
        resolved: HirFunction,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
            else 0
        )
        saw_record_arg = False
        for index, arg in enumerate(expr.args):
            if not (
                self._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_names, container_names):
                return False
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if not self._exception_record_param_payload_uses_match_type_guard(
                resolved,
                params[param_index],
                guarded_classes,
                visiting=visiting,
            ):
                return False
            saw_record_arg = True
        for name, arg in (expr.kwargs or {}).items():
            if not (
                self._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_names, container_names):
                return False
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return False
            if not self._exception_record_param_payload_uses_match_type_guard(
                resolved,
                param,
                guarded_classes,
                visiting=visiting,
            ):
                return False
            saw_record_arg = True
        return saw_record_arg
