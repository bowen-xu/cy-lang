"""
HIR Builder: transforms ANTLR parse tree into HIR nodes.

Uses the ANTLR-generated visitor to walk the parse tree and
build corresponding HIR nodes. At this stage, types may be
unresolved (HirUnresolvedType).
"""

from cyc.grammar.antlr.CyParser import CyParser
from cyc.grammar.antlr.CyVisitor import CyVisitor as CyVisitorBase
from cyc.hir.builder_expressions import ExpressionBuilderMixin
from cyc.hir.builder_statements import StatementBuilderMixin
from cyc.hir.builder_types import TypeBuilderMixin
from cyc.hir.decorators import decorators_mark_interface, decorators_strip_implicit_self
from cyc.hir.nodes import (
    HirModule, HirImport, HirFunction, HirClass, HirParam,
    HirType, HirUnresolvedType,
    HirStatement,
    HirVarDecl,
    HirTypeAlias,
    HirPrimitiveType,
    HirTupleType,
    HirGenericParam,
    HirDecorator,
    HirAssociatedTypeDecl,
    HirProtocol,
    HirProtocolMethod,
    PrimitiveKind,
)


class HirBuilder(ExpressionBuilderMixin, StatementBuilderMixin, TypeBuilderMixin, CyVisitorBase):
    """Visit parse tree and build HIR."""

    def __init__(self, module_name: str = "main"):
        self.module_name = module_name
        self._lambda_counter = 0
        safe_module = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in module_name)
        self._lambda_prefix = f"__lambda_{safe_module}"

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
        top_level_body = []
        for stmt in ctx.top_level_stmt():
            node = self.visit(stmt)
            if node is not None:
                if isinstance(node, HirImport):
                    if seen_main or top_level_body:
                        raise ValueError("Module declarations cannot appear after main")
                    module.imports.append(node)
                    module.body.append(node)
                elif isinstance(node, HirStatement) and not isinstance(node, (HirVarDecl, HirTypeAlias)):
                    if seen_main:
                        raise ValueError("Top-level executable statements cannot appear with main")
                    top_level_body.append(node)
                else:
                    is_main = isinstance(node, HirFunction) and node.name == "main"
                    if top_level_body:
                        raise ValueError("Module declarations cannot appear after top-level executable statements")
                    if is_main:
                        if seen_main:
                            raise ValueError("Module can define main only once")
                        seen_main = True
                    elif seen_main:
                        raise ValueError("Module declarations cannot appear after main")
                    module.declarations.append(node)
                    module.body.append(node)
        if top_level_body:
            main = HirFunction(
                name="main",
                return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
                body=top_level_body,
            )
            main._synthetic_top_level_main = True
            module.declarations.append(main)
            module.body.append(main)
        return module

    # ============================================================
    # Top-level statements
    # ============================================================

    def visitTop_level_stmt(self, ctx: CyParser.Top_level_stmtContext):
        return self.visitChildren(ctx)

    def visitDecorated_top_level_stmt(self, ctx: CyParser.Decorated_top_level_stmtContext):
        decorator_calls = self._decorator_calls(ctx)
        decorators = [d.name for d in decorator_calls]
        target = ctx.decorated_top_level_target()
        if target.IMPORT() is not None or target.FROM() is not None:
            return self._visit_import_like(target, decorators, decorator_calls)
        if target.DEF() is not None:
            return self._visit_function_like(target, decorators, decorator_calls)
        return None

    def visitImport_stmt(self, ctx: CyParser.Import_stmtContext) -> HirImport:
        return self._visit_import_like(ctx, [], [])

    def visitTop_level_var_decl(self, ctx):
        name = ctx.NAME().getText()
        type_ann = self._visit_type(ctx.type_expr()) if ctx.type_expr() else None
        init = self.visit(ctx.expr()) if ctx.expr() else None
        if init is None and type_ann is not None and ctx.LPAREN() is not None:
            init = self._build_typed_direct_init(type_ann, ctx.arglist())
        return self._build_var_decl(name, type_ann, init)

    def visitTop_level_type_alias_decl(self, ctx):
        name = ctx.NAME().getText()
        return HirTypeAlias(name=name, target_type=self._visit_type(ctx.type_alias_type_expr()))

    def _decorator_names(self, ctx) -> list[str]:
        return [d.name for d in self._decorator_calls(ctx)]

    def _decorator_calls(self, ctx) -> list[HirDecorator]:
        decorators = []
        if hasattr(ctx, "decorator"):
            for d in ctx.decorator():
                arglist_ctx = d.arglist()
                arglist = self._visit_arglist(arglist_ctx) if arglist_ctx is not None else None
                called = d.LPAREN() is not None
                if arglist is not None:
                    self._reject_kw_unpack(arglist, "decorator")
                    args, kwargs = arglist
                else:
                    args, kwargs = [], {}
                decorators.append(HirDecorator(d.decorator_name().getText(), args, kwargs, called=called))
        return decorators

    def _visit_import_like(self, ctx, decorators: list[str], decorator_calls: list[HirDecorator]) -> HirImport:
        module_path = ctx.dotted_name().getText()
        # import math (no from)
        if ctx.FROM() is None:
            names_raw = ctx.NAME() if hasattr(ctx, 'NAME') else None
            alias = names_raw[1].getText() if isinstance(names_raw, list) and len(names_raw) > 1 else None
            return HirImport(
                module=module_path,
                names=[(module_path, alias)],
                is_namespace_import=True,
                decorators=decorators,
                decorator_calls=decorator_calls,
            )
        # from math import x, y or from math import *
        items_ctx = ctx.import_items()
        if items_ctx and hasattr(items_ctx, 'getText') and items_ctx.getText() == '*':
            return HirImport(
                module=module_path,
                is_wildcard=True,
                decorators=decorators,
                decorator_calls=decorator_calls,
            )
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
        return HirImport(
            module=module_path,
            names=names,
            decorators=decorators,
            decorator_calls=decorator_calls,
        )

    # ============================================================
    # Functions
    # ============================================================

    def visitFunc_def(self, ctx: CyParser.Func_defContext) -> HirFunction:
        decorator_calls = self._decorator_calls(ctx)
        return self._visit_function_like(ctx, [d.name for d in decorator_calls], decorator_calls)

    def _visit_params(self, ctx) -> list[HirParam]:
        params = []
        if ctx:
            for child in ctx.getChildren():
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
        return params

    def _visit_function_like(
        self,
        ctx,
        decorators: list[str],
        decorator_calls: list[HirDecorator] | None = None,
    ) -> HirFunction:
        name = self._name_text(ctx, 0)

        generics = []
        gp = ctx.generic_params()
        if gp:
            generics = self._visit_generic_params(gp)
        
        params = self._visit_params(ctx.params())
        
        if decorators_strip_implicit_self(decorator_calls or []) and params and params[0].name == 'self':
            params = params[1:]
        
        ret_type = None
        rt = ctx.return_type()
        if rt:
            ret_type = self._visit_return_type(rt)
        
        block_ctx = ctx.block()
        is_ellipsis_body = block_ctx is None
        is_interface_abi = decorators_mark_interface(decorator_calls or [])
        body = self._visit_block(block_ctx) if block_ctx is not None else []
        
        return HirFunction(
            name=name,
            generic_params=generics,
            params=params,
            return_type=ret_type,
            body=body,
            is_template=len(generics) > 0,
            decorators=decorators,
            decorator_calls=decorator_calls or [],
            is_ellipsis_body=is_ellipsis_body,
            is_interface_abi=is_interface_abi,
        )

    def _visit_generic_params(self, ctx) -> list[HirGenericParam]:
        result = []
        for gc in ctx.generic_param():
            name = gc.NAME().getText()
            constraint = None
            default = None
            types = gc.type_expr() if hasattr(gc, 'type_expr') else []
            if isinstance(types, list):
                marker = gc.getChild(1).getText() if gc.getChildCount() > 1 else None
                if marker == ":" and len(types) >= 1:
                    constraint = self._visit_type(types[0])
                if marker == ":" and len(types) >= 2:
                    default = self._visit_type(types[1])
                elif marker == "=" and len(types) >= 1:
                    default = self._visit_type(types[0])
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
    # Classes
    # ============================================================

    def visitProtocol_def(self, ctx) -> HirProtocol:
        name = self._name_text(ctx, 0)
        generics = self._visit_generic_params(ctx.generic_params()) if ctx.generic_params() else []
        base_types = ctx.type_expr()
        if base_types and not isinstance(base_types, list):
            base_types = [base_types]
        parsed_bases = [self._visit_type(t) for t in base_types] if base_types else []
        associated_types = []
        methods = []
        for member in ctx.protocol_block().protocol_member():
            associated_type = self._visit_associated_type_member(member)
            if associated_type is not None:
                associated_types.append(associated_type)
            else:
                methods.append(self._visit_protocol_member(member))
        return HirProtocol(
            name=name,
            generic_params=generics,
            base_types=parsed_bases,
            associated_types=associated_types,
            methods=methods,
        )

    def _visit_associated_type_member(self, ctx) -> HirAssociatedTypeDecl | None:
        decl_ctx = ctx.associated_type_decl() if hasattr(ctx, "associated_type_decl") else ctx
        if decl_ctx is None:
            return None
        type_expr = decl_ctx.type_expr()
        return HirAssociatedTypeDecl(
            name=decl_ctx.NAME().getText(),
            type_annotation=self._visit_type(type_expr) if type_expr else None,
        )

    def _visit_protocol_member(self, ctx) -> HirProtocolMethod:
        name = self._name_text(ctx, 0)
        generics = self._visit_generic_params(ctx.generic_params()) if ctx.generic_params() else []
        ret_type = self._visit_return_type(ctx.return_type()) if ctx.return_type() else None
        body = self._visit_block(ctx.block()) if ctx.block() else []
        return HirProtocolMethod(
            name=name,
            generic_params=generics,
            params=self._visit_params(ctx.params()),
            return_type=ret_type,
            body=body,
        )

    def visitClass_def(self, ctx: CyParser.Class_defContext) -> HirClass:
        name = self._name_text(ctx, 0)
        decorator_calls = self._decorator_calls(ctx)
        decorators = [d.name for d in decorator_calls]
        generics = []
        if ctx.generic_params():
            generics = self._visit_generic_params(ctx.generic_params())
        base_types = []
        base_types = ctx.type_expr()
        if base_types and not isinstance(base_types, list):
            base_types = [base_types]
        parsed_bases = [self._visit_type(t) for t in base_types] if base_types else []
        body = self._visit_class_block(ctx.class_block())
        return HirClass(
            name=name,
            generic_params=generics,
            base_type=parsed_bases[0] if parsed_bases else None,
            base_types=parsed_bases,
            members=body,
            decorators=decorators,
            decorator_calls=decorator_calls,
        )

    def _visit_class_block(self, ctx) -> list:
        if not ctx:
            return []
        members = []
        for child in ctx.getChildren():
            if type(child).__name__ != "Class_memberContext":
                continue
            associated_type = self._visit_associated_type_member(child)
            if associated_type is not None:
                members.append(associated_type)
                continue
            stmt = child.stmt()
            if stmt is not None:
                members.append(self.visit(stmt))
        return [member for member in members if member is not None]
