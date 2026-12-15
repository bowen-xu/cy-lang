"""Destructor receiver proof and cleanup risk analysis."""

from __future__ import annotations

from typing import override

from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGlobal,
    HirIf,
    HirMatch,
    HirNameRef,
    HirNonlocal,
    HirPass,
    HirPrimitiveType,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirStatement,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallDestructorReceiverMixin"]


class CallDestructorReceiverMixin(CallExpressionInferenceMixinBase):
    """Maintain destructor receiver proofs and analyze cleanup risks."""

    @override
    def _destructor_call_uses_self_receiver(
        self, expr: HirCall, target: HirFunction | None
    ) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(target.decorator_calls):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = expr.runtime_dispatch.cref_method_receiver or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return (
            isinstance(receiver, HirNameRef) and receiver.name == "self"
        ) or self._destructor_receiver_is_self_ref_receiver(receiver)

    @override
    def _destructor_call_uses_self_field_receiver(
        self, expr: HirCall, target: HirFunction | None
    ) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(target.decorator_calls):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = expr.runtime_dispatch.cref_method_receiver or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return self._destructor_receiver_is_self_field_chain(receiver)

    @override
    def _destructor_call_uses_local_constructor_receiver(
        self, expr: HirCall, target: HirFunction | None
    ) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(target.decorator_calls):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = expr.runtime_dispatch.cref_method_receiver or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return self._destructor_receiver_is_local_constructor_chain(receiver)

    @override
    def _destructor_receiver_is_self_field_chain(
        self,
        expr: HirExpression | None,
    ) -> bool:
        saw_field = False
        current = expr
        while isinstance(current, HirAttr):
            saw_field = True
            current = current.obj
        return saw_field and isinstance(current, HirNameRef) and current.name == "self"

    @override
    def _destructor_receiver_is_local_constructor_chain(
        self,
        expr: HirExpression | None,
    ) -> bool:
        current = expr
        while isinstance(current, HirAttr):
            current = current.obj
        return (
            isinstance(current, HirNameRef)
            and current.name in self._destructor_local_constructor_receivers
        )

    @override
    def _destructor_receiver_is_self_ref_receiver(
        self,
        expr: HirExpression | None,
    ) -> bool:
        return (
            isinstance(expr, HirNameRef)
            and expr.name in self._destructor_self_ref_receivers
        )

    @override
    def _destructor_receiver_is_scanned_local_constructor_chain(
        self,
        expr: HirExpression | None,
        local_receivers: set[str],
    ) -> bool:
        current = expr
        while isinstance(current, HirAttr):
            current = current.obj
        return isinstance(current, HirNameRef) and current.name in local_receivers

    @override
    def _destructor_receiver_is_scanned_self_ref_receiver(
        self,
        expr: HirExpression | None,
        self_ref_receivers: set[str],
    ) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in self_ref_receivers

    def _destructor_expr_is_safe_local_constructor_field_receiver(
        self,
        expr: HirExpression | None,
        local_receivers: set[str],
    ) -> bool:
        current = expr
        saw_field = False
        while isinstance(current, HirAttr):
            saw_field = True
            current = current.obj
        if not saw_field:
            return False
        if not isinstance(current, HirNameRef) or current.name not in local_receivers:
            return False
        if expr is None:
            return False
        typ = self._resolve_type(expr.resolved_type)
        if not isinstance(typ, HirUnresolvedType):
            return False
        cls = self._classes.get(typ.name)
        return cls is not None and not self._destructor_class_has_cleanup_risk(
            cls, set()
        )

    @override
    def _destructor_update_scanned_local_constructor_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        local_receivers: set[str],
    ) -> None:
        local_receivers.discard(name)
        if isinstance(initializer, HirNameRef) and initializer.name in local_receivers:
            local_receivers.add(name)
            return
        if self._destructor_expr_is_safe_local_constructor_field_receiver(
            initializer, local_receivers
        ):
            local_receivers.add(name)
            return
        if not isinstance(initializer, HirCall):
            return
        ctor = initializer.resolved_ctor
        target_class = self._destructor_constructor_expr_class(initializer)
        if target_class is None:
            return
        if ctor is None:
            if (
                not initializer.args
                and not initializer.kwargs
                and not initializer.kw_unpack_args
                and not self._destructor_class_has_cleanup_risk(target_class, set())
            ):
                local_receivers.add(name)
            return
        if not isinstance(ctor, HirFunction):
            raise TypeError("resolved constructor must be a function")
        if self._destructor_constructor_call_is_static_no_unwind(
            target_class,
            ctor,
            require_current_destructor=False,
        ):
            local_receivers.add(name)

    @override
    def _destructor_update_scanned_self_ref_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        self_ref_receivers: set[str],
    ) -> None:
        self_ref_receivers.discard(name)
        if (
            isinstance(initializer, HirNameRef)
            and initializer.name in self_ref_receivers
        ):
            self_ref_receivers.add(name)
            return
        if (
            isinstance(initializer, (HirRefExpr, HirCrefExpr))
            and isinstance(initializer.target, HirNameRef)
            and initializer.target.name == "self"
        ):
            self_ref_receivers.add(name)

    @override
    def _destructor_staticmethod_call_target(self, expr: HirCall) -> HirFunction | None:
        if not expr.runtime_dispatch.class_static_method_call:
            return None
        target = expr.resolved_func
        if not isinstance(target, HirFunction):
            return None
        if not decorators_mark_staticmethod(target.decorator_calls):
            return None
        return target

    @override
    def _destructor_instance_method_call_target(
        self,
        expr: HirCall,
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> tuple[HirFunction, bool, bool, bool] | None:
        target = expr.resolved_func
        if not isinstance(target, HirFunction):
            return None
        if decorators_mark_staticmethod(target.decorator_calls):
            return None
        if not target.params or target.params[0].name != "self":
            return None
        if not isinstance(expr.callee, HirAttr):
            return None
        receiver = expr.runtime_dispatch.cref_method_receiver or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        if isinstance(receiver, HirNameRef) and receiver.name == "self":
            return target, True, False, False
        if self._destructor_receiver_is_self_ref_receiver(receiver):
            return target, True, False, False
        if (
            self_ref_receivers is not None
            and self._destructor_receiver_is_scanned_self_ref_receiver(
                receiver,
                self_ref_receivers,
            )
        ):
            return target, True, False, False
        if self._destructor_receiver_is_self_field_chain(receiver):
            return target, False, True, False
        if (
            local_receivers is not None
            and self._destructor_receiver_is_scanned_local_constructor_chain(
                receiver, local_receivers
            )
        ):
            return target, False, False, True
        return None

    @override
    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        if isinstance(expr.callee, HirNameRef) and isinstance(
            expr.callee.resolved_def,
            HirClass,
        ):
            return expr.callee.resolved_def
        return None

    @override
    def _destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        cls_id = id(cls)
        if cls_id in visiting:
            return True
        if "__del__" in cls.method_definitions:
            return True
        visiting.add(cls_id)
        try:
            for field_type in cls.field_types.values():
                if not self._destructor_type_is_trivial_cleanup(field_type, visiting):
                    return True
            return False
        finally:
            visiting.remove(cls_id)

    def _destructor_type_is_trivial_cleanup(
        self,
        typ: HirType,
        visiting: set[int],
    ) -> bool:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirPrimitiveType):
            return typ.kind != PrimitiveKind.STR
        if isinstance(typ, HirUnresolvedType):
            if typ.name == "NoneType":
                return True
            field_class = self._classes.get(typ.name)
            return (
                field_class is not None
                and not self._destructor_class_has_cleanup_risk(field_class, visiting)
            )
        return False

    @override
    def _destructor_target_is_static_no_unwind(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        allow_constructor: bool = False,
    ) -> bool:
        target_id = id(target)
        if target_id in visiting:
            return False
        public_name = target.source_name
        if public_name == "__del__" or target.name == "main":
            return True
        if public_name == "__init__" and not allow_constructor:
            return False
        if (
            target.provenance.provider_sealed_interface
            and target.provenance.provider_exception_may_unwind is False
        ):
            return True
        if target.is_interface_abi or target.specialization.interface_slot is not None:
            return False
        body = target.body
        visiting.add(target_id)
        try:
            return not self._destructor_body_may_unwind(body, visiting)
        finally:
            visiting.remove(target_id)

    @override
    def _destructor_body_may_unwind(
        self,
        body: list[HirStatement],
        visiting: set[int],
    ) -> bool:
        return any(self._destructor_stmt_may_unwind(stmt, visiting) for stmt in body)

    @override
    def _destructor_stmt_may_unwind(
        self,
        stmt: HirStatement,
        visiting: set[int],
    ) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirVarDecl):
            return stmt.initializer is not None and self._destructor_expr_may_unwind(
                stmt.initializer, visiting
            )
        if isinstance(stmt, HirAssign):
            return self._destructor_expr_may_unwind(
                stmt.target, visiting
            ) or self._destructor_expr_may_unwind(stmt.value, visiting)
        if isinstance(stmt, HirReturn):
            return stmt.value is not None and self._destructor_expr_may_unwind(
                stmt.value, visiting
            )
        if isinstance(stmt, HirExprStmt):
            return self._destructor_expr_may_unwind(stmt.expr, visiting)
        if isinstance(stmt, HirIf):
            if self._destructor_expr_may_unwind(stmt.cond, visiting):
                return True
            if self._destructor_body_may_unwind(stmt.then_body, visiting):
                return True
            for cond, body in stmt.elif_clauses:
                if self._destructor_expr_may_unwind(
                    cond, visiting
                ) or self._destructor_body_may_unwind(body, visiting):
                    return True
            return bool(stmt.else_body) and self._destructor_body_may_unwind(
                stmt.else_body, visiting
            )
        if isinstance(stmt, HirWhile):
            return self._destructor_expr_may_unwind(
                stmt.cond, visiting
            ) or self._destructor_body_may_unwind(stmt.body, visiting)
        if isinstance(stmt, HirFor):
            return self._destructor_expr_may_unwind(
                stmt.iterable, visiting
            ) or self._destructor_body_may_unwind(stmt.body, visiting)
        if isinstance(stmt, HirMatch):
            if self._destructor_expr_may_unwind(stmt.subject, visiting):
                return True
            for case in stmt.cases:
                if case.guard is not None and self._destructor_expr_may_unwind(
                    case.guard, visiting
                ):
                    return True
                if self._destructor_body_may_unwind(case.body, visiting):
                    return True
            return False
        # Manual del and try/finally require destructor-unwind policy; keep them outside
        # this no-unwind helper fast path.
        return not isinstance(
            stmt,
            (HirBreak, HirContinue, HirPass, HirNonlocal, HirGlobal),
        )
