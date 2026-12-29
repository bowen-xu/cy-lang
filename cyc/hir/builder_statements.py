"""Statement and block parsing helpers for the HIR builder."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_expression_unwrap import (
    many_contexts,
    node_text,
    required_context,
)
from cyc.hir.builder_match_statements import (
    MatchStatementBuilderHost,
    build_match_case,
)
from cyc.hir.builder_statement_stack import (
    ElseBranchPlaceholder,
    StatementStackHost,
    evaluate_block,
    evaluate_statement_node,
    evaluate_suite,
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

if TYPE_CHECKING:
    from cyc.hir.builder_visitor_host import BuilderVisitorHost

    _StatementBuilderHostBase = BuilderVisitorHost
else:

    class _StatementBuilderHostBase:
        pass

__all__: list[str] = ["StatementBuilderMixin"]


class StatementBuilderMixin(_StatementBuilderHostBase):
    """Build HIR statements and block bodies from ANTLR contexts in O(1) stack depth."""

    def _stmt_stack_host(self) -> StatementStackHost:
        return cast(StatementStackHost, cast(object, self))

    @override
    def build_block(self, ctx: CyParser.BlockContext | None) -> list[HirStatement]:
        """Expose iterative block construction to match-pattern collaborators."""

        return evaluate_block(self._stmt_stack_host(), ctx)

    def _visit_block(
        self,
        ctx: CyParser.BlockContext | None,
    ) -> list[HirStatement]:
        return evaluate_block(self._stmt_stack_host(), ctx)

    def visitSuite(self, ctx: CyParser.SuiteContext) -> list[HirStatement]:
        """Construct a statement list from a `SuiteContext` iteratively."""

        return evaluate_suite(self._stmt_stack_host(), ctx)

    def visitStmt(self, ctx: CyParser.StmtContext) -> HirNode | None:
        """Dispatch a function-body statement iteratively."""

        result = evaluate_statement_node(self._stmt_stack_host(), ctx)
        if isinstance(result, ElseBranchPlaceholder):
            return cast(HirNode, cast(object, result))
        return result

    @override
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
                expr=self.eval_expression(exprs[0], "raise expression")
                if exprs
                else None
            )
        if ctx.DEL() is not None:
            exprs = self._expr_list(ctx)
            return (
                HirDel(target=self.eval_expression(exprs[0], "del target"))
                if exprs
                else HirPass()
            )
        if ctx.NONLOCAL() is not None:
            return HirNonlocal(names=[node_text(n) for n in self._names(ctx)])
        if ctx.GLOBAL() is not None:
            return HirGlobal(names=[node_text(n) for n in self._names(ctx)])
        if ctx.type_alias_decl() is not None:
            return self.visitType_alias_decl(
                required_context(ctx.type_alias_decl(), "type alias")
            )
        if ctx.var_decl() is not None:
            return self.visitVar_decl(
                required_context(ctx.var_decl(), "variable declaration")
            )
        if ctx.const_decl() is not None:
            return self.visitConst_decl(
                required_context(ctx.const_decl(), "constant declaration")
            )
        if ctx.typed_assignment() is not None:
            return self.visitTyped_assignment(
                required_context(ctx.typed_assignment(), "typed assignment")
            )
        if ctx.assignment() is not None:
            return self.visitAssignment(required_context(ctx.assignment(), "assignment"))
        if ctx.expr() is not None:
            return self._visit_expr_stmt(ctx)
        return self.visitChildren(ctx)

    def _visit_return_stmt(self, ctx: CyParser.Simple_stmtContext) -> HirReturn:
        exprs = self._expr_list(ctx)
        if len(exprs) == 1:
            value: HirExpression | None = self.eval_expression(
                exprs[0],
                "return expression",
            )
        elif len(exprs) > 1:
            value = HirTupleLiteral(
                elements=[
                    self.eval_expression(expr, "return expression") for expr in exprs
                ]
            )
        else:
            value = None
        return HirReturn(value=value)

    def _visit_expr_stmt(self, ctx: CyParser.Simple_stmtContext) -> HirExprStmt:
        exprs = many_contexts(ctx.expr())
        return HirExprStmt(
            expr=self.eval_expression(exprs[0], "expression statement")
        )

    def visitVar_decl(self, ctx: CyParser.Var_declContext) -> HirVarDecl:
        """Construct a local variable declaration."""

        name = node_text(ctx.NAME())
        type_ann = (
            self._visit_type(ctx.type_expr()) if ctx.type_expr() is not None else None
        )
        init = (
            self.eval_expression(ctx.expr(), "variable initializer")
            if ctx.expr() is not None
            else None
        )
        decl = self._build_var_decl(name, type_ann, init)
        _ = attach_name_span_from_terminal(decl, ctx.NAME())
        return attach_span_from_context(decl, ctx)

    def visitType_alias_decl(
        self,
        ctx: CyParser.Type_alias_declContext,
    ) -> HirTypeAlias:
        """Construct a local type alias declaration."""

        alias = HirTypeAlias(
            name=node_text(ctx.NAME()),
            target_type=self._visit_type(ctx.type_alias_type_expr()),
        )
        _ = attach_name_span_from_terminal(alias, ctx.NAME())
        return attach_span_from_context(alias, ctx)

    def visitConst_decl(self, ctx: CyParser.Const_declContext) -> HirVarDecl:
        """Construct a read-only local constant declaration."""

        name = node_text(ctx.NAME())
        inner = (
            self._visit_type(ctx.type_expr())
            if ctx.type_expr() is not None
            else HirUnresolvedType(name="?")
        )
        type_ann = attach_span_from_context(
            HirConstType(inner=inner),
            ctx.type_expr() or ctx,
        )
        init = (
            self.eval_expression(ctx.expr(), "constant initializer")
            if ctx.expr() is not None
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

    def visitIf_stmt(self, ctx: CyParser.If_stmtContext) -> HirIf:
        """Construct the primary `if` branch iteratively."""

        return cast(HirIf, evaluate_statement_node(self._stmt_stack_host(), ctx))

    def visitMatch_stmt(self, ctx: CyParser.Match_stmtContext) -> HirMatch:
        """Construct a `match` statement body and its cases in source order."""

        return cast(HirMatch, evaluate_statement_node(self._stmt_stack_host(), ctx))

    def visitCase_clause(self, ctx: CyParser.Case_clauseContext) -> HirMatchCase:
        """Construct a `match` case and its nested pattern."""

        host = cast(MatchStatementBuilderHost, cast(object, self))
        return build_match_case(host, ctx)

    def visitWhile_stmt(self, ctx: CyParser.While_stmtContext) -> HirWhile:
        """Construct a `while` loop iteratively."""

        return cast(HirWhile, evaluate_statement_node(self._stmt_stack_host(), ctx))

    def visitFor_stmt(self, ctx: CyParser.For_stmtContext) -> HirFor:
        """Construct a `for` loop iteratively."""

        return cast(HirFor, evaluate_statement_node(self._stmt_stack_host(), ctx))

    def visitTry_stmt(self, ctx: CyParser.Try_stmtContext) -> HirTry:
        """Construct a `try`/`except`/`finally` statement iteratively."""

        return cast(HirTry, evaluate_statement_node(self._stmt_stack_host(), ctx))

    def visitElif_stmt(self, ctx: CyParser.Elif_stmtContext) -> HirIf:
        """Construct an `elif` branch pending merge with a preceding `if`."""

        return cast(HirIf, evaluate_statement_node(self._stmt_stack_host(), ctx))

    def visitElse_stmt(
        self,
        ctx: CyParser.Else_stmtContext,
    ) -> ElseBranchPlaceholder:
        """Construct an `else` branch pending merge with a preceding `if`."""

        return cast(
            ElseBranchPlaceholder,
            evaluate_statement_node(self._stmt_stack_host(), ctx),
        )

    @override
    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        """Construct a primitive literal."""

        if ctx.INTEGER() is not None:
            return attach_span_from_context(
                self._visit_int_literal(node_text(ctx.INTEGER())),
                ctx,
            )
        if ctx.FLOAT() is not None:
            return attach_span_from_context(
                HirLiteral(value=float(node_text(ctx.FLOAT())), kind="float"),
                ctx,
            )
        if ctx.STRING() is not None:
            return attach_span_from_context(
                HirLiteral(
                    value=self._decode_string_literal(node_text(ctx.STRING())),
                    kind="str",
                ),
                ctx,
            )
        raw_text = ctx.getText()
        if raw_text == "True":
            return attach_span_from_context(HirLiteral(value=True, kind="bool"), ctx)
        if raw_text == "False":
            return attach_span_from_context(HirLiteral(value=False, kind="bool"), ctx)
        if raw_text == "None":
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
        inner = text[3:-3] if text.startswith(('"""', "'''")) else text[1:-1]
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
        while i < len(inner):
            if inner[i] == "\\" and i + 1 < len(inner):
                seq = inner[i : i + 2]
                if seq in escapes:
                    decoded.append(escapes[seq])
                    i += 2
                    continue
            decoded.append(inner[i])
            i += 1
        return "".join(decoded)

    @override
    def visitList_literal(self, ctx: CyParser.List_literalContext) -> HirListLiteral:
        """Construct a list literal iteratively."""

        return cast(HirListLiteral, self.eval_expression(ctx, "list literal"))

    @override
    def visitTuple_literal(self, ctx: CyParser.Tuple_literalContext) -> HirTupleLiteral:
        """Construct a tuple literal iteratively."""

        return cast(HirTupleLiteral, self.eval_expression(ctx, "tuple literal"))
