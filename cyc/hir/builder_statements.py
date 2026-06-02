"""Statement and block parsing helpers for the HIR builder."""

from __future__ import annotations

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirBreak,
    HirConstType,
    HirContinue,
    HirDel,
    HirExprStmt,
    HirFor,
    HirGlobal,
    HirIf,
    HirListLiteral,
    HirLiteral,
    HirNonlocal,
    HirPass,
    HirRaise,
    HirReturn,
    HirTry,
    HirTupleLiteral,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
)


class _ElsePlaceholder:
    """Temporary node for else block during if/elif/else merging."""

    def __init__(self, else_body):
        self.else_body = else_body


def _is_else_stmt(node) -> bool:
    return isinstance(node, _ElsePlaceholder)


class StatementBuilderMixin:
    """Build HIR statements and block bodies from ANTLR contexts."""

    def _visit_block(self, ctx) -> list:
        """Visit a block context and return a list of statements."""
        if not ctx:
            return []

        stmts = []
        for child in ctx.getChildren():
            if type(child).__name__ != "StmtContext":
                continue
            node = self.visit(child)
            if node is None:
                continue
            if isinstance(node, HirIf) and hasattr(node, "_is_elif"):
                self._merge_elif(stmts, node)
            elif _is_else_stmt(node):
                self._merge_else(stmts, node)
            else:
                stmts.append(node)
        return stmts

    def visitSuite(self, ctx) -> list:
        """Suite is: (stmt | NEWLINE)*."""
        if not ctx:
            return []

        stmts = []
        for child in ctx.getChildren():
            if type(child).__name__ != "StmtContext":
                continue
            node = self.visit(child)
            if node is not None:
                stmts.append(node)
        return stmts

    def visitStmt(self, ctx: CyParser.StmtContext):
        if ctx.simple_stmt():
            return self.visit(ctx.simple_stmt())
        if ctx.compound_stmt():
            return self.visit(ctx.compound_stmt())
        if ctx.func_def():
            return self.visitFunc_def(ctx.func_def())
        return None

    def visitSimple_stmt(self, ctx: CyParser.Simple_stmtContext):
        if ctx.RETURN() is not None:
            return self._visit_return_stmt(ctx)
        if ctx.BREAK() is not None:
            return HirBreak()
        if ctx.CONTINUE() is not None:
            return HirContinue()
        if ctx.PASS() is not None:
            return HirPass()
        if ctx.RAISE() is not None:
            exprs = self._expr_list(ctx)
            return HirRaise(expr=self.visit(exprs[0]) if exprs else None)
        if ctx.DEL() is not None:
            exprs = self._expr_list(ctx)
            return HirDel(target=self.visit(exprs[0])) if exprs else HirPass()
        if ctx.NONLOCAL() is not None:
            return HirNonlocal(names=[n.getText() for n in self._names(ctx)])
        if ctx.GLOBAL() is not None:
            return HirGlobal(names=[n.getText() for n in self._names(ctx)])
        if ctx.var_decl():
            return self.visitVar_decl(ctx.var_decl())
        if ctx.const_decl():
            return self.visitConst_decl(ctx.const_decl())
        if ctx.assignment():
            return self.visitAssignment(ctx.assignment())
        if ctx.expr():
            return self._visit_expr_stmt(ctx)
        return self.visitChildren(ctx)

    def _visit_return_stmt(self, ctx: CyParser.Simple_stmtContext) -> HirReturn:
        exprs = self._expr_list(ctx)
        if len(exprs) == 1:
            value = self.visit(exprs[0])
        elif len(exprs) > 1:
            value = HirTupleLiteral(elements=[self.visit(expr) for expr in exprs])
        else:
            value = None
        return HirReturn(value=value)

    def _visit_expr_stmt(self, ctx: CyParser.Simple_stmtContext) -> HirExprStmt:
        exprs = ctx.expr()
        if isinstance(exprs, list):
            return HirExprStmt(expr=self.visit(exprs[0]))
        return HirExprStmt(expr=self.visit(exprs))

    def visitVar_decl(self, ctx: CyParser.Var_declContext) -> HirVarDecl:
        name = ctx.NAME().getText()
        type_ann = self._visit_type(ctx.type_expr()) if ctx.type_expr() else None
        init = self.visit(ctx.expr()) if ctx.expr() else None
        return self._build_var_decl(name, type_ann, init)

    def visitConst_decl(self, ctx: CyParser.Const_declContext) -> HirVarDecl:
        name = ctx.NAME().getText()
        inner = self._visit_type(ctx.type_expr()) if ctx.type_expr() else HirUnresolvedType(name="?")
        type_ann = HirConstType(inner=inner)
        init = self.visit(ctx.expr()) if ctx.expr() else None
        return self._build_var_decl(name, type_ann, init)

    def _build_var_decl(self, name: str, type_ann: HirType | None, init) -> HirVarDecl:
        return HirVarDecl(
            name=name,
            type_annotation=type_ann,
            initializer=init,
            is_const=isinstance(type_ann, HirConstType),
        )

    def visitIf_stmt(self, ctx: CyParser.If_stmtContext) -> HirIf:
        return HirIf(cond=self.visit(ctx.expr()), then_body=self._visit_block(ctx.block()))

    def visitWhile_stmt(self, ctx: CyParser.While_stmtContext) -> HirWhile:
        return HirWhile(cond=self.visit(ctx.expr()), body=self._visit_block(ctx.block()))

    def visitFor_stmt(self, ctx: CyParser.For_stmtContext) -> HirFor:
        targets = [target.getText() for target in ctx.target_list().target()] if hasattr(ctx.target_list(), "target") else ["it"]
        return HirFor(
            target=targets[0],
            targets=targets,
            iterable=self.visit(ctx.expr()),
            body=self._visit_block(ctx.block()),
        )

    def visitTry_stmt(self, ctx: CyParser.Try_stmtContext) -> HirTry:
        catches = []
        for catch_ctx in ctx.catch_clause():
            names = self._names(catch_ctx)
            exc_type = names[0].getText() if names else "Exception"
            as_name = names[1].getText() if len(names) > 1 else None
            catches.append((exc_type, as_name, self._visit_block(catch_ctx.block())))
        return HirTry(body=self._visit_block(ctx.block()), catch_clauses=catches)

    def _merge_elif(self, stmts: list, elif_node):
        if stmts and isinstance(stmts[-1], HirIf):
            stmts[-1].elif_clauses.append((elif_node.cond, elif_node.then_body))

    def _merge_else(self, stmts: list, else_node):
        if stmts and isinstance(stmts[-1], HirIf):
            stmts[-1].else_body = else_node.else_body

    def visitElif_stmt(self, ctx) -> HirIf:
        node = HirIf(cond=self.visit(ctx.expr()), then_body=self._visit_block(ctx.block()))
        node._is_elif = True
        return node

    def visitElse_stmt(self, ctx):
        return _ElsePlaceholder(else_body=self._visit_block(ctx.block()))

    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        if ctx.INTEGER():
            return self._visit_int_literal(ctx.INTEGER().getText())
        if ctx.FLOAT():
            return HirLiteral(value=float(ctx.FLOAT().getText()), kind="float")
        if ctx.STRING():
            return HirLiteral(value=self._decode_string_literal(ctx.STRING().getText()), kind="str")
        if ctx.getText() == "True":
            return HirLiteral(value=True, kind="bool")
        if ctx.getText() == "False":
            return HirLiteral(value=False, kind="bool")
        if ctx.getText() == "None":
            return HirLiteral(value=None, kind="none")
        return HirLiteral(value=0, kind="int")

    def _visit_int_literal(self, text: str) -> HirLiteral:
        base = 10
        if text.startswith(("0x", "0X")):
            base = 16
            text = text[2:]
        elif text.startswith(("0b", "0B")):
            base = 2
            text = text[2:]
        elif text.startswith(("0o", "0O")):
            base = 8
            text = text[2:]
        return HirLiteral(value=int(text, base), kind="int")

    def _decode_string_literal(self, text: str) -> str:
        if text.startswith('"""') or text.startswith("'''"):
            text = text[3:-3]
        else:
            text = text[1:-1]
        return bytes(text, "utf-8").decode("unicode_escape")

    def visitList_literal(self, ctx: CyParser.List_literalContext) -> HirListLiteral:
        return HirListLiteral(elements=[self.visit(e) for e in self._expr_list(ctx)])

    def visitTuple_literal(self, ctx: CyParser.Tuple_literalContext) -> HirTupleLiteral:
        return HirTupleLiteral(elements=[self.visit(e) for e in self._expr_list(ctx)])
