"""Call inference 的 destructor_boundary 职责分片 5。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.call_expressions import (
    HirAssign,
    HirAttr,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirExprStmt,
    HirExpression,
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
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
    PrimitiveKind,
    decorators_mark_staticmethod,
)

class _CallExpressionInferenceDestructorBoundary05:
    """封装 destructor_boundary 相关的 HIR 调用语义。"""

    def _destructor_call_uses_self_receiver(self, expr: HirCall, target: HirFunction | None) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return (
            (isinstance(receiver, HirNameRef) and receiver.name == "self")
            or self._destructor_receiver_is_self_ref_receiver(receiver)
        )

    def _destructor_call_uses_self_field_receiver(self, expr: HirCall, target: HirFunction | None) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return self._destructor_receiver_is_self_field_chain(receiver)

    def _destructor_call_uses_local_constructor_receiver(self, expr: HirCall, target: HirFunction | None) -> bool:
        if not self._current_function_is_destructor() or target is None:
            return False
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return False
        if not target.params or target.params[0].name != "self":
            return False
        if not isinstance(expr.callee, HirAttr):
            return False
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        return self._destructor_receiver_is_local_constructor_chain(receiver)

    def _destructor_receiver_is_self_field_chain(self, expr) -> bool:
        saw_field = False
        current = expr
        while isinstance(current, HirAttr):
            saw_field = True
            current = current.obj
        return saw_field and isinstance(current, HirNameRef) and current.name == "self"

    def _destructor_receiver_is_local_constructor_chain(self, expr) -> bool:
        current = expr
        while isinstance(current, HirAttr):
            current = current.obj
        return (
            isinstance(current, HirNameRef)
            and current.name in getattr(self, "_destructor_local_constructor_receivers", set())
        )

    def _destructor_receiver_is_self_ref_receiver(self, expr) -> bool:
        return (
            isinstance(expr, HirNameRef)
            and expr.name in getattr(self, "_destructor_self_ref_receivers", set())
        )

    def _destructor_receiver_is_scanned_local_constructor_chain(self, expr, local_receivers: set[str]) -> bool:
        current = expr
        while isinstance(current, HirAttr):
            current = current.obj
        return isinstance(current, HirNameRef) and current.name in local_receivers

    def _destructor_receiver_is_scanned_self_ref_receiver(self, expr, self_ref_receivers: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in self_ref_receivers

    def _destructor_expr_is_safe_local_constructor_field_receiver(
        self,
        expr,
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
        typ = self._resolve_type(getattr(expr, "resolved_type", None))
        if not isinstance(typ, HirUnresolvedType):
            return False
        cls = self._classes.get(typ.name)
        return cls is not None and not self._destructor_class_has_cleanup_risk(cls, set())

    def _destructor_update_scanned_local_constructor_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        local_receivers: set[str],
    ) -> None:
        local_receivers.discard(name)
        if isinstance(initializer, HirNameRef):
            if initializer.name in local_receivers:
                local_receivers.add(name)
                return
        if self._destructor_expr_is_safe_local_constructor_field_receiver(initializer, local_receivers):
            local_receivers.add(name)
            return
        if not isinstance(initializer, HirCall):
            return
        ctor = getattr(initializer, "resolved_ctor", None)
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
        if self._destructor_constructor_call_is_static_no_unwind(
            target_class,
            ctor,
            require_current_destructor=False,
        ):
            local_receivers.add(name)

    def _destructor_update_scanned_self_ref_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        self_ref_receivers: set[str],
    ) -> None:
        self_ref_receivers.discard(name)
        if isinstance(initializer, HirNameRef) and initializer.name in self_ref_receivers:
            self_ref_receivers.add(name)
            return
        if (
            isinstance(initializer, (HirRefExpr, HirCrefExpr))
            and isinstance(initializer.target, HirNameRef)
            and initializer.target.name == "self"
        ):
            self_ref_receivers.add(name)

    def _destructor_staticmethod_call_target(self, expr: HirCall) -> HirFunction | None:
        if not getattr(expr, "_class_staticmethod_call", False):
            return None
        target = getattr(expr, "resolved_func", None)
        if not isinstance(target, HirFunction):
            return None
        if not decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return None
        return target

    def _destructor_instance_method_call_target(
        self,
        expr: HirCall,
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> tuple[HirFunction, bool, bool, bool] | None:
        target = getattr(expr, "resolved_func", None)
        if not isinstance(target, HirFunction):
            return None
        if decorators_mark_staticmethod(getattr(target, "decorator_calls", [])):
            return None
        if not target.params or target.params[0].name != "self":
            return None
        if not isinstance(expr.callee, HirAttr):
            return None
        receiver = getattr(expr, "_cref_method_receiver", None) or expr.callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            receiver = receiver.source
        if (
            isinstance(receiver, HirNameRef)
            and receiver.name == "self"
        ):
            return target, True, False, False
        if self._destructor_receiver_is_self_ref_receiver(receiver):
            return target, True, False, False
        if self_ref_receivers is not None and self._destructor_receiver_is_scanned_self_ref_receiver(
            receiver,
            self_ref_receivers,
        ):
            return target, True, False, False
        if self._destructor_receiver_is_self_field_chain(receiver):
            return target, False, True, False
        if local_receivers is not None and self._destructor_receiver_is_scanned_local_constructor_chain(receiver, local_receivers):
            return target, False, False, True
        return None

    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        if isinstance(expr.callee, HirNameRef) and isinstance(getattr(expr.callee, "resolved_def", None), HirClass):
            return expr.callee.resolved_def
        return None

    def _destructor_class_has_cleanup_risk(self, cls: HirClass, visiting: set[int]) -> bool:
        cls_id = id(cls)
        if cls_id in visiting:
            return True
        if "__del__" in getattr(cls, "_method_defs", {}):
            return True
        visiting.add(cls_id)
        try:
            for field_type in getattr(cls, "_field_types", {}).values():
                if not self._destructor_type_is_trivial_cleanup(field_type, visiting):
                    return True
            return False
        finally:
            visiting.remove(cls_id)

    def _destructor_type_is_trivial_cleanup(self, typ, visiting: set[int]) -> bool:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirPrimitiveType):
            return typ.kind != PrimitiveKind.STR
        if isinstance(typ, HirUnresolvedType):
            if typ.name == "NoneType":
                return True
            field_class = self._classes.get(typ.name)
            return field_class is not None and not self._destructor_class_has_cleanup_risk(field_class, visiting)
        return False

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
        public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
        if public_name == "__del__" or getattr(target, "name", None) == "main":
            return True
        if public_name == "__init__" and not allow_constructor:
            return False
        if getattr(target, "is_interface_abi", False) or getattr(target, "_interface_slot_instance", False):
            return False
        if getattr(target, "is_external", False) or getattr(target, "is_runtime", False):
            return False
        body = getattr(target, "body", None)
        if body is None:
            return False
        visiting.add(target_id)
        try:
            return not self._destructor_body_may_unwind(body, visiting)
        finally:
            visiting.remove(target_id)

    def _destructor_body_may_unwind(self, body, visiting: set[int]) -> bool:
        return any(self._destructor_stmt_may_unwind(stmt, visiting) for stmt in body)

    def _destructor_stmt_may_unwind(self, stmt, visiting: set[int]) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirVarDecl):
            return stmt.initializer is not None and self._destructor_expr_may_unwind(stmt.initializer, visiting)
        if isinstance(stmt, HirAssign):
            return self._destructor_expr_may_unwind(stmt.target, visiting) or self._destructor_expr_may_unwind(stmt.value, visiting)
        if isinstance(stmt, HirReturn):
            return stmt.value is not None and self._destructor_expr_may_unwind(stmt.value, visiting)
        if isinstance(stmt, HirExprStmt):
            return self._destructor_expr_may_unwind(stmt.expr, visiting)
        if isinstance(stmt, HirIf):
            if self._destructor_expr_may_unwind(stmt.cond, visiting):
                return True
            if self._destructor_body_may_unwind(stmt.then_body, visiting):
                return True
            for cond, body in stmt.elif_clauses:
                if self._destructor_expr_may_unwind(cond, visiting) or self._destructor_body_may_unwind(body, visiting):
                    return True
            return bool(stmt.else_body) and self._destructor_body_may_unwind(stmt.else_body, visiting)
        if isinstance(stmt, HirWhile):
            return self._destructor_expr_may_unwind(stmt.cond, visiting) or self._destructor_body_may_unwind(stmt.body, visiting)
        if isinstance(stmt, HirFor):
            return self._destructor_expr_may_unwind(stmt.iterable, visiting) or self._destructor_body_may_unwind(stmt.body, visiting)
        if isinstance(stmt, HirMatch):
            if self._destructor_expr_may_unwind(stmt.subject, visiting):
                return True
            for case in stmt.cases:
                if case.guard is not None and self._destructor_expr_may_unwind(case.guard, visiting):
                    return True
                if self._destructor_body_may_unwind(case.body, visiting):
                    return True
            return False
        if isinstance(stmt, (HirBreak, HirContinue, HirPass, HirNonlocal, HirGlobal)):
            return False
        # Manual del and try/finally require destructor-unwind policy; keep them outside
        # this no-unwind helper fast path.
        return True
