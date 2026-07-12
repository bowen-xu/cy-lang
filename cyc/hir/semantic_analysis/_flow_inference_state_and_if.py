"""Flow inference 的 state_and_if 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.flow import (
    HirIf,
    HirIsinstance,
    HirStatement,
    HirUnaryOp,
    HirUnionType,
    HirVarDecl,
    HirVariantType,
    match_narrowing_key,
)


class _FlowInferenceStateAndIf:
    """封装控制流推导的 state_and_if 阶段。"""

    def _flow_snapshot(self) -> tuple[set[str], set[str], set[str], set[str]]:
        return (
            set(self._assigned),
            set(self._deleted_refs),
            set(getattr(self, "_destructor_local_constructor_receivers", set())),
            set(getattr(self, "_destructor_self_ref_receivers", set())),
        )

    def _flow_restore(self, snapshot: tuple[set[str], set[str], set[str], set[str]]) -> None:
        assigned, deleted_refs, destructor_local_receivers, destructor_self_ref_receivers = snapshot
        self._assigned = set(assigned)
        self._deleted_refs = set(deleted_refs)
        self._destructor_local_constructor_receivers = set(destructor_local_receivers)
        self._destructor_self_ref_receivers = set(destructor_self_ref_receivers)

    def _flow_intersection(
        self,
        snapshots: list[tuple[set[str], set[str], set[str], set[str]]],
    ) -> tuple[set[str], set[str], set[str], set[str]]:
        if not snapshots:
            return set(), set(), set(), set()
        assigned_sets = [assigned for assigned, _, _, _ in snapshots]
        deleted_sets = [deleted_refs for _, deleted_refs, _, _ in snapshots]
        local_receiver_sets = [local_receivers for _, _, local_receivers, _ in snapshots]
        self_ref_receiver_sets = [self_ref_receivers for _, _, _, self_ref_receivers in snapshots]
        return (
            set.intersection(*assigned_sets),
            set.intersection(*deleted_sets),
            set.intersection(*local_receiver_sets),
            set.intersection(*self_ref_receiver_sets),
        )

    def _infer_flow_body(self, body) -> tuple[set[str], set[str], set[str], set[str]]:
        for stmt in body:
            self._infer_stmt(stmt)
            if self._stmt_stops_current_flow(stmt):
                break
        return self._flow_snapshot()

    def _infer_if_stmt(self, stmt: HirIf) -> None:
        self._infer_predeclared_variant_unions(stmt)
        incoming = self._flow_snapshot()
        self._infer_expr(stmt.cond)
        self._flow_restore(incoming)
        fallthrough_states: list[tuple[set[str], set[str], set[str], set[str]]] = []
        fallthrough_possible = True
        failed_conditions = []

        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            self._flow_restore(incoming)
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            self._push_if_isinstance_narrowing(stmt.cond, truthy=True)
            try:
                branch_state = self._infer_flow_body(stmt.then_body)
            finally:
                self._match_narrowing_stack = self._match_narrowing_stack[:narrowing_len]
            if self._block_can_fallthrough(stmt.then_body):
                fallthrough_states.append(branch_state)
        if cond_value is True:
            fallthrough_possible = False
        else:
            failed_conditions.append(stmt.cond)

        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            self._flow_restore(incoming)
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            self._infer_expr(cond)
            self._match_narrowing_stack = self._match_narrowing_stack[:narrowing_len]
            self._flow_restore(incoming)
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                self._flow_restore(incoming)
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                self._push_if_isinstance_narrowing(cond, truthy=True)
                try:
                    branch_state = self._infer_flow_body(body)
                finally:
                    self._match_narrowing_stack = self._match_narrowing_stack[:narrowing_len]
                if self._block_can_fallthrough(body):
                    fallthrough_states.append(branch_state)
            if cond_value is True:
                fallthrough_possible = False
            else:
                failed_conditions.append(cond)

        if stmt.else_body and fallthrough_possible:
            self._flow_restore(incoming)
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            try:
                branch_state = self._infer_flow_body(stmt.else_body)
            finally:
                self._match_narrowing_stack = self._match_narrowing_stack[:narrowing_len]
            if self._block_can_fallthrough(stmt.else_body):
                fallthrough_states.append(branch_state)
        elif fallthrough_possible:
            fallthrough_states.append((set(incoming[0]), set(incoming[1]), set(incoming[2]), set(incoming[3])))

        if fallthrough_states:
            self._flow_restore(self._flow_intersection(fallthrough_states))
        else:
            self._flow_restore(incoming)

    def _push_if_condition_narrowings(self, conditions, *, truthy: bool) -> None:
        for cond in conditions:
            self._push_if_isinstance_narrowing(cond, truthy=truthy)

    def _push_if_isinstance_narrowing(self, cond, *, truthy: bool) -> None:
        snapshot = self._flow_snapshot()
        try:
            narrowing = self._if_isinstance_narrowing(cond, truthy=truthy) or {}
        finally:
            self._flow_restore(snapshot)
        self._match_narrowing_stack.append(narrowing)

    def _if_isinstance_narrowing(self, cond, *, truthy: bool) -> dict[str, object] | None:
        if isinstance(cond, HirUnaryOp) and cond.op == "not":
            return self._if_isinstance_narrowing(cond.operand, truthy=not truthy)
        if not isinstance(cond, HirIsinstance):
            return None
        key = match_narrowing_key(cond.expr)
        if key is None:
            return None
        subject_type = self._match_narrowed_expr_type(cond.expr) or cond.expr.resolved_type
        narrowed_type = self._isinstance_narrowed_type(subject_type, cond.type, truthy=truthy)
        if narrowed_type is None:
            return None
        return {key: narrowed_type}

    def _isinstance_narrowed_type(self, subject_type, target_type, *, truthy: bool = True):
        subject_type = self._resolve_type(subject_type)
        target_type = self._resolve_type(target_type)
        if isinstance(subject_type, HirVariantType):
            targets = target_type.members if isinstance(target_type, HirUnionType) else [target_type]
            matches = []
            misses = []
            for member in subject_type.members:
                matched = False
                for target in targets:
                    if self._static_type_matches_isinstance(member, target) is True:
                        matched = True
                        break
                if matched:
                    matches.append(self._resolve_type(member))
                else:
                    misses.append(self._resolve_type(member))
            selected = matches if truthy else misses
            if not matches or len(matches) == len(subject_type.members):
                return None
            if len(selected) == len(subject_type.members):
                return None
            if len(selected) == 1:
                return None if self._is_none_type(selected[0]) else selected[0]
            return HirVariantType(members=selected)
        return None

    def _infer_predeclared_variant_unions(self, stmt: HirStatement) -> None:
        for decl in self._predeclared_variant_union_decls(stmt):
            if decl.type_annotation is None:
                continue
            decl.type_annotation = self._resolve_type(decl.type_annotation)
            decl.resolved_type = decl.type_annotation

    def _predeclared_variant_union_decls(self, stmt: HirStatement) -> list[HirVarDecl]:
        decls: list[HirVarDecl] = []
        seen: set[int] = set()
        for decl in getattr(stmt, "_predeclare_explicit_variant_union_decls", []) or []:
            if id(decl) in seen:
                continue
            seen.add(id(decl))
            decls.append(decl)
        return decls
