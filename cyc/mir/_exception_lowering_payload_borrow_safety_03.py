"""Exception lowering 的 payload_borrow_safety 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirDel,
    HirDictLiteral,
    HirDictType,
    HirIListType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirRefExpr,
    HirSetLiteral,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    decorators_mark_const_method,
)

class _ExceptionLoweringPayloadBorrowSafety03:
    """封装 payload_borrow_safety 相关的 zero-cost EH 行为。"""

    def _expr_is_direct_borrowed_payload_ref_container_return(
        self,
        expr,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if self._expr_is_payload_ref_container_literal(expr, ref_alias_names | container_alias_names):
            return True
        typ = self._canonical_type(getattr(expr, "resolved_type", None))
        has_payload_ref_container_type = self._type_is_user_exception_payload_ref_container(
            typ,
            caught_name,
        )
        if has_payload_ref_container_type and self._expr_yields_payload_ref_container_alias(expr, container_alias_names):
            return True
        if not isinstance(expr, HirCall):
            return has_payload_ref_container_type
        if getattr(expr, "kw_unpack_args", None):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        if not has_payload_ref_container_type and not all(
            self._type_is_user_exception_payload_ref_container(
                getattr(target, "return_type", None),
                caught_name,
            )
            for target in targets
        ):
            return False
        raw_args = list(getattr(expr, "args", []) or [])
        kwargs = getattr(expr, "kwargs", None) or {}
        receiver = self._payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self._expr_is_payload_ref_alias(receiver, ref_alias_names)
            or self._expr_yields_payload_ref_alias(
                receiver,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
        )
        if receiver_is_payload_ref:
            for target in targets:
                if getattr(target, "_owner_class_name", None) != caught_name:
                    return False
                if not decorators_mark_const_method(getattr(target, "decorator_calls", [])):
                    return False
                params = list(getattr(target, "params", []) or [])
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
            arg for arg in [*raw_args, *kwargs.values()]
            if self._expr_yields_payload_ref_alias(
                arg,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
            or self._expr_yields_payload_ref_container_alias(arg, container_alias_names)
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self._payload_ref_call_param_for_arg(expr, target, arg)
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

    def _type_is_user_exception_payload_ref_container(self, typ, caught_name: str) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(
            typ,
            (HirListType, HirIListType, HirDictType, HirTupleType, HirSetType, HirArrayType),
        ) and self._type_contains_ref_to_user_exception_class(typ, caught_name)

    def _return_syntactically_escapes_user_exception_payload_ref(
        self,
        expr,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
    ) -> bool:
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            return expr.name in ref_alias_names or expr.name in container_alias_names
        if isinstance(expr, HirAttr):
            if self._expr_references_names(expr.obj, container_alias_names):
                return self._expr_yields_payload_ref_alias(
                    expr,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                ) or self._expr_yields_payload_ref_container_alias(expr, container_alias_names)
            return False
        if self._expr_yields_payload_ref_container_alias(expr, container_alias_names):
            return True
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(expr.target, ref_alias_names | container_alias_names)
        if self._expr_yields_payload_ref_alias(
            expr,
            ref_alias_names,
            container_alias_names,
            caught_name,
        ):
            return True
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    element,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirArrayConsExpr):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    element,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for element in (expr.elements or [])
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    key,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                or self._return_syntactically_escapes_user_exception_payload_ref(
                    value,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for key, value in expr.entries
            )
        return False

    def _stmt_uses_user_exception_payload_ref_mutably(
        self,
        stmt,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        visiting = visiting or set()
        tracked_names = ref_alias_names | container_alias_names
        if not tracked_names:
            return False
        if isinstance(stmt, HirDel) and self._expr_references_names(stmt.target, tracked_names):
            return True
        if isinstance(stmt, HirAssign) and not isinstance(stmt.target, HirNameRef):
            if self._expr_references_names(stmt.target, tracked_names):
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
                if self._expr_references_names(receiver, tracked_names):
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
        return False
