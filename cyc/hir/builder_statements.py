"""Statement and block parsing helpers for the HIR builder."""

from __future__ import annotations

from cyc.grammar.antlr.CyParser import CyParser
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
from cyc.hir.typed_direct_init import HirDirectInitArgs, build_typed_direct_init

__all__: list[str] = ["StatementBuilderMixin"]


class _ElsePlaceholder:
    """Temporary node for else block during if/elif/else merging."""

    def __init__(self, else_body: list[HirStatement]) -> None:
        self.else_body = else_body


def _is_else_stmt(node: object) -> bool:
    return isinstance(node, _ElsePlaceholder)


class StatementBuilderMixin:
    """Build HIR statements and block bodies from ANTLR contexts."""

    def _visit_block(
        self,
        ctx: CyParser.BlockContext | None,
    ) -> list[HirStatement]:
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
            if isinstance(node, HirIf) and node.is_elif_clause:
                self._merge_elif(stmts, node)
            elif _is_else_stmt(node):
                self._merge_else(stmts, node)
            else:
                stmts.append(node)
        return stmts

    def visitSuite(self, ctx: CyParser.SuiteContext) -> list[HirStatement]:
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

    def visitStmt(self, ctx: CyParser.StmtContext) -> HirNode | None:
        """分派一条函数体语句。"""

        if ctx.simple_stmt():
            return self.visit(ctx.simple_stmt())
        if ctx.compound_stmt():
            return self.visit(ctx.compound_stmt())
        if ctx.func_def():
            return self.visitFunc_def(ctx.func_def())
        return None

    def visitSimple_stmt(self, ctx: CyParser.Simple_stmtContext) -> HirNode | None:
        """构造无嵌套 block 的简单语句。"""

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
        if ctx.type_alias_decl():
            return self.visitType_alias_decl(ctx.type_alias_decl())
        if ctx.var_decl():
            return self.visitVar_decl(ctx.var_decl())
        if ctx.const_decl():
            return self.visitConst_decl(ctx.const_decl())
        if ctx.typed_assignment():
            return self.visitTyped_assignment(ctx.typed_assignment())
        if ctx.assignment():
            return self.visitAssignment(ctx.assignment())
        if ctx.expr():
            return self._visit_expr_stmt(ctx)
        return self.visitChildren(ctx)

    def visitTop_level_exec_stmt(
        self,
        ctx: CyParser.Top_level_exec_stmtContext,
    ) -> HirNode | None:
        """构造模块入口中的可执行语句。"""

        if ctx.top_level_simple_stmt():
            return self.visitTop_level_simple_stmt(ctx.top_level_simple_stmt())
        if ctx.compound_stmt():
            return self.visit(ctx.compound_stmt())
        return None

    def visitTop_level_simple_stmt(
        self,
        ctx: CyParser.Top_level_simple_stmtContext,
    ) -> HirNode | None:
        """构造模块入口中的简单语句。"""

        if ctx.RETURN() is not None:
            return self._visit_return_stmt(ctx)
        if ctx.PASS() is not None:
            return HirPass()
        if ctx.RAISE() is not None:
            exprs = self._expr_list(ctx)
            return HirRaise(expr=self.visit(exprs[0]) if exprs else None)
        if ctx.DEL() is not None:
            exprs = self._expr_list(ctx)
            return HirDel(target=self.visit(exprs[0])) if exprs else HirPass()
        if ctx.typed_assignment():
            return self.visitTyped_assignment(ctx.typed_assignment())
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
        """构造局部变量声明。"""

        name = ctx.NAME().getText()
        type_ann = self._visit_type(ctx.type_expr()) if ctx.type_expr() else None
        init = self.visit(ctx.expr()) if ctx.expr() else None
        if init is None and type_ann is not None and ctx.LPAREN() is not None:
            init = self._build_typed_direct_init(type_ann, ctx.arglist())
        return self._build_var_decl(name, type_ann, init)

    def visitType_alias_decl(
        self, ctx: CyParser.Type_alias_declContext
    ) -> HirTypeAlias:
        """构造局部类型别名声明。"""

        return HirTypeAlias(
            name=ctx.NAME().getText(),
            target_type=self._visit_type(ctx.type_alias_type_expr()),
        )

    def visitConst_decl(self, ctx: CyParser.Const_declContext) -> HirVarDecl:
        """构造只读局部常量声明。"""

        name = ctx.NAME().getText()
        inner = (
            self._visit_type(ctx.type_expr())
            if ctx.type_expr()
            else HirUnresolvedType(name="?")
        )
        type_ann = HirConstType(inner=inner)
        init = self.visit(ctx.expr()) if ctx.expr() else None
        return self._build_var_decl(name, type_ann, init)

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
            ),
        )

    def visitIf_stmt(self, ctx: CyParser.If_stmtContext) -> HirIf:
        """构造 if 主分支；elif/else 由 block 合并阶段处理。"""

        return HirIf(
            cond=self.visit(ctx.expr()), then_body=self._visit_block(ctx.block())
        )

    def visitMatch_stmt(self, ctx: CyParser.Match_stmtContext) -> HirMatch:
        """构造 match 主体及按源码顺序排列的 case。"""

        cases = [self.visitCase_clause(case_ctx) for case_ctx in ctx.case_clause()]
        return HirMatch(subject=self.visit(ctx.expr()), cases=cases)

    def visitCase_clause(self, ctx: CyParser.Case_clauseContext) -> HirMatchCase:
        """构造一条 match case 及其嵌套模式。"""

        pattern = ctx.match_pattern()
        body = self._visit_block(ctx.block())
        guard = self.visit(ctx.expr()) if ctx.expr() else None
        bind_name = ctx.NAME().getText() if ctx.NAME() else None
        if pattern.getText() == "_":
            return HirMatchCase(
                kind="wildcard", body=body, guard=guard, bind_name=bind_name
            )
        if pattern.tuple_match_pattern():
            return HirMatchCase(
                kind="tuple",
                pattern_elements=self._build_tuple_match_pattern_elements(
                    pattern.tuple_match_pattern()
                ),
                body=body,
                guard=guard,
                bind_name=bind_name,
            )
        if pattern.class_match_pattern():
            class_pattern = pattern.class_match_pattern()
            return HirMatchCase(
                kind="class",
                pattern_type=HirUnresolvedType(name=class_pattern.type_name.text),
                pattern_fields=[
                    self._build_class_match_pattern_field(field_ctx)
                    for field_ctx in class_pattern.class_match_pattern_field()
                ],
                pattern_elements=[
                    self._build_class_match_pattern_element(element_ctx)
                    for element_ctx in class_pattern.class_match_pattern_element()
                ],
                body=body,
                guard=guard,
                bind_name=bind_name,
            )
        if pattern.literal():
            return HirMatchCase(
                kind="literal",
                pattern_expr=self.visitLiteral(pattern.literal()),
                body=body,
                guard=guard,
                bind_name=bind_name,
            )
        return HirMatchCase(
            kind="type",
            pattern_type=self._visit_type(pattern.type_expr()),
            body=body,
            guard=guard,
            bind_name=bind_name,
        )

    def _build_tuple_match_pattern_element(
        self,
        ctx: CyParser.Tuple_match_pattern_elementContext,
    ) -> HirMatchCase:
        if ctx.getText().startswith("*"):
            text = ctx.getText()
            bind_name = None if text == "*_" else text[1:]
            return HirMatchCase(
                kind="wildcard", body=[], bind_name=bind_name, is_rest=True
            )
        bind_name = ctx.NAME().getText() if ctx.NAME() else None
        if ctx.getText().startswith("_"):
            return HirMatchCase(kind="wildcard", body=[], bind_name=bind_name)
        if ctx.tuple_match_pattern():
            return HirMatchCase(
                kind="tuple",
                pattern_elements=self._build_tuple_match_pattern_elements(
                    ctx.tuple_match_pattern()
                ),
                body=[],
                bind_name=bind_name,
            )
        if ctx.class_match_pattern():
            class_pattern = ctx.class_match_pattern()
            return self._build_class_match_pattern_case(
                class_pattern, bind_name=bind_name
            )
        if ctx.literal():
            return HirMatchCase(
                kind="literal",
                pattern_expr=self.visitLiteral(ctx.literal()),
                body=[],
                bind_name=bind_name,
            )
        return HirMatchCase(
            kind="type",
            pattern_type=self._visit_type(ctx.type_expr()),
            body=[],
            bind_name=bind_name,
        )

    def _build_tuple_match_pattern_elements(
        self,
        ctx: CyParser.Tuple_match_patternContext,
    ) -> list[HirMatchCase]:
        elements = [
            self._build_tuple_match_pattern_element(element)
            for element in ctx.tuple_match_pattern_element()
        ]
        if sum(1 for element in elements if element.is_rest) > 1:
            raise SyntaxError("tuple match pattern can contain only one rest element")
        return elements

    def _build_class_match_pattern_case(
        self,
        class_pattern: CyParser.Class_match_patternContext,
        *,
        bind_name: str | None = None,
        field_name: str | None = None,
    ) -> HirMatchCase:
        return HirMatchCase(
            kind="class",
            pattern_type=HirUnresolvedType(name=class_pattern.type_name.text),
            pattern_fields=[
                self._build_class_match_pattern_field(field_ctx)
                for field_ctx in class_pattern.class_match_pattern_field()
            ],
            pattern_elements=[
                self._build_class_match_pattern_element(element_ctx)
                for element_ctx in class_pattern.class_match_pattern_element()
            ],
            body=[],
            bind_name=bind_name,
            field_name=field_name,
        )

    def _build_class_match_pattern_field(
        self,
        ctx: CyParser.Class_match_pattern_fieldContext,
    ) -> HirMatchCase:
        field_name = ctx.field_name.text
        bind_name = ctx.bind_name.text if ctx.bind_name else None
        if ctx.tuple_match_pattern():
            return HirMatchCase(
                kind="tuple",
                pattern_elements=self._build_tuple_match_pattern_elements(
                    ctx.tuple_match_pattern()
                ),
                body=[],
                bind_name=bind_name,
                field_name=field_name,
            )
        if ctx.class_match_pattern():
            return self._build_class_match_pattern_case(
                ctx.class_match_pattern(), bind_name=bind_name, field_name=field_name
            )
        if ctx.literal():
            return HirMatchCase(
                kind="literal",
                pattern_expr=self.visitLiteral(ctx.literal()),
                body=[],
                bind_name=bind_name,
                field_name=field_name,
            )
        if ctx.type_expr():
            return HirMatchCase(
                kind="type",
                pattern_type=self._visit_type(ctx.type_expr()),
                body=[],
                bind_name=bind_name,
                field_name=field_name,
            )
        return HirMatchCase(
            kind="wildcard", body=[], bind_name=bind_name, field_name=field_name
        )

    def _build_class_match_pattern_element(
        self,
        ctx: CyParser.Class_match_pattern_elementContext,
    ) -> HirMatchCase:
        bind_name = ctx.bind_name.text if ctx.bind_name else None
        if ctx.getText().startswith("_"):
            return HirMatchCase(kind="wildcard", body=[], bind_name=bind_name)
        if ctx.tuple_match_pattern():
            return HirMatchCase(
                kind="tuple",
                pattern_elements=self._build_tuple_match_pattern_elements(
                    ctx.tuple_match_pattern()
                ),
                body=[],
                bind_name=bind_name,
            )
        if ctx.class_match_pattern():
            return self._build_class_match_pattern_case(
                ctx.class_match_pattern(), bind_name=bind_name
            )
        if ctx.literal():
            return HirMatchCase(
                kind="literal",
                pattern_expr=self.visitLiteral(ctx.literal()),
                body=[],
                bind_name=bind_name,
            )
        return HirMatchCase(
            kind="type",
            pattern_type=self._visit_type(ctx.type_expr()),
            body=[],
            bind_name=bind_name,
        )

    def visitWhile_stmt(self, ctx: CyParser.While_stmtContext) -> HirWhile:
        """构造 while 循环。"""

        return HirWhile(
            cond=self.visit(ctx.expr()), body=self._visit_block(ctx.block())
        )

    def visitFor_stmt(self, ctx: CyParser.For_stmtContext) -> HirFor:
        """构造 for 循环与解构目标名称。"""

        targets = (
            [target.getText() for target in ctx.target_list().target()]
            if ctx.target_list().target()
            else ["it"]
        )
        return HirFor(
            target=targets[0],
            targets=targets,
            iterable=self.visit(ctx.expr()),
            body=self._visit_block(ctx.block()),
        )

    def visitTry_stmt(self, ctx: CyParser.Try_stmtContext) -> HirTry:
        """构造 try/except/finally 语句。"""

        except_clauses = []
        for except_ctx in ctx.except_clause():
            names = self._names(except_ctx)
            exc_type = names[0].getText() if names else "BaseException"
            as_name = names[1].getText() if len(names) > 1 else None
            except_clauses.append(
                (exc_type, as_name, self._visit_block(except_ctx.block()))
            )
        finally_body = []
        if ctx.finally_clause():
            finally_body = self._visit_block(ctx.finally_clause().block())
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
        """构造等待与前置 if 合并的 elif 分支。"""

        node = HirIf(
            cond=self.visit(ctx.expr()), then_body=self._visit_block(ctx.block())
        )
        node.is_elif_clause = True
        return node

    def visitElse_stmt(
        self,
        ctx: CyParser.Else_stmtContext,
    ) -> _ElsePlaceholder:
        """构造等待与前置 if 合并的 else 分支。"""

        return _ElsePlaceholder(else_body=self._visit_block(ctx.block()))

    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        """构造 primitive 字面量。"""

        if ctx.INTEGER():
            return self._visit_int_literal(ctx.INTEGER().getText())
        if ctx.FLOAT():
            return HirLiteral(value=float(ctx.FLOAT().getText()), kind="float")
        if ctx.STRING():
            return HirLiteral(
                value=self._decode_string_literal(ctx.STRING().getText()), kind="str"
            )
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
        decoded = []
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

    def visitList_literal(self, ctx: CyParser.List_literalContext) -> HirListLiteral:
        """构造列表字面量。"""

        return HirListLiteral(elements=[self.visit(e) for e in self._expr_list(ctx)])

    def visitTuple_literal(self, ctx: CyParser.Tuple_literalContext) -> HirTupleLiteral:
        """构造元组字面量。"""

        return HirTupleLiteral(elements=[self.visit(e) for e in self._expr_list(ctx)])
