"""声明 HIR builder fragment 共享的 visitor 能力。"""

from antlr4 import ParserRuleContext
from antlr4.tree.Tree import TerminalNode

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_expressions import HirArgList
from cyc.hir.nodes import HirNode, HirType

__all__: list[str] = ["BuilderVisitorHost"]


class BuilderVisitorHost:
    """汇总 expression/type/constructor fragment 的静态 visitor 协作。"""

    def visit(self, tree: ParserRuleContext) -> HirNode | None: ...
    def visitChildren(self, node: ParserRuleContext) -> HirNode | None: ...
    def _visit_type(
        self,
        ctx: CyParser.Type_exprContext
        | CyParser.Type_alias_type_exprContext
        | CyParser.Type_termContext
        | CyParser.Type_alias_type_termContext
        | None,
    ) -> HirType: ...
    def _visit_arglist(self, ctx: CyParser.ArglistContext | None) -> HirArgList: ...
    def _reject_kw_unpack(self, arglist: HirArgList, context: str) -> None: ...
    def _expr_list(self, ctx: ParserRuleContext) -> list[ParserRuleContext]: ...
    def _names(self, ctx: ParserRuleContext) -> list[TerminalNode]: ...
    def visitFunc_def(self, ctx: CyParser.Func_defContext) -> HirNode: ...
    def visitTyped_assignment(
        self, ctx: CyParser.Typed_assignmentContext
    ) -> HirNode: ...
    def visitAssignment(self, ctx: CyParser.AssignmentContext) -> HirNode: ...
