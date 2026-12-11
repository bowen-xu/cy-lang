"""Resolves local type aliases and type-object branch writes."""

from __future__ import annotations

from typing import cast, override

from cyc.hir.generic_subscript_fallback import generic_subscript_fallback_index
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirGenericClassType,
    HirIf,
    HirNameRef,
    HirNode,
    HirStatement,
    HirSubscript,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.semantic_analysis.name_resolution_statement_host import (
    StatementNameResolutionMixinBase,
)

__all__: list[str] = ["TypeAliasNameResolutionMixin"]


class TypeAliasNameResolutionMixin(StatementNameResolutionMixinBase):
    """Encapsulates name-binding rules related to type_object_and_alias."""

    @override
    def _type_object_union_writes_in_branch(
        self, body: list[HirStatement]
    ) -> dict[str, list[tuple[HirVarDecl, HirType]]]:
        writes: dict[str, list[tuple[HirVarDecl, HirType]]] = {}
        repeated_names: set[str] = set()
        for stmt in body:
            stmt_writes = self._type_object_union_writes_in_statement(stmt)
            if not stmt_writes:
                continue
            for name, candidates in stmt_writes.items():
                if name in writes or name in repeated_names:
                    _ = writes.pop(name, None)
                    repeated_names.add(name)
                    continue
                writes[name] = candidates
        return writes

    def _type_object_union_writes_in_statement(
        self,
        stmt: HirStatement,
    ) -> dict[str, list[tuple[HirVarDecl, HirType]]] | None:
        if isinstance(stmt, HirVarDecl):
            if stmt.type_annotation is not None or stmt.initializer is None:
                return None
            target = self._class_target_name_ref(stmt.initializer)
            if target is None:
                return None
            member_type = HirTypeObjectType(inner=HirUnresolvedType(name=target.name))
            return {stmt.name: [(stmt, member_type)]}
        if isinstance(stmt, HirIf):
            return self._type_object_union_writes_from_nested_if(stmt)
        return None

    def _type_object_union_writes_from_nested_if(
        self,
        stmt: HirIf,
    ) -> dict[str, list[tuple[HirVarDecl, HirType]]] | None:
        branches = self._if_type_object_union_branches(
            stmt, require_distinct_classes=False
        )
        if not branches:
            return None
        name = next(iter(branches[0]))
        candidates: list[tuple[HirVarDecl, HirType]] = []
        for writes in branches:
            candidates.extend(writes[name])
        return {name: candidates}

    def _if_type_object_union_branches(
        self,
        stmt: HirIf,
        *,
        require_distinct_classes: bool = True,
    ) -> list[dict[str, list[tuple[HirVarDecl, HirType]]]] | None:
        if self._if_variant_union_has_implicit_fallthrough(stmt):
            return None
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        return self._type_object_union_branches_from_bodies(
            branch_bodies,
            require_distinct_classes=require_distinct_classes,
        )

    @override
    def _resolve_type_alias_stmt(self, stmt: HirTypeAlias) -> None:
        existing = self._current_scope.lookup_local(stmt.name)
        if existing is not None and existing is not stmt:
            raise self._name_error(
                f"Type alias {stmt.name} redefines an existing local symbol"
            )
        self._current_scope.define(stmt.name, stmt)
        self._resolve_type_exprs(stmt.target_type)

    @override
    def _type_alias_stmt_subscript_fallback(
        self,
        stmt: HirTypeAlias,
    ) -> HirTypeAlias | HirVarDecl:
        target = stmt.target_type
        if not isinstance(target, HirGenericClassType) or len(target.type_args) != 1:
            return stmt
        resolved = self._current_scope.lookup(target.name)
        if isinstance(resolved, (HirClass, HirTypeAlias)):
            return stmt
        if isinstance(resolved, HirVarDecl) and isinstance(
            resolved.type_alias_target,
            HirTypeAlias,
        ):
            return stmt
        index = self._subscript_fallback_index_from_type_arg(target.type_args[0])
        obj = HirNameRef(name=target.name, resolved_def=resolved)
        obj.scope = cast(
            "SemanticScopeView[HirNode, HirNode]", cast(object, self._current_scope)
        )
        initializer = HirSubscript(obj=obj, index=index)
        initializer.scope = cast(
            "SemanticScopeView[HirNode, HirNode]", cast(object, self._current_scope)
        )
        decl = HirVarDecl(name=stmt.name, initializer=initializer)
        decl.scope = cast(
            "SemanticScopeView[HirNode, HirNode]", cast(object, self._current_scope)
        )
        return decl

    def _subscript_fallback_index_from_type_arg(
        self, type_arg: HirType
    ) -> HirExpression:
        scope = cast(
            "SemanticScopeView[HirNode, HirNode]", cast(object, self._current_scope)
        )
        index = generic_subscript_fallback_index(type_arg, scope)
        if index is not None:
            return index
        raise self._name_error(
            "Name[...] is not a type alias when Name resolves to a value"
        )
