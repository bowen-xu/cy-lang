"""Helpers for clearing cached HIR inference state."""

from __future__ import annotations

from collections.abc import Sequence

from cyc.hir.class_assignment import clear_resolved_class_assignment
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDel,
    HirDictLiteral,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirMatch,
    HirMatchCase,
    HirNewExpr,
    HirNode,
    HirParam,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirType,
    HirTypeAlias,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
    HirWhile,
)
from cyc.hir.traversal import direct_hir_children

__all__: list[str] = ["InferenceStateResetMixin"]


class InferenceStateResetMixin:
    """Clear cached type/call inference fields before reinference."""

    def _clear_inference_state(self, node: HirNode | Sequence[HirNode] | None) -> None:
        if isinstance(node, Sequence) and not isinstance(node, (str, bytes)):
            for item in node:
                self._clear_inference_state(item)
            return
        if isinstance(node, HirExpression):
            node.resolved_type = None
            node.is_readonly = False
            node.call_metadata.fallback = None
        if isinstance(node, HirCall):
            clear_resolved_class_assignment(node)
            node.resolved_func = None
            node.concrete_types = None
            node.is_type_object_zero_call = False
            node.alloc_element_type = None
            node.dealloc_reference_type = None
            node.ptr_intrinsic_kind = None
            node.ptr_intrinsic_element_type = None
            self._clear_inference_state(node.callee)
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
            self._clear_inference_state(node.kw_unpack_args)
        elif isinstance(node, HirVarDecl):
            clear_resolved_class_assignment(node)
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
            clear_resolved_class_assignment(node)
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
            node.loop_dispatch.sequence_len_function = None
            node.loop_dispatch.sequence_getitem_function = None
            node.loop_dispatch.iterator_iter_function = None
            node.loop_dispatch.iterator_next_function = None
            node.loop_dispatch.iterator_next_opt_function = None
            node.loop_dispatch.cref_receiver = None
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
            self._clear_inference_state(node.params)
            self._clear_inference_state(node.body)
        elif isinstance(node, HirParam):
            clear_resolved_class_assignment(node)
            self._clear_inference_state(node.default)
        elif isinstance(node, HirBinOp):
            node.resolved_operator_function = None
            node.operator_arguments.clear()
            node.membership_dispatch.contains_function = None
            node.membership_dispatch.contains_argument = None
            node.membership_dispatch.sequence_len_function = None
            node.membership_dispatch.sequence_getitem_function = None
            node.membership_dispatch.cref_receiver = None
            self._clear_inference_state(node.left)
            self._clear_inference_state(node.right)
        elif isinstance(node, HirUnaryOp):
            self._clear_inference_state(node.operand)
        elif isinstance(node, HirAttr):
            self._clear_inference_state(node.obj)
        elif isinstance(node, (HirIsinstance, HirTypeExpr)):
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
        elif isinstance(node, HirGenericClassConsExpr):
            node.resolved_call = None
            node.intrinsic_kind = None
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
            self._clear_inference_state(node.kw_unpack_args)
        elif isinstance(node, HirGenericClassTypeObjectExpr):
            node.resolved_class = None
            node.subscript_fallback = None
        elif isinstance(node, (HirRefExpr, HirCrefExpr, HirVrefExpr)):
            self._clear_inference_state(node.target)
        elif isinstance(node, HirCrefLoadExpr):
            self._clear_inference_state(node.source)
        elif isinstance(node, (HirUnsafeCastExpr, HirStarArg, HirKwStarArg)):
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

    def _clear_type_inference_state(self, typ: HirType | HirExpression) -> None:
        if isinstance(typ, HirExpression):
            self._clear_inference_state(typ)
            return
        for child in direct_hir_children(typ):
            if isinstance(child, HirType):
                self._clear_type_inference_state(child)
            elif isinstance(child, HirExpression):
                self._clear_inference_state(child)

    def _clear_match_pattern_inference_state(self, case: HirMatchCase) -> None:
        if case.pattern_expr is not None:
            self._clear_inference_state(case.pattern_expr)
        for element in case.pattern_elements:
            self._clear_match_pattern_inference_state(element)
        for field in case.pattern_fields:
            self._clear_match_pattern_inference_state(field)
