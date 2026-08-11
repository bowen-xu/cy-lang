"""Helpers for clearing cached HIR inference state."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirDel,
    HirDictLiteral,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirListLiteral,
    HirMatch,
    HirNewExpr,
    HirRaise,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirKwStarArg,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTypeExpr,
    HirType,
    HirTypeAlias,
    HirUnaryOp,
    HirVarDecl,
    HirVariantConsExpr,
    HirWhile,
)


class InferenceStateResetMixin:
    """Clear cached type/call inference fields before reinference."""

    def _clear_inference_state(self, node):
        if isinstance(node, list):
            for item in node:
                self._clear_inference_state(item)
            return
        if isinstance(node, HirExpression):
            node.resolved_type = None
        if isinstance(node, HirCall):
            node.resolved_func = None
            node.concrete_types = None
            self._clear_inference_state(node.callee)
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
            self._clear_inference_state(node.kw_unpack_args)
        elif isinstance(node, HirVarDecl):
            node.resolved_type = None
            if node.initializer:
                self._clear_inference_state(node.initializer)
        elif isinstance(node, HirTypeAlias):
            node.resolved_type = None
            self._clear_type_inference_state(node.target_type)
        elif isinstance(node, HirDel):
            self._clear_inference_state(node.target)
        elif isinstance(node, HirReturn):
            if node.value:
                self._clear_inference_state(node.value)
        elif isinstance(node, HirExprStmt):
            self._clear_inference_state(node.expr)
        elif isinstance(node, HirAssign):
            self._clear_inference_state(node.target)
            self._clear_inference_state(node.value)
        elif isinstance(node, HirIf):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.then_body)
            for cond, body in node.elif_clauses:
                self._clear_inference_state(cond)
                self._clear_inference_state(body)
            if node.else_body:
                self._clear_inference_state(node.else_body)
        elif isinstance(node, HirMatch):
            self._clear_inference_state(node.subject)
            for case in node.cases:
                self._clear_match_pattern_inference_state(case)
                if case.guard is not None:
                    self._clear_inference_state(case.guard)
                self._clear_inference_state(case.body)
        elif isinstance(node, HirWhile):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.body)
        elif isinstance(node, HirFor):
            self._clear_inference_state(node.iterable)
            self._clear_inference_state(node.body)
        elif isinstance(node, HirTry):
            self._clear_inference_state(node.body)
            for _, _, body in node.except_clauses:
                self._clear_inference_state(body)
            self._clear_inference_state(node.finally_body)
        elif isinstance(node, HirRaise):
            if node.expr:
                self._clear_inference_state(node.expr)

        elif isinstance(node, HirFunction):
            self._clear_inference_state(node.body)
        elif isinstance(node, HirBinOp):
            node.resolved_operator_function = None
            node.operator_arguments.clear()
            self._clear_inference_state(node.left)
            self._clear_inference_state(node.right)
        elif isinstance(node, HirUnaryOp):
            self._clear_inference_state(node.operand)
        elif isinstance(node, HirAttr):
            self._clear_inference_state(node.obj)
        elif isinstance(node, HirIsinstance):
            self._clear_inference_state(node.expr)
        elif isinstance(node, HirTypeExpr):
            self._clear_inference_state(node.expr)
        elif isinstance(node, HirHasattr):
            self._clear_inference_state(node.obj)
        elif isinstance(node, HirSubscript):
            node.resolved_setitem = None
            node.resolved_getitem_function = None
            node.is_slice_value_subscript = False
            self._clear_inference_state(node.obj)
            self._clear_inference_state(node.index)
        elif isinstance(node, HirSlice):
            if node.start:
                self._clear_inference_state(node.start)
            if node.stop:
                self._clear_inference_state(node.stop)
            if node.step:
                self._clear_inference_state(node.step)
        elif isinstance(node, HirArrayConsExpr):
            self._clear_inference_state(node.elements)
        elif isinstance(node, HirVariantConsExpr):
            node.selected_index = None
            self._clear_inference_state(node.value)
        elif isinstance(node, HirStarArg):
            self._clear_inference_state(node.value)
        elif isinstance(node, HirKwStarArg):
            self._clear_inference_state(node.value)
        elif isinstance(node, HirNewExpr):
            self._clear_inference_state(node.placement)
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
            self._clear_inference_state(node.kw_unpack_args)
        elif isinstance(node, HirTernary):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.true_val)
            self._clear_inference_state(node.false_val)
        elif isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
            self._clear_inference_state(node.elements)
        elif isinstance(node, HirDictLiteral):
            for key, value in node.entries:
                self._clear_inference_state(key)
                self._clear_inference_state(value)

    def _clear_type_inference_state(self, typ) -> None:
        if isinstance(typ, HirExpression):
            self._clear_inference_state(typ)
            return
        if not isinstance(typ, HirType):
            return
        for value in getattr(typ, "__dict__", {}).values():
            if isinstance(value, HirExpression):
                self._clear_inference_state(value)
            elif isinstance(value, HirType):
                self._clear_type_inference_state(value)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    self._clear_type_inference_state(item)
            elif isinstance(value, dict):
                for item in value.values():
                    self._clear_type_inference_state(item)

    def _clear_match_pattern_inference_state(self, case) -> None:
        if case.pattern_expr is not None:
            self._clear_inference_state(case.pattern_expr)
        for element in getattr(case, "pattern_elements", []):
            self._clear_match_pattern_inference_state(element)
        for field in getattr(case, "pattern_fields", []):
            self._clear_match_pattern_inference_state(field)
