"""Control-flow state handling for HIR type inference."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirBinOp,
    HirBreak,
    HirContinue,
    HirFor,
    HirIf,
    HirIsinstance,
    HirMatch,
    HirPrimitiveType,
    HirCrefType,
    HirRefType,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirTupleType,
    HirUnionType,
    HirUnresolvedType,
    HirUnaryOp,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.match_narrowing import match_narrowing_key
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.semantic_analysis.match_flow import MatchFlowInferenceMixin
from cyc.mir.exception_abi import exception_record_value_type


class FlowInferenceMixin(MatchFlowInferenceMixin):
    """Track definite assignment and definite ref deletion across statements."""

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

    def _infer_while_stmt(self, stmt: HirWhile) -> None:
        self._infer_expr(stmt.cond)
        cond_value = self._const_bool(stmt.cond)
        if cond_value is False:
            return
        incoming = self._flow_snapshot()
        self._infer_flow_body(stmt.body)
        if cond_value is True:
            break_states = self._while_true_break_states(stmt.body, incoming)
            if break_states:
                self._flow_restore(self._flow_intersection(break_states))
                return
        self._flow_restore(incoming)

    def _while_true_break_states(
        self,
        body: list[HirStatement],
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> list[tuple[set[str], set[str], set[str], set[str]]]:
        self._flow_restore(incoming)
        return self._collect_break_states_in_block(body)

    def _collect_break_states_in_block(self, body: list[HirStatement]) -> list[tuple[set[str], set[str], set[str], set[str]]]:
        break_states: list[tuple[set[str], set[str], set[str], set[str]]] = []
        for child in body:
            if isinstance(child, HirBreak):
                break_states.append(self._flow_snapshot())
                return break_states
            if isinstance(child, (HirContinue, HirRaise, HirReturn)):
                return break_states
            if isinstance(child, HirIf):
                before_if = self._flow_snapshot()
                branch_breaks, fallthrough_state = self._collect_break_states_in_if(child, before_if)
                break_states.extend(branch_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            if isinstance(child, HirMatch):
                before_match = self._flow_snapshot()
                case_breaks, fallthrough_state = self._collect_break_states_in_match(child, before_match)
                break_states.extend(case_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            if isinstance(child, HirTry):
                before_try = self._flow_snapshot()
                try_breaks, fallthrough_state = self._collect_break_states_in_try(child, before_try)
                break_states.extend(try_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            self._infer_stmt(child)
        return break_states

    def _collect_break_states_in_if(
        self,
        stmt: HirIf,
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> tuple[
        list[tuple[set[str], set[str], set[str], set[str]]],
        tuple[set[str], set[str], set[str], set[str]] | None,
    ]:
        branch_specs = self._reachable_if_branch_specs(stmt)
        branch_breaks: list[tuple[set[str], set[str], set[str], set[str]]] = []
        fallthrough_states: list[tuple[set[str], set[str], set[str], set[str]]] = []
        for body in branch_specs:
            self._flow_restore(incoming)
            breaks = self._collect_break_states_in_block(body)
            branch_breaks.extend(breaks)
            if self._block_can_fallthrough(body):
                fallthrough_states.append(self._flow_snapshot())
        if not branch_specs or self._if_has_implicit_fallthrough(stmt):
            fallthrough_states.append(incoming)
        if not fallthrough_states:
            return branch_breaks, None
        return branch_breaks, self._flow_intersection(fallthrough_states)

    def _collect_break_states_in_match(
        self,
        stmt: HirMatch,
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> tuple[
        list[tuple[set[str], set[str], set[str], set[str]]],
        tuple[set[str], set[str], set[str], set[str]] | None,
    ]:
        case_breaks: list[tuple[set[str], set[str], set[str], set[str]]] = []
        fallthrough_states: list[tuple[set[str], set[str], set[str], set[str]]] = []
        has_wildcard = False
        for case in stmt.cases:
            if self._match_case_is_statically_unreachable(stmt, case):
                continue
            self._flow_restore(incoming)
            narrowed_subject = getattr(case, "narrowed_subject_decl", None)
            if isinstance(narrowed_subject, HirVarDecl):
                narrowed_type = self._match_case_narrowed_type(stmt, case)
                narrowed_subject.type_annotation = narrowed_type
                narrowed_subject.resolved_type = narrowed_type
                self._assigned.add(narrowed_subject.name)
            if case.bind_name:
                self._assigned.add(case.bind_name)
            self._mark_match_pattern_bindings_assigned(case)
            self._push_match_case_narrowing(stmt, case)
            try:
                case_breaks.extend(self._collect_break_states_in_block(case.body))
            finally:
                self._match_narrowing_stack.pop()
            if self._block_can_fallthrough(case.body):
                fallthrough_states.append(self._flow_snapshot())
            if case.kind == "wildcard":
                has_wildcard = True
                break
        if not has_wildcard:
            fallthrough_states.append(incoming)
        if not fallthrough_states:
            return case_breaks, None
        return case_breaks, self._flow_intersection(fallthrough_states)

    def _collect_break_states_in_try(
        self,
        stmt: HirTry,
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> tuple[
        list[tuple[set[str], set[str], set[str], set[str]]],
        tuple[set[str], set[str], set[str], set[str]] | None,
    ]:
        self._flow_restore(incoming)
        body_breaks = self._collect_break_states_in_block(stmt.body)
        body_state = self._flow_snapshot()
        all_branch_states = [body_state, *body_breaks]
        fallthrough_states = [body_state] if self._block_can_fallthrough(stmt.body) else []
        break_states = list(body_breaks)
        try_deleted_delta = body_state[1] - incoming[1]
        except_decls = getattr(stmt, "_except_decls", [])

        for index, (exc_type, as_name, body) in enumerate(stmt.except_clauses):
            self._flow_restore(incoming)
            self._deleted_refs.update(try_deleted_delta)
            self._check_except_exception_type(exc_type)
            if as_name:
                except_decl = except_decls[index] if index < len(except_decls) else None
                if isinstance(except_decl, HirVarDecl):
                    except_decl.resolved_type = self._except_binding_inferred_type(exc_type, except_decl)
                self._assigned.add(as_name)
            self._except_depth += 1
            try:
                except_breaks = self._collect_break_states_in_block(body)
                assigned, deleted_refs, local_receivers, self_ref_receivers = self._flow_snapshot()
            finally:
                self._except_depth -= 1
            if as_name and as_name not in incoming[0]:
                assigned.discard(as_name)
                local_receivers.discard(as_name)
                self_ref_receivers.discard(as_name)
            except_state = (assigned, deleted_refs, local_receivers, self_ref_receivers)
            break_states.extend(except_breaks)
            all_branch_states.extend([except_state, *except_breaks])
            if self._block_can_fallthrough(body):
                fallthrough_states.append(except_state)

        all_branch_state = self._flow_intersection(all_branch_states)
        post_try_state = self._flow_intersection(fallthrough_states) if fallthrough_states else incoming
        if not stmt.finally_body:
            return break_states, post_try_state if fallthrough_states else None

        self._flow_restore(all_branch_state)
        self._infer_flow_body(stmt.finally_body)
        after_finally_state = self._flow_snapshot()
        if not self._block_can_fallthrough(stmt.finally_body):
            return [], None
        finally_assigned = after_finally_state[0] - all_branch_state[0]
        finally_deleted_refs = after_finally_state[1] - all_branch_state[1]
        finally_local_receivers = after_finally_state[2] - all_branch_state[2]
        finally_self_ref_receivers = after_finally_state[3] - all_branch_state[3]
        break_states = [
            (
                assigned | finally_assigned,
                deleted_refs | finally_deleted_refs,
                local_receivers | finally_local_receivers,
                self_ref_receivers | finally_self_ref_receivers,
            )
            for assigned, deleted_refs, local_receivers, self_ref_receivers in break_states
        ]
        fallthrough_state = (
            post_try_state[0] | finally_assigned,
            post_try_state[1] | finally_deleted_refs,
            post_try_state[2] | finally_local_receivers,
            post_try_state[3] | finally_self_ref_receivers,
        ) if fallthrough_states else None
        return break_states, fallthrough_state

    def _reachable_if_branch_specs(self, stmt: HirIf) -> list[list[HirStatement]]:
        specs: list[list[HirStatement]] = []
        fallthrough_possible = True
        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            specs.append(stmt.then_body)
        if cond_value is True:
            fallthrough_possible = False
        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            self._infer_expr(cond)
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                specs.append(body)
            if cond_value is True:
                fallthrough_possible = False
        if stmt.else_body and fallthrough_possible:
            specs.append(stmt.else_body)
        return specs

    def _if_has_implicit_fallthrough(self, stmt: HirIf) -> bool:
        fallthrough_possible = True
        cond_value = self._const_bool(stmt.cond)
        if cond_value is True:
            fallthrough_possible = False
        for cond, _body in stmt.elif_clauses:
            if not fallthrough_possible:
                return False
            cond_value = self._const_bool(cond)
            if cond_value is True:
                fallthrough_possible = False
        return fallthrough_possible and stmt.else_body is None

    def _block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        for child in body:
            if self._stmt_stops_current_flow(child):
                return False
            if isinstance(child, HirIf):
                branch_specs = self._reachable_if_branch_specs(child)
                if not branch_specs or self._if_has_implicit_fallthrough(child):
                    continue
                if not any(self._block_can_fallthrough(branch) for branch in branch_specs):
                    return False
            if isinstance(child, HirWhile):
                if not self._while_can_fallthrough(child):
                    return False
        return True

    def _if_can_fallthrough(self, stmt: HirIf) -> bool:
        branch_specs = self._reachable_if_branch_specs(stmt)
        if not branch_specs or self._if_has_implicit_fallthrough(stmt):
            return True
        return any(self._block_can_fallthrough(branch) for branch in branch_specs)

    def _while_can_fallthrough(self, stmt: HirWhile) -> bool:
        cond_value = self._const_bool(stmt.cond)
        if cond_value is not True:
            return True
        if self._block_can_fallthrough(stmt.body):
            return True

        incoming = self._flow_snapshot()
        try:
            return bool(self._while_true_break_states(stmt.body, incoming))
        finally:
            self._flow_restore(incoming)

    def _stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        if isinstance(stmt, (HirBreak, HirContinue, HirRaise, HirReturn)):
            return True
        if isinstance(stmt, HirIf):
            return not self._if_can_fallthrough(stmt)
        if isinstance(stmt, HirWhile):
            return not self._while_can_fallthrough(stmt)
        if isinstance(stmt, HirMatch):
            return not self._match_can_fallthrough(stmt)
        if isinstance(stmt, HirTry):
            return not self._try_can_fallthrough(stmt)
        return False

    def _const_bool(self, expr) -> bool | None:
        isinstance_value = self._static_isinstance_bool(expr)
        if isinstance_value is not None:
            return isinstance_value
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            operand_value = self._const_bool(expr.operand)
            if operand_value is not None:
                return not operand_value
            return None
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left = self._const_bool(expr.left)
            if expr.op == "and":
                if left is False:
                    return False
                if left is True:
                    return self._const_bool(expr.right)
                return None
            if left is True:
                return True
            if left is False:
                return self._const_bool(expr.right)
            return None
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

    def _static_isinstance_bool(self, expr) -> bool | None:
        if not isinstance(expr, HirIsinstance):
            return None
        subject_type = self._resolve_type(getattr(expr.expr, "resolved_type", None))
        if subject_type is None:
            return None
        if self._is_dynamic_isinstance_subject_type(subject_type):
            return None
        return self._static_type_matches_isinstance(subject_type, self._resolve_type(expr.type))

    def _static_type_matches_isinstance(self, subject_type, target_type) -> bool | None:
        subject_type = self._resolve_type(subject_type)
        target_type = self._resolve_type(target_type)
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            subject_type = self._resolve_type(subject_type.inner)
        if isinstance(target_type, HirUnionType):
            saw_static = False
            for member in target_type.members:
                result = self._static_type_matches_isinstance(subject_type, self._resolve_type(member))
                if result is True:
                    return True
                if result is not None:
                    saw_static = True
            return False if saw_static else None
        if isinstance(subject_type, HirTupleType) and isinstance(target_type, HirTupleType):
            if len(subject_type.elements) != len(target_type.elements):
                return False
            return all(
                repr(self._resolve_type(subject_elem)) == repr(self._resolve_type(target_elem))
                for subject_elem, target_elem in zip(subject_type.elements, target_type.elements)
            )
        if isinstance(subject_type, HirPrimitiveType) and isinstance(target_type, HirPrimitiveType):
            return subject_type.kind == target_type.kind
        if isinstance(subject_type, HirUnresolvedType) and self._is_protocol_type(target_type):
            if subject_type.name in getattr(self, "_classes", {}):
                return self._class_satisfies_protocol(subject_type, target_type)
        if isinstance(subject_type, HirUnresolvedType) and isinstance(target_type, HirUnresolvedType):
            if subject_type.name in getattr(self, "_classes", {}) and target_type.name in getattr(self, "_classes", {}):
                if self._is_subclass(subject_type.name, target_type.name):
                    return True
                interface_result = self._class_satisfies_class_interface(subject_type, target_type)
                if interface_result is not None:
                    return interface_result
                if self._class_interface_target_has_surface(target_type):
                    return None
                return False
        if isinstance(subject_type, HirUnresolvedType) and self._is_class_interface_type(target_type):
            if subject_type.name in getattr(self, "_classes", {}):
                return self._class_satisfies_class_interface(subject_type, target_type)
        return None

    def _is_dynamic_isinstance_subject_type(self, typ) -> bool:
        if isinstance(typ, (HirVrefType, HirVariantType, HirUnionType)):
            return True
        return False

    def _infer_for_stmt_flow(self, stmt: HirFor) -> None:
        incoming = self._flow_snapshot()
        self._infer_for_stmt(stmt)
        self._flow_restore(incoming)

    def _infer_try_stmt(self, stmt: HirTry) -> None:
        incoming = self._flow_snapshot()
        self._infer_predeclared_variant_unions(stmt)

        body_state = self._infer_flow_body(stmt.body)
        all_branch_states = [body_state]
        fallthrough_states = [body_state] if self._block_can_fallthrough(stmt.body) else []
        try_deleted_delta = body_state[1] - incoming[1]
        except_decls = getattr(stmt, "_except_decls", [])

        for index, (exc_type, as_name, body) in enumerate(stmt.except_clauses):
            self._flow_restore(incoming)
            self._deleted_refs.update(try_deleted_delta)
            self._check_except_exception_type(exc_type)
            if as_name:
                except_decl = except_decls[index] if index < len(except_decls) else None
                if isinstance(except_decl, HirVarDecl):
                    except_decl.resolved_type = self._except_binding_inferred_type(exc_type, except_decl)
                self._assigned.add(as_name)
            self._except_depth += 1
            try:
                assigned, deleted_refs, local_receivers, self_ref_receivers = self._infer_flow_body(body)
            finally:
                self._except_depth -= 1
            if as_name and as_name not in incoming[0]:
                assigned.discard(as_name)
                local_receivers.discard(as_name)
                self_ref_receivers.discard(as_name)
            except_state = (assigned, deleted_refs, local_receivers, self_ref_receivers)
            all_branch_states.append(except_state)
            if self._block_can_fallthrough(body):
                fallthrough_states.append(except_state)

        all_branch_state = self._flow_intersection(all_branch_states)
        if fallthrough_states:
            post_try_state = self._flow_intersection(fallthrough_states)
        else:
            post_try_state = incoming
        if stmt.finally_body:
            self._flow_restore(all_branch_state)
            self._infer_flow_body(stmt.finally_body)
            after_finally_state = self._flow_snapshot()
            finally_assigned = after_finally_state[0] - all_branch_state[0]
            finally_deleted_refs = after_finally_state[1] - all_branch_state[1]
            finally_local_receivers = after_finally_state[2] - all_branch_state[2]
            finally_self_ref_receivers = after_finally_state[3] - all_branch_state[3]
            self._flow_restore((
                post_try_state[0] | finally_assigned,
                post_try_state[1] | finally_deleted_refs,
                post_try_state[2] | finally_local_receivers,
                post_try_state[3] | finally_self_ref_receivers,
            ))
        else:
            self._flow_restore(post_try_state)

    def _try_can_fallthrough(self, stmt: HirTry) -> bool:
        if stmt.finally_body and not self._block_can_fallthrough(stmt.finally_body):
            return False
        if self._block_can_fallthrough(stmt.body):
            return True
        return any(self._block_can_fallthrough(body) for _exc_type, _as_name, body in stmt.except_clauses)

    def _except_binding_inferred_type(self, exc_type: str, except_decl: HirVarDecl) -> HirUnresolvedType | HirRefType:
        if except_decl.type_annotation is not None:
            return self._resolve_type(except_decl.type_annotation)
        if exc_type in getattr(self, "_classes", {}):
            return HirRefType(inner=HirUnresolvedType(name=exc_type))
        return exception_record_value_type()

    def _check_except_exception_type(self, exc_type: str) -> None:
        if exc_type in BUILTIN_EXCEPTIONS:
            return
        if exc_type in getattr(self, "_classes", {}) and self._is_exception_class_name(exc_type):
            return
        raise self._type_error_cls(f"except type {exc_type} must inherit BaseException")
