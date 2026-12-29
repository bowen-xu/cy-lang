"""Explicit heap-allocated work-stack trampoline for HIR statements and nested declarations."""

from __future__ import annotations

from typing import cast

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_expression_unwrap import (
    many_contexts,
    node_text,
    required_context,
)
from cyc.hir.builder_statement_frames import (
    BlockAccumulatorFrame,
    ClassDefFrame,
    CompletedStmtItem,
    CompoundWorkFrame,
    ElseBranchFrame,
    ElseBranchPlaceholder,
    ForStmtFrame,
    FunctionDefFrame,
    IfBranchFrame,
    MatchStmtFrame,
    NextBlockRequest,
    StatementStackHost,
    TryStmtFrame,
    WhileStmtFrame,
)
from cyc.hir.decorators import (
    decorators_mark_interface,
    decorators_strip_implicit_self,
)
from cyc.hir.nodes import (
    HirClass,
    HirDecorator,
    HirFunction,
    HirMatch,
    HirNode,
    HirStatement,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
)

__all__: list[str] = [
    "ElseBranchPlaceholder",
    "StatementStackHost",
    "evaluate_block",
    "evaluate_class_block",
    "evaluate_class_def",
    "evaluate_function_like",
    "evaluate_statement_node",
    "evaluate_suite",
]

type _StackEntry = BlockAccumulatorFrame | CompoundWorkFrame | ClassDefFrame


def evaluate_block(
    host: StatementStackHost,
    ctx: CyParser.BlockContext | None,
) -> list[HirStatement]:
    """Evaluate an indented block iteratively in O(1) Python stack depth."""

    if ctx is None:
        return []
    frame = _make_stmt_block_frame(ctx, merge_branches=True)
    return cast(list[HirStatement], _run_block_trampoline(host, frame))


def evaluate_suite(
    host: StatementStackHost,
    ctx: CyParser.SuiteContext,
) -> list[HirStatement]:
    """Evaluate a `SuiteContext` iteratively in O(1) Python stack depth."""

    frame = _make_stmt_block_frame(ctx, merge_branches=False)
    return cast(list[HirStatement], _run_block_trampoline(host, frame))


def evaluate_class_block(
    host: StatementStackHost,
    ctx: CyParser.Class_blockContext | None,
) -> list[HirNode]:
    """Evaluate a `Class_blockContext` iteratively in O(1) Python stack depth."""

    if ctx is None:
        return []
    return _run_block_trampoline(host, _make_class_block_frame(ctx))


def evaluate_function_like(
    host: StatementStackHost,
    ctx: CyParser.Func_defContext | CyParser.Decorated_top_level_targetContext,
    decorators: list[str],
    decorator_calls: list[HirDecorator] | None = None,
) -> HirFunction:
    """Build a function and its arbitrarily nested body in O(1) Python stack depth."""

    started = _prepare_function_like(host, ctx, decorators, decorator_calls)
    if isinstance(started, HirFunction):
        return started
    func_frame, block_ctx = started
    body = evaluate_block(host, block_ctx)
    return cast(HirFunction, func_frame.accept_block(host, body))


def evaluate_class_def(
    host: StatementStackHost,
    ctx: CyParser.Class_defContext,
) -> HirClass:
    """Build a class and all nested method bodies in O(1) Python stack depth."""

    cls_frame, class_block_ctx = _prepare_class_def(host, ctx)
    members = evaluate_class_block(host, class_block_ctx)
    return cls_frame.finalize_members(host, members)


def evaluate_statement_node(
    host: StatementStackHost,
    ctx: ParserRuleContext,
) -> CompletedStmtItem:
    """Evaluate a single statement or compound clause CST iteratively."""

    wrapper = BlockAccumulatorFrame(children=(ctx,), merge_branches=False)
    results = _run_block_trampoline(host, wrapper, preserve_else_placeholder=True)
    if not results:
        return None
    first = results[0]
    raw: object = first
    if isinstance(raw, ElseBranchPlaceholder):
        return raw
    return first


def _make_stmt_block_frame(
    ctx: ParserRuleContext | None,
    *,
    merge_branches: bool,
) -> BlockAccumulatorFrame:
    if ctx is None:
        return BlockAccumulatorFrame(children=(), merge_branches=merge_branches)
    children = tuple(
        cast(ParserRuleContext, child)
        for child in ctx.getChildren()
        if isinstance(child, CyParser.StmtContext)
    )
    return BlockAccumulatorFrame(children=children, merge_branches=merge_branches)


def _make_class_block_frame(
    ctx: CyParser.Class_blockContext | None,
) -> BlockAccumulatorFrame:
    if ctx is None:
        return BlockAccumulatorFrame(
            children=(),
            merge_branches=False,
            is_class_block=True,
        )
    children = tuple(
        cast(ParserRuleContext, child)
        for child in ctx.getChildren()
        if isinstance(child, CyParser.Class_memberContext)
    )
    return BlockAccumulatorFrame(
        children=children,
        merge_branches=False,
        is_class_block=True,
    )


def _run_block_trampoline(
    host: StatementStackHost,
    root_block: BlockAccumulatorFrame,
    *,
    preserve_else_placeholder: bool = False,
) -> list[HirNode]:
    stack: list[_StackEntry] = [root_block]
    raw_else_results: list[HirNode] = []
    while stack:
        top = stack[-1]
        if isinstance(top, BlockAccumulatorFrame):
            if top.index < len(top.children):
                child_ctx = top.children[top.index]
                top.index += 1
                _ = _dispatch_block_child(host, stack, top, child_ctx)
                continue
            _ = stack.pop()
            if not stack:
                return raw_else_results if raw_else_results else top.items
            parent = stack[-1]
            if isinstance(parent, ClassDefFrame):
                _ = stack.pop()
                cls_node = parent.finalize_members(host, top.items)
                cast(BlockAccumulatorFrame, stack[-1]).append_completed(cls_node)
                continue
            compound = cast(CompoundWorkFrame, parent)
            step = compound.accept_block(host, cast(list[HirStatement], top.items))
            if isinstance(step, NextBlockRequest):
                stack.append(_make_stmt_block_frame(step.block_ctx, merge_branches=True))
                continue
            _ = stack.pop()
            enclosing_block = cast(BlockAccumulatorFrame, stack[-1])
            if (
                preserve_else_placeholder
                and enclosing_block is root_block
                and isinstance(step, ElseBranchPlaceholder)
            ):
                raw_else_results.append(cast(HirNode, cast(object, step)))
            else:
                enclosing_block.append_completed(step)
    return root_block.items


def _dispatch_block_child(
    host: StatementStackHost,
    stack: list[_StackEntry],
    block_frame: BlockAccumulatorFrame,
    raw_ctx: ParserRuleContext,
) -> bool:
    ctx = raw_ctx
    if isinstance(ctx, CyParser.Class_memberContext):
        assoc = host.build_associated_type_member(ctx)
        if assoc is not None:
            block_frame.append_completed(assoc)
            return False
        stmt_ctx = ctx.stmt()
        if stmt_ctx is None:
            return False
        ctx = stmt_ctx

    if isinstance(ctx, CyParser.StmtContext):
        if ctx.simple_stmt() is not None:
            simple = required_context(ctx.simple_stmt(), "simple_stmt")
            node = host.visitSimple_stmt(simple)
            if isinstance(node, HirNode):
                _ = attach_span_from_context(node, simple)
                _ = attach_span_from_context(node, ctx)
            block_frame.append_completed(node)
            return False
        if ctx.func_def() is not None:
            func_ctx = required_context(ctx.func_def(), "func_def")
            return _push_function_def(host, stack, block_frame, func_ctx)
        if ctx.compound_stmt() is not None:
            comp = required_context(ctx.compound_stmt(), "compound_stmt")
            inner = (
                cast(object, comp.getChild(0)) if comp.getChildCount() > 0 else None
            )
            if isinstance(inner, ParserRuleContext):
                return _push_compound_clause(host, stack, block_frame, inner)
        return False

    if isinstance(ctx, CyParser.Simple_stmtContext):
        node = host.visitSimple_stmt(ctx)
        if isinstance(node, HirNode):
            _ = attach_span_from_context(node, ctx)
        block_frame.append_completed(node)
        return False
    if isinstance(ctx, CyParser.Func_defContext):
        return _push_function_def(host, stack, block_frame, ctx)
    if isinstance(ctx, CyParser.Class_defContext):
        cls_frame, cls_block = _prepare_class_def(host, ctx)
        stack.append(cls_frame)
        stack.append(_make_class_block_frame(cls_block))
        return True
    if isinstance(ctx, CyParser.Compound_stmtContext):
        inner_child = (
            cast(object, ctx.getChild(0)) if ctx.getChildCount() > 0 else None
        )
        if isinstance(inner_child, ParserRuleContext):
            return _push_compound_clause(host, stack, block_frame, inner_child)
        return False
    return _push_compound_clause(host, stack, block_frame, ctx)


def _push_function_def(
    host: StatementStackHost,
    stack: list[_StackEntry],
    block_frame: BlockAccumulatorFrame,
    ctx: CyParser.Func_defContext,
) -> bool:
    decorator_calls = host.build_decorator_calls(ctx)
    started = _prepare_function_like(
        host,
        ctx,
        [d.name for d in decorator_calls],
        decorator_calls,
    )
    if isinstance(started, HirFunction):
        block_frame.append_completed(started)
        return False
    func_frame, func_block_ctx = started
    stack.append(func_frame)
    stack.append(_make_stmt_block_frame(func_block_ctx, merge_branches=True))
    return True


def _push_compound_clause(
    host: StatementStackHost,
    stack: list[_StackEntry],
    block_frame: BlockAccumulatorFrame,
    ctx: ParserRuleContext,
) -> bool:
    if isinstance(ctx, CyParser.If_stmtContext):
        cond = host.eval_expression(ctx.expr(), "if condition")
        stack.append(IfBranchFrame(ctx, cond, is_elif=False))
        stack.append(_make_stmt_block_frame(ctx.block(), merge_branches=True))
        return True
    if isinstance(ctx, CyParser.Elif_stmtContext):
        cond = host.eval_expression(ctx.expr(), "elif condition")
        stack.append(IfBranchFrame(ctx, cond, is_elif=True))
        stack.append(_make_stmt_block_frame(ctx.block(), merge_branches=True))
        return True
    if isinstance(ctx, CyParser.Else_stmtContext):
        stack.append(ElseBranchFrame())
        stack.append(_make_stmt_block_frame(ctx.block(), merge_branches=True))
        return True
    if isinstance(ctx, CyParser.While_stmtContext):
        cond = host.eval_expression(ctx.expr(), "while condition")
        stack.append(WhileStmtFrame(ctx, cond))
        stack.append(_make_stmt_block_frame(ctx.block(), merge_branches=True))
        return True
    if isinstance(ctx, CyParser.For_stmtContext):
        target_list = ctx.target_list()
        target_nodes = (
            many_contexts(target_list.target()) if target_list is not None else ()
        )
        targets = [node_text(t) for t in target_nodes] or ["it"]
        iterable = host.eval_expression(ctx.expr(), "for iterable")
        stack.append(ForStmtFrame(ctx, targets, target_nodes, iterable))
        stack.append(_make_stmt_block_frame(ctx.block(), merge_branches=True))
        return True
    if isinstance(ctx, CyParser.Try_stmtContext):
        return _push_try_stmt(host, stack, ctx)
    if isinstance(ctx, CyParser.Match_stmtContext):
        case_contexts = many_contexts(ctx.case_clause())
        if not case_contexts:
            subject = host.eval_expression(ctx.expr(), "match subject")
            block_frame.append_completed(
                attach_span_from_context(HirMatch(subject=subject, cases=[]), ctx)
            )
            return False
        stack.append(MatchStmtFrame(source_ctx=ctx, case_contexts=case_contexts))
        stack.append(
            _make_stmt_block_frame(case_contexts[0].block(), merge_branches=True)
        )
        return True
    return False


def _push_try_stmt(
    host: StatementStackHost,
    stack: list[_StackEntry],
    ctx: CyParser.Try_stmtContext,
) -> bool:
    except_contexts = many_contexts(ctx.except_clause())
    specs: list[tuple[str, str | None, CyParser.BlockContext | None]] = []
    for except_ctx in except_contexts:
        names = host.name_tokens(except_ctx)
        exc_type = node_text(names[0]) if names else "BaseException"
        as_name = node_text(names[1]) if len(names) > 1 else None
        specs.append((exc_type, as_name, except_ctx.block()))
    finally_clause = ctx.finally_clause()
    finally_block = (
        finally_clause.block() if finally_clause is not None else None
    )
    if specs:
        try_frame = TryStmtFrame(
            source_ctx=ctx,
            except_specs=tuple(specs),
            finally_block_ctx=finally_block,
            has_finally=finally_clause is not None,
            stage="except",
        )
        stack.append(try_frame)
        stack.append(_make_stmt_block_frame(specs[0][2], merge_branches=True))
        return True
    if finally_clause is not None:
        try_frame = TryStmtFrame(
            source_ctx=ctx,
            except_specs=(),
            finally_block_ctx=finally_block,
            has_finally=True,
            stage="finally",
        )
        stack.append(try_frame)
        stack.append(_make_stmt_block_frame(finally_block, merge_branches=True))
        return True
    raise ValueError("try statement requires at least one except or finally clause")


def _prepare_function_like(
    host: StatementStackHost,
    ctx: CyParser.Func_defContext | CyParser.Decorated_top_level_targetContext,
    decorators: list[str],
    decorator_calls: list[HirDecorator] | None,
) -> tuple[FunctionDefFrame, CyParser.BlockContext] | HirFunction:
    resolved_calls = decorator_calls or []
    name_tok = host.name_token(ctx, 0)
    name = node_text(name_tok) if name_tok is not None else "?"
    gp = ctx.generic_params()
    generics = host.build_generic_params(gp) if gp is not None else []
    params = host.build_params(ctx.params())
    if (
        decorators_strip_implicit_self(resolved_calls)
        and params
        and params[0].name == "self"
    ):
        params = params[1:]
    rt = ctx.return_type()
    ret_type = host.build_return_type(rt) if rt is not None else None
    is_interface_abi = decorators_mark_interface(resolved_calls)
    block_ctx = ctx.block()
    if block_ctx is None:
        func = HirFunction(
            name=name,
            generic_params=generics,
            params=params,
            return_type=ret_type,
            body=[],
            is_template=len(generics) > 0,
            decorators=decorators,
            decorator_calls=resolved_calls,
            is_ellipsis_body=True,
            is_interface_abi=is_interface_abi,
        )
        _ = attach_name_span_from_terminal(func, name_tok)
        return attach_span_from_context(func, ctx)
    return (
        FunctionDefFrame(
            source_ctx=ctx,
            name=name,
            generics=generics,
            params=params,
            ret_type=ret_type,
            decorators=decorators,
            decorator_calls=resolved_calls,
            is_interface_abi=is_interface_abi,
        ),
        block_ctx,
    )


def _prepare_class_def(
    host: StatementStackHost,
    ctx: CyParser.Class_defContext,
) -> tuple[ClassDefFrame, CyParser.Class_blockContext | None]:
    name_tok = host.name_token(ctx, 0)
    name = node_text(name_tok) if name_tok is not None else "?"
    decorator_calls = host.build_decorator_calls(ctx)
    decorators = [d.name for d in decorator_calls]
    generic_ctx = ctx.generic_params()
    generics = (
        host.build_generic_params(generic_ctx) if generic_ctx is not None else []
    )
    parsed_bases = [host.build_type(t) for t in many_contexts(ctx.type_expr())]
    return (
        ClassDefFrame(
            source_ctx=ctx,
            name=name,
            generics=generics,
            parsed_bases=parsed_bases,
            decorators=decorators,
            decorator_calls=decorator_calls,
        ),
        ctx.class_block(),
    )
