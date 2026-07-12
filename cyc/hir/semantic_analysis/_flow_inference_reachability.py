"""Flow inference 的 reachability 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_types_equal
from cyc.hir.semantic_analysis.flow import (
    ConstEvalError,
    HirBinOp,
    HirBreak,
    HirContinue,
    HirCrefType,
    HirIf,
    HirIsinstance,
    HirMatch,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirReturn,
    HirStatement,
    HirTry,
    HirTupleType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    HirWhile,
    eval_const_expr,
)


class _FlowInferenceReachability:
    """封装控制流推导的 reachability 阶段。"""

    def _reachable_if_branch_specs(self, stmt: HirIf) -> list[list[HirStatement]]:
        specs: list[list[HirStatement]] = []
        fallthrough_possible = True
        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            specs.append(stmt.then_body)
        if cond_value is True:
            fallthrough_possible = False
        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            self._infer_expr(cond)
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                specs.append(body)
            if cond_value is True:
                fallthrough_possible = False
        if stmt.else_body and fallthrough_possible:
            specs.append(stmt.else_body)
        return specs

    def _if_has_implicit_fallthrough(self, stmt: HirIf) -> bool:
        fallthrough_possible = True
        cond_value = self._const_bool(stmt.cond)
        if cond_value is True:
            fallthrough_possible = False
        for cond, _body in stmt.elif_clauses:
            if not fallthrough_possible:
                return False
            cond_value = self._const_bool(cond)
            if cond_value is True:
                fallthrough_possible = False
        return fallthrough_possible and stmt.else_body is None

    def _block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        for child in body:
            if self._stmt_stops_current_flow(child):
                return False
            if isinstance(child, HirIf):
                branch_specs = self._reachable_if_branch_specs(child)
                if not branch_specs or self._if_has_implicit_fallthrough(child):
                    continue
                if not any(self._block_can_fallthrough(branch) for branch in branch_specs):
                    return False
            if isinstance(child, HirWhile):
                if not self._while_can_fallthrough(child):
                    return False
        return True

    def _if_can_fallthrough(self, stmt: HirIf) -> bool:
        branch_specs = self._reachable_if_branch_specs(stmt)
        if not branch_specs or self._if_has_implicit_fallthrough(stmt):
            return True
        return any(self._block_can_fallthrough(branch) for branch in branch_specs)

    def _while_can_fallthrough(self, stmt: HirWhile) -> bool:
        cond_value = self._const_bool(stmt.cond)
        if cond_value is not True:
            return True
        if self._block_can_fallthrough(stmt.body):
            return True

        incoming = self._flow_snapshot()
        try:
            return bool(self._while_true_break_states(stmt.body, incoming))
        finally:
            self._flow_restore(incoming)

    def _stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        if isinstance(stmt, (HirBreak, HirContinue, HirRaise, HirReturn)):
            return True
        if isinstance(stmt, HirIf):
            return not self._if_can_fallthrough(stmt)
        if isinstance(stmt, HirWhile):
            return not self._while_can_fallthrough(stmt)
        if isinstance(stmt, HirMatch):
            return not self._match_can_fallthrough(stmt)
        if isinstance(stmt, HirTry):
            return not self._try_can_fallthrough(stmt)
        return False

    def _const_bool(self, expr) -> bool | None:
        isinstance_value = self._static_isinstance_bool(expr)
        if isinstance_value is not None:
            return isinstance_value
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            operand_value = self._const_bool(expr.operand)
            if operand_value is not None:
                return not operand_value
            return None
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left = self._const_bool(expr.left)
            if expr.op == "and":
                if left is False:
                    return False
                if left is True:
                    return self._const_bool(expr.right)
                return None
            if left is True:
                return True
            if left is False:
                return self._const_bool(expr.right)
            return None
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

    def _static_isinstance_bool(self, expr) -> bool | None:
        if not isinstance(expr, HirIsinstance):
            return None
        subject_type = self._resolve_type(getattr(expr.expr, "resolved_type", None))
        if subject_type is None:
            return None
        if self._is_dynamic_isinstance_subject_type(subject_type):
            return None
        return self._static_type_matches_isinstance(subject_type, self._resolve_type(expr.type))

    def _static_type_matches_isinstance(self, subject_type, target_type) -> bool | None:
        subject_type = self._resolve_type(subject_type)
        target_type = self._resolve_type(target_type)
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            subject_type = self._resolve_type(subject_type.inner)
        if isinstance(target_type, HirUnionType):
            saw_static = False
            for member in target_type.members:
                result = self._static_type_matches_isinstance(subject_type, self._resolve_type(member))
                if result is True:
                    return True
                if result is not None:
                    saw_static = True
            return False if saw_static else None
        if isinstance(subject_type, HirTupleType) and isinstance(target_type, HirTupleType):
            if len(subject_type.elements) != len(target_type.elements):
                return False
            return all(
                semantic_types_equal(
                    self._resolve_type(subject_elem),
                    self._resolve_type(target_elem),
                )
                for subject_elem, target_elem in zip(subject_type.elements, target_type.elements)
            )
        if isinstance(subject_type, HirPrimitiveType) and isinstance(target_type, HirPrimitiveType):
            return subject_type.kind == target_type.kind
        if isinstance(subject_type, HirUnresolvedType) and self._is_protocol_type(target_type):
            if subject_type.name in getattr(self, "_classes", {}):
                return self._class_satisfies_protocol(subject_type, target_type)
        if isinstance(subject_type, HirUnresolvedType) and isinstance(target_type, HirUnresolvedType):
            if subject_type.name in getattr(self, "_classes", {}) and target_type.name in getattr(self, "_classes", {}):
                if self._is_subclass(subject_type.name, target_type.name):
                    return True
                interface_result = self._class_satisfies_class_interface(subject_type, target_type)
                if interface_result is not None:
                    return interface_result
                if self._class_interface_target_has_surface(target_type):
                    return None
                return False
        if isinstance(subject_type, HirUnresolvedType) and self._is_class_interface_type(target_type):
            if subject_type.name in getattr(self, "_classes", {}):
                return self._class_satisfies_class_interface(subject_type, target_type)
        return None

    def _is_dynamic_isinstance_subject_type(self, typ) -> bool:
        if isinstance(typ, (HirVrefType, HirVariantType, HirUnionType)):
            return True
        return False
