"""CyHIRAdapter 的第 7 个有界职责分片。"""

from __future__ import annotations

__all__: list[str] = ["CyHIRAdapterPart07"]

from typeflow.adapters.cy_hir import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.model import (
    Break,
    Continue,
    Del,
    ExceptHandler,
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


class CyHIRAdapterPart07:
    """保留原协作类方法契约的内部实现分片。"""

    def _adapt_return_field_spec(self, item: object) -> object:
        if isinstance(item, dict):
            result = dict(item)
            for key in ("fields", "field_writes", "return_field_writes"):
                if key in result:
                    result[key] = self._adapt_return_field_writes_from_raw(result[key])
            if "annotation" in result and result["annotation"] is not None:
                result["annotation"] = str(result["annotation"])
            if "type" in result and result["type"] is not None:
                result["type"] = str(result["type"])
            return result
        return str(item)

    def _adapt_global_writes(
        self,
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
            return {str(name): str(annotation) for name, annotation in raw.items()}
        writes: dict[str, str] = {}
        for item in raw:
            if isinstance(item, dict):
                name = item.get("name")
                annotation = item.get("annotation", item.get("type"))
            else:
                name, annotation = item
            if name is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[str(name)] = str(annotation)
        return writes

    def _adapt_param_index(self, node: object, param: object) -> int:
        if isinstance(param, int):
            return param
        if isinstance(param, str):
            for index, hir_param in enumerate(optional_attribute(node, "params", ())):
                if optional_attribute(hir_param, "name", None) == param:
                    return index
        raise UnsupportedHIRNode(node)

    def adapt_stmt(self, node: object) -> Stmt:
        """提供 TypeFlow 的 adapt_stmt 操作。"""
        if isinstance(node, cy.HirTypeAlias):
            return ExprStmt(Literal(None))
        if isinstance(node, cy.HirVarDecl):
            if self._compile_time_alias_kind(node) is not None:
                return ExprStmt(Literal(None))
            return VarDecl(
                node.name,
                self.adapt_expr(node.initializer)
                if node.initializer is not None
                else None,
                self.adapt_type(node.type_annotation),
            )
        if isinstance(node, cy.HirFunction):
            return VarDecl(node.name, self._adapt_local_function_expr(node))
        if isinstance(node, cy.HirAssign):
            return self._adapt_assignment(node.target, node.value)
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
            return self._adapt_if(node)
        if isinstance(node, cy.HirWhile):
            return While(self.adapt_expr(node.cond), self.adapt_stmts(node.body))
        if isinstance(node, cy.HirFor):
            raw_targets = tuple(node.targets) if node.targets else (node.target,)
            targets = tuple(self._adapt_for_target(target) for target in raw_targets)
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
                        self._adapt_exception_type(exc_type),
                        as_name,
                        self._adapt_except_binding_annotation(node, index),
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
                [self._adapt_match_case(case) for case in node.cases],
            )
        if isinstance(node, cy.HirPass):
            return Pass()
        raise UnsupportedHIRNode(node)

    def _adapt_match_case(self, case: object) -> MatchCase:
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
                    self._adapt_match_pattern(element)
                    for element in case.pattern_elements
                ),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "class":
            return MatchCase(
                self.adapt_stmts(case.body),
                class_pattern=self._adapt_match_pattern(case),
                guard=guard,
            )
        if case.kind == "wildcard":
            return MatchCase(
                self.adapt_stmts(case.body), guard=guard, bind_name=case.bind_name
            )
        raise UnsupportedHIRNode(case)

    def _adapt_except_binding_annotation(self, node: object, index: int) -> str | None:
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

    def _adapt_match_pattern(self, case: object) -> MatchPattern:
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
                    self._adapt_match_pattern(element)
                    for element in case.pattern_elements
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
                    self._adapt_match_pattern(element)
                    for element in case.pattern_elements
                ),
                fields=tuple(
                    (field.field_name, self._adapt_match_pattern(field))
                    for field in case.pattern_fields
                    if field.field_name is not None
                ),
                bind_name=case.bind_name,
            )
        raise UnsupportedHIRNode(case)

    def adapt_stmts(self, nodes: list[object]) -> list[Stmt]:
        """提供 TypeFlow 的 adapt_stmts 操作。"""
        local_functions = frozenset(
            node.name for node in nodes if isinstance(node, cy.HirFunction)
        )
        self._local_function_scopes.append(local_functions)
        self._push_alias_scope(nodes)
        try:
            return [self.adapt_stmt(node) for node in nodes]
        finally:
            self._pop_alias_scope()
            self._local_function_scopes.pop()

    def _adapt_local_function_expr(self, node: object) -> LocalFunctionExpr:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        return LocalFunctionExpr(
            node.name,
            tuple(self.adapt_param(param) for param in node.params),
            tuple(self.adapt_stmts(node.body)),
            self.adapt_type(node.return_type),
            site_key=id(node),
        )
