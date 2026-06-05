# Generated from cyc/grammar/definition/Cy.g4 by ANTLR 4.13.2
from antlr4 import *
if "." in __name__:
    from .CyParser import CyParser
else:
    from CyParser import CyParser

# This class defines a complete listener for a parse tree produced by CyParser.
class CyListener(ParseTreeListener):

    # Enter a parse tree produced by CyParser#module.
    def enterModule(self, ctx:CyParser.ModuleContext):
        pass

    # Exit a parse tree produced by CyParser#module.
    def exitModule(self, ctx:CyParser.ModuleContext):
        pass


    # Enter a parse tree produced by CyParser#top_level_stmt.
    def enterTop_level_stmt(self, ctx:CyParser.Top_level_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#top_level_stmt.
    def exitTop_level_stmt(self, ctx:CyParser.Top_level_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#top_level_type_alias_decl.
    def enterTop_level_type_alias_decl(self, ctx:CyParser.Top_level_type_alias_declContext):
        pass

    # Exit a parse tree produced by CyParser#top_level_type_alias_decl.
    def exitTop_level_type_alias_decl(self, ctx:CyParser.Top_level_type_alias_declContext):
        pass


    # Enter a parse tree produced by CyParser#top_level_var_decl.
    def enterTop_level_var_decl(self, ctx:CyParser.Top_level_var_declContext):
        pass

    # Exit a parse tree produced by CyParser#top_level_var_decl.
    def exitTop_level_var_decl(self, ctx:CyParser.Top_level_var_declContext):
        pass


    # Enter a parse tree produced by CyParser#top_level_exec_stmt.
    def enterTop_level_exec_stmt(self, ctx:CyParser.Top_level_exec_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#top_level_exec_stmt.
    def exitTop_level_exec_stmt(self, ctx:CyParser.Top_level_exec_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#top_level_simple_stmt.
    def enterTop_level_simple_stmt(self, ctx:CyParser.Top_level_simple_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#top_level_simple_stmt.
    def exitTop_level_simple_stmt(self, ctx:CyParser.Top_level_simple_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#decorated_top_level_stmt.
    def enterDecorated_top_level_stmt(self, ctx:CyParser.Decorated_top_level_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#decorated_top_level_stmt.
    def exitDecorated_top_level_stmt(self, ctx:CyParser.Decorated_top_level_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#decorated_top_level_target.
    def enterDecorated_top_level_target(self, ctx:CyParser.Decorated_top_level_targetContext):
        pass

    # Exit a parse tree produced by CyParser#decorated_top_level_target.
    def exitDecorated_top_level_target(self, ctx:CyParser.Decorated_top_level_targetContext):
        pass


    # Enter a parse tree produced by CyParser#import_stmt.
    def enterImport_stmt(self, ctx:CyParser.Import_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#import_stmt.
    def exitImport_stmt(self, ctx:CyParser.Import_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#import_items.
    def enterImport_items(self, ctx:CyParser.Import_itemsContext):
        pass

    # Exit a parse tree produced by CyParser#import_items.
    def exitImport_items(self, ctx:CyParser.Import_itemsContext):
        pass


    # Enter a parse tree produced by CyParser#dotted_name.
    def enterDotted_name(self, ctx:CyParser.Dotted_nameContext):
        pass

    # Exit a parse tree produced by CyParser#dotted_name.
    def exitDotted_name(self, ctx:CyParser.Dotted_nameContext):
        pass


    # Enter a parse tree produced by CyParser#var_decl.
    def enterVar_decl(self, ctx:CyParser.Var_declContext):
        pass

    # Exit a parse tree produced by CyParser#var_decl.
    def exitVar_decl(self, ctx:CyParser.Var_declContext):
        pass


    # Enter a parse tree produced by CyParser#const_decl.
    def enterConst_decl(self, ctx:CyParser.Const_declContext):
        pass

    # Exit a parse tree produced by CyParser#const_decl.
    def exitConst_decl(self, ctx:CyParser.Const_declContext):
        pass


    # Enter a parse tree produced by CyParser#func_def.
    def enterFunc_def(self, ctx:CyParser.Func_defContext):
        pass

    # Exit a parse tree produced by CyParser#func_def.
    def exitFunc_def(self, ctx:CyParser.Func_defContext):
        pass


    # Enter a parse tree produced by CyParser#decorator.
    def enterDecorator(self, ctx:CyParser.DecoratorContext):
        pass

    # Exit a parse tree produced by CyParser#decorator.
    def exitDecorator(self, ctx:CyParser.DecoratorContext):
        pass


    # Enter a parse tree produced by CyParser#decorator_name.
    def enterDecorator_name(self, ctx:CyParser.Decorator_nameContext):
        pass

    # Exit a parse tree produced by CyParser#decorator_name.
    def exitDecorator_name(self, ctx:CyParser.Decorator_nameContext):
        pass


    # Enter a parse tree produced by CyParser#generic_params.
    def enterGeneric_params(self, ctx:CyParser.Generic_paramsContext):
        pass

    # Exit a parse tree produced by CyParser#generic_params.
    def exitGeneric_params(self, ctx:CyParser.Generic_paramsContext):
        pass


    # Enter a parse tree produced by CyParser#generic_param.
    def enterGeneric_param(self, ctx:CyParser.Generic_paramContext):
        pass

    # Exit a parse tree produced by CyParser#generic_param.
    def exitGeneric_param(self, ctx:CyParser.Generic_paramContext):
        pass


    # Enter a parse tree produced by CyParser#params.
    def enterParams(self, ctx:CyParser.ParamsContext):
        pass

    # Exit a parse tree produced by CyParser#params.
    def exitParams(self, ctx:CyParser.ParamsContext):
        pass


    # Enter a parse tree produced by CyParser#param.
    def enterParam(self, ctx:CyParser.ParamContext):
        pass

    # Exit a parse tree produced by CyParser#param.
    def exitParam(self, ctx:CyParser.ParamContext):
        pass


    # Enter a parse tree produced by CyParser#pos_rest.
    def enterPos_rest(self, ctx:CyParser.Pos_restContext):
        pass

    # Exit a parse tree produced by CyParser#pos_rest.
    def exitPos_rest(self, ctx:CyParser.Pos_restContext):
        pass


    # Enter a parse tree produced by CyParser#kw_rest.
    def enterKw_rest(self, ctx:CyParser.Kw_restContext):
        pass

    # Exit a parse tree produced by CyParser#kw_rest.
    def exitKw_rest(self, ctx:CyParser.Kw_restContext):
        pass


    # Enter a parse tree produced by CyParser#return_type.
    def enterReturn_type(self, ctx:CyParser.Return_typeContext):
        pass

    # Exit a parse tree produced by CyParser#return_type.
    def exitReturn_type(self, ctx:CyParser.Return_typeContext):
        pass


    # Enter a parse tree produced by CyParser#protocol_def.
    def enterProtocol_def(self, ctx:CyParser.Protocol_defContext):
        pass

    # Exit a parse tree produced by CyParser#protocol_def.
    def exitProtocol_def(self, ctx:CyParser.Protocol_defContext):
        pass


    # Enter a parse tree produced by CyParser#protocol_block.
    def enterProtocol_block(self, ctx:CyParser.Protocol_blockContext):
        pass

    # Exit a parse tree produced by CyParser#protocol_block.
    def exitProtocol_block(self, ctx:CyParser.Protocol_blockContext):
        pass


    # Enter a parse tree produced by CyParser#protocol_member.
    def enterProtocol_member(self, ctx:CyParser.Protocol_memberContext):
        pass

    # Exit a parse tree produced by CyParser#protocol_member.
    def exitProtocol_member(self, ctx:CyParser.Protocol_memberContext):
        pass


    # Enter a parse tree produced by CyParser#associated_type_decl.
    def enterAssociated_type_decl(self, ctx:CyParser.Associated_type_declContext):
        pass

    # Exit a parse tree produced by CyParser#associated_type_decl.
    def exitAssociated_type_decl(self, ctx:CyParser.Associated_type_declContext):
        pass


    # Enter a parse tree produced by CyParser#class_def.
    def enterClass_def(self, ctx:CyParser.Class_defContext):
        pass

    # Exit a parse tree produced by CyParser#class_def.
    def exitClass_def(self, ctx:CyParser.Class_defContext):
        pass


    # Enter a parse tree produced by CyParser#class_block.
    def enterClass_block(self, ctx:CyParser.Class_blockContext):
        pass

    # Exit a parse tree produced by CyParser#class_block.
    def exitClass_block(self, ctx:CyParser.Class_blockContext):
        pass


    # Enter a parse tree produced by CyParser#class_member.
    def enterClass_member(self, ctx:CyParser.Class_memberContext):
        pass

    # Exit a parse tree produced by CyParser#class_member.
    def exitClass_member(self, ctx:CyParser.Class_memberContext):
        pass


    # Enter a parse tree produced by CyParser#block.
    def enterBlock(self, ctx:CyParser.BlockContext):
        pass

    # Exit a parse tree produced by CyParser#block.
    def exitBlock(self, ctx:CyParser.BlockContext):
        pass


    # Enter a parse tree produced by CyParser#suite.
    def enterSuite(self, ctx:CyParser.SuiteContext):
        pass

    # Exit a parse tree produced by CyParser#suite.
    def exitSuite(self, ctx:CyParser.SuiteContext):
        pass


    # Enter a parse tree produced by CyParser#stmt.
    def enterStmt(self, ctx:CyParser.StmtContext):
        pass

    # Exit a parse tree produced by CyParser#stmt.
    def exitStmt(self, ctx:CyParser.StmtContext):
        pass


    # Enter a parse tree produced by CyParser#simple_stmt.
    def enterSimple_stmt(self, ctx:CyParser.Simple_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#simple_stmt.
    def exitSimple_stmt(self, ctx:CyParser.Simple_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#type_alias_decl.
    def enterType_alias_decl(self, ctx:CyParser.Type_alias_declContext):
        pass

    # Exit a parse tree produced by CyParser#type_alias_decl.
    def exitType_alias_decl(self, ctx:CyParser.Type_alias_declContext):
        pass


    # Enter a parse tree produced by CyParser#compound_stmt.
    def enterCompound_stmt(self, ctx:CyParser.Compound_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#compound_stmt.
    def exitCompound_stmt(self, ctx:CyParser.Compound_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#if_stmt.
    def enterIf_stmt(self, ctx:CyParser.If_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#if_stmt.
    def exitIf_stmt(self, ctx:CyParser.If_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#elif_stmt.
    def enterElif_stmt(self, ctx:CyParser.Elif_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#elif_stmt.
    def exitElif_stmt(self, ctx:CyParser.Elif_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#else_stmt.
    def enterElse_stmt(self, ctx:CyParser.Else_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#else_stmt.
    def exitElse_stmt(self, ctx:CyParser.Else_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#match_stmt.
    def enterMatch_stmt(self, ctx:CyParser.Match_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#match_stmt.
    def exitMatch_stmt(self, ctx:CyParser.Match_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#case_clause.
    def enterCase_clause(self, ctx:CyParser.Case_clauseContext):
        pass

    # Exit a parse tree produced by CyParser#case_clause.
    def exitCase_clause(self, ctx:CyParser.Case_clauseContext):
        pass


    # Enter a parse tree produced by CyParser#match_pattern.
    def enterMatch_pattern(self, ctx:CyParser.Match_patternContext):
        pass

    # Exit a parse tree produced by CyParser#match_pattern.
    def exitMatch_pattern(self, ctx:CyParser.Match_patternContext):
        pass


    # Enter a parse tree produced by CyParser#tuple_match_pattern.
    def enterTuple_match_pattern(self, ctx:CyParser.Tuple_match_patternContext):
        pass

    # Exit a parse tree produced by CyParser#tuple_match_pattern.
    def exitTuple_match_pattern(self, ctx:CyParser.Tuple_match_patternContext):
        pass


    # Enter a parse tree produced by CyParser#tuple_match_pattern_element.
    def enterTuple_match_pattern_element(self, ctx:CyParser.Tuple_match_pattern_elementContext):
        pass

    # Exit a parse tree produced by CyParser#tuple_match_pattern_element.
    def exitTuple_match_pattern_element(self, ctx:CyParser.Tuple_match_pattern_elementContext):
        pass


    # Enter a parse tree produced by CyParser#class_match_pattern.
    def enterClass_match_pattern(self, ctx:CyParser.Class_match_patternContext):
        pass

    # Exit a parse tree produced by CyParser#class_match_pattern.
    def exitClass_match_pattern(self, ctx:CyParser.Class_match_patternContext):
        pass


    # Enter a parse tree produced by CyParser#class_match_pattern_field.
    def enterClass_match_pattern_field(self, ctx:CyParser.Class_match_pattern_fieldContext):
        pass

    # Exit a parse tree produced by CyParser#class_match_pattern_field.
    def exitClass_match_pattern_field(self, ctx:CyParser.Class_match_pattern_fieldContext):
        pass


    # Enter a parse tree produced by CyParser#class_match_pattern_element.
    def enterClass_match_pattern_element(self, ctx:CyParser.Class_match_pattern_elementContext):
        pass

    # Exit a parse tree produced by CyParser#class_match_pattern_element.
    def exitClass_match_pattern_element(self, ctx:CyParser.Class_match_pattern_elementContext):
        pass


    # Enter a parse tree produced by CyParser#while_stmt.
    def enterWhile_stmt(self, ctx:CyParser.While_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#while_stmt.
    def exitWhile_stmt(self, ctx:CyParser.While_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#for_stmt.
    def enterFor_stmt(self, ctx:CyParser.For_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#for_stmt.
    def exitFor_stmt(self, ctx:CyParser.For_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#try_stmt.
    def enterTry_stmt(self, ctx:CyParser.Try_stmtContext):
        pass

    # Exit a parse tree produced by CyParser#try_stmt.
    def exitTry_stmt(self, ctx:CyParser.Try_stmtContext):
        pass


    # Enter a parse tree produced by CyParser#except_clause.
    def enterExcept_clause(self, ctx:CyParser.Except_clauseContext):
        pass

    # Exit a parse tree produced by CyParser#except_clause.
    def exitExcept_clause(self, ctx:CyParser.Except_clauseContext):
        pass


    # Enter a parse tree produced by CyParser#finally_clause.
    def enterFinally_clause(self, ctx:CyParser.Finally_clauseContext):
        pass

    # Exit a parse tree produced by CyParser#finally_clause.
    def exitFinally_clause(self, ctx:CyParser.Finally_clauseContext):
        pass


    # Enter a parse tree produced by CyParser#target_list.
    def enterTarget_list(self, ctx:CyParser.Target_listContext):
        pass

    # Exit a parse tree produced by CyParser#target_list.
    def exitTarget_list(self, ctx:CyParser.Target_listContext):
        pass


    # Enter a parse tree produced by CyParser#target.
    def enterTarget(self, ctx:CyParser.TargetContext):
        pass

    # Exit a parse tree produced by CyParser#target.
    def exitTarget(self, ctx:CyParser.TargetContext):
        pass


    # Enter a parse tree produced by CyParser#typed_target.
    def enterTyped_target(self, ctx:CyParser.Typed_targetContext):
        pass

    # Exit a parse tree produced by CyParser#typed_target.
    def exitTyped_target(self, ctx:CyParser.Typed_targetContext):
        pass


    # Enter a parse tree produced by CyParser#attr_access.
    def enterAttr_access(self, ctx:CyParser.Attr_accessContext):
        pass

    # Exit a parse tree produced by CyParser#attr_access.
    def exitAttr_access(self, ctx:CyParser.Attr_accessContext):
        pass


    # Enter a parse tree produced by CyParser#expr.
    def enterExpr(self, ctx:CyParser.ExprContext):
        pass

    # Exit a parse tree produced by CyParser#expr.
    def exitExpr(self, ctx:CyParser.ExprContext):
        pass


    # Enter a parse tree produced by CyParser#assignment.
    def enterAssignment(self, ctx:CyParser.AssignmentContext):
        pass

    # Exit a parse tree produced by CyParser#assignment.
    def exitAssignment(self, ctx:CyParser.AssignmentContext):
        pass


    # Enter a parse tree produced by CyParser#typed_assignment.
    def enterTyped_assignment(self, ctx:CyParser.Typed_assignmentContext):
        pass

    # Exit a parse tree produced by CyParser#typed_assignment.
    def exitTyped_assignment(self, ctx:CyParser.Typed_assignmentContext):
        pass


    # Enter a parse tree produced by CyParser#ternary.
    def enterTernary(self, ctx:CyParser.TernaryContext):
        pass

    # Exit a parse tree produced by CyParser#ternary.
    def exitTernary(self, ctx:CyParser.TernaryContext):
        pass


    # Enter a parse tree produced by CyParser#or_expr.
    def enterOr_expr(self, ctx:CyParser.Or_exprContext):
        pass

    # Exit a parse tree produced by CyParser#or_expr.
    def exitOr_expr(self, ctx:CyParser.Or_exprContext):
        pass


    # Enter a parse tree produced by CyParser#and_expr.
    def enterAnd_expr(self, ctx:CyParser.And_exprContext):
        pass

    # Exit a parse tree produced by CyParser#and_expr.
    def exitAnd_expr(self, ctx:CyParser.And_exprContext):
        pass


    # Enter a parse tree produced by CyParser#not_expr.
    def enterNot_expr(self, ctx:CyParser.Not_exprContext):
        pass

    # Exit a parse tree produced by CyParser#not_expr.
    def exitNot_expr(self, ctx:CyParser.Not_exprContext):
        pass


    # Enter a parse tree produced by CyParser#comparison.
    def enterComparison(self, ctx:CyParser.ComparisonContext):
        pass

    # Exit a parse tree produced by CyParser#comparison.
    def exitComparison(self, ctx:CyParser.ComparisonContext):
        pass


    # Enter a parse tree produced by CyParser#comp_op.
    def enterComp_op(self, ctx:CyParser.Comp_opContext):
        pass

    # Exit a parse tree produced by CyParser#comp_op.
    def exitComp_op(self, ctx:CyParser.Comp_opContext):
        pass


    # Enter a parse tree produced by CyParser#bitwise.
    def enterBitwise(self, ctx:CyParser.BitwiseContext):
        pass

    # Exit a parse tree produced by CyParser#bitwise.
    def exitBitwise(self, ctx:CyParser.BitwiseContext):
        pass


    # Enter a parse tree produced by CyParser#bit_op.
    def enterBit_op(self, ctx:CyParser.Bit_opContext):
        pass

    # Exit a parse tree produced by CyParser#bit_op.
    def exitBit_op(self, ctx:CyParser.Bit_opContext):
        pass


    # Enter a parse tree produced by CyParser#arith.
    def enterArith(self, ctx:CyParser.ArithContext):
        pass

    # Exit a parse tree produced by CyParser#arith.
    def exitArith(self, ctx:CyParser.ArithContext):
        pass


    # Enter a parse tree produced by CyParser#add_op.
    def enterAdd_op(self, ctx:CyParser.Add_opContext):
        pass

    # Exit a parse tree produced by CyParser#add_op.
    def exitAdd_op(self, ctx:CyParser.Add_opContext):
        pass


    # Enter a parse tree produced by CyParser#term.
    def enterTerm(self, ctx:CyParser.TermContext):
        pass

    # Exit a parse tree produced by CyParser#term.
    def exitTerm(self, ctx:CyParser.TermContext):
        pass


    # Enter a parse tree produced by CyParser#mul_op.
    def enterMul_op(self, ctx:CyParser.Mul_opContext):
        pass

    # Exit a parse tree produced by CyParser#mul_op.
    def exitMul_op(self, ctx:CyParser.Mul_opContext):
        pass


    # Enter a parse tree produced by CyParser#unary.
    def enterUnary(self, ctx:CyParser.UnaryContext):
        pass

    # Exit a parse tree produced by CyParser#unary.
    def exitUnary(self, ctx:CyParser.UnaryContext):
        pass


    # Enter a parse tree produced by CyParser#unary_op.
    def enterUnary_op(self, ctx:CyParser.Unary_opContext):
        pass

    # Exit a parse tree produced by CyParser#unary_op.
    def exitUnary_op(self, ctx:CyParser.Unary_opContext):
        pass


    # Enter a parse tree produced by CyParser#exponent.
    def enterExponent(self, ctx:CyParser.ExponentContext):
        pass

    # Exit a parse tree produced by CyParser#exponent.
    def exitExponent(self, ctx:CyParser.ExponentContext):
        pass


    # Enter a parse tree produced by CyParser#primary.
    def enterPrimary(self, ctx:CyParser.PrimaryContext):
        pass

    # Exit a parse tree produced by CyParser#primary.
    def exitPrimary(self, ctx:CyParser.PrimaryContext):
        pass


    # Enter a parse tree produced by CyParser#ParenExpr.
    def enterParenExpr(self, ctx:CyParser.ParenExprContext):
        pass

    # Exit a parse tree produced by CyParser#ParenExpr.
    def exitParenExpr(self, ctx:CyParser.ParenExprContext):
        pass


    # Enter a parse tree produced by CyParser#LitExpr.
    def enterLitExpr(self, ctx:CyParser.LitExprContext):
        pass

    # Exit a parse tree produced by CyParser#LitExpr.
    def exitLitExpr(self, ctx:CyParser.LitExprContext):
        pass


    # Enter a parse tree produced by CyParser#GenericClassConsExpr.
    def enterGenericClassConsExpr(self, ctx:CyParser.GenericClassConsExprContext):
        pass

    # Exit a parse tree produced by CyParser#GenericClassConsExpr.
    def exitGenericClassConsExpr(self, ctx:CyParser.GenericClassConsExprContext):
        pass


    # Enter a parse tree produced by CyParser#GenericClassTypeObjectExpr.
    def enterGenericClassTypeObjectExpr(self, ctx:CyParser.GenericClassTypeObjectExprContext):
        pass

    # Exit a parse tree produced by CyParser#GenericClassTypeObjectExpr.
    def exitGenericClassTypeObjectExpr(self, ctx:CyParser.GenericClassTypeObjectExprContext):
        pass


    # Enter a parse tree produced by CyParser#NameExpr.
    def enterNameExpr(self, ctx:CyParser.NameExprContext):
        pass

    # Exit a parse tree produced by CyParser#NameExpr.
    def exitNameExpr(self, ctx:CyParser.NameExprContext):
        pass


    # Enter a parse tree produced by CyParser#SelfExpr.
    def enterSelfExpr(self, ctx:CyParser.SelfExprContext):
        pass

    # Exit a parse tree produced by CyParser#SelfExpr.
    def exitSelfExpr(self, ctx:CyParser.SelfExprContext):
        pass


    # Enter a parse tree produced by CyParser#IsinstanceExpr.
    def enterIsinstanceExpr(self, ctx:CyParser.IsinstanceExprContext):
        pass

    # Exit a parse tree produced by CyParser#IsinstanceExpr.
    def exitIsinstanceExpr(self, ctx:CyParser.IsinstanceExprContext):
        pass


    # Enter a parse tree produced by CyParser#TypeExpr.
    def enterTypeExpr(self, ctx:CyParser.TypeExprContext):
        pass

    # Exit a parse tree produced by CyParser#TypeExpr.
    def exitTypeExpr(self, ctx:CyParser.TypeExprContext):
        pass


    # Enter a parse tree produced by CyParser#HasattrExpr.
    def enterHasattrExpr(self, ctx:CyParser.HasattrExprContext):
        pass

    # Exit a parse tree produced by CyParser#HasattrExpr.
    def exitHasattrExpr(self, ctx:CyParser.HasattrExprContext):
        pass


    # Enter a parse tree produced by CyParser#SliceConsExpr.
    def enterSliceConsExpr(self, ctx:CyParser.SliceConsExprContext):
        pass

    # Exit a parse tree produced by CyParser#SliceConsExpr.
    def exitSliceConsExpr(self, ctx:CyParser.SliceConsExprContext):
        pass


    # Enter a parse tree produced by CyParser#ListLitExpr.
    def enterListLitExpr(self, ctx:CyParser.ListLitExprContext):
        pass

    # Exit a parse tree produced by CyParser#ListLitExpr.
    def exitListLitExpr(self, ctx:CyParser.ListLitExprContext):
        pass


    # Enter a parse tree produced by CyParser#TupleLitExpr.
    def enterTupleLitExpr(self, ctx:CyParser.TupleLitExprContext):
        pass

    # Exit a parse tree produced by CyParser#TupleLitExpr.
    def exitTupleLitExpr(self, ctx:CyParser.TupleLitExprContext):
        pass


    # Enter a parse tree produced by CyParser#DictLitExpr.
    def enterDictLitExpr(self, ctx:CyParser.DictLitExprContext):
        pass

    # Exit a parse tree produced by CyParser#DictLitExpr.
    def exitDictLitExpr(self, ctx:CyParser.DictLitExprContext):
        pass


    # Enter a parse tree produced by CyParser#SetLitExpr.
    def enterSetLitExpr(self, ctx:CyParser.SetLitExprContext):
        pass

    # Exit a parse tree produced by CyParser#SetLitExpr.
    def exitSetLitExpr(self, ctx:CyParser.SetLitExprContext):
        pass


    # Enter a parse tree produced by CyParser#LambdaExpr.
    def enterLambdaExpr(self, ctx:CyParser.LambdaExprContext):
        pass

    # Exit a parse tree produced by CyParser#LambdaExpr.
    def exitLambdaExpr(self, ctx:CyParser.LambdaExprContext):
        pass


    # Enter a parse tree produced by CyParser#RefExpr.
    def enterRefExpr(self, ctx:CyParser.RefExprContext):
        pass

    # Exit a parse tree produced by CyParser#RefExpr.
    def exitRefExpr(self, ctx:CyParser.RefExprContext):
        pass


    # Enter a parse tree produced by CyParser#CrefExpr.
    def enterCrefExpr(self, ctx:CyParser.CrefExprContext):
        pass

    # Exit a parse tree produced by CyParser#CrefExpr.
    def exitCrefExpr(self, ctx:CyParser.CrefExprContext):
        pass


    # Enter a parse tree produced by CyParser#VrefExpr.
    def enterVrefExpr(self, ctx:CyParser.VrefExprContext):
        pass

    # Exit a parse tree produced by CyParser#VrefExpr.
    def exitVrefExpr(self, ctx:CyParser.VrefExprContext):
        pass


    # Enter a parse tree produced by CyParser#UnsafeCastExpr.
    def enterUnsafeCastExpr(self, ctx:CyParser.UnsafeCastExprContext):
        pass

    # Exit a parse tree produced by CyParser#UnsafeCastExpr.
    def exitUnsafeCastExpr(self, ctx:CyParser.UnsafeCastExprContext):
        pass


    # Enter a parse tree produced by CyParser#NewExpr.
    def enterNewExpr(self, ctx:CyParser.NewExprContext):
        pass

    # Exit a parse tree produced by CyParser#NewExpr.
    def exitNewExpr(self, ctx:CyParser.NewExprContext):
        pass


    # Enter a parse tree produced by CyParser#EmptySetConsExpr.
    def enterEmptySetConsExpr(self, ctx:CyParser.EmptySetConsExprContext):
        pass

    # Exit a parse tree produced by CyParser#EmptySetConsExpr.
    def exitEmptySetConsExpr(self, ctx:CyParser.EmptySetConsExprContext):
        pass


    # Enter a parse tree produced by CyParser#ArrayConsExpr.
    def enterArrayConsExpr(self, ctx:CyParser.ArrayConsExprContext):
        pass

    # Exit a parse tree produced by CyParser#ArrayConsExpr.
    def exitArrayConsExpr(self, ctx:CyParser.ArrayConsExprContext):
        pass


    # Enter a parse tree produced by CyParser#VariantConsExpr.
    def enterVariantConsExpr(self, ctx:CyParser.VariantConsExprContext):
        pass

    # Exit a parse tree produced by CyParser#VariantConsExpr.
    def exitVariantConsExpr(self, ctx:CyParser.VariantConsExprContext):
        pass


    # Enter a parse tree produced by CyParser#CallTrailer.
    def enterCallTrailer(self, ctx:CyParser.CallTrailerContext):
        pass

    # Exit a parse tree produced by CyParser#CallTrailer.
    def exitCallTrailer(self, ctx:CyParser.CallTrailerContext):
        pass


    # Enter a parse tree produced by CyParser#SubscriptTrailer.
    def enterSubscriptTrailer(self, ctx:CyParser.SubscriptTrailerContext):
        pass

    # Exit a parse tree produced by CyParser#SubscriptTrailer.
    def exitSubscriptTrailer(self, ctx:CyParser.SubscriptTrailerContext):
        pass


    # Enter a parse tree produced by CyParser#AttrTrailer.
    def enterAttrTrailer(self, ctx:CyParser.AttrTrailerContext):
        pass

    # Exit a parse tree produced by CyParser#AttrTrailer.
    def exitAttrTrailer(self, ctx:CyParser.AttrTrailerContext):
        pass


    # Enter a parse tree produced by CyParser#DerefTrailer.
    def enterDerefTrailer(self, ctx:CyParser.DerefTrailerContext):
        pass

    # Exit a parse tree produced by CyParser#DerefTrailer.
    def exitDerefTrailer(self, ctx:CyParser.DerefTrailerContext):
        pass


    # Enter a parse tree produced by CyParser#arglist.
    def enterArglist(self, ctx:CyParser.ArglistContext):
        pass

    # Exit a parse tree produced by CyParser#arglist.
    def exitArglist(self, ctx:CyParser.ArglistContext):
        pass


    # Enter a parse tree produced by CyParser#KeywordArgument.
    def enterKeywordArgument(self, ctx:CyParser.KeywordArgumentContext):
        pass

    # Exit a parse tree produced by CyParser#KeywordArgument.
    def exitKeywordArgument(self, ctx:CyParser.KeywordArgumentContext):
        pass


    # Enter a parse tree produced by CyParser#KwStarArgument.
    def enterKwStarArgument(self, ctx:CyParser.KwStarArgumentContext):
        pass

    # Exit a parse tree produced by CyParser#KwStarArgument.
    def exitKwStarArgument(self, ctx:CyParser.KwStarArgumentContext):
        pass


    # Enter a parse tree produced by CyParser#StarArgument.
    def enterStarArgument(self, ctx:CyParser.StarArgumentContext):
        pass

    # Exit a parse tree produced by CyParser#StarArgument.
    def exitStarArgument(self, ctx:CyParser.StarArgumentContext):
        pass


    # Enter a parse tree produced by CyParser#PositionalArgument.
    def enterPositionalArgument(self, ctx:CyParser.PositionalArgumentContext):
        pass

    # Exit a parse tree produced by CyParser#PositionalArgument.
    def exitPositionalArgument(self, ctx:CyParser.PositionalArgumentContext):
        pass


    # Enter a parse tree produced by CyParser#SingleSubscript.
    def enterSingleSubscript(self, ctx:CyParser.SingleSubscriptContext):
        pass

    # Exit a parse tree produced by CyParser#SingleSubscript.
    def exitSingleSubscript(self, ctx:CyParser.SingleSubscriptContext):
        pass


    # Enter a parse tree produced by CyParser#SliceSubscript.
    def enterSliceSubscript(self, ctx:CyParser.SliceSubscriptContext):
        pass

    # Exit a parse tree produced by CyParser#SliceSubscript.
    def exitSliceSubscript(self, ctx:CyParser.SliceSubscriptContext):
        pass


    # Enter a parse tree produced by CyParser#SliceSubscriptStart.
    def enterSliceSubscriptStart(self, ctx:CyParser.SliceSubscriptStartContext):
        pass

    # Exit a parse tree produced by CyParser#SliceSubscriptStart.
    def exitSliceSubscriptStart(self, ctx:CyParser.SliceSubscriptStartContext):
        pass


    # Enter a parse tree produced by CyParser#deref_expr.
    def enterDeref_expr(self, ctx:CyParser.Deref_exprContext):
        pass

    # Exit a parse tree produced by CyParser#deref_expr.
    def exitDeref_expr(self, ctx:CyParser.Deref_exprContext):
        pass


    # Enter a parse tree produced by CyParser#subscript.
    def enterSubscript(self, ctx:CyParser.SubscriptContext):
        pass

    # Exit a parse tree produced by CyParser#subscript.
    def exitSubscript(self, ctx:CyParser.SubscriptContext):
        pass


    # Enter a parse tree produced by CyParser#lambda_expr.
    def enterLambda_expr(self, ctx:CyParser.Lambda_exprContext):
        pass

    # Exit a parse tree produced by CyParser#lambda_expr.
    def exitLambda_expr(self, ctx:CyParser.Lambda_exprContext):
        pass


    # Enter a parse tree produced by CyParser#lambda_params.
    def enterLambda_params(self, ctx:CyParser.Lambda_paramsContext):
        pass

    # Exit a parse tree produced by CyParser#lambda_params.
    def exitLambda_params(self, ctx:CyParser.Lambda_paramsContext):
        pass


    # Enter a parse tree produced by CyParser#lambda_param.
    def enterLambda_param(self, ctx:CyParser.Lambda_paramContext):
        pass

    # Exit a parse tree produced by CyParser#lambda_param.
    def exitLambda_param(self, ctx:CyParser.Lambda_paramContext):
        pass


    # Enter a parse tree produced by CyParser#literal.
    def enterLiteral(self, ctx:CyParser.LiteralContext):
        pass

    # Exit a parse tree produced by CyParser#literal.
    def exitLiteral(self, ctx:CyParser.LiteralContext):
        pass


    # Enter a parse tree produced by CyParser#list_literal.
    def enterList_literal(self, ctx:CyParser.List_literalContext):
        pass

    # Exit a parse tree produced by CyParser#list_literal.
    def exitList_literal(self, ctx:CyParser.List_literalContext):
        pass


    # Enter a parse tree produced by CyParser#tuple_literal.
    def enterTuple_literal(self, ctx:CyParser.Tuple_literalContext):
        pass

    # Exit a parse tree produced by CyParser#tuple_literal.
    def exitTuple_literal(self, ctx:CyParser.Tuple_literalContext):
        pass


    # Enter a parse tree produced by CyParser#dict_literal.
    def enterDict_literal(self, ctx:CyParser.Dict_literalContext):
        pass

    # Exit a parse tree produced by CyParser#dict_literal.
    def exitDict_literal(self, ctx:CyParser.Dict_literalContext):
        pass


    # Enter a parse tree produced by CyParser#set_literal.
    def enterSet_literal(self, ctx:CyParser.Set_literalContext):
        pass

    # Exit a parse tree produced by CyParser#set_literal.
    def exitSet_literal(self, ctx:CyParser.Set_literalContext):
        pass


    # Enter a parse tree produced by CyParser#type_expr.
    def enterType_expr(self, ctx:CyParser.Type_exprContext):
        pass

    # Exit a parse tree produced by CyParser#type_expr.
    def exitType_expr(self, ctx:CyParser.Type_exprContext):
        pass


    # Enter a parse tree produced by CyParser#type_alias_type_expr.
    def enterType_alias_type_expr(self, ctx:CyParser.Type_alias_type_exprContext):
        pass

    # Exit a parse tree produced by CyParser#type_alias_type_expr.
    def exitType_alias_type_expr(self, ctx:CyParser.Type_alias_type_exprContext):
        pass


    # Enter a parse tree produced by CyParser#type_alias_type_term.
    def enterType_alias_type_term(self, ctx:CyParser.Type_alias_type_termContext):
        pass

    # Exit a parse tree produced by CyParser#type_alias_type_term.
    def exitType_alias_type_term(self, ctx:CyParser.Type_alias_type_termContext):
        pass


    # Enter a parse tree produced by CyParser#type_alias_type_primary.
    def enterType_alias_type_primary(self, ctx:CyParser.Type_alias_type_primaryContext):
        pass

    # Exit a parse tree produced by CyParser#type_alias_type_primary.
    def exitType_alias_type_primary(self, ctx:CyParser.Type_alias_type_primaryContext):
        pass


    # Enter a parse tree produced by CyParser#primitive_type_alias_keyword.
    def enterPrimitive_type_alias_keyword(self, ctx:CyParser.Primitive_type_alias_keywordContext):
        pass

    # Exit a parse tree produced by CyParser#primitive_type_alias_keyword.
    def exitPrimitive_type_alias_keyword(self, ctx:CyParser.Primitive_type_alias_keywordContext):
        pass


    # Enter a parse tree produced by CyParser#type_term.
    def enterType_term(self, ctx:CyParser.Type_termContext):
        pass

    # Exit a parse tree produced by CyParser#type_term.
    def exitType_term(self, ctx:CyParser.Type_termContext):
        pass


    # Enter a parse tree produced by CyParser#primitive_type_keyword.
    def enterPrimitive_type_keyword(self, ctx:CyParser.Primitive_type_keywordContext):
        pass

    # Exit a parse tree produced by CyParser#primitive_type_keyword.
    def exitPrimitive_type_keyword(self, ctx:CyParser.Primitive_type_keywordContext):
        pass


    # Enter a parse tree produced by CyParser#type_primary.
    def enterType_primary(self, ctx:CyParser.Type_primaryContext):
        pass

    # Exit a parse tree produced by CyParser#type_primary.
    def exitType_primary(self, ctx:CyParser.Type_primaryContext):
        pass


    # Enter a parse tree produced by CyParser#associated_type_constraint.
    def enterAssociated_type_constraint(self, ctx:CyParser.Associated_type_constraintContext):
        pass

    # Exit a parse tree produced by CyParser#associated_type_constraint.
    def exitAssociated_type_constraint(self, ctx:CyParser.Associated_type_constraintContext):
        pass



del CyParser