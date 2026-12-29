"""Resolve match pattern bindings and join branch-local variables."""

from __future__ import annotations

from typing import override

from cyc.hir.match_coverage import (
    match_case_guard_value,
    match_case_is_exhaustive_wildcard,
)
from cyc.hir.nodes import (
    HirIf,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirScope,
    HirStatement,
    HirType,
    HirUnionType,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.name_resolution_statement_host import (
    StatementNameResolutionMixinBase,
)
from cyc.hir.type_identity import CanonicalTypeKey, semantic_type_key

__all__: list[str] = ["MatchBindingNameResolutionMixin"]


class MatchBindingNameResolutionMixin(StatementNameResolutionMixinBase):
    """Encapsulate name-binding rules for match_and_join."""

    @override
    def _resolve_match_stmt(self, stmt: HirMatch) -> None:
        self._resolve_expr(stmt.subject)
        for case in stmt.cases:
            self._resolve_match_case_pattern(case)
        self._prepare_match_variant_union_bindings(stmt)
        self._prepare_match_joined_local_bindings(stmt)
        candidate_names: set[str] = set()
        for case in stmt.cases:
            _collect_pattern_binding_names(case, candidate_names)
        pre_match_function_vars = {
            name
            for name in candidate_names
            if isinstance(
                self._current_scope.lookup_in_function_scope(name),
                HirVarDecl,
            )
        }
        for case in stmt.cases:
            previous_scope = self._current_scope
            binding_scope = previous_scope.binding_scope()
            case_scope = HirScope(parent=previous_scope, is_lexical_subscope=True)
            case_is_isolated = (
                case.guard is None or match_case_guard_value(case) is True
            ) and not self._name_resolution_block_can_fallthrough(case.body)
            # Temporarily hold the case-local scope during match case resolution.
            self._current_scope = case_scope  # pyright: ignore[reportUnannotatedClassAttribute]
            self._define_match_case_subject_narrowing(stmt, case)
            self._define_match_case_binding(
                case,
                previous_scope=previous_scope,
                binding_scope=binding_scope,
                case_scope=case_scope,
                pre_match_function_vars=pre_match_function_vars,
                case_is_isolated=case_is_isolated,
            )
            self._define_match_pattern_bindings(
                case,
                previous_scope=previous_scope,
                binding_scope=binding_scope,
                case_scope=case_scope,
                pre_match_function_vars=pre_match_function_vars,
                case_is_isolated=case_is_isolated,
            )
            if case.guard is not None:
                self._resolve_expr(case.guard)
            for index, child in enumerate(case.body):
                case.body[index] = self._resolve_stmt(child)
            self._current_scope = previous_scope

    def _prepare_match_variant_union_bindings(self, stmt: HirMatch) -> None:
        branches = self._match_explicit_variant_union_branches(stmt)
        if not branches:
            return
        self._prepare_explicit_variant_union_binding(stmt, branches)

    def _prepare_match_joined_local_bindings(self, stmt: HirMatch) -> None:
        if stmt.predeclared_variant_union_decls:
            binding_scope = self._current_scope.binding_scope()
            for joined_decl in stmt.predeclared_variant_union_decls:
                self._resolve_type_exprs(joined_decl.type_annotation)
                if (
                    self._current_scope.lookup_in_function_scope(joined_decl.name)
                    is None
                ):
                    binding_scope.define(joined_decl.name, joined_decl)
            return
        branches = self._match_joined_local_branches(stmt)
        if not branches:
            return
        self._prepare_unannotated_joined_local_binding(stmt, branches)

    @override
    def _prepare_unannotated_joined_local_binding(
        self,
        stmt: HirStatement,
        branches: list[dict[str, list[HirVarDecl]]],
    ) -> None:
        name = next(iter(branches[0]))
        if self._current_scope.lookup_in_function_scope(name) is not None:
            return
        joined_decl = HirVarDecl(name=name)
        self._current_scope.binding_scope().define(name, joined_decl)
        stmt.predeclared_variant_union_decls = [joined_decl]
        for writes in branches:
            for decl in writes[name]:
                decl.is_redefinition = True
                decl.redefined_target = joined_decl
                decl.is_variant_union_initial_write = True

    def _match_explicit_variant_union_branches(
        self, stmt: HirMatch
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        branch_bodies = self._match_covered_branch_bodies(stmt)
        if branch_bodies is None:
            return None
        return self._explicit_variant_union_branches_from_bodies(branch_bodies)

    def _match_joined_local_branches(
        self, stmt: HirMatch
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        branch_bodies = self._match_covered_branch_bodies(stmt)
        if branch_bodies is None:
            return None
        return self._joined_local_branches_from_bodies(branch_bodies)

    @override
    def _joined_local_branches_from_bodies(
        self,
        branch_bodies: list[list[HirStatement]],
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        if len(branch_bodies) < 2:
            return None
        per_branch = [
            self._joined_local_decls_in_branch(body) for body in branch_bodies
        ]
        common_names = set(per_branch[0])
        for writes in per_branch[1:]:
            common_names &= set(writes)
        if len(common_names) != 1:
            return None
        name = next(iter(common_names))
        for writes in per_branch:
            if len(writes[name]) != 1:
                return None
        return [{name: writes[name]} for writes in per_branch]

    def _joined_local_decls_in_branch(
        self, body: list[HirStatement]
    ) -> dict[str, list[HirVarDecl]]:
        writes: dict[str, list[HirVarDecl]] = {}
        repeated_names: set[str] = set()
        for stmt in body:
            stmt_writes = self._joined_local_decls_in_statement(stmt)
            if not stmt_writes:
                continue
            for name, candidates in stmt_writes.items():
                if name in writes or name in repeated_names:
                    _ = writes.pop(name, None)
                    repeated_names.add(name)
                    continue
                writes[name] = candidates
        return writes

    def _joined_local_decls_in_statement(
        self,
        stmt: HirStatement,
    ) -> dict[str, list[HirVarDecl]] | None:
        if isinstance(stmt, HirVarDecl):
            if stmt.initializer is None:
                return None
            return {stmt.name: [stmt]}
        if isinstance(stmt, HirIf):
            return self._joined_local_decls_from_nested_if(stmt)
        return None

    def _joined_local_decls_from_nested_if(
        self,
        stmt: HirIf,
    ) -> dict[str, list[HirVarDecl]] | None:
        branches = self._if_explicit_variant_union_branches(stmt)
        if not branches:
            return None
        name = next(iter(branches[0]))
        candidates: list[HirVarDecl] = []
        for writes in branches:
            candidates.extend(writes[name])
        return {name: candidates}

    def _match_type_object_union_branches(
        self, stmt: HirMatch
    ) -> list[dict[str, list[tuple[HirVarDecl, HirType]]]] | None:
        branch_bodies = self._match_covered_branch_bodies(stmt)
        if branch_bodies is None:
            return None
        return self._type_object_union_branches_from_bodies(branch_bodies)

    def _match_covered_branch_bodies(
        self, stmt: HirMatch
    ) -> list[list[HirStatement]] | None:
        if not stmt.cases:
            return None
        branch_bodies: list[list[HirStatement]] = []
        has_wildcard = False
        for case_index, case in enumerate(stmt.cases):
            if match_case_guard_value(case) is False:
                continue
            branch_bodies.append(case.body)
            if match_case_is_exhaustive_wildcard(
                case,
                stmt.cases[case_index - 1] if case_index else None,
            ):
                has_wildcard = True
                break
        if not has_wildcard:
            return None
        return branch_bodies

    @override
    def _type_object_union_branches_from_bodies(
        self,
        branch_bodies: list[list[HirStatement]],
        *,
        require_distinct_classes: bool = True,
    ) -> list[dict[str, list[tuple[HirVarDecl, HirType]]]] | None:
        if len(branch_bodies) < 2:
            return None
        per_branch = [
            self._type_object_union_writes_in_branch(body) for body in branch_bodies
        ]
        common_names = set(per_branch[0])
        for writes in per_branch[1:]:
            common_names &= set(writes)
        if len(common_names) != 1:
            return None
        name = next(iter(common_names))
        seen_members: set[CanonicalTypeKey] = set()
        for writes in per_branch:
            for _decl, member_type in writes[name]:
                seen_members.add(semantic_type_key(member_type))
        if require_distinct_classes and len(seen_members) < 2:
            return None
        return [{name: writes[name]} for writes in per_branch]

    def _resolve_match_case_pattern(self, case: HirMatchCase) -> None:
        if case.pattern_expr is not None:
            self._resolve_expr(case.pattern_expr)
        if case.pattern_type is not None:
            self._resolve_type_exprs(case.pattern_type)
        for element in case.pattern_elements:
            self._resolve_match_case_pattern(element)
        for field in case.pattern_fields:
            self._resolve_match_case_pattern(field)

    def _define_match_case_binding(
        self,
        case: HirMatchCase,
        *,
        previous_scope: HirScope,
        binding_scope: HirScope,
        case_scope: HirScope,
        pre_match_function_vars: set[str],
        case_is_isolated: bool,
    ) -> None:
        name = case.bind_name
        if not name:
            return
        if case_is_isolated and name not in pre_match_function_vars:
            existing_in_case = case_scope.lookup_local(name)
            decl = HirVarDecl(name=name)
            decl.is_case_local_match_binding = True
            if (
                isinstance(existing_in_case, HirVarDecl)
                and existing_in_case.is_case_local_match_binding
            ):
                decl.is_redefinition = True
                decl.redefined_target = existing_in_case
            else:
                if (
                    previous_scope.lookup_in_function_scope(name) is None
                    and previous_scope.lookup(name) is not None
                ):
                    self._check_implicit_local_write_after_outer_read(name)
                case_scope.define(name, decl)
            case.bind_decl = decl
            return
        existing_in_function = previous_scope.lookup_in_function_scope(name)
        decl = HirVarDecl(name=name)
        if isinstance(existing_in_function, HirVarDecl):
            decl.is_redefinition = True
            decl.redefined_target = existing_in_function
        else:
            if (
                existing_in_function is None
                and previous_scope.lookup(name) is not None
            ):
                self._check_implicit_local_write_after_outer_read(name)
            binding_scope.define(name, decl)
        case.bind_decl = decl

    def _define_match_pattern_bindings(
        self,
        case: HirMatchCase,
        *,
        previous_scope: HirScope,
        binding_scope: HirScope,
        case_scope: HirScope,
        pre_match_function_vars: set[str],
        case_is_isolated: bool,
    ) -> None:
        for element in case.pattern_elements:
            self._define_match_case_binding(
                element,
                previous_scope=previous_scope,
                binding_scope=binding_scope,
                case_scope=case_scope,
                pre_match_function_vars=pre_match_function_vars,
                case_is_isolated=case_is_isolated,
            )
            self._define_match_pattern_bindings(
                element,
                previous_scope=previous_scope,
                binding_scope=binding_scope,
                case_scope=case_scope,
                pre_match_function_vars=pre_match_function_vars,
                case_is_isolated=case_is_isolated,
            )
        for field in case.pattern_fields:
            self._define_match_case_binding(
                field,
                previous_scope=previous_scope,
                binding_scope=binding_scope,
                case_scope=case_scope,
                pre_match_function_vars=pre_match_function_vars,
                case_is_isolated=case_is_isolated,
            )
            self._define_match_pattern_bindings(
                field,
                previous_scope=previous_scope,
                binding_scope=binding_scope,
                case_scope=case_scope,
                pre_match_function_vars=pre_match_function_vars,
                case_is_isolated=case_is_isolated,
            )

    def _define_match_case_subject_narrowing(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> None:
        if case.kind != "type" or not isinstance(stmt.subject, HirNameRef):
            return
        if isinstance(case.pattern_type, HirUnionType):
            return
        original = stmt.subject.resolved_def
        if not isinstance(original, HirVarDecl):
            return
        narrowed = HirVarDecl(name=stmt.subject.name, type_annotation=case.pattern_type)
        case.narrowed_subject_decl = narrowed
        self._current_scope.define(stmt.subject.name, narrowed)


def _collect_pattern_binding_names(case: HirMatchCase, out: set[str]) -> None:
    """Collect all ``as`` binding names declared in ``case`` and its subpatterns."""
    if case.bind_name:
        out.add(case.bind_name)
    for child in (*case.pattern_elements, *case.pattern_fields):
        _collect_pattern_binding_names(child, out)
