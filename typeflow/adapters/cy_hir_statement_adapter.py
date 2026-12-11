"""Adapt Cy HIR statements, match constructs, and local functions into TypeFlow models."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol, cast

from cyc.hir.nodes import HirMatchCase

__all__: list[str] = ["CyHIRStatementAdapter"]

from typeflow.adapters.cy_hir_context import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.functions import FunctionParam
from typeflow.model import (
    AssignmentTarget,
    Break,
    Continue,
    Del,
    ExceptHandler,
    Expr,
    ExprStmt,
    For,
    GlobalDecl,
    Literal,
    LocalFunctionExpr,
    Match,
    MatchCase,
    MatchPattern,
    NonlocalDecl,
    Pass,
    Raise,
    Return,
    Stmt,
    Try,
    VarDecl,
    While,
)


class _CyHIRStatementAdapterHost(Protocol):
    """Declare the collaborator surface required by slice 7 to avoid treating the composition root as an implicit type."""

    _local_function_scopes: list[frozenset[str]]

    def _adapt_return_field_writes_from_raw(self, raw: object) -> dict[str, object]: ...

    def _compile_time_alias_kind(self, node: object) -> str | None: ...

    def _adapt_assignment(self, target: object, value: object) -> Stmt: ...

    def _adapt_if(self, node: object) -> Stmt: ...

    def _adapt_for_target(self, target: object) -> AssignmentTarget: ...

    def _adapt_exception_type(self, node: object | None) -> str | None: ...

    def _push_alias_scope(self, nodes: Sequence[object]) -> None: ...

    def _pop_alias_scope(self) -> None: ...

    def adapt_expr(self, node: object) -> Expr:
        """Adapt an HIR expression into a TypeFlow expression."""

        ...

    def adapt_type(self, node: object | None) -> str | None:
        """Adapt an HIR type annotation into TypeFlow type text."""

        ...

    def adapt_param(self, node: object) -> FunctionParam:
        """Adapt an HIR parameter into a TypeFlow function parameter."""

        ...

    def adapt_stmts(self, nodes: Sequence[object]) -> list[Stmt]:
        """Adapt HIR statements in batch while preserving local scope order."""

        ...

    def adapt_stmt(self, node: object) -> Stmt:
        """Adapt a single HIR statement into a TypeFlow statement."""

        ...

    def _adapt_local_function_expr(self, node: object) -> LocalFunctionExpr: ...

    def _adapt_except_binding_annotation(
        self, node: object, index: int
    ) -> str | None: ...

    def _adapt_match_case(self, case: HirMatchCase) -> MatchCase: ...

    def _adapt_match_pattern(self, case: HirMatchCase) -> MatchPattern: ...


class CyHIRStatementAdapter:
    """Internal implementation slice preserving the original collaborator method contract."""

    def _adapt_return_field_spec(self: _CyHIRStatementAdapterHost, item: object) -> object:
        if isinstance(item, dict):
            result = dict(cast(dict[object, object], item))
            # Cross-responsibility host contract.
            adapt_return_field_writes = self._adapt_return_field_writes_from_raw  # pyright: ignore[reportPrivateUsage]
            for key in ("fields", "field_writes", "return_field_writes"):
                if key in result:
                    result[key] = adapt_return_field_writes(result[key])
            if "annotation" in result and result["annotation"] is not None:
                result["annotation"] = str(result["annotation"])
            if "type" in result and result["type"] is not None:
                result["type"] = str(result["type"])
            return result
        return str(item)

    def _adapt_global_writes(
        self: _CyHIRStatementAdapterHost,
        node: object,
        private_name: str = "_typeflow_global_writes",
        public_name: str = "global_writes",
    ) -> dict[str, str]:
        raw = optional_attribute(node, private_name, None)
        if raw is None:
            raw = optional_attribute(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            raw_mapping = cast(dict[object, object], raw)
            return {
                str(name): str(annotation) for name, annotation in raw_mapping.items()
            }
        writes: dict[str, str] = {}
        if not isinstance(raw, Iterable):
            raise UnsupportedHIRNode(node)
        for item in raw:
            if isinstance(item, dict):
                item_mapping = cast(dict[object, object], item)
                name = item_mapping.get("name")
                annotation = item_mapping.get("annotation", item_mapping.get("type"))
            else:
                if not isinstance(item, Iterable):
                    raise UnsupportedHIRNode(node)
                pair = tuple(item)
                if len(pair) != 2:
                    raise UnsupportedHIRNode(node)
                name, annotation = pair
            if name is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[str(name)] = str(annotation)
        return writes

    def _adapt_param_index(
        self: _CyHIRStatementAdapterHost, node: object, param: object
    ) -> int:
        if isinstance(param, int):
            return param
        if isinstance(param, str):
            params = optional_attribute(node, "params", ())
            if not isinstance(params, Iterable):
                raise UnsupportedHIRNode(node)
            for index, hir_param in enumerate(params):
                if optional_attribute(hir_param, "name", None) == param:
                    return index
        raise UnsupportedHIRNode(node)

    def adapt_stmt(self: _CyHIRStatementAdapterHost, node: object) -> Stmt:
        """Provide the adapt_stmt operation for TypeFlow."""
        # Cross-responsibility host contract.
        compile_time_alias_kind = self._compile_time_alias_kind  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        adapt_local_function_expr = self._adapt_local_function_expr  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        adapt_assignment = self._adapt_assignment  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        adapt_if = self._adapt_if  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        adapt_for_target = self._adapt_for_target  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        adapt_exception_type = self._adapt_exception_type  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        adapt_except_binding_annotation = self._adapt_except_binding_annotation  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        adapt_match_case = self._adapt_match_case  # pyright: ignore[reportPrivateUsage]
        if isinstance(node, cy.HirTypeAlias):
            return ExprStmt(Literal(None))
        if isinstance(node, cy.HirVarDecl):
            if compile_time_alias_kind(node) is not None:
                return ExprStmt(Literal(None))
            return VarDecl(
                node.name,
                self.adapt_expr(node.initializer)
                if node.initializer is not None
                else None,
                self.adapt_type(node.type_annotation),
            )
        if isinstance(node, cy.HirFunction):
            return VarDecl(node.name, adapt_local_function_expr(node))
        if isinstance(node, cy.HirAssign):
            return adapt_assignment(node.target, node.value)
        if isinstance(node, cy.HirDel):
            return Del(self.adapt_expr(node.target))
        if isinstance(node, cy.HirGlobal):
            return GlobalDecl(tuple(node.names))
        if isinstance(node, cy.HirNonlocal):
            return NonlocalDecl(tuple(node.names))
        if isinstance(node, cy.HirReturn):
            return Return(
                self.adapt_expr(node.value) if node.value is not None else None
            )
        if isinstance(node, cy.HirExprStmt):
            return ExprStmt(self.adapt_expr(node.expr))
        if isinstance(node, cy.HirIf):
            return adapt_if(node)
        if isinstance(node, cy.HirWhile):
            return While(self.adapt_expr(node.cond), self.adapt_stmts(node.body))
        if isinstance(node, cy.HirFor):
            raw_targets = tuple(node.targets) if node.targets else (node.target,)
            targets = tuple(adapt_for_target(target) for target in raw_targets)
            return For(
                targets[0] if len(targets) == 1 else targets,
                self.adapt_expr(node.iterable),
                self.adapt_stmts(node.body),
            )
        if isinstance(node, cy.HirBreak):
            return Break()
        if isinstance(node, cy.HirContinue):
            return Continue()
        if isinstance(node, cy.HirRaise):
            return Raise(self.adapt_expr(node.expr) if node.expr is not None else None)
        if isinstance(node, cy.HirTry):
            return Try(
                try_body=self.adapt_stmts(node.body),
                handlers=[
                    ExceptHandler(
                        self.adapt_stmts(body),
                        adapt_exception_type(exc_type),
                        as_name,
                        adapt_except_binding_annotation(node, index),
                    )
                    for index, (exc_type, as_name, body) in enumerate(
                        node.except_clauses
                    )
                ],
                finally_body=self.adapt_stmts(node.finally_body),
            )
        if isinstance(node, cy.HirMatch):
            return Match(
                self.adapt_expr(node.subject),
                [adapt_match_case(case) for case in node.cases],
            )
        if isinstance(node, cy.HirPass):
            return Pass()
        raise UnsupportedHIRNode(node)

    def _adapt_match_case(
        self: _CyHIRStatementAdapterHost, case: HirMatchCase
    ) -> MatchCase:
        # Cross-responsibility host contract.
        adapt_match_pattern = self._adapt_match_pattern  # pyright: ignore[reportPrivateUsage]
        guard = self.adapt_expr(case.guard) if case.guard is not None else None
        if case.kind == "type":
            return MatchCase(
                self.adapt_stmts(case.body),
                type_name=self.adapt_type(case.pattern_type),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "literal":
            if case.pattern_expr is None:
                raise UnsupportedHIRNode(case)
            return MatchCase(
                self.adapt_stmts(case.body),
                literal=self.adapt_expr(case.pattern_expr),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "tuple":
            return MatchCase(
                self.adapt_stmts(case.body),
                tuple_pattern=tuple(
                    adapt_match_pattern(element) for element in case.pattern_elements
                ),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "class":
            return MatchCase(
                self.adapt_stmts(case.body),
                class_pattern=adapt_match_pattern(case),
                guard=guard,
            )
        if case.kind == "wildcard":
            return MatchCase(
                self.adapt_stmts(case.body), guard=guard, bind_name=case.bind_name
            )
        raise UnsupportedHIRNode(case)

    def _adapt_except_binding_annotation(
        self: _CyHIRStatementAdapterHost, node: object, index: int
    ) -> str | None:
        if not isinstance(node, cy.HirTry):
            return None
        decls = node.except_decls
        if index >= len(decls):
            return None
        decl = decls[index]
        if decl is None:
            return None
        annotation = decl.type_annotation or decl.resolved_type
        return self.adapt_type(annotation)

    def _adapt_match_pattern(
        self: _CyHIRStatementAdapterHost, case: HirMatchCase
    ) -> MatchPattern:
        # Cross-responsibility host contract.
        adapt_match_pattern = self._adapt_match_pattern  # pyright: ignore[reportPrivateUsage]
        if optional_attribute(case, "guard", None) is not None:
            raise UnsupportedHIRNode(case)
        if optional_attribute(case, "is_rest", False):
            return MatchPattern("rest", bind_name=case.bind_name)
        if case.kind == "wildcard":
            return MatchPattern("wildcard", bind_name=case.bind_name)
        if case.kind == "type":
            if case.pattern_type is None:
                raise UnsupportedHIRNode(case)
            return MatchPattern(
                "type",
                type_name=self.adapt_type(case.pattern_type),
                bind_name=case.bind_name,
            )
        if case.kind == "literal":
            if case.pattern_expr is None:
                raise UnsupportedHIRNode(case)
            return MatchPattern(
                "literal",
                literal=self.adapt_expr(case.pattern_expr),
                bind_name=case.bind_name,
            )
        if case.kind == "tuple":
            return MatchPattern(
                "tuple",
                elements=tuple(
                    adapt_match_pattern(element) for element in case.pattern_elements
                ),
                bind_name=case.bind_name,
            )
        if case.kind == "class":
            if case.pattern_type is None:
                raise UnsupportedHIRNode(case)
            if any(field.field_name is None for field in case.pattern_fields):
                raise UnsupportedHIRNode(case)
            return MatchPattern(
                "class",
                type_name=self.adapt_type(case.pattern_type),
                elements=tuple(
                    adapt_match_pattern(element) for element in case.pattern_elements
                ),
                fields=tuple(
                    (field.field_name, adapt_match_pattern(field))
                    for field in case.pattern_fields
                    if field.field_name is not None
                ),
                bind_name=case.bind_name,
            )
        raise UnsupportedHIRNode(case)

    def adapt_stmts(
        self: _CyHIRStatementAdapterHost, nodes: Sequence[object]
    ) -> list[Stmt]:
        """Provide the adapt_stmts operation for TypeFlow."""
        # Cross-responsibility host contract.
        local_function_scopes = self._local_function_scopes  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        push_alias_scope = self._push_alias_scope  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        pop_alias_scope = self._pop_alias_scope  # pyright: ignore[reportPrivateUsage]
        local_functions = frozenset(
            node.name for node in nodes if isinstance(node, cy.HirFunction)
        )
        local_function_scopes.append(local_functions)
        push_alias_scope(nodes)
        try:
            return [self.adapt_stmt(node) for node in nodes]
        finally:
            pop_alias_scope()
            _ = local_function_scopes.pop()

    def _adapt_local_function_expr(
        self: _CyHIRStatementAdapterHost, node: object
    ) -> LocalFunctionExpr:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        return LocalFunctionExpr(
            node.name,
            tuple(self.adapt_param(param) for param in node.params),
            tuple(self.adapt_stmts(node.body)),
            self.adapt_type(node.return_type),
            site_key=id(node),
        )
