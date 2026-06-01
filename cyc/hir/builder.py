"""
HIR Builder: transforms ANTLR parse tree into HIR nodes.

Uses the ANTLR-generated visitor to walk the parse tree and
build corresponding HIR nodes. At this stage, types may be
unresolved (HirUnresolvedType).
"""

from cyc.grammar.antlr.CyParser import CyParser
from cyc.grammar.antlr.CyVisitor import CyVisitor as CyVisitorBase
from cyc.hir.nodes import (
    HirModule, HirImport, HirFunction, HirClass, HirParam,
    HirVarDecl, HirAssign, HirReturn, HirExprStmt, HirDel,
    HirIf, HirWhile, HirFor, HirBreak, HirContinue, HirPass,
    HirTry, HirRaise, HirNonlocal, HirGlobal,
    HirLiteral, HirNameRef, HirBinOp, HirUnaryOp, HirCall,
    HirSubscript, HirAttr, HirTernary,
    HirListLiteral, HirTupleLiteral, HirArrayConsExpr, HirVariantConsExpr,
    HirRefExpr, HirCrefExpr, HirVrefExpr, HirUnsafeCastExpr, HirDictLiteral, HirSetLiteral,
    HirNewExpr,
    HirIsinstance, HirTypeExpr, HirHasattr,
    HirType, HirUnresolvedType, HirPrimitiveType, HirRefType,
    HirCrefType, HirUrefType, HirVrefType, HirConstType, HirListType, HirDictType,
    HirSetType, HirTupleType, HirArrayType, HirVariantType,
    HirUnionType, HirStatement,
    HirGenericParam, HirScope,
    PrimitiveKind,
)


class _ElsePlaceholder:
    """Temporary node for else block during if/elif/else merging."""
    def __init__(self, else_body):
        self.else_body = else_body


def _is_else_stmt(node):
    return isinstance(node, _ElsePlaceholder)


class HirBuilder(CyVisitorBase):
    """Visit parse tree and build HIR."""

    def __init__(self, module_name: str = "main"):
        self.module_name = module_name

    # ============================================================
    # Helpers — ANTLR4 Python3 v4.13+ uses list-returning getters
    # ============================================================
    
    def _name(self, ctx, index: int = 0):
        """Get NAME at index from context. Returns None if out of range."""
        if hasattr(ctx, 'NAME'):
            names = ctx.NAME()
            if isinstance(names, list):
                return names[index] if index < len(names) else None
            # Single TerminalNode
            return names if index == 0 else None
        return None
    
    def _name_text(self, ctx, index: int = 0) -> str:
        token = self._name(ctx, index)
        return token.getText() if token else "?"
    
    def _names(self, ctx) -> list:
        """Get all NAME tokens."""
        if hasattr(ctx, 'NAME'):
            result = ctx.NAME()
            return result if isinstance(result, list) else []
        return []
    
    def _expr_list(self, ctx) -> list:
        """Get list of expr() contexts."""
        if hasattr(ctx, 'expr'):
            result = ctx.expr()
            return result if isinstance(result, list) else []
        return []
    
    def _expr(self, ctx, index: int = 0):
        """Get expr at index."""
        exprs = self._expr_list(ctx)
        return exprs[index] if index < len(exprs) else None
    
    def _block_list(self, ctx) -> list:
        """Get list of block() contexts."""
        if hasattr(ctx, 'block'):
            result = ctx.block()
            return result if isinstance(result, list) else []
        return []
    
    def _block(self, ctx, index: int = 0):
        blocks = self._block_list(ctx)
        return blocks[index] if index < len(blocks) else None

    # ============================================================
    # Module
    # ============================================================

    def visitModule(self, ctx: CyParser.ModuleContext) -> HirModule:
        module = HirModule(name=self.module_name)
        seen_main = False
        for stmt in ctx.top_level_stmt():
            node = self.visit(stmt)
            if node is not None:
                if isinstance(node, HirImport):
                    if seen_main:
                        raise ValueError("Module declarations cannot appear after main")
                    module.imports.append(node)
                    module.body.append(node)
                else:
                    is_main = isinstance(node, HirFunction) and node.name == "main"
                    if is_main:
                        if seen_main:
                            raise ValueError("Module can define main only once")
                        seen_main = True
                    elif seen_main:
                        raise ValueError("Module declarations cannot appear after main")
                    module.declarations.append(node)
                    module.body.append(node)
        return module

    # ============================================================
    # Top-level statements
    # ============================================================

    def visitTop_level_stmt(self, ctx: CyParser.Top_level_stmtContext):
        return self.visitChildren(ctx)

    def visitDecorated_top_level_stmt(self, ctx: CyParser.Decorated_top_level_stmtContext):
        decorators = self._decorator_names(ctx)
        target = ctx.decorated_top_level_target()
        if target.IMPORT() is not None or target.FROM() is not None:
            return self._visit_import_like(target, decorators)
        if target.DEF() is not None:
            return self._visit_function_like(target, decorators)
        return None

    def visitImport_stmt(self, ctx: CyParser.Import_stmtContext) -> HirImport:
        return self._visit_import_like(ctx, [])

    def _decorator_names(self, ctx) -> list[str]:
        decorators = []
        if hasattr(ctx, "decorator"):
            for d in ctx.decorator():
                if d.getChildCount() > 1:
                    decorators.append(d.getChild(1).getText())
        return decorators

    def _visit_import_like(self, ctx, decorators: list[str]) -> HirImport:
        module_path = ctx.dotted_name().getText()
        # import math (no from)
        if ctx.FROM() is None:
            names_raw = ctx.NAME() if hasattr(ctx, 'NAME') else None
            alias = names_raw[1].getText() if isinstance(names_raw, list) and len(names_raw) > 1 else None
            return HirImport(module=module_path, names=[(module_path, alias)], decorators=decorators)
        # from math import x, y or from math import *
        items_ctx = ctx.import_items()
        if items_ctx and hasattr(items_ctx, 'getText') and items_ctx.getText() == '*':
            return HirImport(module=module_path, is_wildcard=True, decorators=decorators)
        names = []
        if items_ctx:
            children = list(items_ctx.getChildren())
            index = 0
            while index < len(children):
                child = children[index]
                text = child.getText()
                if text == ',':
                    index += 1
                    continue
                name = text
                alias = None
                if index + 2 < len(children) and children[index + 1].getText() == 'as':
                    alias = children[index + 2].getText()
                    index += 3
                else:
                    index += 1
                names.append((name, alias))
        return HirImport(module=module_path, names=names, decorators=decorators)

    # ============================================================
    # Functions
    # ============================================================

    def visitFunc_def(self, ctx: CyParser.Func_defContext) -> HirFunction:
        return self._visit_function_like(ctx, self._decorator_names(ctx))

    def _visit_function_like(self, ctx, decorators: list[str]) -> HirFunction:
        name = self._name_text(ctx, 0)

        generics = []
        gp = ctx.generic_params()
        if gp:
            generics = self._visit_generic_params(gp)
        
        params = []
        pp = ctx.params()
        if pp:
            for child in pp.getChildren():
                ctype = type(child).__name__
                if ctype == 'ParamContext':
                    params.append(self._visit_param(child))
                elif ctype == 'Pos_restContext':
                    rest_name = child.NAME().getText()
                    type_ann = self._visit_type(child.type_expr()) if child.type_expr() else None
                    params.append(HirParam(name=rest_name, type_annotation=type_ann, is_args=True))
                elif ctype == 'Kw_restContext':
                    rest_name = child.NAME().getText()
                    type_ann = self._visit_type(child.type_expr()) if child.type_expr() else None
                    params.append(HirParam(name=rest_name, type_annotation=type_ann, is_kwargs=True))
        
        # Apply @staticmethod: remove self param
        if 'staticmethod' in decorators and params and params[0].name == 'self':
            params = params[1:]
        
        ret_type = None
        rt = ctx.return_type()
        if rt:
            ret_type = self._visit_return_type(rt)
        
        body = self._visit_block(ctx.block())
        
        return HirFunction(
            name=name,
            generic_params=generics,
            params=params,
            return_type=ret_type,
            body=body,
            is_template=len(generics) > 0,
            decorators=decorators,
        )

    def _visit_generic_params(self, ctx) -> list[HirGenericParam]:
        result = []
        for gc in ctx.generic_param():
            name = gc.NAME().getText()
            constraint = None
            default = None
            types = gc.type_expr() if hasattr(gc, 'type_expr') else []
            if isinstance(types, list):
                if len(types) >= 1:
                    constraint = self._visit_type(types[0])
                if len(types) >= 2:
                    default = self._visit_type(types[1])
            result.append(HirGenericParam(name=name, constraint=constraint, default=default))
        return result

    def _visit_param(self, ctx: CyParser.ParamContext) -> HirParam:
        name = ctx.NAME().getText() if ctx.NAME() else 'self'
        type_ann = None
        default = None
        if ctx.type_expr():
            type_ann = self._visit_type(ctx.type_expr())
        if ctx.expr():
            default = self.visit(ctx.expr())
        return HirParam(name=name, type_annotation=type_ann, default=default)

    def _visit_return_type(self, ctx) -> HirType:
        types = ctx.type_expr() if hasattr(ctx, 'type_expr') else []
        if isinstance(types, list):
            if not types:
                return HirUnresolvedType(name="NoneType")
            if len(types) == 1:
                return self._visit_type(types[0])
            return HirTupleType(elements=[self._visit_type(t) for t in types])
        return self._visit_type(types)

    # ============================================================
    # Block & Suite
    # ============================================================

    def _visit_block(self, ctx) -> list:
        """Visit a block context and return list of statements.
        
        Block is: INDENT (NEWLINE* stmt)* NEWLINE* DEDENT
        Also handles if/elif/else grouping.
        """
        if not ctx:
            return []
        stmts = []
        for child in ctx.getChildren():
            ctype = type(child).__name__
            if ctype == 'StmtContext':
                node = self.visit(child)
                if node is not None:
                    # If this is an elif/else, merge with previous if
                    if isinstance(node, HirIf) and hasattr(node, '_is_elif'):
                        self._merge_elif(stmts, node)
                    elif _is_else_stmt(node):
                        self._merge_else(stmts, node)
                    else:
                        stmts.append(node)
        return stmts

    def visitSuite(self, ctx) -> list:
        """Suite is: (stmt | NEWLINE)*"""
        if not ctx:
            return []
        stmts = []
        for child in ctx.getChildren():
            ctype = type(child).__name__
            if ctype == 'StmtContext':
                node = self.visit(child)
                if node is not None:
                    stmts.append(node)
        return stmts

    # ============================================================
    # Statements
    # ============================================================

    def visitStmt(self, ctx: CyParser.StmtContext):
        # StmtContext: simple_stmt NEWLINE | compound_stmt | func_def
        if ctx.simple_stmt():
            return self.visit(ctx.simple_stmt())
        if ctx.compound_stmt():
            return self.visit(ctx.compound_stmt())
        if ctx.func_def():
            return self.visitFunc_def(ctx.func_def())
        return None

    def visitSimple_stmt(self, ctx: CyParser.Simple_stmtContext):
        # Check keyword stmts first (they have higher priority than generic expr/var)
        if ctx.RETURN() is not None:
            exprs = self._expr_list(ctx)
            if len(exprs) == 1:
                val = self.visit(exprs[0])
            elif len(exprs) > 1:
                # Multiple return values → tuple
                elements = [self.visit(e) for e in exprs]
                val = HirTupleLiteral(elements=elements)
            else:
                val = None
            return HirReturn(value=val)
        if ctx.BREAK() is not None:
            return HirBreak()
        if ctx.CONTINUE() is not None:
            return HirContinue()
        if ctx.PASS() is not None:
            return HirPass()
        if ctx.RAISE() is not None:
            exprs = self._expr_list(ctx)
            val = self.visit(exprs[0]) if exprs else None
            return HirRaise(expr=val)
        if ctx.DEL() is not None:
            exprs = self._expr_list(ctx)
            e = exprs[0] if exprs else None
            return HirDel(target=self.visit(e)) if e else HirPass()
        if ctx.NONLOCAL() is not None:
            names = [n.getText() for n in self._names(ctx)]
            return HirNonlocal(names=names)
        if ctx.GLOBAL() is not None:
            names = [n.getText() for n in self._names(ctx)]
            return HirGlobal(names=names)
        # Then check declarations
        if ctx.var_decl():
            return self.visitVar_decl(ctx.var_decl())
        if ctx.const_decl():
            return self.visitConst_decl(ctx.const_decl())
        if ctx.assignment():
            return self.visitAssignment(ctx.assignment())
        if ctx.expr():
            exprs = ctx.expr()
            if isinstance(exprs, list) and len(exprs) == 1:
                return HirExprStmt(expr=self.visit(exprs[0]))
            elif isinstance(exprs, list):
                return HirExprStmt(expr=self.visit(exprs[0]))  # take first
            else:
                return HirExprStmt(expr=self.visit(exprs))
        return self.visitChildren(ctx)

    # ============================================================
    # Declarations
    # ============================================================

    def visitVar_decl(self, ctx: CyParser.Var_declContext) -> HirVarDecl:
        name = ctx.NAME().getText()
        type_ann = None
        if ctx.type_expr():
            type_ann = self._visit_type(ctx.type_expr())
        init = None
        if ctx.expr():
            init = self.visit(ctx.expr())
        return self._build_var_decl(name, type_ann, init)

    def visitConst_decl(self, ctx: CyParser.Const_declContext) -> HirVarDecl:
        name = ctx.NAME().getText()
        inner = self._visit_type(ctx.type_expr()) if ctx.type_expr() else HirUnresolvedType(name="?")
        type_ann = HirConstType(inner=inner)
        init = self.visit(ctx.expr()) if ctx.expr() else None
        return self._build_var_decl(name, type_ann, init)

    def _build_var_decl(self, name: str, type_ann: HirType | None, init) -> HirVarDecl:
        is_const = isinstance(type_ann, HirConstType)
        return HirVarDecl(
            name=name,
            type_annotation=type_ann,
            initializer=init,
            is_const=is_const,
        )

    # ============================================================
    # Control Flow
    # ============================================================

    def visitIf_stmt(self, ctx: CyParser.If_stmtContext) -> HirIf:
        cond = self.visit(ctx.expr())
        body = self._visit_block(ctx.block())
        return HirIf(cond=cond, then_body=body)

    def visitWhile_stmt(self, ctx: CyParser.While_stmtContext) -> HirWhile:
        cond_expr = ctx.expr()
        return HirWhile(
            cond=self.visit(cond_expr),
            body=self._visit_block(ctx.block()),
        )

    def visitFor_stmt(self, ctx: CyParser.For_stmtContext) -> HirFor:
        targets = [target.getText() for target in ctx.target_list().target()] if hasattr(ctx.target_list(), 'target') else ["it"]
        return HirFor(
            target=targets[0],
            targets=targets,
            iterable=self.visit(ctx.expr()),
            body=self._visit_block(ctx.block()),
        )

    def visitTry_stmt(self, ctx: CyParser.Try_stmtContext) -> HirTry:
        body = self._visit_block(ctx.block())
        catches = []
        for cc in ctx.catch_clause():
            names = self._names(cc)
            exc_type = names[0].getText() if names else "Exception"
            as_name = names[1].getText() if len(names) > 1 else None
            cb = self._visit_block(cc.block())
            catches.append((exc_type, as_name, cb))
        return HirTry(body=body, catch_clauses=catches)

    def _merge_elif(self, stmts: list, elif_node):
        if stmts and isinstance(stmts[-1], HirIf):
            stmts[-1].elif_clauses.append((elif_node.cond, elif_node.then_body))

    def _merge_else(self, stmts: list, else_node):
        if stmts and isinstance(stmts[-1], HirIf):
            stmts[-1].else_body = else_node.else_body

    def visitElif_stmt(self, ctx) -> HirIf:
        cond = self.visit(ctx.expr())
        body = self._visit_block(ctx.block())
        node = HirIf(cond=cond, then_body=body)
        node._is_elif = True
        return node

    def visitElse_stmt(self, ctx):
        body = self._visit_block(ctx.block())
        return _ElsePlaceholder(else_body=body)

    # ============================================================
    # Expressions
    # ============================================================

    def visitExpr(self, ctx: CyParser.ExprContext):
        t = ctx.ternary()
        return self.visit(t) if t else None

    def visitTernary(self, ctx: CyParser.TernaryContext):
        # Grammar: or_expr ('if' or_expr 'else' ternary)?
        or_exprs = ctx.or_expr() if hasattr(ctx, 'or_expr') else []
        if not isinstance(or_exprs, list):
            or_exprs = [or_exprs]
        # When there IS an 'if'/'else': or_exprs has [true_val, cond]
        else_tern = ctx.ternary() if hasattr(ctx, 'ternary') else None
        if len(or_exprs) >= 2 and else_tern is not None:
            true_val = self.visit(or_exprs[0])
            cond = self.visit(or_exprs[1])
            false_val = self.visit(else_tern)
            return HirTernary(cond=cond, true_val=true_val, false_val=false_val)
        if or_exprs:
            return self.visit(or_exprs[0])
        return self.visitChildren(ctx)

    def visitOr_expr(self, ctx: CyParser.Or_exprContext):
        exprs = ctx.and_expr()
        result = self.visit(exprs[0])
        for i in range(1, len(exprs)):
            right = self.visit(exprs[i])
            result = HirBinOp(op='or', left=result, right=right)
        return result

    def visitAnd_expr(self, ctx: CyParser.And_exprContext):
        exprs = ctx.not_expr()
        result = self.visit(exprs[0])
        for i in range(1, len(exprs)):
            right = self.visit(exprs[i])
            result = HirBinOp(op='and', left=result, right=right)
        return result

    def visitNot_expr(self, ctx: CyParser.Not_exprContext):
        if ctx.NOT() is not None:
            return HirUnaryOp(op='not', operand=self.visit(ctx.not_expr()))
        return self.visit(ctx.comparison())

    def visitComparison(self, ctx: CyParser.ComparisonContext):
        exprs = ctx.bitwise()
        result = self.visit(exprs[0])
        ops = ctx.comp_op()
        if isinstance(ops, list):
            for i, op_ctx in enumerate(ops):
                right = self.visit(exprs[i + 1])
                result = HirBinOp(op=op_ctx.getText(), left=result, right=right)
        return result

    def visitBitwise(self, ctx: CyParser.BitwiseContext):
        exprs = ctx.arith()
        result = self.visit(exprs[0])
        ops = ctx.bit_op()
        if isinstance(ops, list):
            for i, op_ctx in enumerate(ops):
                right = self.visit(exprs[i + 1])
                result = HirBinOp(op=op_ctx.getText(), left=result, right=right)
        return result

    def visitArith(self, ctx: CyParser.ArithContext):
        exprs = ctx.term()
        result = self.visit(exprs[0])
        ops = ctx.add_op()
        if isinstance(ops, list):
            for i, op_ctx in enumerate(ops):
                right = self.visit(exprs[i + 1])
                result = HirBinOp(op=op_ctx.getText(), left=result, right=right)
        return result

    def visitTerm(self, ctx: CyParser.TermContext):
        exprs = ctx.unary()
        result = self.visit(exprs[0])
        ops = ctx.mul_op()
        if isinstance(ops, list):
            for i, op_ctx in enumerate(ops):
                right = self.visit(exprs[i + 1])
                result = HirBinOp(op=op_ctx.getText(), left=result, right=right)
        return result

    def visitUnary(self, ctx: CyParser.UnaryContext):
        if ctx.unary_op():
            op = ctx.unary_op().getText()
            operand = self.visit(ctx.unary())
            if op in ('+', '-') and isinstance(operand, HirLiteral) and operand.kind in ('int', 'float'):
                return HirLiteral(
                    value=operand.value if op == '+' else -operand.value,
                    kind=operand.kind,
                )
            return HirUnaryOp(op=op, operand=operand)
        return self.visit(ctx.exponent())

    def visitExponent(self, ctx: CyParser.ExponentContext):
        base = self.visit(ctx.primary())
        if ctx.exponent():
            exp = self.visit(ctx.exponent())
            return HirBinOp(op='**', left=base, right=exp)
        return base

    def visitPrimary(self, ctx: CyParser.PrimaryContext):
        atom = self.visit(ctx.atom())
        trailers = ctx.trailer()
        if isinstance(trailers, list):
            for trailer in trailers:
                atom = self._apply_trailer(atom, trailer)
        return atom

    def visitAtom(self, ctx: CyParser.AtomContext):
        # This should not be called directly since labeled alternatives
        # generate specific visitor methods. Fallback for safety.
        return self.visitChildren(ctx)
    
    # Label-specific atom visitors
    def visitNameExpr(self, ctx):
        return HirNameRef(name=ctx.NAME().getText())
    
    def visitLitExpr(self, ctx):
        return self.visitLiteral(ctx.literal())
    
    def visitParenExpr(self, ctx):
        return self.visit(ctx.expr())
    
    def visitSelfExpr(self, ctx):
        return HirNameRef(name='self')
    
    def visitListLitExpr(self, ctx):
        return self.visitList_literal(ctx.list_literal())
    
    def visitTupleLitExpr(self, ctx):
        return self.visitTuple_literal(ctx.tuple_literal())
    
    def visitDictLitExpr(self, ctx):
        if ctx.dict_literal():
            dl = ctx.dict_literal()
            exprs = self._expr_list(dl)
            entries = []
            for i in range(0, len(exprs), 2):
                if i + 1 < len(exprs):
                    entries.append((self.visit(exprs[i]), self.visit(exprs[i+1])))
            return HirDictLiteral(entries=entries)
        return HirDictLiteral(entries=[])
    
    def visitSetLitExpr(self, ctx):
        if ctx.set_literal():
            elements = [self.visit(e) for e in self._expr_list(ctx.set_literal())]
            return HirSetLiteral(elements=elements)
        return HirSetLiteral(elements=[])

    def visitEmptySetConsExpr(self, ctx):
        expr = HirSetLiteral(elements=[])
        expr.resolved_type = HirSetType(inner=self._visit_type(ctx.type_expr()))
        return expr
    
    def visitRefExpr(self, ctx):
        return HirRefExpr(target=self.visit(ctx.expr()))
    
    def visitCrefExpr(self, ctx):
        return HirCrefExpr(target=self.visit(ctx.expr()))

    def visitVrefExpr(self, ctx):
        return HirVrefExpr(
            target_type=self._visit_type(ctx.type_expr()),
            target=self.visit(ctx.expr()),
        )

    def visitUnsafeCastExpr(self, ctx):
        return HirUnsafeCastExpr(
            target_type=HirRefType(inner=self._visit_type(ctx.type_expr())),
            value=self.visit(ctx.expr()),
        )
    
    def visitLambdaExpr(self, ctx):
        return self._visit_lambda(ctx.lambda_expr())
    
    def _visit_lambda(self, ctx):
        """Build a lambda as an anonymous function + ref."""
        params = []
        if ctx.lambda_params():
            for pc in ctx.lambda_params().lambda_param():
                name = pc.NAME().getText() if hasattr(pc, 'NAME') and pc.NAME() else "x"
                type_ann = None
                if hasattr(pc, 'type_expr') and pc.type_expr():
                    type_ann = self._visit_type(pc.type_expr())
                params.append(HirParam(name=name, type_annotation=type_ann))
        
        body_expr = self.visit(ctx.expr()) if ctx.expr() else HirLiteral(value=0, kind='int')
        
        # Create an anonymous function
        func_name = f"__lambda_{abs(id(ctx))}"
        func = HirFunction(
            name=func_name,
            params=params,
            return_type=HirUnresolvedType(name="int64"),  # placeholder, will be inferred
            body=[HirReturn(value=body_expr)],
            is_template=False,
        )
        
        # Store the lambda function for later registration
        if not hasattr(self, '_lambdas'):
            self._lambdas = []
        self._lambdas.append(func)
        
        # The lambda expression itself evaluates to the function reference
        return HirNameRef(name=func_name)
    
    def visitLambda_expr(self, ctx):
        return self._visit_lambda(ctx)
    
    def visitNewExpr(self, ctx):
        args, kwargs = self._visit_arglist(ctx.arglist())
        return HirNewExpr(
            target_type=self._visit_type(ctx.type_expr()),
            args=args,
            kwargs=kwargs,
        )
    
    def visitArrayConsExpr(self, ctx):
        args, kwargs = self._visit_arglist(ctx.arglist())
        if kwargs:
            raise NotImplementedError("array constructor keyword arguments are not supported")
        elements = []
        if len(args) == 1 and isinstance(args[0], HirListLiteral):
            elements = args[0].elements
        elif len(args) == 0:
            elements = []
        else:
            raise NotImplementedError("array constructors currently require a single list literal argument")
        size = '...'
        if ctx.expr():
            size = self.visit(ctx.expr())
        return HirArrayConsExpr(
            element_type=self._visit_type(ctx.type_expr()),
            size=size,
            elements=elements,
            default_initialized=len(args) == 0,
        )
    
    def visitVariantConsExpr(self, ctx):
        type_exprs = ctx.type_expr()
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirVariantConsExpr(
            variant_type=HirVariantType(members=[self._visit_type(t) for t in type_exprs]),
            value=self.visit(ctx.expr()),
        )
    
    def visitIsinstanceExpr(self, ctx):
        return HirIsinstance(
            expr=self.visit(ctx.expr()),
            type=self._visit_type(ctx.type_expr()),
        )
    
    def visitTypeExpr(self, ctx):
        return HirTypeExpr(expr=self.visit(ctx.expr()))
    
    def visitHasattrExpr(self, ctx):
        s = ctx.STRING().getText()
        if s.startswith('"') or s.startswith("'"):
            s = s[1:-1]
        return HirHasattr(obj=self.visit(ctx.expr()), name=s)

    def _apply_trailer(self, obj, trailer):
        t = trailer
        ttype = type(t).__name__
        
        if ttype == 'CallTrailerContext':
            al = t.arglist()
            args, kwargs = self._visit_arglist(al)
            return HirCall(callee=obj, args=args, kwargs=kwargs)
        if ttype == 'DerefTrailerContext':
            return HirCall(callee=obj, args=[])
        if ttype == 'SubscriptTrailerContext':
            sl = t.subscript_list()
            if sl and self._is_slice_subscript(sl):
                return self._build_slice(obj, sl)
            if sl:
                exprs = sl.expr() if hasattr(sl, 'expr') else []
                if isinstance(exprs, list) and exprs:
                    idx = self.visit(exprs[0])
                elif exprs:
                    idx = self.visit(exprs)
                else:
                    idx = HirLiteral(value=0, kind='int')
                return HirSubscript(obj=obj, index=idx)
        if ttype == 'AttrTrailerContext':
            return HirAttr(obj=obj, name=t.NAME().getText())
        return obj

    def _visit_arglist(self, ctx):
        if not ctx:
            return [], {}
        args = []
        kwargs = {}
        arguments = ctx.argument() if hasattr(ctx, 'argument') else []
        if not isinstance(arguments, list):
            arguments = [arguments]
        for arg in arguments:
            if type(arg).__name__ == 'KeywordArgumentContext':
                kwargs[arg.NAME().getText()] = self.visit(arg.expr())
            else:
                args.append(self.visit(arg.expr()))
        return args, kwargs

    def _is_slice_subscript(self, sl) -> bool:
        """Detect slice syntax a:b or a:b:c in a subscript_list context."""
        text = sl.getText() if hasattr(sl, 'getText') else ''
        return ':' in text

    def _build_slice(self, obj, sl):
        """Build a HirSubscript with a HirSlice index for a:b:c syntax."""
        from cyc.hir.nodes import HirSlice
        parts = [None, None, None]
        part_idx = 0
        for child in sl.getChildren():
            text = child.getText() if hasattr(child, 'getText') else ''
            if text == ':':
                part_idx += 1
                continue
            if part_idx < len(parts):
                parts[part_idx] = self.visit(child)
        start, stop, step = parts
        return HirSubscript(obj=obj, index=HirSlice(start=start, stop=stop, step=step))

    def visitAssignment(self, ctx: CyParser.AssignmentContext):
        value = self.visit(ctx.expr())
        target_list = ctx.target_list()
        targets = [self._target_to_expr(t) for t in target_list.target()]
        if len(targets) > 1:
            return HirAssign(target=HirTupleLiteral(elements=targets), value=value)
        return HirAssign(
            target=targets[0],
            value=value,
        )

    def _target_to_expr(self, target):
        if hasattr(target, 'subscript') and target.subscript():
            sub = target.subscript()
            obj = self.visit(sub.primary())
            sl = sub.subscript_list()
            if sl and self._is_slice_subscript(sl):
                return self._build_slice(obj, sl)
            exprs = sl.expr() if hasattr(sl, 'expr') else []
            if isinstance(exprs, list) and exprs:
                idx = self.visit(exprs[0])
            elif exprs:
                idx = self.visit(exprs)
            else:
                idx = HirLiteral(value=0, kind='int')
            return HirSubscript(obj=obj, index=idx)
        if hasattr(target, 'attr_access') and target.attr_access():
            attr = target.attr_access()
            if attr.SELF():
                obj_name = 'self'
            else:
                names = attr.NAME()
                obj_name = names.getText() if hasattr(names, 'getText') else (names[0].getText() if isinstance(names, list) else '?')
            field_token = attr.NAME()
            if isinstance(field_token, list):
                field_name = field_token[-1].getText() if len(field_token) > 0 else '?'
            else:
                field_name = field_token.getText() if field_token else '?'
            return HirAttr(obj=HirNameRef(name=obj_name), name=field_name)
        if hasattr(target, 'deref_expr') and target.deref_expr():
            # x() = expr → dereference assignment marker
            inner = target.deref_expr().primary()
            deref_target = self.visit(inner)
            return HirCall(callee=deref_target, args=[])
        if hasattr(target, 'NAME') and target.NAME():
            return HirNameRef(name=target.NAME().getText())
        raise NotImplementedError(f"unsupported assignment target: {target.getText()}")

    # ============================================================
    # Literals
    # ============================================================

    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        if ctx.INTEGER():
            text = ctx.INTEGER().getText()
            base = 10
            if text.startswith('0x') or text.startswith('0X'):
                base = 16; text = text[2:]
            elif text.startswith('0b') or text.startswith('0B'):
                base = 2; text = text[2:]
            elif text.startswith('0o') or text.startswith('0O'):
                base = 8; text = text[2:]
            return HirLiteral(value=int(text, base), kind='int')
        if ctx.FLOAT():
            return HirLiteral(value=float(ctx.FLOAT().getText()), kind='float')
        if ctx.STRING():
            s = ctx.STRING().getText()
            if s.startswith('"""') or s.startswith("'''"):
                s = s[3:-3]
            else:
                s = s[1:-1]
            s = bytes(s, 'utf-8').decode('unicode_escape')
            return HirLiteral(value=s, kind='str')
        if ctx.getText() == 'True':
            return HirLiteral(value=True, kind='bool')
        if ctx.getText() == 'False':
            return HirLiteral(value=False, kind='bool')
        if ctx.getText() == 'None':
            return HirLiteral(value=None, kind='none')
        return HirLiteral(value=0, kind='int')

    def visitList_literal(self, ctx: CyParser.List_literalContext) -> HirListLiteral:
        elements = [self.visit(e) for e in self._expr_list(ctx)]
        return HirListLiteral(elements=elements)

    def visitTuple_literal(self, ctx: CyParser.Tuple_literalContext) -> HirTupleLiteral:
        elements = [self.visit(e) for e in self._expr_list(ctx)]
        return HirTupleLiteral(elements=elements)

    # ============================================================
    # Types
    # ============================================================

    def _visit_type(self, ctx) -> HirType:
        """Visit a type_expr or type_term context and return HirType."""
        if ctx is None:
            return HirUnresolvedType(name="?")
        
        # type_expr: type_term ('|' type_term)*
        if hasattr(ctx, 'type_term'):
            tt = ctx.type_term()
            if isinstance(tt, list) and len(tt) > 1:
                # Union type: A | B | C (constraint context)
                members = [self._visit_type_term(t) for t in tt]
                return HirUnionType(members=members)
            elif isinstance(tt, list):
                return self._visit_type_term(tt[0])
            else:
                return self._visit_type_term(tt)
        
        return self._visit_type_term(ctx)
    
    def _visit_type_term(self, ctx) -> HirType:
        """Visit a single type_term."""
        if ctx is None:
            return HirUnresolvedType(name="?")
        
        text = ctx.getText()
        type_exprs = ctx.type_expr() if hasattr(ctx, 'type_expr') else []
        if type_exprs and not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        
        # Labeled alternatives: check which one matches
        if text.startswith('ref['):
            inner = self._visit_type(type_exprs[0])
            return HirRefType(inner=inner)
        if text.startswith('cref['):
            inner = self._visit_type(type_exprs[0])
            return HirCrefType(inner=inner)
        if text == 'uref':
            return HirUrefType()
        if text.startswith('vref['):
            inner = self._visit_type(type_exprs[0])
            return HirVrefType(inner=inner)
        if text.startswith('list['):
            return HirListType(inner=self._visit_type(type_exprs[0]))
        if text.startswith('dict['):
            return HirDictType(key=self._visit_type(type_exprs[0]), value=self._visit_type(type_exprs[1]))
        if text.startswith('set['):
            return HirSetType(inner=self._visit_type(type_exprs[0]))
        if text.startswith('tuple['):
            return HirTupleType(elements=[self._visit_type(t) for t in type_exprs])
        if text.startswith('array['):
            size = '...'
            exprs = ctx.expr() if hasattr(ctx, 'expr') else []
            if exprs and not isinstance(exprs, list):
                exprs = [exprs]
            if exprs:
                size = self.visit(exprs[0])
            return HirArrayType(inner=self._visit_type(type_exprs[0]), size=size)
        if text.startswith('variant['):
            return HirVariantType(members=[self._visit_type(t) for t in type_exprs])
        if text.startswith('const['):
            inner = self._visit_type(type_exprs[0])
            return HirConstType(inner=inner)
        if text.startswith('optional['):
            members = [self._visit_type(t) for t in type_exprs]
            members.append(HirPrimitiveType(kind=PrimitiveKind.NONETYPE))
            return HirVariantType(members=members)
        
        # SimpleType or NamedType: check type_primary
        if hasattr(ctx, 'type_primary') and ctx.type_primary():
            tp = ctx.type_primary()
            name = tp.getText()
            primitives = {
                'int8': PrimitiveKind.INT8, 'int16': PrimitiveKind.INT16,
                'int32': PrimitiveKind.INT32, 'int64': PrimitiveKind.INT64,
                'uint8': PrimitiveKind.UINT8, 'uint16': PrimitiveKind.UINT16,
                'uint32': PrimitiveKind.UINT32, 'uint64': PrimitiveKind.UINT64,
                'float32': PrimitiveKind.FLOAT32, 'float64': PrimitiveKind.FLOAT64,
                'bool': PrimitiveKind.BOOL, 'str': PrimitiveKind.STR,
                'None': PrimitiveKind.NONETYPE, 'NoneType': PrimitiveKind.NONETYPE,
            }
            if name in primitives:
                return HirPrimitiveType(kind=primitives[name])
            return HirUnresolvedType(name=name)
        
        # Fallback: try text-based matching
        primitives = {
            'int8': PrimitiveKind.INT8, 'int16': PrimitiveKind.INT16,
            'int32': PrimitiveKind.INT32, 'int64': PrimitiveKind.INT64,
            'uint8': PrimitiveKind.UINT8, 'uint16': PrimitiveKind.UINT16,
            'uint32': PrimitiveKind.UINT32, 'uint64': PrimitiveKind.UINT64,
            'float32': PrimitiveKind.FLOAT32, 'float64': PrimitiveKind.FLOAT64,
            'bool': PrimitiveKind.BOOL, 'str': PrimitiveKind.STR,
            'None': PrimitiveKind.NONETYPE, 'NoneType': PrimitiveKind.NONETYPE,
        }
        if text in primitives:
            return HirPrimitiveType(kind=primitives[text])
        
        return HirUnresolvedType(name=text)

    # ============================================================
    # Classes
    # ============================================================

    def visitClass_def(self, ctx: CyParser.Class_defContext) -> HirClass:
        name = self._name_text(ctx, 0)
        generics = []
        if ctx.generic_params():
            generics = self._visit_generic_params(ctx.generic_params())
        base = None
        if ctx.type_expr():
            base = self._visit_type(ctx.type_expr())
        body = self._visit_block(ctx.block())
        return HirClass(name=name, generic_params=generics, base_type=base, members=body)
