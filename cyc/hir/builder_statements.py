"""Statement and block parsing helpers for the HIR builder."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, TypeGuard, TypeVar, cast, override

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_match_statements import (
    MatchStatementBuilderHost,
    build_match_case,
    build_match_statement,
)
from cyc.hir.nodes import (
    HirBreak,
    HirConstType,
    HirContinue,
    HirDel,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirGlobal,
    HirIf,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNode,
    HirNonlocal,
    HirPass,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirTupleLiteral,
    HirType,
    HirTypeAlias,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
)
from cyc.hir.typed_direct_init import HirDirectInitArgs, build_typed_direct_init

if TYPE_CHECKING:
    from cyc.hir.builder_visitor_host import BuilderVisitorHost

    _StatementBuilderHostBase = BuilderVisitorHost
else:

    class _StatementBuilderHostBase:
        pass

__all__: list[str] = ["StatementBuilderMixin"]

_T = TypeVar("_T")


class _ElsePlaceholder:
    """Temporary node for else block during if/elif/else merging."""

    def __init__(self, else_body: list[HirStatement]) -> None:
        self.else_body: list[HirStatement] = else_body


def _is_else_stmt(node: object) -> TypeGuard[_ElsePlaceholder]:
    return isinstance(node, _ElsePlaceholder)


class _TextNode(Protocol):
    def getText(self) -> str:
        """Return parser-node source text."""

        ...


def _text(node: object | None) -> str:
    """Read parser text through a narrow generated-node boundary."""

    if node is None:
        raise ValueError("required parser token is missing")
    return cast(_TextNode, node).getText()


class StatementBuilderMixin(_StatementBuilderHostBase):
    """Build HIR statements and block bodies from ANTLR contexts."""

    def build_block(self, ctx: CyParser.BlockContext | None) -> list[HirStatement]:
        """Expose block construction to match-pattern collaborators."""

        return self._visit_block(ctx)

    @staticmethod
    def _required_context(ctx: _T | None, context: str) -> _T:
        """Return a grammar-required context through a typed boundary."""

        if ctx is None:
            raise ValueError(f"{context} is missing")
        return ctx

    def _visit_expression(self, ctx: object | None, context: str) -> HirExpression:
        """Visit a grammar expression and narrow the visitor result."""

        node = self.visit(
            cast(ParserRuleContext, self._required_context(ctx, context))
        )
        return cast(HirExpression, node)

    def _visit_block(
        self,
        ctx: CyParser.BlockContext | None,
    ) -> list[HirStatement]:
        """Visit a block context and return a list of statements."""
        if not ctx:
            return []

        stmts: list[HirStatement] = []
        for child in ctx.getChildren():
            if type(child).__name__ != "StmtContext":
                continue
            node = self.visit(cast(ParserRuleContext, child))
            if node is None:
                continue
            if isinstance(node, HirIf) and node.is_elif_clause:
                self._merge_elif(stmts, node)
            elif _is_else_stmt(node):
                self._merge_else(stmts, node)
            else:
                stmts.append(cast(HirStatement, node))
        return stmts

    def visitSuite(self, ctx: CyParser.SuiteContext) -> list[HirStatement]:
        """Suite is: (stmt | NEWLINE)*."""
        stmts: list[HirStatement] = []
        for child in ctx.getChildren():
            if type(child).__name__ != "StmtContext":
                continue
            node = self.visit(cast(ParserRuleContext, child))
            if node is not None:
                stmts.append(cast(HirStatement, node))
        return stmts

    def visitStmt(self, ctx: CyParser.StmtContext) -> HirNode | None:
        """Dispatch a function-body statement."""

        if ctx.simple_stmt():
            return self.visit(self._required_context(ctx.simple_stmt(), "simple_stmt"))
        if ctx.compound_stmt():
            return self.visit(
                self._required_context(ctx.compound_stmt(), "compound_stmt")
            )
        if ctx.func_def():
            return attach_span_from_context(
                self.visitFunc_def(self._required_context(ctx.func_def(), "func_def")),
                ctx.func_def(),
            )
        return None

    def visitSimple_stmt(self, ctx: CyParser.Simple_stmtContext) -> HirNode | None:
        """Construct a simple statement without nested blocks."""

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
            return HirRaise(
                expr=self._visit_expression(exprs[0], "raise expression")
                if exprs
                else None
            )
        if ctx.DEL() is not None:
            exprs = self._expr_list(ctx)
            return (
                HirDel(target=self._visit_expression(exprs[0], "del target"))
                if exprs
                else HirPass()
            )
        if ctx.NONLOCAL() is not None:
            return HirNonlocal(names=[_text(n) for n in self._names(ctx)])
        if ctx.GLOBAL() is not None:
            return HirGlobal(names=[_text(n) for n in self._names(ctx)])
        if ctx.type_alias_decl():
            return self.visitType_alias_decl(
                self._required_context(ctx.type_alias_decl(), "type alias")
            )
        if ctx.var_decl():
            return self.visitVar_decl(
                self._required_context(ctx.var_decl(), "variable declaration")
            )
        if ctx.const_decl():
            return self.visitConst_decl(
                self._required_context(ctx.const_decl(), "constant declaration")
            )
        if ctx.typed_assignment():
            return self.visitTyped_assignment(
                self._required_context(ctx.typed_assignment(), "typed assignment")
            )
        if ctx.assignment():
            return self.visitAssignment(
                self._required_context(ctx.assignment(), "assignment")
            )
        if ctx.expr():
            return self._visit_expr_stmt(ctx)
        return self.visitChildren(ctx)

    def visitTop_level_exec_stmt(
        self,
        ctx: CyParser.Top_level_exec_stmtContext,
    ) -> HirNode | None:
        """Construct an executable statement in a module entry point."""

        if ctx.top_level_simple_stmt():
            simple_ctx = self._required_context(
                ctx.top_level_simple_stmt(), "top-level simple_stmt"
            )
            result = self.visitTop_level_simple_stmt(simple_ctx)
            return (
                attach_span_from_context(result, simple_ctx)
                if isinstance(result, HirNode)
                else result
            )
        if ctx.compound_stmt():
            return self.visit(
                self._required_context(ctx.compound_stmt(), "compound_stmt")
            )
        return None

    def visitTop_level_simple_stmt(
        self,
        ctx: CyParser.Top_level_simple_stmtContext,
    ) -> HirNode | None:
        """Construct a simple statement in a module entry point."""

        if ctx.RETURN() is not None:
            return self._visit_return_stmt(ctx)
        if ctx.PASS() is not None:
            return HirPass()
        if ctx.RAISE() is not None:
            exprs = self._expr_list(ctx)
            return HirRaise(
                expr=self._visit_expression(exprs[0], "raise expression")
                if exprs
                else None
            )
        if ctx.DEL() is not None:
            exprs = self._expr_list(ctx)
            return (
                HirDel(target=self._visit_expression(exprs[0], "del target"))
                if exprs
                else HirPass()
            )
        if ctx.typed_assignment():
            return self.visitTyped_assignment(
                self._required_context(ctx.typed_assignment(), "typed assignment")
            )
        if ctx.assignment():
            return self.visitAssignment(
                self._required_context(ctx.assignment(), "assignment")
            )
        if ctx.expr():
            return self._visit_expr_stmt(ctx)
        return self.visitChildren(ctx)

    def _visit_return_stmt(
        self, ctx: CyParser.Simple_stmtContext | CyParser.Top_level_simple_stmtContext
    ) -> HirReturn:
        exprs = self._expr_list(ctx)
        if len(exprs) == 1:
            value = self._visit_expression(exprs[0], "return expression")
        elif len(exprs) > 1:
            value = HirTupleLiteral(
                elements=[
                    self._visit_expression(expr, "return expression")
                    for expr in exprs
                ]
            )
        else:
            value = None
        return HirReturn(value=value)

    def _visit_expr_stmt(
        self, ctx: CyParser.Simple_stmtContext | CyParser.Top_level_simple_stmtContext
    ) -> HirExprStmt:
        exprs = cast(
            CyParser.ExprContext | list[CyParser.ExprContext],
            ctx.expr(),
        )
        if isinstance(exprs, list):
            return HirExprStmt(
                expr=self._visit_expression(exprs[0], "expression statement")
            )
        return HirExprStmt(expr=self._visit_expression(exprs, "expression statement"))

    def visitVar_decl(self, ctx: CyParser.Var_declContext) -> HirVarDecl:
        """Construct a local variable declaration."""

        name = _text(ctx.NAME())
        type_ann = self._visit_type(ctx.type_expr()) if ctx.type_expr() else None
        init = (
            self._visit_expression(ctx.expr(), "variable initializer")
            if ctx.expr()
            else None
        )
        if init is None and type_ann is not None and ctx.LPAREN() is not None:
            init = self._build_typed_direct_init(type_ann, ctx.arglist())
        decl = self._build_var_decl(name, type_ann, init)
        _ = attach_name_span_from_terminal(decl, ctx.NAME())
        return attach_span_from_context(decl, ctx)

    def visitType_alias_decl(
        self, ctx: CyParser.Type_alias_declContext
    ) -> HirTypeAlias:
        """Construct a local type alias declaration."""

        alias = HirTypeAlias(
            name=_text(ctx.NAME()),
            target_type=self._visit_type(ctx.type_alias_type_expr()),
        )
        _ = attach_name_span_from_terminal(alias, ctx.NAME())
        return attach_span_from_context(alias, ctx)

    def visitConst_decl(self, ctx: CyParser.Const_declContext) -> HirVarDecl:
        """Construct a read-only local constant declaration."""

        name = _text(ctx.NAME())
        inner = (
            self._visit_type(ctx.type_expr())
            if ctx.type_expr()
            else HirUnresolvedType(name="?")
        )
        type_ann = attach_span_from_context(HirConstType(inner=inner), ctx.type_expr() or ctx)
        init = (
            self._visit_expression(ctx.expr(), "constant initializer")
            if ctx.expr()
            else None
        )
        decl = self._build_var_decl(name, type_ann, init)
        _ = attach_name_span_from_terminal(decl, ctx.NAME())
        return attach_span_from_context(decl, ctx)

    def _build_var_decl(
        self,
        name: str,
        type_ann: HirType | None,
        init: HirExpression | None,
    ) -> HirVarDecl:
        return HirVarDecl(
            name=name,
            type_annotation=type_ann,
            initializer=init,
            is_const=isinstance(type_ann, HirConstType),
        )

    def _build_typed_direct_init(
        self,
        type_ann: HirType,
        arglist_ctx: CyParser.ArglistContext | None,
    ) -> HirExpression:
        arglist = self._visit_arglist(arglist_ctx)
        return build_typed_direct_init(
            type_ann,
            HirDirectInitArgs(
                args=arglist.args,
                kwargs=arglist.kwargs,
                kw_unpack_args=arglist.kw_unpack_args,
                source_entries=list(arglist.source_entries),
            ),
        )

    def visitIf_stmt(self, ctx: CyParser.If_stmtContext) -> HirIf:
        """Construct the primary if branch; elif/else branches are handled during block merging."""

        return HirIf(
            cond=self._visit_expression(ctx.expr(), "if condition"),
            then_body=self._visit_block(ctx.block()),
        )

    def visitMatch_stmt(self, ctx: CyParser.Match_stmtContext) -> HirMatch:
        """Construct a match statement body and its cases in source order."""

        host = cast(MatchStatementBuilderHost, cast(object, self))
        return build_match_statement(host, ctx)

    def visitCase_clause(self, ctx: CyParser.Case_clauseContext) -> HirMatchCase:
        """Construct a match case and its nested pattern."""

        host = cast(MatchStatementBuilderHost, cast(object, self))
        return build_match_case(host, ctx)

    def visitWhile_stmt(self, ctx: CyParser.While_stmtContext) -> HirWhile:
        """Construct a while loop."""

        return HirWhile(
            cond=self._visit_expression(ctx.expr(), "while condition"),
            body=self._visit_block(ctx.block()),
        )

    def visitFor_stmt(self, ctx: CyParser.For_stmtContext) -> HirFor:
        """Construct a for loop and its destructuring target names."""

        target_list = ctx.target_list()
        raw_targets = cast(
            CyParser.TargetContext | list[CyParser.TargetContext] | None,
            target_list.target() if target_list else None,
        )
        target_nodes = (
            raw_targets
            if isinstance(raw_targets, list)
            else [raw_targets]
            if raw_targets is not None
            else []
        )
        targets = [_text(target) for target in target_nodes] or ["it"]
        for_node = HirFor(
            target=targets[0],
            targets=targets,
            iterable=self._visit_expression(ctx.expr(), "for iterable"),
            body=self._visit_block(ctx.block()),
        )
        if target_nodes:
            _ = attach_span_from_context(for_node, ctx)
            first_target = target_nodes[0]
            if first_target.NAME():
                _ = attach_name_span_from_terminal(for_node, first_target.NAME())
        return for_node

    def visitTry_stmt(self, ctx: CyParser.Try_stmtContext) -> HirTry:
        """Construct a try/except/finally statement."""

        except_contexts = cast(
            CyParser.Except_clauseContext
            | list[CyParser.Except_clauseContext]
            | None,
            ctx.except_clause(),
        )
        if not isinstance(except_contexts, list):
            except_contexts = [except_contexts] if except_contexts else []
        except_clauses: list[tuple[str, str | None, list[HirStatement]]] = []
        for except_ctx in except_contexts:
            names = self._names(except_ctx)
            exc_type = _text(names[0]) if names else "BaseException"
            as_name = _text(names[1]) if len(names) > 1 else None
            except_clauses.append(
                (exc_type, as_name, self._visit_block(except_ctx.block()))
            )
        finally_body: list[HirStatement] = []
        finally_clause = ctx.finally_clause()
        if finally_clause is not None:
            finally_block = cast(CyParser.BlockContext, finally_clause.block())
            finally_body = self._visit_block(finally_block)
        if not except_clauses and not finally_body:
            raise ValueError(
                "try statement requires at least one except or finally clause"
            )
        return HirTry(
            body=self._visit_block(ctx.block()),
            except_clauses=except_clauses,
            finally_body=finally_body,
        )

    def _merge_elif(
        self,
        stmts: list[HirStatement],
        elif_node: HirIf,
    ) -> None:
        if stmts and isinstance(stmts[-1], HirIf):
            stmts[-1].elif_clauses.append((elif_node.cond, elif_node.then_body))

    def _merge_else(
        self,
        stmts: list[HirStatement],
        else_node: _ElsePlaceholder,
    ) -> None:
        if stmts and isinstance(stmts[-1], HirIf):
            stmts[-1].else_body = else_node.else_body

    def visitElif_stmt(self, ctx: CyParser.Elif_stmtContext) -> HirIf:
        """Construct an elif branch pending merge with a preceding if."""

        node = HirIf(
            cond=self._visit_expression(ctx.expr(), "elif condition"),
            then_body=self._visit_block(ctx.block()),
        )
        node.is_elif_clause = True
        return node

    def visitElse_stmt(
        self,
        ctx: CyParser.Else_stmtContext,
    ) -> _ElsePlaceholder:
        """Construct an else branch pending merge with a preceding if."""

        return _ElsePlaceholder(else_body=self._visit_block(ctx.block()))

    @override
    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        """Construct a primitive literal."""

        if ctx.INTEGER():
            return attach_span_from_context(
                self._visit_int_literal(_text(ctx.INTEGER())), ctx
            )
        if ctx.FLOAT():
            return attach_span_from_context(
                HirLiteral(value=float(_text(ctx.FLOAT())), kind="float"), ctx
            )
        if ctx.STRING():
            return attach_span_from_context(
                HirLiteral(
                    value=self._decode_string_literal(_text(ctx.STRING())), kind="str"
                ),
                ctx,
            )
        if ctx.getText() == "True":
            return attach_span_from_context(HirLiteral(value=True, kind="bool"), ctx)
        if ctx.getText() == "False":
            return attach_span_from_context(HirLiteral(value=False, kind="bool"), ctx)
        if ctx.getText() == "None":
            return attach_span_from_context(HirLiteral(value=None, kind="none"), ctx)
        return attach_span_from_context(HirLiteral(value=0, kind="int"), ctx)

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
        if text.startswith(('"""', "'''")):
            text = text[3:-3]
        else:
            text = text[1:-1]
        escapes = {
            "\\\\": "\\",
            '\\"': '"',
            "\\'": "'",
            "\\n": "\n",
            "\\r": "\r",
            "\\t": "\t",
            "\\0": "\0",
        }
        decoded: list[str] = []
        i = 0
        while i < len(text):
            if text[i] == "\\" and i + 1 < len(text):
                seq = text[i : i + 2]
                if seq in escapes:
                    decoded.append(escapes[seq])
                    i += 2
                    continue
            decoded.append(text[i])
            i += 1
        return "".join(decoded)

    @override
    def visitList_literal(self, ctx: CyParser.List_literalContext) -> HirListLiteral:
        """Construct a list literal."""

        elements: list[HirExpression] = [
            self._visit_expression(e, "list element") for e in self._expr_list(ctx)
        ]
        return attach_span_from_context(HirListLiteral(elements=elements), ctx)

    @override
    def visitTuple_literal(self, ctx: CyParser.Tuple_literalContext) -> HirTupleLiteral:
        """Construct a tuple literal."""

        elements: list[HirExpression] = [
            self._visit_expression(e, "tuple element") for e in self._expr_list(ctx)
        ]
        return attach_span_from_context(HirTupleLiteral(elements=elements), ctx)
