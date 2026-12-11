"""
HIR Builder: transforms ANTLR parse tree into HIR nodes.

Uses the ANTLR-generated visitor to walk the parse tree and
build corresponding HIR nodes. At this stage, types may be
unresolved (HirUnresolvedType).

Reading guide: read ``cyc.hir.nodes`` first, then use this visitor to map CST
rules from ``Cy.g4`` into HIR declarations/expressions. Semantic meaning is
completed later by ``NameResolver`` and ``TypeInferrer``.
"""

from typing import TYPE_CHECKING, Protocol, cast, override

from antlr4 import ParserRuleContext
from antlr4.tree.Tree import TerminalNode

from cyc.grammar.antlr.CyParser import CyParser
from cyc.grammar.antlr.CyVisitor import CyVisitor as CyVisitorBase
from cyc.hir.builder_expressions import ExpressionBuilderMixin
from cyc.hir.builder_statements import StatementBuilderMixin
from cyc.hir.builder_types import TypeBuilderMixin
from cyc.hir.decorators import decorators_mark_interface, decorators_strip_implicit_self
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirDecorator,
    HirExpression,
    HirFunction,
    HirGenericParam,
    HirImport,
    HirModule,
    HirNode,
    HirParam,
    HirPrimitiveType,
    HirStatement,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
)

if TYPE_CHECKING:

    class _CyVisitorBase:
        """Minimal static visitor surface to prevent generated visitor None stubs from polluting the builder."""

        def visit(self, _tree: ParserRuleContext) -> HirNode | None:
            """Visit a single CST node."""

            ...

        def visitChildren(self, _node: ParserRuleContext) -> HirNode | None:
            """Visit the direct children of a CST node."""

            ...

else:
    _CyVisitorBase = CyVisitorBase

__all__: list[str] = ["HirBuilder"]


class _NameContext(Protocol):
    """Declare an ANTLR context that provides a NAME token."""

    def NAME(self) -> TerminalNode | list[TerminalNode] | None:
        """Return the name token of the current rule."""

        ...


class _ExpressionContext(Protocol):
    """Declare an ANTLR context that provides an expression subrule."""

    def expr(self) -> ParserRuleContext | list[ParserRuleContext] | None:
        """Return the expression child node of the current rule."""

        ...


class _BlockContext(Protocol):
    """Declare an ANTLR context that provides a block subrule."""

    def block(self) -> ParserRuleContext | list[ParserRuleContext] | None:
        """Return the block child node of the current rule."""

        ...


class _DecoratorContext(Protocol):
    """Declare an ANTLR context that provides a decorator subrule."""

    def decorator(self) -> list[CyParser.DecoratorContext]:
        """Return the decorator child node of the current rule."""

        ...


class _TextNode(Protocol):
    """Declare text-reading capability for an ANTLR token/tree node."""

    def getText(self) -> str:
        """Return the source text corresponding to the node."""

        ...


def _text(node: object) -> str:
    """Read ANTLR node text, isolating the incomplete type surface of generated stubs."""

    return cast(_TextNode, node).getText()


class HirBuilder(
    ExpressionBuilderMixin, StatementBuilderMixin, TypeBuilderMixin, _CyVisitorBase
):
    """Visit parse tree and build HIR.

    Most expression/type/statement details live in the mixins. This class owns
    module-level structure, top-level declaration ordering, imports, decorators,
    and synthetic ``main`` creation for top-level executable statements.
    """

    module_name: str
    _lambda_counter: int
    _lambda_prefix: str

    def __init__(self, module_name: str = "main") -> None:
        self.module_name = module_name
        self._lambda_counter = 0
        self._lambdas: list[HirFunction] = []
        safe_module = "".join(
            ch if ch.isalnum() or ch == "_" else "_" for ch in module_name
        )
        self._lambda_prefix = f"__lambda_{safe_module}"

    @property
    def lambda_functions(self) -> tuple[HirFunction, ...]:
        """Return the lambda helper functions generated during construction."""

        return tuple(self._lambdas)

    @override
    def visit(self, tree: ParserRuleContext) -> HirNode | None:
        """Visit a CST node and automatically populate the source span if the returned HIR node lacks location info."""

        node = super().visit(tree)
        if isinstance(node, HirNode):
            return attach_span_from_context(node, tree)
        return node

    # ============================================================
    # Helpers — ANTLR4 Python3 v4.13+ uses list-returning getters
    # ============================================================

    def _name(self, ctx: ParserRuleContext, index: int = 0) -> TerminalNode | None:
        """Get NAME at index from context. Returns None if out of range."""
        try:
            names = cast(_NameContext, cast(object, ctx)).NAME()
        except AttributeError:
            return None
        if isinstance(names, list):
            return names[index] if index < len(names) else None
        return names if index == 0 else None

    def _name_text(self, ctx: ParserRuleContext, index: int = 0) -> str:
        token = self._name(ctx, index)
        return _text(token) if token else "?"

    @override
    def _names(self, ctx: ParserRuleContext) -> list[TerminalNode]:
        """Get all NAME tokens."""
        try:
            result = cast(_NameContext, cast(object, ctx)).NAME()
        except AttributeError:
            return []
        return result if isinstance(result, list) else []

    @override
    def _expr_list(self, ctx: ParserRuleContext) -> list[ParserRuleContext]:
        """Get list of expr() contexts."""
        try:
            result = cast(_ExpressionContext, cast(object, ctx)).expr()
        except AttributeError:
            return []
        return result if isinstance(result, list) else []

    def _expr(self, ctx: ParserRuleContext, index: int = 0) -> ParserRuleContext | None:
        """Get expr at index."""
        exprs = self._expr_list(ctx)
        return exprs[index] if index < len(exprs) else None

    def _block_list(self, ctx: ParserRuleContext) -> list[ParserRuleContext]:
        """Get list of block() contexts."""
        try:
            result = cast(_BlockContext, cast(object, ctx)).block()
        except AttributeError:
            return []
        return result if isinstance(result, list) else []

    def _block(
        self, ctx: ParserRuleContext, index: int = 0
    ) -> ParserRuleContext | None:
        blocks = self._block_list(ctx)
        return blocks[index] if index < len(blocks) else None

    # ============================================================
    # Module
    # ============================================================

    def visitModule(self, ctx: CyParser.ModuleContext) -> HirModule:
        """Convert a module CST into top-level HIR declarations and a synthesized entry function."""

        # Top-level executable statements are normalized into a synthetic main.
        # That keeps later phases focused on functions, not raw module bodies.
        module = attach_span_from_context(HirModule(name=self.module_name), ctx)
        seen_main = False
        top_level_body: list[HirStatement] = []
        top_level_stmts = cast(
            list[CyParser.Top_level_stmtContext], cast(object, ctx.top_level_stmt())
        )
        for stmt in top_level_stmts:
            node = self.visit(stmt)
            if node is not None:
                if isinstance(node, HirImport):
                    if seen_main or top_level_body:
                        raise ValueError("Module declarations cannot appear after main")
                    module.imports.append(node)
                    module.body.append(node)
                elif isinstance(node, HirStatement) and not isinstance(
                    node, (HirVarDecl, HirTypeAlias)
                ):
                    if seen_main:
                        raise ValueError(
                            "Top-level executable statements cannot appear with main"
                        )
                    top_level_body.append(node)
                else:
                    is_main = isinstance(node, HirFunction) and node.name == "main"
                    if top_level_body:
                        raise ValueError(
                            "Module declarations cannot appear after top-level executable "
                            + "statements"
                        )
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
            main.is_synthetic_top_level_main = True
            module.declarations.append(main)
            module.body.append(main)
        return module

    # ============================================================
    # Top-level statements
    # ============================================================

    def visitTop_level_stmt(
        self,
        ctx: CyParser.Top_level_stmtContext,
    ) -> HirNode | None:
        """Dispatch a top-level declaration or executable statement."""

        return self.visitChildren(ctx)

    def visitDecorated_top_level_stmt(
        self, ctx: CyParser.Decorated_top_level_stmtContext
    ) -> HirNode | None:
        """Construct a decorated top-level import or function declaration."""

        decorator_calls = self._decorator_calls(ctx)
        decorators = [d.name for d in decorator_calls]
        target = ctx.decorated_top_level_target()
        if target is None:
            return None
        if target.IMPORT() is not None or target.FROM() is not None:
            return self._visit_import_like(target, decorators, decorator_calls)
        if target.DEF() is not None:
            return self._visit_function_like(target, decorators, decorator_calls)
        return None

    def visitImport_stmt(self, ctx: CyParser.Import_stmtContext) -> HirImport:
        """Construct an undecorated import declaration."""

        return self._visit_import_like(ctx, [], [])

    def visitTop_level_var_decl(
        self,
        ctx: CyParser.Top_level_var_declContext,
    ) -> HirVarDecl:
        """Construct a module top-level variable declaration."""

        name = _text(ctx.NAME())
        type_ann = self._visit_type(ctx.type_expr()) if ctx.type_expr() else None
        init_ctx = ctx.expr()
        init = (
            cast(HirExpression, self.visit(init_ctx))
            if init_ctx is not None
            else None
        )
        if init is None and type_ann is not None and ctx.LPAREN() is not None:
            init = self._build_typed_direct_init(type_ann, ctx.arglist())
        decl = self._build_var_decl(name, type_ann, init)
        _ = attach_name_span_from_terminal(decl, ctx.NAME())
        return attach_span_from_context(decl, ctx)

    def visitTop_level_type_alias_decl(
        self,
        ctx: CyParser.Top_level_type_alias_declContext,
    ) -> HirTypeAlias:
        """Construct a module top-level type alias declaration."""

        name = _text(ctx.NAME())
        alias = HirTypeAlias(
            name=name, target_type=self._visit_type(ctx.type_alias_type_expr())
        )
        _ = attach_name_span_from_terminal(alias, ctx.NAME())
        return attach_span_from_context(alias, ctx)

    def _decorator_names(self, ctx: ParserRuleContext) -> list[str]:
        return [d.name for d in self._decorator_calls(ctx)]

    def _decorator_calls(self, ctx: ParserRuleContext) -> list[HirDecorator]:
        decorators: list[HirDecorator] = []
        try:
            decorator_contexts = cast(
                _DecoratorContext, cast(object, ctx)
            ).decorator()
        except AttributeError:
            decorator_contexts = []
        for d in decorator_contexts:
            arglist_ctx = d.arglist()
            arglist = (
                self._visit_arglist(arglist_ctx) if arglist_ctx is not None else None
            )
            called = d.LPAREN() is not None
            if arglist is not None:
                self._reject_kw_unpack(arglist, "decorator")
                args, kwargs = arglist.args, arglist.kwargs
            else:
                args, kwargs = [], {}
            dec_node = HirDecorator(_text(d.decorator_name()), args, kwargs, called=called)
            decorators.append(attach_span_from_context(dec_node, d))
        return decorators

    def _visit_import_like(
        self,
        ctx: CyParser.Import_stmtContext | CyParser.Decorated_top_level_targetContext,
        decorators: list[str],
        decorator_calls: list[HirDecorator],
    ) -> HirImport:
        module_path = _text(ctx.dotted_name())
        # import math (no from)
        if ctx.FROM() is None:
            names_raw = cast(_NameContext, ctx).NAME() if ctx.AS() else None
            if isinstance(names_raw, list):
                alias = _text(names_raw[-1]) if names_raw else None
            else:
                alias = _text(names_raw) if names_raw is not None else None
            return HirImport(
                module=module_path,
                names=[(module_path, alias)],
                is_namespace_import=True,
                decorators=decorators,
                decorator_calls=decorator_calls,
            )
        # from math import x, y or from math import *
        items_ctx = ctx.import_items()
        if items_ctx and _text(items_ctx) == "*":
            return HirImport(
                module=module_path,
                is_wildcard=True,
                decorators=decorators,
                decorator_calls=decorator_calls,
            )
        names: list[tuple[str, str | None]] = []
        if items_ctx:
            children = list(items_ctx.getChildren())
            index = 0
            while index < len(children):
                child = children[index]
                text = _text(child)
                if text == ",":
                    index += 1
                    continue
                name = text
                alias = None
                if index + 2 < len(children) and _text(children[index + 1]) == "as":
                    alias = _text(children[index + 2])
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

    @override
    def visitFunc_def(self, ctx: CyParser.Func_defContext) -> HirFunction:
        """Construct a function declaration with its decorators, generics, and parameters."""

        decorator_calls = self._decorator_calls(ctx)
        return self._visit_function_like(
            ctx, [d.name for d in decorator_calls], decorator_calls
        )

    def _visit_params(self, ctx: CyParser.ParamsContext | None) -> list[HirParam]:
        params: list[HirParam] = []
        if ctx:
            for child in ctx.getChildren():
                ctype = type(child).__name__
                if ctype == "ParamContext":
                    params.append(
                        self._visit_param(cast(CyParser.ParamContext, cast(object, child)))
                    )
                elif ctype == "Pos_restContext":
                    rest = cast(CyParser.Pos_restContext, cast(object, child))
                    rest_name = _text(rest.NAME())
                    type_ann = (
                        self._visit_type(rest.type_expr())
                        if rest.type_expr()
                        else None
                    )
                    rest_param = HirParam(
                        name=rest_name, type_annotation=type_ann, is_args=True
                    )
                    _ = attach_name_span_from_terminal(rest_param, rest.NAME())
                    params.append(attach_span_from_context(rest_param, rest))
                elif ctype == "Kw_restContext":
                    rest = cast(CyParser.Kw_restContext, cast(object, child))
                    rest_name = _text(rest.NAME())
                    type_ann = (
                        self._visit_type(rest.type_expr())
                        if rest.type_expr()
                        else None
                    )
                    rest_param = HirParam(
                        name=rest_name, type_annotation=type_ann, is_kwargs=True
                    )
                    _ = attach_name_span_from_terminal(rest_param, rest.NAME())
                    params.append(attach_span_from_context(rest_param, rest))
        return params

    def _visit_function_like(
        self,
        ctx: CyParser.Func_defContext | CyParser.Decorated_top_level_targetContext,
        decorators: list[str],
        decorator_calls: list[HirDecorator] | None = None,
    ) -> HirFunction:
        name = self._name_text(ctx, 0)

        generics: list[HirGenericParam] = []
        gp = ctx.generic_params()
        if gp:
            generics = self._visit_generic_params(gp)

        params = self._visit_params(ctx.params())

        if (
            decorators_strip_implicit_self(decorator_calls or [])
            and params
            and params[0].name == "self"
        ):
            params = params[1:]

        ret_type = None
        rt = ctx.return_type()
        if rt:
            ret_type = self._visit_return_type(rt)

        block_ctx = ctx.block()
        is_ellipsis_body = block_ctx is None
        is_interface_abi = decorators_mark_interface(decorator_calls or [])
        body = self._visit_block(block_ctx) if block_ctx is not None else []

        func = HirFunction(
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
        _ = attach_name_span_from_terminal(func, self._name(ctx, 0))
        return attach_span_from_context(func, ctx)

    def _visit_generic_params(
        self, ctx: CyParser.Generic_paramsContext
    ) -> list[HirGenericParam]:
        result: list[HirGenericParam] = []
        generic_params = cast(
            list[CyParser.Generic_paramContext], cast(object, ctx.generic_param())
        )
        for gc in generic_params:
            name = _text(gc.NAME())
            constraint = None
            default = None
            types = cast(
                CyParser.Type_exprContext | list[CyParser.Type_exprContext] | None,
                gc.type_expr(),
            )
            if isinstance(types, list):
                marker = _text(gc.getChild(1)) if gc.getChildCount() > 1 else None
                if marker == ":" and len(types) >= 1:
                    constraint = self._visit_type(types[0])
                if marker == ":" and len(types) >= 2:
                    default = self._visit_type(types[1])
                elif marker == "=" and len(types) >= 1:
                    default = self._visit_type(types[0])
            gparam = HirGenericParam(name=name, constraint=constraint, default=default)
            _ = attach_name_span_from_terminal(gparam, gc.NAME())
            result.append(attach_span_from_context(gparam, gc))
        return result

    def _visit_param(self, ctx: CyParser.ParamContext) -> HirParam:
        name = _text(ctx.NAME()) if ctx.NAME() else "self"
        type_ann = None
        default = None
        if ctx.type_expr():
            type_ann = self._visit_type(ctx.type_expr())
        if ctx.expr():
            expr_ctx = ctx.expr()
            if expr_ctx is not None:
                default = cast(HirExpression, self.visit(expr_ctx))
        param = HirParam(name=name, type_annotation=type_ann, default=default)
        name_token: object | None = ctx.NAME() if ctx.NAME() else ctx.SELF()
        _ = attach_name_span_from_terminal(param, name_token)
        return attach_span_from_context(param, ctx)

    def _visit_return_type(self, ctx: CyParser.Return_typeContext) -> HirType:
        types = cast(
            CyParser.Type_exprContext | list[CyParser.Type_exprContext] | None,
            ctx.type_expr(),
        )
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

    def _visit_associated_type_member(
        self, ctx: CyParser.Class_memberContext
    ) -> HirAssociatedTypeDecl | None:
        decl_ctx = ctx.associated_type_decl()
        if decl_ctx is None:
            return None
        type_expr = decl_ctx.type_expr()
        assoc = HirAssociatedTypeDecl(
            name=_text(decl_ctx.NAME()),
            type_annotation=self._visit_type(type_expr) if type_expr else None,
        )
        _ = attach_name_span_from_terminal(assoc, decl_ctx.NAME())
        return attach_span_from_context(assoc, decl_ctx)

    def visitClass_def(self, ctx: CyParser.Class_defContext) -> HirClass:
        """Construct a class declaration with its base types and member list."""

        name = self._name_text(ctx, 0)
        decorator_calls = self._decorator_calls(ctx)
        decorators = [d.name for d in decorator_calls]
        generics: list[HirGenericParam] = []
        generic_ctx = ctx.generic_params()
        if generic_ctx is not None:
            generics = self._visit_generic_params(generic_ctx)
        base_types = cast(
            CyParser.Type_exprContext | list[CyParser.Type_exprContext] | None,
            ctx.type_expr(),
        )
        if base_types and not isinstance(base_types, list):
            base_types = [base_types]
        parsed_bases = [self._visit_type(t) for t in base_types] if base_types else []
        body = self._visit_class_block(ctx.class_block())
        cls_node = HirClass(
            name=name,
            generic_params=generics,
            base_type=parsed_bases[0] if parsed_bases else None,
            base_types=parsed_bases,
            members=body,
            decorators=decorators,
            decorator_calls=decorator_calls,
        )
        _ = attach_name_span_from_terminal(cls_node, self._name(ctx, 0))
        return attach_span_from_context(cls_node, ctx)

    def _visit_class_block(
        self, ctx: CyParser.Class_blockContext | None
    ) -> list[HirNode]:
        if not ctx:
            return []
        members: list[HirNode] = []
        for child in ctx.getChildren():
            if type(child).__name__ != "Class_memberContext":
                continue
            member = cast(CyParser.Class_memberContext, cast(object, child))
            associated_type = self._visit_associated_type_member(member)
            if associated_type is not None:
                members.append(associated_type)
                continue
            stmt = member.stmt()
            if stmt is not None:
                node = self.visit(stmt)
                if node is not None:
                    members.append(node)
        return members
