"""Analyze direct return paths of payload-borrowed references and containers."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.nodes import (
    HirCall,
    HirCrefExpr,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirRefExpr,
)
from cyc.mir.exception_payload_borrow_contract import PayloadVisitKey
from cyc.mir.exception_payload_borrow_host import PayloadAliasQueryHost

__all__: list[str] = ["PayloadBorrowReturnAnalysisMixin"]


class PayloadBorrowReturnAnalysisMixin:
    """Encapsulate direct-reference and container-return checks for payload borrows."""

    if TYPE_CHECKING:

        queries: PayloadAliasQueryHost = cast(PayloadAliasQueryHost, object())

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
            """Determine whether a function body keeps its payload parameter read-only."""
            _ = (
                func,
                param_name,
                caught_name,
                visiting,
                require_param_ref_type,
                allow_direct_borrowed_return,
                allow_direct_borrowed_container_return,
            )
            raise NotImplementedError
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
