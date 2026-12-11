"""TypeFlow assignment and expected-annotation responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

__all__ = ["AssignmentExpectedTypes"]

from dataclasses import replace

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionKey
from typeflow.model import (
    AssignmentTarget,
    ConditionalExpr,
    Deref,
    ExceptionBind,
    Expr,
    FieldAccess,
    FieldAssign,
    GlobalDecl,
    IndexAccess,
    ListLiteral,
    MatchNonExhaustive,
    Move,
    Name,
    NonlocalDecl,
    TupleAssign,
    TupleLiteral,
    VariantCons,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
    variant_members_in_source_order,
)


class _AssignmentExpectedTypesHost(Protocol):
    """Minimal host contract for assignment/expected inference and tuple/lvalue write-back."""

    _active_summaries: set[FunctionKey]
    _primitive_supports_unary_operator: Callable[[TypeKey, str], bool]
    _binop_candidate_types: Callable[[TypeKey], tuple[TypeKey, ...]]
    _binop_result_type: Callable[[str, TypeKey, TypeKey], str | None]
    _resolve_annotation: Callable[[str | None], str | None]
    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _check_assignable: Callable[..., None]
    _coerce_value_for_declared_storage: Callable[..., AbstractValue]
    _tuple_target_element_sets: Callable[..., tuple[TypeSet, ...]]
    _static_tuple_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _tuple_runtime_const: Callable[[AbstractValue], object]
    _distribute_tuple_local_ref_targets: Callable[
        ..., list[AbstractValue] | tuple[AbstractValue, ...]
    ]
    _distribute_tuple_contained_object_ids: Callable[..., tuple[AbstractValue, ...]]
    _assign_field_value_with_receiver: Callable[..., TypeEnv]
    _assign_index_value_with_values: Callable[..., TypeEnv]
    _assign_ref_value: Callable[..., TypeEnv]
    infer_expr: Callable[..., AbstractValue]
    _append_diagnostic_once: Callable[[str], None]
    _live_callable_capture_borrowers_for: Callable[..., frozenset[str]]
    _record_param_consume: Callable[[str], None]
    _field_storage_type: Callable[..., str]

    def _ref_of_target_expected_annotation(
        self, expected: str, ref_kind: str
    ) -> str | None: ...

    def _typeof_subject_expected_annotation(self, expected: str) -> str | None: ...

    def _unary_operand_expected_annotation(
        self, op: str, expected: str
    ) -> str | None: ...

    def _binop_operand_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _variant_cons_value_expected_annotation(
        self, expr: VariantCons
    ) -> str | None: ...

    def _bind_exception(self, stmt: ExceptionBind, env: TypeEnv) -> TypeEnv: ...

    def _assign(self, name: str, expr: Expr, env: TypeEnv) -> TypeEnv: ...

    def _assignment_expected_annotation(
        self, name: str, env: TypeEnv
    ) -> str | None: ...

    def _assign_value_to_name(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _assign_tuple(self, stmt: TupleAssign, env: TypeEnv) -> TypeEnv: ...

    def _tuple_assignment_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _assignment_target_expected_annotation(
        self, target: AssignmentTarget, env: TypeEnv
    ) -> str | None: ...

    def _assign_tuple_targets(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _tuple_assignment_values(
        self, value: AbstractValue, arity: int
    ) -> tuple[AbstractValue, ...]: ...

    def _assign_value_to_target(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _match_non_exhaustive(
        self, stmt: MatchNonExhaustive, env: TypeEnv
    ) -> TypeEnv: ...

    def _explicit_expr_storage_type(
        self, expr: Expr, value: AbstractValue
    ) -> str | None: ...

    def _expr_has_explicit_storage(self, expr: Expr) -> bool: ...

    def _infer_move_for_statement(
        self, expr: Move, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _declare_global(self, stmt: GlobalDecl, env: TypeEnv) -> TypeEnv: ...

    def _declare_nonlocal(self, stmt: NonlocalDecl, env: TypeEnv) -> TypeEnv: ...

    def _assign_field(self, stmt: FieldAssign, env: TypeEnv) -> TypeEnv: ...

    def _field_assignment_expected_annotation(
        self, receiver_value: AbstractValue, field_name: str
    ) -> str | None: ...


class AssignmentExpectedTypes:
    """Handle assignment targets, expected expression types, and global/nonlocal bindings."""

    def _ref_of_target_expected_annotation(
        self: _AssignmentExpectedTypesHost, expected: str, ref_kind: str
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        expected_kind = {
            "ref": TypeKind.REF,
            "cref": TypeKind.CREF,
            "vref": TypeKind.VREF,
        }.get(ref_kind)
        if expected_kind is None:
            return None
        target_types = [
            candidate.args[0]
            for candidate in candidates
            if candidate.kind == expected_kind and candidate.args
        ]
        if not target_types and ref_kind == "ref" and len(candidates) == 1:
            candidate = candidates[0]
            if candidate.kind == TypeKind.CREF and candidate.args:
                target_types = [candidate.args[0]]
        if not target_types:
            return None
        return TypeSet.from_iterable(target_types).to_storage_type()

    def _typeof_subject_expected_annotation(
        self: _AssignmentExpectedTypesHost, expected: str
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        target_types = [
            candidate.args[0]
            for candidate in candidates
            if candidate.kind == TypeKind.TYPE_OBJECT and candidate.args
        ]
        if len(target_types) != len(candidates):
            return None
        return TypeSet.from_iterable(target_types).to_storage_type()

    def _unary_operand_expected_annotation(
        self: _AssignmentExpectedTypesHost, op: str, expected: str
    ) -> str | None:
        primitive_supports_unary_operator = (
            # Cross-responsibility host contract.
            self._primitive_supports_unary_operator  # pyright: ignore[reportPrivateUsage]
        )
        if op == "not":
            return None
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        operand_types = [
            candidate
            for candidate in candidates
            if primitive_supports_unary_operator(candidate, op)
        ]
        if not operand_types:
            return None
        return TypeSet.from_iterable(operand_types).to_storage_type()

    def _binop_operand_expected_annotation(
        self: _AssignmentExpectedTypesHost,
        op: str,
        expected: str,
        known: AbstractValue,
        *,
        known_side: str,
    ) -> str | None:
        binop_candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        binop_result_type = (
            # Cross-responsibility host contract.
            self._binop_result_type  # pyright: ignore[reportPrivateUsage]
        )
        if op in {
            "and",
            "or",
            "in",
            "not in",
            "is",
            "is not",
            "==",
            "!=",
            "<",
            "<=",
            ">",
            ">=",
        }:
            return None
        if known_side not in {"left", "right"}:
            return None
        if known.type_set.is_top or known.type_set.is_bottom:
            return None
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        expected_candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        if not expected_candidates:
            return None
        operand_seeds = set(expected_candidates) | set(known.type_set.members)
        operand_types: set[TypeKey] = set()
        for expected_candidate in expected_candidates:
            for operand_seed in operand_seeds:
                for operand_type in binop_candidate_types(operand_seed):
                    for known_member in known.type_set.members:
                        for known_type in binop_candidate_types(known_member):
                            left_type, right_type = (
                                (known_type, operand_type)
                                if known_side == "left"
                                else (operand_type, known_type)
                            )
                            resolved = binop_result_type(op, left_type, right_type)
                            if resolved is None:
                                continue
                            if expected_candidate in type_members_from_storage_type(
                                resolved
                            ):
                                operand_types.add(operand_type)
        if not operand_types:
            return None
        return TypeSet.from_iterable(operand_types).to_storage_type()

    def _variant_cons_value_expected_annotation(
        self: _AssignmentExpectedTypesHost, expr: VariantCons
    ) -> str | None:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        variant_type = resolve_annotation(expr.variant_type)
        if variant_type is None:
            return None
        try:
            storage = parse_type(variant_type)
        except ValueError:
            return None
        if storage.kind != TypeKind.VARIANT:
            return None
        if expr.selected_index is None:
            return variant_type
        source_order_members = (
            variant_members_in_source_order(expr.variant_type) or storage.args
        )
        if expr.selected_index < 0 or expr.selected_index >= len(source_order_members):
            return None
        selected = resolve_annotation(str(source_order_members[expr.selected_index]))
        return selected or str(source_order_members[expr.selected_index])

    def _bind_exception(
        self: _AssignmentExpectedTypesHost, stmt: ExceptionBind, env: TypeEnv
    ) -> TypeEnv:
        existing = env.lookup(stmt.name)
        if existing is not None and existing.initialized:
            return env
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        binding_annotation = resolve_annotation(stmt.binding_annotation)
        if binding_annotation is not None:
            return env.assign(
                stmt.name,
                AbstractValue.of_type(binding_annotation, origin=f"except {stmt.name}"),
                declared_type=binding_annotation,
                storage_type=binding_annotation,
                initialized=True,
            )
        if stmt.type_name is None:
            return env.assign(
                stmt.name,
                AbstractValue.unknown(origin=f"except {stmt.name}"),
                initialized=True,
            )
        annotation = resolve_annotation(stmt.type_name)
        if annotation is None:
            return env.assign(
                stmt.name,
                AbstractValue.unknown(origin=f"except {stmt.name}"),
                initialized=True,
            )
        return env.assign(
            stmt.name,
            AbstractValue.of_type(annotation, origin=f"except {stmt.name}"),
            declared_type=annotation,
            storage_type=annotation,
            initialized=True,
        )

    def _assign(
        self: _AssignmentExpectedTypesHost, name: str, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        assignment_expected_annotation = (
            # Cross-responsibility host contract.
            self._assignment_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_to_name = (
            # Cross-responsibility host contract.
            self._assign_value_to_name  # pyright: ignore[reportPrivateUsage]
        )
        explicit_expr_storage_type = (
            # Cross-responsibility host contract.
            self._explicit_expr_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        expected = assignment_expected_annotation(name, env)
        value, env = (
            infer_expr_for_statement_with_expected(expr, env, expected)
            if expected is not None
            else infer_expr_for_statement(expr, env)
        )
        return assign_value_to_name(
            name, value, env, storage_hint=explicit_expr_storage_type(expr, value)
        )

    def _assignment_expected_annotation(
        self: _AssignmentExpectedTypesHost, name: str, env: TypeEnv
    ) -> str | None:
        active_summaries = (
            # Cross-responsibility host contract.
            self._active_summaries  # pyright: ignore[reportPrivateUsage]
        )
        existing = env.lookup(name)
        if existing is None or existing.declared_type is None:
            return None
        assigning_global = (
            existing.scope == "global" and name in env.global_declarations
        )
        if existing.scope == "global" and not assigning_global and active_summaries:
            return None
        return existing.declared_type

    def _assign_value_to_name(
        self: _AssignmentExpectedTypesHost,
        name: str,
        value: AbstractValue,
        env: TypeEnv,
        *,
        storage_hint: str | None = None,
    ) -> TypeEnv:
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        coerce_value_for_declared_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_declared_storage  # pyright: ignore[reportPrivateUsage]
        )
        active_summaries = (
            # Cross-responsibility host contract.
            self._active_summaries  # pyright: ignore[reportPrivateUsage]
        )
        existing = env.lookup(name)
        assigning_global = (
            existing is not None
            and existing.scope == "global"
            and name in env.global_declarations
        )
        existing_for_assignment = (
            existing
            if existing is not None and (existing.scope != "global" or assigning_global)
            else None
        )
        if (
            existing is not None
            and existing.scope == "global"
            and not assigning_global
            and active_summaries
        ):
            existing_for_assignment = None
        if (
            existing_for_assignment is not None
            and existing_for_assignment.declared_type is not None
        ):
            check_assignable(existing_for_assignment.declared_type, value)
            value = coerce_value_for_declared_storage(
                existing_for_assignment.declared_type, value
            )
            storage_type = (
                existing_for_assignment.storage_type
                or existing_for_assignment.declared_type
            )
        else:
            storage_type = (
                storage_hint or value.storage_type or value.type_set.to_storage_type()
            )
        return env.assign(
            name,
            value,
            declared_type=existing_for_assignment.declared_type
            if existing_for_assignment
            else None,
            storage_type=storage_type,
            initialized=True,
            scope="global" if assigning_global else "local",
        )

    def _assign_tuple(
        self: _AssignmentExpectedTypesHost, stmt: TupleAssign, env: TypeEnv
    ) -> TypeEnv:
        tuple_assignment_expected_annotation = (
            # Cross-responsibility host contract.
            self._tuple_assignment_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_tuple_targets = (
            # Cross-responsibility host contract.
            self._assign_tuple_targets  # pyright: ignore[reportPrivateUsage]
        )
        expected = tuple_assignment_expected_annotation(stmt.targets, env)
        value, current = (
            infer_expr_for_statement_with_expected(stmt.value, env, expected)
            if expected is not None
            else infer_expr_for_statement(stmt.value, env)
        )
        return assign_tuple_targets(stmt.targets, value, current)

    def _tuple_assignment_expected_annotation(
        self: _AssignmentExpectedTypesHost,
        targets: tuple[AssignmentTarget, ...],
        env: TypeEnv,
    ) -> str | None:
        assignment_target_expected_annotation = (
            # Cross-responsibility host contract.
            self._assignment_target_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        elements: list[str] = []
        for target in targets:
            annotation = assignment_target_expected_annotation(target, env)
            if annotation is None:
                return None
            elements.append(annotation)
        return "tuple[" + ", ".join(elements) + "]"

    def _assignment_target_expected_annotation(
        self: _AssignmentExpectedTypesHost, target: AssignmentTarget, env: TypeEnv
    ) -> str | None:
        assignment_expected_annotation = (
            # Cross-responsibility host contract.
            self._assignment_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        tuple_assignment_expected_annotation = (
            # Cross-responsibility host contract.
            self._tuple_assignment_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(target, str):
            return assignment_expected_annotation(target, env)
        if isinstance(target, Name):
            return assignment_expected_annotation(target.name, env)
        if isinstance(target, tuple):
            return tuple_assignment_expected_annotation(target, env)
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return tuple_assignment_expected_annotation(target.elements, env)
        return None

    def _assign_tuple_targets(
        self: _AssignmentExpectedTypesHost,
        targets: tuple[AssignmentTarget, ...],
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        tuple_assignment_values = (
            # Cross-responsibility host contract.
            self._tuple_assignment_values  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_to_target = (
            # Cross-responsibility host contract.
            self._assign_value_to_target  # pyright: ignore[reportPrivateUsage]
        )
        element_values = tuple_assignment_values(value, len(targets))
        for target, element_value in zip(targets, element_values, strict=True):
            current = assign_value_to_target(target, element_value, current)
        return current

    def _tuple_assignment_values(
        self: _AssignmentExpectedTypesHost, value: AbstractValue, arity: int
    ) -> tuple[AbstractValue, ...]:
        tuple_target_element_sets = (
            # Cross-responsibility host contract.
            self._tuple_target_element_sets  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        distribute_tuple_local_ref_targets = (
            # Cross-responsibility host contract.
            self._distribute_tuple_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        distribute_tuple_contained_object_ids = (
            # Cross-responsibility host contract.
            self._distribute_tuple_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top:
            return tuple(
                AbstractValue.unknown(origin="tuple destructure") for _ in range(arity)
            )
        element_sets = tuple_target_element_sets(
            value.type_set, arity, context="assignment"
        )
        values: list[AbstractValue] = []
        static_items = static_tuple_entries(value)
        const_tuple = tuple_runtime_const(value)
        const_items: tuple[object, ...] | None = None
        if isinstance(const_tuple, tuple):
            typed_const_tuple = cast(tuple[object, ...], const_tuple)
            if len(typed_const_tuple) == arity:
                const_items = typed_const_tuple
        for index, element_set in enumerate(element_sets):
            if static_items is not None and len(static_items) == arity:
                element_value = static_items[index].with_type_set(
                    element_set, origin=f"tuple destructure {index}"
                )
            else:
                element_value = AbstractValue.from_type_set(
                    element_set, origin=f"tuple destructure {index}"
                )
            if const_items is not None and element_value.const_value is UNKNOWN_CONST:
                element_value = replace(element_value, const_value=const_items[index])
            values.append(element_value)
        if static_items is None:
            values = list(distribute_tuple_local_ref_targets(value, values))
            return distribute_tuple_contained_object_ids(value, values)
        return tuple(values)

    def _assign_value_to_target(
        self: _AssignmentExpectedTypesHost,
        target: AssignmentTarget,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        assign_value_to_name = (
            # Cross-responsibility host contract.
            self._assign_value_to_name  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_field_value_with_receiver = (
            # Cross-responsibility host contract.
            self._assign_field_value_with_receiver  # pyright: ignore[reportPrivateUsage]
        )
        assign_index_value_with_values = (
            # Cross-responsibility host contract.
            self._assign_index_value_with_values  # pyright: ignore[reportPrivateUsage]
        )
        assign_ref_value = (
            # Cross-responsibility host contract.
            self._assign_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_tuple_targets = (
            # Cross-responsibility host contract.
            self._assign_tuple_targets  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(target, str):
            return assign_value_to_name(target, value, env)
        if isinstance(target, Name):
            return assign_value_to_name(target.name, value, env)
        if isinstance(target, FieldAccess):
            receiver_value, current = infer_expr_for_statement(target.receiver, env)
            return assign_field_value_with_receiver(
                target.receiver, receiver_value, target.field_name, value, current
            )
        if isinstance(target, IndexAccess):
            receiver_value, current = infer_expr_for_statement(target.receiver, env)
            index_value, current = infer_expr_for_statement(target.index, current)
            return assign_index_value_with_values(
                target.receiver,
                receiver_value,
                target.index,
                index_value,
                None,
                value,
                current,
            )
        if isinstance(target, Deref):
            return assign_ref_value(target.ref, value, env)
        if isinstance(target, tuple):
            return assign_tuple_targets(target, value, env)
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return assign_tuple_targets(target.elements, value, env)
        raise TypeFlowError(f"tuple assignment target is not assignable: {target!r}")

    def _match_non_exhaustive(
        self: _AssignmentExpectedTypesHost, stmt: MatchNonExhaustive, env: TypeEnv
    ) -> TypeEnv:
        append_diagnostic_once = (
            # Cross-responsibility host contract.
            self._append_diagnostic_once  # pyright: ignore[reportPrivateUsage]
        )
        value = self.infer_expr(stmt.subject, env)
        if value.type_set.is_top or value.type_set.is_bottom:
            return env
        unmatched = ", ".join(str(member) for member in sorted(value.type_set.members))
        append_diagnostic_once(
            f"match may be non-exhaustive; unmatched possible type(s): {unmatched}"
        )
        return env

    def _explicit_expr_storage_type(
        self: _AssignmentExpectedTypesHost, expr: Expr, value: AbstractValue
    ) -> str | None:
        expr_has_explicit_storage = (
            # Cross-responsibility host contract.
            self._expr_has_explicit_storage  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, VariantCons):
            return value.storage_type
        if (
            isinstance(expr, ConditionalExpr)
            and expr_has_explicit_storage(expr.true_expr)
            and expr_has_explicit_storage(expr.false_expr)
        ):
            return value.storage_type
        return None

    def _expr_has_explicit_storage(
        self: _AssignmentExpectedTypesHost, expr: Expr
    ) -> bool:
        expr_has_explicit_storage = (
            # Cross-responsibility host contract.
            self._expr_has_explicit_storage  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, VariantCons):
            return True
        if isinstance(expr, ConditionalExpr):
            return expr_has_explicit_storage(
                expr.true_expr
            ) and expr_has_explicit_storage(expr.false_expr)
        return False

    def _infer_move_for_statement(
        self: _AssignmentExpectedTypesHost, expr: Move, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        live_callable_capture_borrowers_for = (
            # Cross-responsibility host contract.
            self._live_callable_capture_borrowers_for  # pyright: ignore[reportPrivateUsage]
        )
        record_param_consume = (
            # Cross-responsibility host contract.
            self._record_param_consume  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.target, Name):
            raise TypeFlowError("move currently requires a named binding")
        binding = env.lookup(expr.target.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(
                f"name '{expr.target.name}' is not definitely initialized"
            )
        if binding.deleted:
            raise TypeFlowError(
                f"ref variable {expr.target.name} has already been deleted"
            )
        if binding.moved:
            raise TypeFlowError(f"binding '{expr.target.name}' has been moved")
        if not binding.value.object_ids:
            raise TypeFlowError(
                f"move requires heap-owned binding '{expr.target.name}'"
            )
        borrowers = env.live_ref_borrowers_for(expr.target.name)
        if borrowers:
            borrower_names = ", ".join(sorted(borrowers))
            raise TypeFlowError(
                f"cannot move binding '{expr.target.name}' while borrowed by {borrower_names}"
            )
        callable_borrowers = live_callable_capture_borrowers_for(expr.target.name, env)
        if callable_borrowers:
            callable_borrower_names = ", ".join(sorted(callable_borrowers))
            raise TypeFlowError(
                f"cannot move binding '{expr.target.name}' while "
                +
                f"captured by {callable_borrower_names}"
            )
        unique_ids = env.unique_owned_object_ids(expr.target.name)
        if binding.value.object_ids - unique_ids:
            raise TypeFlowError(
                f"cannot move non-unique or escaped binding '{expr.target.name}'"
            )
        record_param_consume(expr.target.name)
        return binding.value, env.mark_moved(expr.target.name)

    def _declare_global(
        self: _AssignmentExpectedTypesHost, stmt: GlobalDecl, env: TypeEnv
    ) -> TypeEnv:
        current = env
        for name in stmt.names:
            try:
                current = current.declare_global(name)
            except TypeError as exc:
                raise TypeFlowError(str(exc)) from exc
        return current

    def _declare_nonlocal(
        self: _AssignmentExpectedTypesHost, stmt: NonlocalDecl, env: TypeEnv
    ) -> TypeEnv:
        current = env
        for name in stmt.names:
            try:
                current = current.declare_nonlocal(name)
            except TypeError as exc:
                raise TypeFlowError(str(exc)) from exc
        return current

    def _assign_field(
        self: _AssignmentExpectedTypesHost, stmt: FieldAssign, env: TypeEnv
    ) -> TypeEnv:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        field_assignment_expected_annotation = (
            # Cross-responsibility host contract.
            self._field_assignment_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        assign_field_value_with_receiver = (
            # Cross-concern host contract.
            self._assign_field_value_with_receiver  # pyright: ignore[reportPrivateUsage]
        )
        receiver_value, env = infer_expr_for_statement(stmt.receiver, env)
        expected = field_assignment_expected_annotation(receiver_value, stmt.field_name)
        value, env = (
            infer_expr_for_statement_with_expected(stmt.value, env, expected)
            if expected is not None
            else infer_expr_for_statement(stmt.value, env)
        )
        return assign_field_value_with_receiver(
            stmt.receiver, receiver_value, stmt.field_name, value, env
        )

    def _field_assignment_expected_annotation(
        self: _AssignmentExpectedTypesHost,
        receiver_value: AbstractValue,
        field_name: str,
    ) -> str | None:
        field_storage_type = (
            # Cross-concern host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        try:
            return field_storage_type(receiver_value, field_name)
        except TypeFlowError as exc:
            if "is not available for possible type(s)" not in str(exc):
                raise
            return None

    def _assign_field_value(
        self: _AssignmentExpectedTypesHost,
        receiver: Expr,
        field_name: str,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        assign_field_value_with_receiver = (
            # Cross-concern host contract.
            self._assign_field_value_with_receiver  # pyright: ignore[reportPrivateUsage]
        )
        receiver_value = self.infer_expr(receiver, env)
        return assign_field_value_with_receiver(
            receiver, receiver_value, field_name, value, env
        )
