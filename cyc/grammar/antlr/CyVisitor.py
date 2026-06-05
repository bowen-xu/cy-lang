# Generated from cyc/grammar/definition/Cy.g4 by ANTLR 4.13.2
from antlr4 import *
if "." in __name__:
    from .CyParser import CyParser
else:
    from CyParser import CyParser

# This class defines a complete generic visitor for a parse tree produced by CyParser.

class CyVisitor(ParseTreeVisitor):

    # Visit a parse tree produced by CyParser#module.
    def visitModule(self, ctx:CyParser.ModuleContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#top_level_stmt.
    def visitTop_level_stmt(self, ctx:CyParser.Top_level_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#top_level_type_alias_decl.
    def visitTop_level_type_alias_decl(self, ctx:CyParser.Top_level_type_alias_declContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#top_level_var_decl.
    def visitTop_level_var_decl(self, ctx:CyParser.Top_level_var_declContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#top_level_exec_stmt.
    def visitTop_level_exec_stmt(self, ctx:CyParser.Top_level_exec_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#top_level_simple_stmt.
    def visitTop_level_simple_stmt(self, ctx:CyParser.Top_level_simple_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#decorated_top_level_stmt.
    def visitDecorated_top_level_stmt(self, ctx:CyParser.Decorated_top_level_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#decorated_top_level_target.
    def visitDecorated_top_level_target(self, ctx:CyParser.Decorated_top_level_targetContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#import_stmt.
    def visitImport_stmt(self, ctx:CyParser.Import_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#import_items.
    def visitImport_items(self, ctx:CyParser.Import_itemsContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#dotted_name.
    def visitDotted_name(self, ctx:CyParser.Dotted_nameContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#var_decl.
    def visitVar_decl(self, ctx:CyParser.Var_declContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#const_decl.
    def visitConst_decl(self, ctx:CyParser.Const_declContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#func_def.
    def visitFunc_def(self, ctx:CyParser.Func_defContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#decorator.
    def visitDecorator(self, ctx:CyParser.DecoratorContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#decorator_name.
    def visitDecorator_name(self, ctx:CyParser.Decorator_nameContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#generic_params.
    def visitGeneric_params(self, ctx:CyParser.Generic_paramsContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#generic_param.
    def visitGeneric_param(self, ctx:CyParser.Generic_paramContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#params.
    def visitParams(self, ctx:CyParser.ParamsContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#param.
    def visitParam(self, ctx:CyParser.ParamContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#pos_rest.
    def visitPos_rest(self, ctx:CyParser.Pos_restContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#kw_rest.
    def visitKw_rest(self, ctx:CyParser.Kw_restContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#return_type.
    def visitReturn_type(self, ctx:CyParser.Return_typeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#protocol_def.
    def visitProtocol_def(self, ctx:CyParser.Protocol_defContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#protocol_block.
    def visitProtocol_block(self, ctx:CyParser.Protocol_blockContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#protocol_member.
    def visitProtocol_member(self, ctx:CyParser.Protocol_memberContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#associated_type_decl.
    def visitAssociated_type_decl(self, ctx:CyParser.Associated_type_declContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#class_def.
    def visitClass_def(self, ctx:CyParser.Class_defContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#class_block.
    def visitClass_block(self, ctx:CyParser.Class_blockContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#class_member.
    def visitClass_member(self, ctx:CyParser.Class_memberContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#block.
    def visitBlock(self, ctx:CyParser.BlockContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#suite.
    def visitSuite(self, ctx:CyParser.SuiteContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#stmt.
    def visitStmt(self, ctx:CyParser.StmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#simple_stmt.
    def visitSimple_stmt(self, ctx:CyParser.Simple_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#type_alias_decl.
    def visitType_alias_decl(self, ctx:CyParser.Type_alias_declContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#compound_stmt.
    def visitCompound_stmt(self, ctx:CyParser.Compound_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#if_stmt.
    def visitIf_stmt(self, ctx:CyParser.If_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#elif_stmt.
    def visitElif_stmt(self, ctx:CyParser.Elif_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#else_stmt.
    def visitElse_stmt(self, ctx:CyParser.Else_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#match_stmt.
    def visitMatch_stmt(self, ctx:CyParser.Match_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#case_clause.
    def visitCase_clause(self, ctx:CyParser.Case_clauseContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#match_pattern.
    def visitMatch_pattern(self, ctx:CyParser.Match_patternContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#tuple_match_pattern.
    def visitTuple_match_pattern(self, ctx:CyParser.Tuple_match_patternContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#tuple_match_pattern_element.
    def visitTuple_match_pattern_element(self, ctx:CyParser.Tuple_match_pattern_elementContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#class_match_pattern.
    def visitClass_match_pattern(self, ctx:CyParser.Class_match_patternContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#class_match_pattern_field.
    def visitClass_match_pattern_field(self, ctx:CyParser.Class_match_pattern_fieldContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#class_match_pattern_element.
    def visitClass_match_pattern_element(self, ctx:CyParser.Class_match_pattern_elementContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#while_stmt.
    def visitWhile_stmt(self, ctx:CyParser.While_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#for_stmt.
    def visitFor_stmt(self, ctx:CyParser.For_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#try_stmt.
    def visitTry_stmt(self, ctx:CyParser.Try_stmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#except_clause.
    def visitExcept_clause(self, ctx:CyParser.Except_clauseContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#finally_clause.
    def visitFinally_clause(self, ctx:CyParser.Finally_clauseContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#target_list.
    def visitTarget_list(self, ctx:CyParser.Target_listContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#target.
    def visitTarget(self, ctx:CyParser.TargetContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#typed_target.
    def visitTyped_target(self, ctx:CyParser.Typed_targetContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#attr_access.
    def visitAttr_access(self, ctx:CyParser.Attr_accessContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#expr.
    def visitExpr(self, ctx:CyParser.ExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#assignment.
    def visitAssignment(self, ctx:CyParser.AssignmentContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#typed_assignment.
    def visitTyped_assignment(self, ctx:CyParser.Typed_assignmentContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#ternary.
    def visitTernary(self, ctx:CyParser.TernaryContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#or_expr.
    def visitOr_expr(self, ctx:CyParser.Or_exprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#and_expr.
    def visitAnd_expr(self, ctx:CyParser.And_exprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#not_expr.
    def visitNot_expr(self, ctx:CyParser.Not_exprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#comparison.
    def visitComparison(self, ctx:CyParser.ComparisonContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#comp_op.
    def visitComp_op(self, ctx:CyParser.Comp_opContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#bitwise.
    def visitBitwise(self, ctx:CyParser.BitwiseContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#bit_op.
    def visitBit_op(self, ctx:CyParser.Bit_opContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#arith.
    def visitArith(self, ctx:CyParser.ArithContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#add_op.
    def visitAdd_op(self, ctx:CyParser.Add_opContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#term.
    def visitTerm(self, ctx:CyParser.TermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#mul_op.
    def visitMul_op(self, ctx:CyParser.Mul_opContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#unary.
    def visitUnary(self, ctx:CyParser.UnaryContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#unary_op.
    def visitUnary_op(self, ctx:CyParser.Unary_opContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#exponent.
    def visitExponent(self, ctx:CyParser.ExponentContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#primary.
    def visitPrimary(self, ctx:CyParser.PrimaryContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#ParenExpr.
    def visitParenExpr(self, ctx:CyParser.ParenExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#LitExpr.
    def visitLitExpr(self, ctx:CyParser.LitExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#GenericClassConsExpr.
    def visitGenericClassConsExpr(self, ctx:CyParser.GenericClassConsExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#GenericClassTypeObjectExpr.
    def visitGenericClassTypeObjectExpr(self, ctx:CyParser.GenericClassTypeObjectExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#NameExpr.
    def visitNameExpr(self, ctx:CyParser.NameExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#SelfExpr.
    def visitSelfExpr(self, ctx:CyParser.SelfExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#IsinstanceExpr.
    def visitIsinstanceExpr(self, ctx:CyParser.IsinstanceExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#TypeExpr.
    def visitTypeExpr(self, ctx:CyParser.TypeExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#HasattrExpr.
    def visitHasattrExpr(self, ctx:CyParser.HasattrExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#SliceConsExpr.
    def visitSliceConsExpr(self, ctx:CyParser.SliceConsExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#ListLitExpr.
    def visitListLitExpr(self, ctx:CyParser.ListLitExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#TupleLitExpr.
    def visitTupleLitExpr(self, ctx:CyParser.TupleLitExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#DictLitExpr.
    def visitDictLitExpr(self, ctx:CyParser.DictLitExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#SetLitExpr.
    def visitSetLitExpr(self, ctx:CyParser.SetLitExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#LambdaExpr.
    def visitLambdaExpr(self, ctx:CyParser.LambdaExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#RefExpr.
    def visitRefExpr(self, ctx:CyParser.RefExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#CrefExpr.
    def visitCrefExpr(self, ctx:CyParser.CrefExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#VrefExpr.
    def visitVrefExpr(self, ctx:CyParser.VrefExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#UnsafeCastExpr.
    def visitUnsafeCastExpr(self, ctx:CyParser.UnsafeCastExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#NewExpr.
    def visitNewExpr(self, ctx:CyParser.NewExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#EmptySetConsExpr.
    def visitEmptySetConsExpr(self, ctx:CyParser.EmptySetConsExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#ArrayConsExpr.
    def visitArrayConsExpr(self, ctx:CyParser.ArrayConsExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#VariantConsExpr.
    def visitVariantConsExpr(self, ctx:CyParser.VariantConsExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#CallTrailer.
    def visitCallTrailer(self, ctx:CyParser.CallTrailerContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#SubscriptTrailer.
    def visitSubscriptTrailer(self, ctx:CyParser.SubscriptTrailerContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#AttrTrailer.
    def visitAttrTrailer(self, ctx:CyParser.AttrTrailerContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#DerefTrailer.
    def visitDerefTrailer(self, ctx:CyParser.DerefTrailerContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#arglist.
    def visitArglist(self, ctx:CyParser.ArglistContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#KeywordArgument.
    def visitKeywordArgument(self, ctx:CyParser.KeywordArgumentContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#KwStarArgument.
    def visitKwStarArgument(self, ctx:CyParser.KwStarArgumentContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#StarArgument.
    def visitStarArgument(self, ctx:CyParser.StarArgumentContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#PositionalArgument.
    def visitPositionalArgument(self, ctx:CyParser.PositionalArgumentContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#SingleSubscript.
    def visitSingleSubscript(self, ctx:CyParser.SingleSubscriptContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#SliceSubscript.
    def visitSliceSubscript(self, ctx:CyParser.SliceSubscriptContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#SliceSubscriptStart.
    def visitSliceSubscriptStart(self, ctx:CyParser.SliceSubscriptStartContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#deref_expr.
    def visitDeref_expr(self, ctx:CyParser.Deref_exprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#subscript.
    def visitSubscript(self, ctx:CyParser.SubscriptContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#lambda_expr.
    def visitLambda_expr(self, ctx:CyParser.Lambda_exprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#lambda_params.
    def visitLambda_params(self, ctx:CyParser.Lambda_paramsContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#lambda_param.
    def visitLambda_param(self, ctx:CyParser.Lambda_paramContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#literal.
    def visitLiteral(self, ctx:CyParser.LiteralContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#list_literal.
    def visitList_literal(self, ctx:CyParser.List_literalContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#tuple_literal.
    def visitTuple_literal(self, ctx:CyParser.Tuple_literalContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#dict_literal.
    def visitDict_literal(self, ctx:CyParser.Dict_literalContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#set_literal.
    def visitSet_literal(self, ctx:CyParser.Set_literalContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#type_expr.
    def visitType_expr(self, ctx:CyParser.Type_exprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#type_alias_type_expr.
    def visitType_alias_type_expr(self, ctx:CyParser.Type_alias_type_exprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#type_alias_type_term.
    def visitType_alias_type_term(self, ctx:CyParser.Type_alias_type_termContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#type_alias_type_primary.
    def visitType_alias_type_primary(self, ctx:CyParser.Type_alias_type_primaryContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#primitive_type_alias_keyword.
    def visitPrimitive_type_alias_keyword(self, ctx:CyParser.Primitive_type_alias_keywordContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#type_term.
    def visitType_term(self, ctx:CyParser.Type_termContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#primitive_type_keyword.
    def visitPrimitive_type_keyword(self, ctx:CyParser.Primitive_type_keywordContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#type_primary.
    def visitType_primary(self, ctx:CyParser.Type_primaryContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by CyParser#associated_type_constraint.
    def visitAssociated_type_constraint(self, ctx:CyParser.Associated_type_constraintContext):
        return self.visitChildren(ctx)



del CyParser