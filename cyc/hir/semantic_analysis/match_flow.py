"""HIR flow/type inference helpers for match statements."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

from cyc.hir.match_coverage import (
    match_case_guard_value,
    match_case_is_exhaustive_wildcard,
)
from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.match_patterns import (
    tuple_pattern_fixed_element_indexes,
    tuple_pattern_matches_arity,
    tuple_pattern_matching_tuple_members,
    tuple_pattern_rest_index,
    tuple_pattern_rest_type,
)
from cyc.hir.nodes import (
    HirBinOp,
    HirCrefType,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.semantic_analysis.flow_contract import FlowState
from cyc.hir.type_identity import semantic_types_equal

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.match_flow_host import MatchFlowInferenceHost

    _MatchFlowInferenceMixinBase = MatchFlowInferenceHost
else:

    class _MatchFlowInferenceMixinBase:
        pass


__all__: list[str] = ["MatchFlowInferenceMixin"]


class MatchFlowInferenceMixin(_MatchFlowInferenceMixinBase, ABC):
    """Infer match/case pattern types and case-local assignment flow."""

    def _infer_match_stmt(self, stmt: HirMatch) -> None:
        self._infer_predeclared_variant_unions(stmt)
        unannotated_joined = self._unannotated_joined_decls(stmt)
        joined_branch_types: dict[int, list[HirType]] = {
            id(decl): [] for decl in unannotated_joined
        }
        self._infer_expr(stmt.subject)
        stmt.subject_type = stmt.subject.resolved_type
        incoming = self._flow_snapshot()
        fallthrough_states: list[FlowState] = []
        has_wildcard = False

        for case_index, case in enumerate(stmt.cases):
            self._flow_restore(incoming)
            self._infer_match_case_pattern(stmt, case)
            narrowed_subject = case.narrowed_subject_decl
            if isinstance(narrowed_subject, HirVarDecl):
                narrowed_type = self._match_case_narrowed_type(stmt, case)
                narrowed_subject.type_annotation = narrowed_type
                narrowed_subject.resolved_type = narrowed_type
                self._assigned.add(narrowed_subject.name)
            case_bind_names = self._destructor_bound_names_in_match_case(case)
            if case.bind_name:
                self._assigned.add(case.bind_name)
            self._mark_match_pattern_bindings_assigned(case)
            if case_bind_names:
                self._destructor_local_constructor_receivers.difference_update(
                    case_bind_names
                )
                self._destructor_self_ref_receivers.difference_update(case_bind_names)
            self._infer_match_case_guard(case)
            if self._match_case_is_statically_unreachable(stmt, case):
                continue
            narrowing_len = len(self._match_narrowing_stack)
            self._push_match_case_narrowing(stmt, case)
            for decl in unannotated_joined:
                decl.resolved_type = None
            try:
                branch_state = self._infer_flow_body(case.body)
            finally:
                del self._match_narrowing_stack[narrowing_len:]
                for decl in unannotated_joined:
                    if decl.resolved_type is not None:
                        joined_branch_types[id(decl)].append(decl.resolved_type)
                        decl.resolved_type = None
            # Only implicit subject narrowing is case-local; pattern bindings belong to function scope.
            if (
                isinstance(narrowed_subject, HirVarDecl)
                and narrowed_subject.name not in incoming.assigned
            ):
                branch_state.assigned.discard(narrowed_subject.name)
                branch_state.local_constructor_receivers.discard(narrowed_subject.name)
                branch_state.self_ref_receivers.discard(narrowed_subject.name)
            if (
                match_case_guard_value(case) is not False
                and self._block_can_fallthrough(case.body)
            ):
                fallthrough_states.append(branch_state)
            if match_case_is_exhaustive_wildcard(
                case,
                stmt.cases[case_index - 1] if case_index else None,
            ):
                has_wildcard = True
                break

        self._finalize_unannotated_joined_locals(
            unannotated_joined, joined_branch_types
        )

        if not has_wildcard:
            fallthrough_states.append(incoming.clone())

        if fallthrough_states:
            self._flow_restore(self._flow_intersection(fallthrough_states))
        else:
            self._flow_restore(incoming)

    def _unannotated_joined_decls(self, stmt: HirMatch) -> list[HirVarDecl]:
        decls: list[HirVarDecl] = []
        seen: set[int] = set()
        for decl in stmt.predeclared_variant_union_decls:
            if id(decl) in seen:
                continue
            seen.add(id(decl))
            if decl.type_annotation is None and decl.resolved_type is None:
                decls.append(decl)
        return decls

    def _finalize_unannotated_joined_locals(
        self,
        decls: list[HirVarDecl],
        joined_branch_types: dict[int, list[HirType]],
    ) -> None:
        # Finalize unannotated join declarations only when all writing branches infer the same canonical type; otherwise defer to TypeFlow bridging.
        for decl in decls:
            branch_types = joined_branch_types[id(decl)]
            if not branch_types:
                continue
            first_type = self._resolve_type(branch_types[0])
            if all(
                semantic_types_equal(first_type, self._resolve_type(branch_type))
                for branch_type in branch_types[1:]
            ):
                decl.resolved_type = first_type

    @override
    def _match_case_is_statically_unreachable(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> bool:
        if case.kind != "tuple":
            return False
        subject_type = self._resolve_type(stmt.subject.resolved_type)
        return isinstance(
            subject_type, HirTupleType
        ) and not tuple_pattern_matches_arity(case, len(subject_type.elements))

    @override
    def _match_can_fallthrough(self, stmt: HirMatch) -> bool:
        has_wildcard = False
        for case_index, case in enumerate(stmt.cases):
            if (
                self._match_case_is_statically_unreachable(stmt, case)
                or match_case_guard_value(case) is False
            ):
                continue
            if self._block_can_fallthrough(case.body):
                return True
            if match_case_is_exhaustive_wildcard(
                case,
                stmt.cases[case_index - 1] if case_index else None,
            ):
                has_wildcard = True
                break
        return not has_wildcard

    @override
    def _push_match_case_narrowing(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> None:
        key = match_expr_key(stmt.subject) if case.kind == "type" else None
        if not key:
            self._match_narrowing_stack.append({})
            return
        narrowed_type = self._match_case_narrowed_type(stmt, case)
        self._match_narrowing_stack.append(
            {key: narrowed_type} if narrowed_type is not None else {}
        )

    @override
    def _match_case_narrowed_type(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> HirType | None:
        if (
            case.kind != "type"
            or case.pattern_type is None
            or isinstance(case.pattern_type, HirUnionType)
        ):
            return case.pattern_type
        narrowed_type = self._isinstance_narrowed_type(
            stmt.subject.resolved_type, case.pattern_type
        )
        return narrowed_type or case.pattern_type

    def _infer_match_case_pattern(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> None:
        subject_type = stmt.subject.resolved_type
        if case.bind_name and case.kind not in (
            "type",
            "wildcard",
            "literal",
            "tuple",
            "class",
        ):
            raise self._type_error_cls(
                "match binding currently requires a type, wildcard, literal, "
                + "tuple, or class pattern"
            )
        if case.kind == "wildcard":
            if case.bind_name:
                self._infer_match_case_binding(case, subject_type)
            return
        if case.kind == "literal":
            if case.pattern_expr is None:
                raise self._type_error_cls("literal match case is missing its pattern")
            self._infer_expr(case.pattern_expr)
            comparison = HirBinOp("==", stmt.subject, case.pattern_expr)
            comparison.left.resolved_type = subject_type
            comparison.right.resolved_type = case.pattern_expr.resolved_type
            _ = self._binop_type(comparison)
            if case.bind_name:
                self._infer_match_case_binding(case, subject_type)
            return
        if case.kind == "tuple":
            self._infer_tuple_match_case_pattern(case, subject_type)
            return
        if case.kind == "class":
            self._infer_class_match_case_pattern(case, subject_type)
            return
        if case.pattern_type is None:
            raise self._type_error_cls("type match case is missing its pattern")
        pattern_type = cast(
            HirType | None, self._resolve_type(case.pattern_type)
        )
        if pattern_type is None:
            raise self._type_error_cls("type match case pattern is unresolved")
        case.pattern_type = pattern_type
        if case.bind_name:
            bind_type = (
                subject_type
                if isinstance(pattern_type, HirUnionType)
                else self._match_case_narrowed_type(stmt, case)
            )
            self._infer_match_case_binding(case, bind_type)
        subject_resolved = self._resolve_type(subject_type)
        if isinstance(subject_resolved, HirVariantType):
            for member in subject_resolved.members:
                try:
                    self._check_assignable(pattern_type, member)
                    return
                except self._type_error_cls:
                    continue
            return
        if subject_resolved is None:
            raise self._type_error_cls("match subject type is unresolved")
        try:
            self._check_assignable(pattern_type, subject_resolved)
        except self._type_error_cls:
            try:
                self._check_assignable(subject_resolved, pattern_type)
            except self._type_error_cls as exc:
                raise self._type_error_cls(
                    f"match case type {case.pattern_type} is not compatible with {subject_resolved}"
                ) from exc

    def _infer_match_case_binding(
        self,
        case: HirMatchCase,
        bind_source_type: HirType | None,
    ) -> None:
        bind_decl = case.bind_decl
        if not isinstance(bind_decl, HirVarDecl):
            raise self._type_error_cls(
                f"match binding {case.bind_name} was not resolved"
            )
        bind_type = self._resolve_type(bind_source_type)
        if bind_decl.is_redefinition and bind_decl.redefined_target is not None:
            target = bind_decl.redefined_target
            if target.is_const:
                raise self._type_error_cls(
                    f"Cannot reassign const variable {bind_decl.name}"
                )
            raw_target_type = target.resolved_type or target.type_annotation
            target_type = self._resolve_type(raw_target_type)
            if isinstance(target_type, HirCrefType):
                raise self._type_error_cls(
                    f"Cannot reassign cref variable {bind_decl.name}"
                )
            if target_type is not None and bind_type is not None:
                self._check_assignable(target_type, bind_type)
            if target.resolved_type is None and bind_type is not None:
                target.resolved_type = target_type or bind_type
        bind_decl.type_annotation = bind_type
        bind_decl.resolved_type = bind_type

    @override
    def _mark_match_pattern_bindings_assigned(self, case: HirMatchCase) -> None:
        for element in case.pattern_elements:
            if element.bind_name:
                self._assigned.add(element.bind_name)
            self._mark_match_pattern_bindings_assigned(element)
        for field in case.pattern_fields:
            if field.bind_name:
                self._assigned.add(field.bind_name)
            self._mark_match_pattern_bindings_assigned(field)

    def _infer_tuple_match_case_pattern(
        self,
        case: HirMatchCase,
        subject_type: HirType | None,
    ) -> None:
        tuple_type = self._tuple_pattern_subject_type(case, subject_type)
        if tuple_type is None:
            return
        if not tuple_pattern_matches_arity(case, len(tuple_type.elements)):
            return
        rest_index = tuple_pattern_rest_index(case)
        if rest_index is not None:
            rest_case = case.pattern_elements[rest_index]
            if rest_case.bind_name:
                rest_type = tuple_pattern_rest_type(case, tuple_type)
                self._infer_match_case_binding(rest_case, rest_type)
        for element_index, element_case in tuple_pattern_fixed_element_indexes(
            case, tuple_type
        ):
            element_type = tuple_type.elements[element_index]
            self._infer_tuple_match_element_pattern(element_case, element_type)
        case.pattern_type = tuple_type
        if case.bind_name:
            self._infer_match_case_binding(case, tuple_type)

    def _tuple_pattern_subject_type(
        self,
        case: HirMatchCase,
        subject_type: HirType | None,
    ) -> HirTupleType | None:
        subject_resolved = self._resolve_type(subject_type)
        if isinstance(subject_resolved, HirTupleType):
            return subject_resolved
        if isinstance(subject_resolved, HirVariantType):

            def resolve_member_type(member: HirType) -> HirType:
                return self._resolve_type(member) or member

            matches = tuple_pattern_matching_tuple_members(
                case,
                subject_resolved.members,
                resolve_member_type,
            )
            if tuple_pattern_rest_index(case) is not None and len(matches) > 1:
                raise self._type_error_cls(
                    "tuple rest match pattern on variant subject must match "
                    + "exactly one tuple member"
                )
            if matches:
                return matches[0]
        return None

    def _infer_tuple_match_element_pattern(
        self,
        element_case: HirMatchCase,
        element_type: HirType,
    ) -> None:
        if element_case.kind == "wildcard":
            if element_case.bind_name:
                self._infer_match_case_binding(element_case, element_type)
            return
        if element_case.kind == "tuple":
            self._infer_tuple_match_case_pattern(element_case, element_type)
            return
        if element_case.kind == "class":
            self._infer_class_match_case_pattern(element_case, element_type)
            return
        if element_case.kind == "literal":
            if element_case.pattern_expr is None:
                raise self._type_error_cls(
                    "literal tuple match element is missing its pattern"
                )
            self._infer_expr(element_case.pattern_expr)
            comparison = HirBinOp(
                "==", HirLiteral(value=0, kind="int"), element_case.pattern_expr
            )
            comparison.left.resolved_type = element_type
            comparison.right.resolved_type = element_case.pattern_expr.resolved_type
            _ = self._binop_type(comparison)
            if element_case.bind_name:
                self._infer_match_case_binding(element_case, element_type)
            return
        if element_case.kind == "type":
            pattern_type = self._resolve_type(element_case.pattern_type)
            if pattern_type is None:
                raise self._type_error_cls(
                    "tuple match element type pattern is unresolved"
                )
            element_case.pattern_type = pattern_type
            try:
                self._check_assignable(pattern_type, element_type)
            except self._type_error_cls:
                try:
                    self._check_assignable(element_type, pattern_type)
                except self._type_error_cls as exc:
                    raise self._type_error_cls(
                        "tuple match element type "
                        + f"{element_case.pattern_type} is not compatible with "
                        + f"{element_type}"
                    ) from exc
            if element_case.bind_name:
                self._infer_match_case_binding(element_case, pattern_type)
            return
        raise self._type_error_cls(
            f"unsupported tuple match element pattern {element_case.kind}"
        )

    def _infer_class_match_case_pattern(
        self,
        case: HirMatchCase,
        subject_type: HirType | None,
    ) -> None:
        class_type = self._class_pattern_subject_type(case, subject_type)
        if class_type is None:
            return
        class_name = class_type.name
        fields = self._class_field_types(class_name)
        for field_case in self._class_pattern_field_cases(case, class_name, fields):
            field_name = field_case.field_name
            if field_name not in fields:
                raise self._type_error_cls(
                    f"class match pattern {class_name} has no field {field_name}"
                )
            field_type = fields[field_name]
            self._infer_match_subpattern(field_case, field_type)
        case.pattern_type = class_type
        if case.bind_name:
            self._infer_match_case_binding(case, class_type)

    def _class_pattern_subject_type(
        self,
        case: HirMatchCase,
        subject_type: HirType | None,
    ) -> HirUnresolvedType | None:
        pattern_type = self._resolve_type(case.pattern_type)
        if not isinstance(pattern_type, HirUnresolvedType):
            raise self._type_error_cls("class match pattern must name a class type")
        if pattern_type.name not in self._classes:
            raise self._type_error_cls(
                f"class match pattern {pattern_type.name} is not a known class"
            )
        case.pattern_type = pattern_type
        subject_resolved = self._resolve_type(subject_type)
        if isinstance(subject_resolved, HirUnresolvedType):
            if self._class_pattern_type_matches(subject_resolved, pattern_type):
                return pattern_type
            raise self._type_error_cls(
                f"class match pattern {pattern_type} is not compatible with {subject_resolved}"
            )
        if isinstance(subject_resolved, (HirRefType, HirCrefType)):
            inner_type = self._resolve_type(subject_resolved.inner)
            if self._class_pattern_type_matches(inner_type, pattern_type):
                return pattern_type
            raise self._type_error_cls(
                f"class match pattern {pattern_type} is not compatible with {subject_resolved}"
            )
        if isinstance(subject_resolved, HirVrefType):
            inner_type = self._resolve_type(subject_resolved.inner)
            if self._class_pattern_type_matches(inner_type, pattern_type) or (
                isinstance(inner_type, HirUnresolvedType)
                and self._class_pattern_type_matches(pattern_type, inner_type)
            ):
                return pattern_type
            raise self._type_error_cls(
                f"class match pattern {pattern_type} is not compatible with {subject_resolved}"
            )
        if isinstance(subject_resolved, HirVariantType):
            matches: list[HirUnresolvedType] = []
            for member in subject_resolved.members:
                member = self._resolve_type(member)
                if self._class_pattern_type_matches(member, pattern_type):
                    matches.append(pattern_type)
            if len(matches) > 1:
                raise self._type_error_cls(
                    "class match pattern on variant subject must match exactly one class member"
                )
            if matches:
                return matches[0]
        return None

    def _class_pattern_type_matches(
        self,
        subject_type: HirType | None,
        pattern_type: HirUnresolvedType,
    ) -> bool:
        subject_type = self._resolve_type(subject_type)
        if not isinstance(subject_type, HirUnresolvedType):
            return False
        return self._is_subclass(subject_type.name, pattern_type.name)

    def _class_field_types(self, class_name: str) -> dict[str, HirType]:
        cls = self._classes.get(class_name)
        if cls is None:
            return {}
        return dict(cls.field_types)

    def _class_positional_pattern_fields(
        self,
        case: HirMatchCase,
        class_name: str,
        fields: dict[str, HirType],
    ) -> list[tuple[HirMatchCase, str]]:
        elements = list(case.pattern_elements)
        if not elements:
            return []
        field_names = list(fields.keys())
        if len(elements) > len(field_names):
            raise self._type_error_cls(
                f"class match pattern {class_name} has {len(elements)} positional "
                + f"fields but only {len(field_names)} fields"
            )
        return list(zip(elements, field_names))

    def _class_pattern_field_cases(
        self,
        case: HirMatchCase,
        class_name: str,
        fields: dict[str, HirType],
    ) -> list[HirMatchCase]:
        cases: list[HirMatchCase] = []
        seen: set[str] = set()
        for element_case, field_name in self._class_positional_pattern_fields(
            case, class_name, fields
        ):
            element_case.field_name = field_name
            cases.append(element_case)
            seen.add(field_name)
        for field_case in case.pattern_fields:
            field_name = field_case.field_name
            if field_name is None:
                raise self._type_error_cls(
                    f"class match pattern {class_name} field is missing a name"
                )
            if field_name in seen:
                raise self._type_error_cls(
                    f"class match pattern field {field_name} is matched more than once"
                )
            cases.append(field_case)
            seen.add(field_name)
        return cases

    def _infer_match_subpattern(
        self,
        subcase: HirMatchCase,
        subject_type: HirType,
    ) -> None:
        if subcase.kind == "wildcard":
            if subcase.bind_name:
                self._infer_match_case_binding(subcase, subject_type)
            return
        if subcase.kind == "tuple":
            self._infer_tuple_match_case_pattern(subcase, subject_type)
            return
        if subcase.kind == "class":
            self._infer_class_match_case_pattern(subcase, subject_type)
            return
        if subcase.kind == "literal":
            if subcase.pattern_expr is None:
                raise self._type_error_cls(
                    "literal match subpattern is missing its pattern"
                )
            self._infer_expr(subcase.pattern_expr)
            comparison = HirBinOp(
                "==", HirLiteral(value=0, kind="int"), subcase.pattern_expr
            )
            comparison.left.resolved_type = subject_type
            comparison.right.resolved_type = subcase.pattern_expr.resolved_type
            _ = self._binop_type(comparison)
            if subcase.bind_name:
                self._infer_match_case_binding(subcase, subject_type)
            return
        if subcase.kind == "type":
            pattern_type = self._resolve_type(subcase.pattern_type)
            if pattern_type is None:
                raise self._type_error_cls("match subpattern type is unresolved")
            subcase.pattern_type = pattern_type
            try:
                self._check_assignable(pattern_type, subject_type)
            except self._type_error_cls:
                try:
                    self._check_assignable(subject_type, pattern_type)
                except self._type_error_cls as exc:
                    raise self._type_error_cls(
                        f"match subpattern type {subcase.pattern_type} is not "
                        + f"compatible with {subject_type}"
                    ) from exc
            if subcase.bind_name:
                self._infer_match_case_binding(subcase, pattern_type)
            return
        raise self._type_error_cls(f"unsupported match subpattern {subcase.kind}")

    def _infer_match_case_guard(self, case: HirMatchCase) -> None:
        if case.guard is not None:
            self._infer_expr(case.guard)
