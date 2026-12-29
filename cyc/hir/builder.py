"""HIR Builder: transforms ANTLR parse tree into HIR nodes.

Uses the ANTLR-generated visitor surface together with explicit heap-allocated
expression and statement work stacks so arbitrarily nested CSTs lower in O(1)
Python call-stack depth.
"""

from typing import TYPE_CHECKING, Protocol, cast, override

from antlr4 import ParserRuleContext
from antlr4.tree.Tree import TerminalNode

from cyc.grammar.antlr.CyParser import CyParser
from cyc.grammar.antlr.CyVisitor import CyVisitor as CyVisitorBase
from cyc.hir.builder_expression_unwrap import (
    expr_contexts,
    many_contexts,
    node_text,
)
from cyc.hir.builder_expressions import ExpressionBuilderMixin
from cyc.hir.builder_statement_stack import (
    StatementStackHost,
    evaluate_class_block,
    evaluate_class_def,
    evaluate_function_like,
)
from cyc.hir.builder_statements import StatementBuilderMixin
from cyc.hir.builder_types import TypeBuilderMixin
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirDecorator,
    HirFunction,
    HirGenericParam,
    HirImport,
    HirModule,
    HirNode,
    HirParam,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
)

if TYPE_CHECKING:

    class _CyVisitorBase:
        """Minimal static visitor surface isolating generated visitor None stubs."""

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
    def NAME(self) -> TerminalNode | list[TerminalNode] | None:
        """Return the NAME token(s) of the current rule."""

        ...


class _DecoratorContext(Protocol):
    def decorator(self) -> list[CyParser.DecoratorContext]:
        """Return decorator child contexts of the current rule."""

        ...


class HirBuilder(
    ExpressionBuilderMixin,
    StatementBuilderMixin,
    TypeBuilderMixin,
    _CyVisitorBase,
):
    """Visit an ANTLR parse tree and construct untyped HIR declarations."""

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

    def _statement_host(self) -> StatementStackHost:
        return cast(StatementStackHost, cast(object, self))

    @override
    def visit(self, tree: ParserRuleContext) -> HirNode | None:
        """Visit a CST node and populate source span if not already attached."""

        node = super().visit(tree)
        if isinstance(node, HirNode):
            return attach_span_from_context(node, tree)
        return node

    @override
    def name_token(self, ctx: ParserRuleContext, index: int = 0) -> TerminalNode | None:
        """Return the NAME terminal at `index` from `ctx`, or `None` if absent."""

        try:
            names = cast(_NameContext, cast(object, ctx)).NAME()
        except AttributeError:
            return None
        if isinstance(names, list):
            return names[index] if index < len(names) else None
        return names if index == 0 else None

    def _name(self, ctx: ParserRuleContext, index: int = 0) -> TerminalNode | None:
        return self.name_token(ctx, index)

    @override
    def name_tokens(self, ctx: ParserRuleContext) -> list[TerminalNode]:
        """Return all NAME terminals directly owned by `ctx`."""

        try:
            result = cast(_NameContext, cast(object, ctx)).NAME()
        except AttributeError:
            return []
        if result is None:
            return []
        return result if isinstance(result, list) else [result]

    @override
    def _names(self, ctx: ParserRuleContext) -> list[TerminalNode]:
        return self.name_tokens(ctx)

    @override
    def _expr_list(self, ctx: ParserRuleContext) -> list[ParserRuleContext]:
        return expr_contexts(ctx)

    def visitModule(self, ctx: CyParser.ModuleContext) -> HirModule:
        """Convert a module CST into top-level HIR declarations."""

        module = attach_span_from_context(HirModule(name=self.module_name), ctx)
        seen_main = False
        for stmt in many_contexts(ctx.top_level_stmt()):
            node = self.visit(stmt)
            if node is None:
                continue
            if isinstance(node, HirImport):
                if seen_main:
                    raise ValueError("Module declarations cannot appear after main")
                module.imports.append(node)
                module.body.append(node)
                continue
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

    def visitTop_level_stmt(
        self,
        ctx: CyParser.Top_level_stmtContext,
    ) -> HirNode | None:
        """Dispatch a top-level module declaration."""

        return self.visitChildren(ctx)

    def visitDecorated_top_level_stmt(
        self,
        ctx: CyParser.Decorated_top_level_stmtContext,
    ) -> HirNode | None:
        """Construct a decorated top-level import or function declaration."""

        decorator_calls = self.build_decorator_calls(ctx)
        decorators = [d.name for d in decorator_calls]
        target = ctx.decorated_top_level_target()
        if target is None:
            return None
        if target.IMPORT() is not None or target.FROM() is not None:
            return self._visit_import_like(target, decorators, decorator_calls)
        if target.DEF() is not None:
            return evaluate_function_like(
                self._statement_host(),
                target,
                decorators,
                decorator_calls,
            )
        return None

    def visitImport_stmt(self, ctx: CyParser.Import_stmtContext) -> HirImport:
        """Construct an undecorated import declaration."""

        return self._visit_import_like(ctx, [], [])

    def visitTop_level_var_decl(
        self,
        ctx: CyParser.Top_level_var_declContext,
    ) -> HirVarDecl:
        """Construct a module top-level variable declaration."""

        name = node_text(ctx.NAME())
        type_ann = (
            self._visit_type(ctx.type_expr()) if ctx.type_expr() is not None else None
        )
        init_ctx = ctx.expr()
        init = (
            self.eval_expression(init_ctx, "top-level initializer")
            if init_ctx is not None
            else None
        )
        decl = self._build_var_decl(name, type_ann, init)
        _ = attach_name_span_from_terminal(decl, ctx.NAME())
        return attach_span_from_context(decl, ctx)

    def visitTop_level_type_alias_decl(
        self,
        ctx: CyParser.Top_level_type_alias_declContext,
    ) -> HirTypeAlias:
        """Construct a module top-level type alias declaration."""

        alias = HirTypeAlias(
            name=node_text(ctx.NAME()),
            target_type=self._visit_type(ctx.type_alias_type_expr()),
        )
        _ = attach_name_span_from_terminal(alias, ctx.NAME())
        return attach_span_from_context(alias, ctx)

    @override
    def build_decorator_calls(self, ctx: ParserRuleContext) -> list[HirDecorator]:
        """Parse `@decorator` applications attached to a declaration CST."""

        decorators: list[HirDecorator] = []
        try:
            decorator_contexts = cast(_DecoratorContext, cast(object, ctx)).decorator()
        except AttributeError:
            decorator_contexts = []
        for dec_ctx in decorator_contexts:
            arglist_ctx = dec_ctx.arglist()
            arglist = (
                self._visit_arglist(arglist_ctx) if arglist_ctx is not None else None
            )
            called = dec_ctx.LPAREN() is not None
            if arglist is not None:
                self._reject_kw_unpack(arglist, "decorator")
                args, kwargs = arglist.args, arglist.kwargs
            else:
                args, kwargs = [], {}
            dec_node = HirDecorator(
                node_text(dec_ctx.decorator_name()),
                args,
                kwargs,
                called=called,
            )
            decorators.append(attach_span_from_context(dec_node, dec_ctx))
        return decorators

    def _visit_import_like(
        self,
        ctx: CyParser.Import_stmtContext | CyParser.Decorated_top_level_targetContext,
        decorators: list[str],
        decorator_calls: list[HirDecorator],
    ) -> HirImport:
        module_path = node_text(ctx.dotted_name())
        if ctx.FROM() is None:
            names_raw = (
                cast(_NameContext, ctx).NAME() if ctx.AS() is not None else None
            )
            if isinstance(names_raw, list):
                alias = node_text(names_raw[-1]) if names_raw else None
            else:
                alias = node_text(names_raw) if names_raw is not None else None
            return HirImport(
                module=module_path,
                names=[(module_path, alias)],
                is_namespace_import=True,
                decorators=decorators,
                decorator_calls=decorator_calls,
            )
        items_ctx = ctx.import_items()
        if items_ctx is not None and node_text(items_ctx) == "*":
            return HirImport(
                module=module_path,
                is_wildcard=True,
                decorators=decorators,
                decorator_calls=decorator_calls,
            )
        names: list[tuple[str, str | None]] = []
        if items_ctx is not None:
            children = list(items_ctx.getChildren())
            index = 0
            while index < len(children):
                text = node_text(children[index])
                if text == ",":
                    index += 1
                    continue
                alias = None
                if (
                    index + 2 < len(children)
                    and node_text(children[index + 1]) == "as"
                ):
                    alias = node_text(children[index + 2])
                    index += 3
                else:
                    index += 1
                names.append((text, alias))
        return HirImport(
            module=module_path,
            names=names,
            decorators=decorators,
            decorator_calls=decorator_calls,
        )

    @override
    def visitFunc_def(self, ctx: CyParser.Func_defContext) -> HirFunction:
        """Construct a function declaration and its body iteratively."""

        decorator_calls = self.build_decorator_calls(ctx)
        return evaluate_function_like(
            self._statement_host(),
            ctx,
            [d.name for d in decorator_calls],
            decorator_calls,
        )

    @override
    def build_params(self, ctx: CyParser.ParamsContext | None) -> list[HirParam]:
        """Parse function parameters and evaluate default expressions iteratively."""

        params: list[HirParam] = []
        if ctx is None:
            return params
        for child in ctx.getChildren():
            if isinstance(child, CyParser.ParamContext):
                params.append(self._visit_param(child))
            elif isinstance(child, CyParser.Pos_restContext):
                rest_name = node_text(child.NAME())
                type_ann = (
                    self._visit_type(child.type_expr())
                    if child.type_expr() is not None
                    else None
                )
                rest_param = HirParam(
                    name=rest_name,
                    type_annotation=type_ann,
                    is_args=True,
                )
                _ = attach_name_span_from_terminal(rest_param, child.NAME())
                params.append(attach_span_from_context(rest_param, child))
            elif isinstance(child, CyParser.Kw_restContext):
                rest_name = node_text(child.NAME())
                type_ann = (
                    self._visit_type(child.type_expr())
                    if child.type_expr() is not None
                    else None
                )
                rest_param = HirParam(
                    name=rest_name,
                    type_annotation=type_ann,
                    is_kwargs=True,
                )
                _ = attach_name_span_from_terminal(rest_param, child.NAME())
                params.append(attach_span_from_context(rest_param, child))
        return params

    @override
    def build_generic_params(
        self,
        ctx: CyParser.Generic_paramsContext,
    ) -> list[HirGenericParam]:
        """Parse generic type parameter declarations."""

        result: list[HirGenericParam] = []
        for gc in many_contexts(ctx.generic_param()):
            name = node_text(gc.NAME())
            constraint = None
            default = None
            types = many_contexts(gc.type_expr())
            if types:
                marker = (
                    node_text(gc.getChild(1)) if gc.getChildCount() > 1 else None
                )
                if marker == ":":
                    constraint = self._visit_type(types[0])
                    if len(types) >= 2:
                        default = self._visit_type(types[1])
                elif marker == "=":
                    default = self._visit_type(types[0])
            gparam = HirGenericParam(name=name, constraint=constraint, default=default)
            _ = attach_name_span_from_terminal(gparam, gc.NAME())
            result.append(attach_span_from_context(gparam, gc))
        return result

    def _visit_param(self, ctx: CyParser.ParamContext) -> HirParam:
        name = node_text(ctx.NAME()) if ctx.NAME() is not None else "self"
        type_ann = None
        literal_list_only = False
        default = None
        if ctx.type_expr() is not None:
            type_ann, literal_list_only = self._visit_param_type(ctx.type_expr())
        expr_ctx = ctx.expr()
        if expr_ctx is not None:
            default = self.eval_expression(expr_ctx, "parameter default")
        param = HirParam(
            name=name,
            type_annotation=type_ann,
            default=default,
            literal_list_only=literal_list_only,
        )
        name_token: object | None = (
            ctx.NAME() if ctx.NAME() is not None else ctx.SELF()
        )
        _ = attach_name_span_from_terminal(param, name_token)
        return attach_span_from_context(param, ctx)

    @override
    def build_return_type(self, ctx: CyParser.Return_typeContext) -> HirType:
        """Parse single or tuple return-type annotation."""

        types = many_contexts(ctx.type_expr())
        if not types:
            return HirUnresolvedType(name="NoneType")
        if len(types) == 1:
            return self._visit_type(types[0])
        return HirTupleType(elements=[self._visit_type(t) for t in types])

    @override
    def build_associated_type_member(
        self,
        ctx: CyParser.Class_memberContext,
    ) -> HirAssociatedTypeDecl | None:
        """Parse an associated-type declaration inside a class block if present."""

        decl_ctx = ctx.associated_type_decl()
        if decl_ctx is None:
            return None
        type_expr = decl_ctx.type_expr()
        assoc = HirAssociatedTypeDecl(
            name=node_text(decl_ctx.NAME()),
            type_annotation=(
                self._visit_type(type_expr) if type_expr is not None else None
            ),
        )
        _ = attach_name_span_from_terminal(assoc, decl_ctx.NAME())
        return attach_span_from_context(assoc, decl_ctx)

    def visitClass_def(self, ctx: CyParser.Class_defContext) -> HirClass:
        """Construct a class declaration with its base types and member list."""

        return evaluate_class_def(self._statement_host(), ctx)

    def _visit_class_block(
        self,
        ctx: CyParser.Class_blockContext | None,
    ) -> list[HirNode]:
        return evaluate_class_block(self._statement_host(), ctx)
