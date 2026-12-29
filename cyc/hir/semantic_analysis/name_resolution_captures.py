"""Closure capture discovery for name resolution."""

from __future__ import annotations

from collections.abc import Sequence

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirIf,
    HirListLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirScope,
    HirSetLiteral,
    HirSlice,
    HirStatement,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
    HirWhile,
)
from cyc.hir.scope_contract import SemanticScopeView

__all__: list[str] = ["CaptureNameResolutionMixin"]


def _is_declared_in_function_lexical_chain(
    node_scope: SemanticScopeView[HirNode, HirNode] | None,
    function_scope: SemanticScopeView[HirNode, HirFunction] | None,
    definition: HirVarDecl,
) -> bool:
    """Return whether ``definition`` is local to ``function_scope`` or its lexical subscopes."""
    if function_scope is None:
        return False
    if (
        definition.name in function_scope.symbols
        and function_scope.symbols[definition.name] is definition
    ):
        return True
    if node_scope is None:
        return False
    found_in_subscope = False
    current: object = node_scope
    while current is not None:
        if current is function_scope:
            return found_in_subscope
        if not isinstance(current, HirScope) or not current.is_lexical_subscope:
            return False
        if current.symbols.get(definition.name) is definition:
            found_in_subscope = True
        current = current.parent
    return False


class CaptureNameResolutionMixin:
    """Collect outer variable captures for directly callable local functions."""

    def _collect_captures(self, func: HirFunction) -> None:
        """Scan function body (including control-flow blocks) for nested functions and capture outer refs."""
        self._collect_captures_in_stmts(func.body, func)

    def _collect_captures_in_stmts(
        self,
        stmts: Sequence[HirStatement],
        enclosing: HirFunction,
    ) -> None:
        """Recursively find local function definitions inside control-flow blocks."""
        for stmt in stmts:
            if isinstance(stmt, HirFunction):
                self._find_outer_refs(stmt, enclosing)
            elif isinstance(stmt, HirIf):
                self._collect_captures_in_stmts(stmt.then_body, enclosing)
                for _, body in stmt.elif_clauses:
                    self._collect_captures_in_stmts(body, enclosing)
                if stmt.else_body:
                    self._collect_captures_in_stmts(stmt.else_body, enclosing)
            elif isinstance(stmt, (HirWhile, HirFor)):
                self._collect_captures_in_stmts(stmt.body, enclosing)
            elif isinstance(stmt, HirTry):
                self._collect_captures_in_stmts(stmt.body, enclosing)
                for _, _, body in stmt.except_clauses:
                    self._collect_captures_in_stmts(body, enclosing)
                self._collect_captures_in_stmts(stmt.finally_body, enclosing)
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    self._collect_captures_in_stmts(case.body, enclosing)

    def _find_outer_refs(
        self,
        nested: HirFunction,
        enclosing: HirFunction | None,
    ) -> None:
        """Find references to outer scope variables in a nested function."""
        del enclosing
        for stmt in nested.body:
            self._scan_for_outer(stmt, nested)

    def _scan_for_outer(
        self,
        node: HirNode,
        nested_func: HirFunction,
    ) -> None:
        """Scan a node for outer variable references."""
        if isinstance(node, HirReturn):
            if node.value:
                self._scan_for_outer(node.value, nested_func)
        elif isinstance(node, HirExprStmt):
            self._scan_for_outer(node.expr, nested_func)
        elif isinstance(node, HirAssign):
            self._scan_for_outer(node.target, nested_func)
            self._scan_for_outer(node.value, nested_func)
        elif isinstance(node, HirVarDecl):
            if node.initializer:
                self._scan_for_outer(node.initializer, nested_func)
        elif isinstance(node, HirIf):
            self._scan_for_outer(node.cond, nested_func)
            for stmt in node.then_body:
                self._scan_for_outer(stmt, nested_func)
            for _, body in node.elif_clauses:
                for stmt in body:
                    self._scan_for_outer(stmt, nested_func)
            if node.else_body:
                for stmt in node.else_body:
                    self._scan_for_outer(stmt, nested_func)
        elif isinstance(node, HirMatch):
            self._scan_for_outer(node.subject, nested_func)
            for case in node.cases:
                self._scan_match_pattern_for_outer(case, nested_func)
                if case.guard is not None:
                    self._scan_for_outer(case.guard, nested_func)
                for stmt in case.body:
                    self._scan_for_outer(stmt, nested_func)
        elif isinstance(node, HirWhile):
            self._scan_for_outer(node.cond, nested_func)
            for stmt in node.body:
                self._scan_for_outer(stmt, nested_func)
        elif isinstance(node, HirFor):
            self._scan_for_outer(node.iterable, nested_func)
            for stmt in node.body:
                self._scan_for_outer(stmt, nested_func)
        elif isinstance(node, HirTry):
            for stmt in node.body:
                self._scan_for_outer(stmt, nested_func)
            for _, _, body in node.except_clauses:
                for stmt in body:
                    self._scan_for_outer(stmt, nested_func)
            for stmt in node.finally_body:
                self._scan_for_outer(stmt, nested_func)
        elif isinstance(node, HirRaise):
            if node.expr:
                self._scan_for_outer(node.expr, nested_func)

        elif isinstance(node, HirNameRef):
            self._capture_if_outer_var(node, nested_func)
        elif isinstance(node, HirBinOp):
            self._scan_for_outer(node.left, nested_func)
            self._scan_for_outer(node.right, nested_func)
        elif isinstance(node, HirUnaryOp):
            self._scan_for_outer(node.operand, nested_func)
        elif isinstance(node, HirTernary):
            self._scan_for_outer(node.cond, nested_func)
            self._scan_for_outer(node.true_val, nested_func)
            self._scan_for_outer(node.false_val, nested_func)
        elif isinstance(node, HirCall):
            self._scan_for_outer(node.callee, nested_func)
            for arg in node.args:
                self._scan_for_outer(arg, nested_func)
            for arg in node.kwargs.values():
                self._scan_for_outer(arg, nested_func)
            for arg in node.kw_unpack_args:
                self._scan_for_outer(arg, nested_func)
        elif isinstance(node, HirAttr):
            self._scan_for_outer(node.obj, nested_func)
        elif isinstance(node, HirSubscript):
            self._scan_for_outer(node.obj, nested_func)
            self._scan_for_outer(node.index, nested_func)
        elif isinstance(node, HirSlice):
            if node.start:
                self._scan_for_outer(node.start, nested_func)
            if node.stop:
                self._scan_for_outer(node.stop, nested_func)
            if node.step:
                self._scan_for_outer(node.step, nested_func)
        elif isinstance(node, (HirRefExpr, HirCrefExpr)):
            self._capture_ref_target_if_outer_var(node.target, nested_func)
            self._scan_for_outer(node.target, nested_func)
        elif isinstance(node, HirCrefLoadExpr):
            self._scan_for_outer(node.source, nested_func)
        elif isinstance(node, HirVrefExpr):
            self._scan_for_outer(node.target, nested_func)
        elif isinstance(node, (HirVariantConsExpr, HirUnsafeCastExpr)):
            self._scan_for_outer(node.value, nested_func)
        elif isinstance(node, HirNewExpr):
            if node.placement is not None:
                self._scan_for_outer(node.placement, nested_func)
            for arg in node.args:
                self._scan_for_outer(arg, nested_func)
            for arg in node.kwargs.values():
                self._scan_for_outer(arg, nested_func)
        elif isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
            for element in node.elements:
                self._scan_for_outer(element, nested_func)
        elif isinstance(node, HirDictLiteral):
            for key, value in node.entries:
                self._scan_for_outer(key, nested_func)
                self._scan_for_outer(value, nested_func)
        elif isinstance(node, HirFunction):
            # Nested local functions already collect their own captures when their
            # immediate enclosing function finishes body resolution; rescanning them
            # from outer ancestors would only repeat identical work in O(depth^2).
            return

    def _scan_match_pattern_for_outer(
        self,
        case: HirMatchCase,
        nested_func: HirFunction,
    ) -> None:
        if case.pattern_expr is not None:
            self._scan_for_outer(case.pattern_expr, nested_func)
        for element in case.pattern_elements:
            self._scan_match_pattern_for_outer(element, nested_func)
        for field in case.pattern_fields:
            self._scan_match_pattern_for_outer(field, nested_func)

    def _capture_if_outer_var(self, node: HirNameRef, nested_func: HirFunction) -> None:
        if not node.resolved_def:
            return
        definition = node.resolved_def
        if not isinstance(definition, HirVarDecl):
            return

        is_local = _is_declared_in_function_lexical_chain(
            node.scope, nested_func.scope, definition
        )
        if definition in nested_func.captured_by_ref:
            is_local = False
        if not is_local and definition not in nested_func.captured_vars:
            nested_func.captured_vars.append(definition)

    def _capture_ref_target_if_outer_var(
        self,
        target: HirNode,
        nested_func: HirFunction,
    ) -> None:
        if not isinstance(target, HirNameRef):
            return
        before = len(nested_func.captured_vars)
        self._capture_if_outer_var(target, nested_func)
        if (
            len(nested_func.captured_vars) == before
            and target.resolved_def not in nested_func.captured_vars
        ):
            return
        definition = target.resolved_def
        if (
            isinstance(definition, HirVarDecl)
            and definition not in nested_func.captured_by_ref
        ):
            nested_func.captured_by_ref.append(definition)
