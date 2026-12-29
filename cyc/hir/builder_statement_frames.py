"""Heap-allocated work-stack frames for HIR blocks, compound statements, and declarations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, cast

from antlr4 import ParserRuleContext
from antlr4.tree.Tree import TerminalNode

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_match_statements import (
    MatchStatementBuilderHost,
    build_match_case_from_evaluated,
)
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirDecorator,
    HirExpression,
    HirFor,
    HirFunction,
    HirGenericParam,
    HirIf,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNode,
    HirParam,
    HirStatement,
    HirTry,
    HirType,
    HirWhile,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
)

__all__: list[str] = [
    "BlockAccumulatorFrame",
    "ClassDefFrame",
    "CompletedStmtItem",
    "CompoundWorkFrame",
    "ElseBranchFrame",
    "ElseBranchPlaceholder",
    "ForStmtFrame",
    "FunctionDefFrame",
    "IfBranchFrame",
    "MatchStmtFrame",
    "NextBlockRequest",
    "StatementStackHost",
    "TryStmtFrame",
    "WhileStmtFrame",
]


@dataclass(slots=True)
class ElseBranchPlaceholder:
    """Represent a pending `else:` block prior to merging into a preceding `HirIf`."""

    else_body: list[HirStatement]


type CompletedStmtItem = HirNode | ElseBranchPlaceholder | None


@dataclass(frozen=True, slots=True)
class NextBlockRequest:
    """Signal that a compound statement frame requires another child block."""

    block_ctx: CyParser.BlockContext | None


class StatementStackHost(Protocol):
    """Declare public builder capabilities required by the statement work stack."""

    def eval_expression(self, ctx: object | None, context_label: str) -> HirExpression:
        """Evaluate an expression CST iteratively in O(1) Python stack depth."""

        ...

    def build_type(self, ctx: object) -> HirType:
        """Convert a type-expression CST into an HIR type."""

        ...

    def build_decorator_calls(self, ctx: ParserRuleContext) -> list[HirDecorator]:
        """Parse decorator applications attached to a declaration CST."""

        ...

    def build_generic_params(
        self,
        ctx: CyParser.Generic_paramsContext,
    ) -> list[HirGenericParam]:
        """Parse generic type parameters of a function or class declaration."""

        ...

    def build_params(self, ctx: CyParser.ParamsContext | None) -> list[HirParam]:
        """Parse callable value parameters and default expressions."""

        ...

    def build_return_type(self, ctx: CyParser.Return_typeContext) -> HirType:
        """Parse function return-type annotation."""

        ...

    def build_associated_type_member(
        self,
        ctx: CyParser.Class_memberContext,
    ) -> HirAssociatedTypeDecl | None:
        """Parse a `type Name = ...` class associated-type declaration if present."""

        ...

    def name_token(
        self,
        ctx: ParserRuleContext,
        index: int = 0,
    ) -> TerminalNode | None:
        """Return the NAME terminal at `index` on `ctx`."""

        ...

    def name_tokens(self, ctx: ParserRuleContext) -> list[TerminalNode]:
        """Return all NAME terminals directly under `ctx`."""

        ...

    def visitSimple_stmt(self, ctx: CyParser.Simple_stmtContext) -> HirNode | None:
        """Build a non-block simple statement HIR node."""

        ...

    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        """Build a literal HIR node for match patterns."""

        ...

    def visit(self, tree: ParserRuleContext) -> HirNode | None:
        """Fallback visitor entrypoint matching `MatchStatementBuilderHost`."""

        ...

    def build_block(self, ctx: CyParser.BlockContext | None) -> list[HirStatement]:
        """Block entrypoint matching `MatchStatementBuilderHost`."""

        ...


class CompoundWorkFrame(Protocol):
    """Protocol implemented by compound statement and function-body frames."""

    def accept_block(
        self,
        host: StatementStackHost,
        stmts: list[HirStatement],
        /,
    ) -> NextBlockRequest | CompletedStmtItem:
        """Consume an evaluated child block and request next block or return result."""

        ...


@dataclass(slots=True)
class BlockAccumulatorFrame:
    """Iterate statement or class-member children without Python recursion."""

    children: tuple[ParserRuleContext, ...]
    merge_branches: bool
    is_class_block: bool = False
    index: int = 0
    items: list[HirNode] = field(default_factory=list)

    def append_completed(self, item: CompletedStmtItem) -> None:
        """Append or merge a completed statement or class member result."""

        if item is None:
            return
        if self.merge_branches and isinstance(item, HirIf) and item.is_elif_clause:
            if self.items and isinstance(self.items[-1], HirIf):
                self.items[-1].elif_clauses.append((item.cond, item.then_body))
            return
        if self.merge_branches and isinstance(item, ElseBranchPlaceholder):
            if self.items and isinstance(self.items[-1], HirIf):
                self.items[-1].else_body = item.else_body
            return
        if isinstance(item, HirNode):
            self.items.append(item)


@dataclass(slots=True)
class IfBranchFrame:
    """Finalize an `if` or `elif` clause once its body block is evaluated."""

    source_ctx: ParserRuleContext
    cond: HirExpression
    is_elif: bool

    def accept_block(
        self,
        _host: StatementStackHost,
        stmts: list[HirStatement],
    ) -> NextBlockRequest | CompletedStmtItem:
        """Build `HirIf` and mark `is_elif_clause` when appropriate."""

        node = HirIf(cond=self.cond, then_body=stmts)
        node.is_elif_clause = self.is_elif
        return attach_span_from_context(node, self.source_ctx)


@dataclass(slots=True)
class ElseBranchFrame:
    """Wrap an evaluated `else:` block for merging into the preceding `HirIf`."""

    def accept_block(
        self,
        _host: StatementStackHost,
        stmts: list[HirStatement],
    ) -> NextBlockRequest | CompletedStmtItem:
        """Return `ElseBranchPlaceholder` carrying the evaluated body."""

        return ElseBranchPlaceholder(else_body=stmts)


@dataclass(slots=True)
class WhileStmtFrame:
    """Finalize a `while` loop once its body block is evaluated."""

    source_ctx: CyParser.While_stmtContext
    cond: HirExpression

    def accept_block(
        self,
        _host: StatementStackHost,
        stmts: list[HirStatement],
    ) -> NextBlockRequest | CompletedStmtItem:
        """Construct `HirWhile` with source span attached."""

        return attach_span_from_context(
            HirWhile(cond=self.cond, body=stmts),
            self.source_ctx,
        )


@dataclass(slots=True)
class ForStmtFrame:
    """Finalize a `for` loop once its body block is evaluated."""

    source_ctx: CyParser.For_stmtContext
    targets: list[str]
    target_nodes: tuple[CyParser.TargetContext, ...]
    iterable: HirExpression

    def accept_block(
        self,
        _host: StatementStackHost,
        stmts: list[HirStatement],
    ) -> NextBlockRequest | CompletedStmtItem:
        """Construct `HirFor` with target name span and statement span."""

        for_node = HirFor(
            target=self.targets[0],
            targets=self.targets,
            iterable=self.iterable,
            body=stmts,
        )
        if self.target_nodes:
            _ = attach_span_from_context(for_node, self.source_ctx)
            first_target = self.target_nodes[0]
            if first_target.NAME() is not None:
                _ = attach_name_span_from_terminal(for_node, first_target.NAME())
        return attach_span_from_context(for_node, self.source_ctx)


@dataclass(slots=True)
class TryStmtFrame:
    """Evaluate `except*`, optional `finally`, and `try` body in exact visitor order."""

    source_ctx: CyParser.Try_stmtContext
    except_specs: tuple[tuple[str, str | None, CyParser.BlockContext | None], ...]
    finally_block_ctx: CyParser.BlockContext | None
    has_finally: bool
    stage: str
    except_index: int = 0
    except_clauses: list[tuple[str, str | None, list[HirStatement]]] = field(
        default_factory=list
    )
    finally_body: list[HirStatement] = field(default_factory=list)

    def accept_block(
        self,
        _host: StatementStackHost,
        stmts: list[HirStatement],
    ) -> NextBlockRequest | CompletedStmtItem:
        """Advance through except clauses, finally block, and try body."""

        if self.stage == "except":
            exc_type, as_name, _ = self.except_specs[self.except_index]
            self.except_clauses.append((exc_type, as_name, stmts))
            self.except_index += 1
            if self.except_index < len(self.except_specs):
                return NextBlockRequest(self.except_specs[self.except_index][2])
            if self.has_finally:
                self.stage = "finally"
                return NextBlockRequest(self.finally_block_ctx)
            return self._validate_and_request_try_body()
        if self.stage == "finally":
            self.finally_body = stmts
            return self._validate_and_request_try_body()
        node = HirTry(
            body=stmts,
            except_clauses=self.except_clauses,
            finally_body=self.finally_body,
        )
        return attach_span_from_context(node, self.source_ctx)

    def _validate_and_request_try_body(self) -> NextBlockRequest:
        if not self.except_clauses and not self.finally_body:
            raise ValueError(
                "try statement requires at least one except or finally clause"
            )
        self.stage = "body"
        return NextBlockRequest(self.source_ctx.block())


@dataclass(slots=True)
class MatchStmtFrame:
    """Evaluate match case bodies sequentially, then subject expression."""

    source_ctx: CyParser.Match_stmtContext
    case_contexts: tuple[CyParser.Case_clauseContext, ...]
    case_index: int = 0
    cases: list[HirMatchCase] = field(default_factory=list)

    def accept_block(
        self,
        host: StatementStackHost,
        stmts: list[HirStatement],
        /,
    ) -> NextBlockRequest | CompletedStmtItem:
        """Build each `HirMatchCase` after its body block and finalize `HirMatch`."""

        case_ctx = self.case_contexts[self.case_index]
        guard = (
            host.eval_expression(case_ctx.expr(), "match guard")
            if case_ctx.expr() is not None
            else None
        )
        match_host = cast(MatchStatementBuilderHost, cast(object, host))
        self.cases.append(
            build_match_case_from_evaluated(
                match_host,
                case_ctx,
                body=stmts,
                guard=guard,
            )
        )
        self.case_index += 1
        if self.case_index < len(self.case_contexts):
            return NextBlockRequest(self.case_contexts[self.case_index].block())
        subject = host.eval_expression(self.source_ctx.expr(), "match subject")
        return attach_span_from_context(
            HirMatch(subject=subject, cases=self.cases),
            self.source_ctx,
        )


@dataclass(slots=True)
class FunctionDefFrame:
    """Finalize a `HirFunction` once its body block is evaluated."""

    source_ctx: CyParser.Func_defContext | CyParser.Decorated_top_level_targetContext
    name: str
    generics: list[HirGenericParam]
    params: list[HirParam]
    ret_type: HirType | None
    decorators: list[str]
    decorator_calls: list[HirDecorator]
    is_interface_abi: bool

    def accept_block(
        self,
        host: StatementStackHost,
        stmts: list[HirStatement],
        /,
    ) -> NextBlockRequest | CompletedStmtItem:
        """Construct `HirFunction` and attach name and definition spans."""

        func = HirFunction(
            name=self.name,
            generic_params=self.generics,
            params=self.params,
            return_type=self.ret_type,
            body=stmts,
            is_template=len(self.generics) > 0,
            decorators=self.decorators,
            decorator_calls=self.decorator_calls,
            is_ellipsis_body=False,
            is_interface_abi=self.is_interface_abi,
        )
        _ = attach_name_span_from_terminal(func, host.name_token(self.source_ctx, 0))
        return attach_span_from_context(func, self.source_ctx)


@dataclass(slots=True)
class ClassDefFrame:
    """Finalize a `HirClass` once all class-block members are evaluated."""

    source_ctx: CyParser.Class_defContext
    name: str
    generics: list[HirGenericParam]
    parsed_bases: list[HirType]
    decorators: list[str]
    decorator_calls: list[HirDecorator]

    def finalize_members(
        self,
        host: StatementStackHost,
        members: list[HirNode],
    ) -> HirClass:
        """Construct `HirClass` once all class block members are evaluated."""

        cls_node = HirClass(
            name=self.name,
            generic_params=self.generics,
            base_type=self.parsed_bases[0] if self.parsed_bases else None,
            base_types=self.parsed_bases,
            members=members,
            decorators=self.decorators,
            decorator_calls=self.decorator_calls,
        )
        _ = attach_name_span_from_terminal(cls_node, host.name_token(self.source_ctx, 0))
        return attach_span_from_context(cls_node, self.source_ctx)
