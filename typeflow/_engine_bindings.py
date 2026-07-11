"""绑定、赋值、引用、捕获与 invoke 推导。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    ArrayLiteral,
    Assign,
    AssignmentTarget,
    BinOp,
    Call,
    ClassDef,
    ClassPatternMatch,
    ConditionalExpr,
    DELETED_CONST,
    Del,
    Deref,
    DictLiteral,
    Escape,
    ExceptionBind,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    ForIterBinding,
    FunctionDef,
    FunctionParam,
    GlobalDecl,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    Iterable,
    KwStarArg,
    LambdaExpr,
    ListLiteral,
    Literal,
    LiteralPatternMatch,
    LocalFunctionExpr,
    Match,
    MatchNonExhaustive,
    MatchPattern,
    MethodCall,
    Move,
    Name,
    NewObject,
    NonlocalDecl,
    Raise,
    RefAssign,
    RefOf,
    Return,
    Sequence,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
    Try,
    TupleAssign,
    TupleLiteral,
    TuplePatternMatch,
    TypeEnv,
    TypeFlowError,
    TypeIs,
    TypeKey,
    TypeKind,
    TypeOf,
    TypeSet,
    UNKNOWN_CONST,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
    _SET_MAYBE_PRESENT_ORIGIN,
    _STATIC_SEARCH_MISSING,
    _STR_PREDICATE_METHODS,
    _dynamic_dict_key_marker,
    _is_static_dict_key,
    _join_static_set_entries,
    _kwstar_value,
    _normalize_static_dict_entries,
    _slice_const,
    _target_label,
    _target_names,
    literal_type,
    parse_type,
    replace,
    type_members_from_storage_type,
    variant_members_in_source_order,
)


class _BindingFlowMixin:
    """绑定、赋值、引用、捕获与 invoke 推导。"""

    def _ref_of_target_expected_annotation(self, expected: str, ref_kind: str) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = expected_type.args if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} else (expected_type,)
        expected_kind = {
            "ref": TypeKind.REF,
            "cref": TypeKind.CREF,
            "vref": TypeKind.VREF,
        }.get(ref_kind)
        if expected_kind is None:
            return None
        target_types = [candidate.args[0] for candidate in candidates if candidate.kind == expected_kind and candidate.args]
        if not target_types and ref_kind == "ref" and len(candidates) == 1:
            candidate = candidates[0]
            if candidate.kind == TypeKind.CREF and candidate.args:
                target_types = [candidate.args[0]]
        if not target_types:
            return None
        return TypeSet.from_iterable(target_types).to_storage_type()

    def _typeof_subject_expected_annotation(self, expected: str) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = expected_type.args if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} else (expected_type,)
        target_types = [
            candidate.args[0]
            for candidate in candidates
            if candidate.kind == TypeKind.TYPE_OBJECT and candidate.args
        ]
        if len(target_types) != len(candidates):
            return None
        return TypeSet.from_iterable(target_types).to_storage_type()

    def _unary_operand_expected_annotation(self, op: str, expected: str) -> str | None:
        if op == "not":
            return None
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = expected_type.args if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} else (expected_type,)
        operand_types = [
            candidate
            for candidate in candidates
            if self._primitive_supports_unary_operator(candidate, op)
        ]
        if not operand_types:
            return None
        return TypeSet.from_iterable(operand_types).to_storage_type()

    def _binop_operand_expected_annotation(
        self,
        op: str,
        expected: str,
        known: AbstractValue,
        *,
        known_side: str,
    ) -> str | None:
        if op in {"and", "or", "in", "not in", "is", "is not", "==", "!=", "<", "<=", ">", ">="}:
            return None
        if known_side not in {"left", "right"}:
            return None
        if known.type_set.is_top or known.type_set.is_bottom:
            return None
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        expected_candidates = expected_type.args if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} else (expected_type,)
        if not expected_candidates:
            return None
        operand_seeds = set(expected_candidates) | set(known.type_set.members)
        operand_types: set[TypeKey] = set()
        for expected_candidate in expected_candidates:
            for operand_seed in operand_seeds:
                for operand_type in self._binop_candidate_types(operand_seed):
                    for known_member in known.type_set.members:
                        for known_type in self._binop_candidate_types(known_member):
                            left_type, right_type = (
                                (known_type, operand_type)
                                if known_side == "left"
                                else (operand_type, known_type)
                            )
                            resolved = self._binop_result_type(op, left_type, right_type)
                            if resolved is None:
                                continue
                            if expected_candidate in type_members_from_storage_type(resolved):
                                operand_types.add(operand_type)
        if not operand_types:
            return None
        return TypeSet.from_iterable(operand_types).to_storage_type()

    def _variant_cons_value_expected_annotation(self, expr: VariantCons) -> str | None:
        variant_type = self._resolve_annotation(expr.variant_type)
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
        source_order_members = variant_members_in_source_order(expr.variant_type) or storage.args
        if expr.selected_index < 0 or expr.selected_index >= len(source_order_members):
            return None
        selected = self._resolve_annotation(str(source_order_members[expr.selected_index]))
        return selected or str(source_order_members[expr.selected_index])

    def _bind_exception(self, stmt: ExceptionBind, env: TypeEnv) -> TypeEnv:
        existing = env.lookup(stmt.name)
        if existing is not None and existing.initialized:
            return env
        binding_annotation = self._resolve_annotation(stmt.binding_annotation)
        if binding_annotation is not None:
            return env.assign(
                stmt.name,
                AbstractValue.of_type(binding_annotation, origin=f"except {stmt.name}"),
                declared_type=binding_annotation,
                storage_type=binding_annotation,
                initialized=True,
            )
        if stmt.type_name is None:
            return env.assign(stmt.name, AbstractValue.unknown(origin=f"except {stmt.name}"), initialized=True)
        annotation = self._resolve_annotation(stmt.type_name)
        return env.assign(
            stmt.name,
            AbstractValue.of_type(annotation, origin=f"except {stmt.name}"),
            declared_type=annotation,
            storage_type=annotation,
            initialized=True,
        )

    def _assign(self, name: str, expr: Expr, env: TypeEnv) -> TypeEnv:
        expected = self._assignment_expected_annotation(name, env)
        value, env = (
            self._infer_expr_for_statement_with_expected(expr, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(expr, env)
        )
        return self._assign_value_to_name(name, value, env, storage_hint=self._explicit_expr_storage_type(expr, value))

    def _assignment_expected_annotation(self, name: str, env: TypeEnv) -> str | None:
        existing = env.lookup(name)
        if existing is None or existing.declared_type is None:
            return None
        assigning_global = existing.scope == "global" and name in env.global_declarations
        if existing.scope == "global" and not assigning_global and self._active_summaries:
            return None
        return existing.declared_type

    def _assign_value_to_name(
        self,
        name: str,
        value: AbstractValue,
        env: TypeEnv,
        *,
        storage_hint: str | None = None,
    ) -> TypeEnv:
        existing = env.lookup(name)
        assigning_global = existing is not None and existing.scope == "global" and name in env.global_declarations
        existing_for_assignment = existing if existing is not None and (existing.scope != "global" or assigning_global) else None
        if existing is not None and existing.scope == "global" and not assigning_global and self._active_summaries:
            existing_for_assignment = None
        if existing_for_assignment is not None and existing_for_assignment.declared_type is not None:
            self._check_assignable(existing_for_assignment.declared_type, value)
            value = self._coerce_value_for_declared_storage(existing_for_assignment.declared_type, value)
            storage_type = existing_for_assignment.storage_type or existing_for_assignment.declared_type
        else:
            storage_type = storage_hint or value.storage_type or value.type_set.to_storage_type()
        return env.assign(
            name,
            value,
            declared_type=existing_for_assignment.declared_type if existing_for_assignment else None,
            storage_type=storage_type,
            initialized=True,
            scope="global" if assigning_global else "local",
        )

    def _assign_tuple(self, stmt: TupleAssign, env: TypeEnv) -> TypeEnv:
        expected = self._tuple_assignment_expected_annotation(stmt.targets, env)
        value, current = (
            self._infer_expr_for_statement_with_expected(stmt.value, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(stmt.value, env)
        )
        return self._assign_tuple_targets(stmt.targets, value, current)

    def _tuple_assignment_expected_annotation(
        self,
        targets: tuple[AssignmentTarget, ...],
        env: TypeEnv,
    ) -> str | None:
        elements: list[str] = []
        for target in targets:
            annotation = self._assignment_target_expected_annotation(target, env)
            if annotation is None:
                return None
            elements.append(annotation)
        return "tuple[" + ", ".join(elements) + "]"

    def _assignment_target_expected_annotation(self, target: AssignmentTarget, env: TypeEnv) -> str | None:
        if isinstance(target, str):
            return self._assignment_expected_annotation(target, env)
        if isinstance(target, Name):
            return self._assignment_expected_annotation(target.name, env)
        if isinstance(target, tuple):
            return self._tuple_assignment_expected_annotation(target, env)
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return self._tuple_assignment_expected_annotation(target.elements, env)
        return None

    def _assign_tuple_targets(self, targets: tuple[AssignmentTarget, ...], value: AbstractValue, env: TypeEnv) -> TypeEnv:
        current = env
        element_values = self._tuple_assignment_values(value, len(targets))
        for target, element_value in zip(targets, element_values, strict=True):
            current = self._assign_value_to_target(target, element_value, current)
        return current

    def _tuple_assignment_values(self, value: AbstractValue, arity: int) -> tuple[AbstractValue, ...]:
        if value.type_set.is_top:
            return tuple(AbstractValue.unknown(origin="tuple destructure") for _ in range(arity))
        element_sets = self._tuple_target_element_sets(value.type_set, arity, context="assignment")
        values: list[AbstractValue] = []
        static_items = self._static_tuple_entries(value)
        const_tuple = self._tuple_runtime_const(value)
        const_items = const_tuple if isinstance(const_tuple, tuple) and len(const_tuple) == arity else None
        for index, element_set in enumerate(element_sets):
            if static_items is not None and len(static_items) == arity:
                element_value = static_items[index].with_type_set(element_set, origin=f"tuple destructure {index}")
            else:
                element_value = AbstractValue.from_type_set(element_set, origin=f"tuple destructure {index}")
            if const_items is not None and element_value.const_value is UNKNOWN_CONST:
                element_value = replace(element_value, const_value=const_items[index])
            values.append(element_value)
        if static_items is None:
            values = list(self._distribute_tuple_local_ref_targets(value, values))
            return self._distribute_tuple_contained_object_ids(value, values)
        return tuple(values)

    def _assign_value_to_target(self, target: AssignmentTarget, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if isinstance(target, str):
            return self._assign_value_to_name(target, value, env)
        if isinstance(target, Name):
            return self._assign_value_to_name(target.name, value, env)
        if isinstance(target, FieldAccess):
            receiver_value, current = self._infer_expr_for_statement(target.receiver, env)
            return self._assign_field_value_with_receiver(target.receiver, receiver_value, target.field_name, value, current)
        if isinstance(target, IndexAccess):
            receiver_value, current = self._infer_expr_for_statement(target.receiver, env)
            index_value, current = self._infer_expr_for_statement(target.index, current)
            return self._assign_index_value_with_values(target.receiver, receiver_value, target.index, index_value, None, value, current)
        if isinstance(target, Deref):
            return self._assign_ref_value(target.ref, value, env)
        if isinstance(target, tuple):
            return self._assign_tuple_targets(target, value, env)
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return self._assign_tuple_targets(target.elements, value, env)
        raise TypeFlowError(f"tuple assignment target is not assignable: {target!r}")

    def _match_non_exhaustive(self, stmt: MatchNonExhaustive, env: TypeEnv) -> TypeEnv:
        value = self.infer_expr(stmt.subject, env)
        if value.type_set.is_top or value.type_set.is_bottom:
            return env
        unmatched = ", ".join(str(member) for member in sorted(value.type_set.members))
        self._append_diagnostic_once(f"match may be non-exhaustive; unmatched possible type(s): {unmatched}")
        return env

    def _explicit_expr_storage_type(self, expr: Expr, value: AbstractValue) -> str | None:
        if isinstance(expr, VariantCons):
            return value.storage_type
        if isinstance(expr, ConditionalExpr):
            if self._expr_has_explicit_storage(expr.true_expr) and self._expr_has_explicit_storage(expr.false_expr):
                return value.storage_type
        return None

    def _expr_has_explicit_storage(self, expr: Expr) -> bool:
        if isinstance(expr, VariantCons):
            return True
        if isinstance(expr, ConditionalExpr):
            return self._expr_has_explicit_storage(expr.true_expr) and self._expr_has_explicit_storage(expr.false_expr)
        return False

    def _infer_move_for_statement(self, expr: Move, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        if not isinstance(expr.target, Name):
            raise TypeFlowError("move currently requires a named binding")
        binding = env.lookup(expr.target.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.target.name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {expr.target.name} has already been deleted")
        if binding.moved:
            raise TypeFlowError(f"binding '{expr.target.name}' has been moved")
        if not binding.value.object_ids:
            raise TypeFlowError(f"move requires heap-owned binding '{expr.target.name}'")
        borrowers = env.live_ref_borrowers_for(expr.target.name)
        if borrowers:
            raise TypeFlowError(f"cannot move binding '{expr.target.name}' while borrowed by {', '.join(sorted(borrowers))}")
        callable_borrowers = self._live_callable_capture_borrowers_for(expr.target.name, env)
        if callable_borrowers:
            raise TypeFlowError(
                f"cannot move binding '{expr.target.name}' while captured by {', '.join(sorted(callable_borrowers))}"
            )
        unique_ids = env.unique_owned_object_ids(expr.target.name)
        if binding.value.object_ids - unique_ids:
            raise TypeFlowError(f"cannot move non-unique or escaped binding '{expr.target.name}'")
        self._record_param_consume(expr.target.name)
        return binding.value, env.mark_moved(expr.target.name)

    def _declare_global(self, stmt: GlobalDecl, env: TypeEnv) -> TypeEnv:
        current = env
        for name in stmt.names:
            try:
                current = current.declare_global(name)
            except TypeError as exc:
                raise TypeFlowError(str(exc)) from exc
        return current

    def _declare_nonlocal(self, stmt: NonlocalDecl, env: TypeEnv) -> TypeEnv:
        current = env
        for name in stmt.names:
            try:
                current = current.declare_nonlocal(name)
            except TypeError as exc:
                raise TypeFlowError(str(exc)) from exc
        return current

    def _assign_field(self, stmt: FieldAssign, env: TypeEnv) -> TypeEnv:
        receiver_value, env = self._infer_expr_for_statement(stmt.receiver, env)
        expected = self._field_assignment_expected_annotation(receiver_value, stmt.field_name)
        value, env = (
            self._infer_expr_for_statement_with_expected(stmt.value, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(stmt.value, env)
        )
        return self._assign_field_value_with_receiver(stmt.receiver, receiver_value, stmt.field_name, value, env)

    def _field_assignment_expected_annotation(self, receiver_value: AbstractValue, field_name: str) -> str | None:
        try:
            return self._field_storage_type(receiver_value, field_name)
        except TypeFlowError as exc:
            if "is not available for possible type(s)" not in str(exc):
                raise
            return None

    def _assign_field_value(self, receiver: Expr, field_name: str, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        receiver_value = self.infer_expr(receiver, env)
        return self._assign_field_value_with_receiver(receiver, receiver_value, field_name, value, env)

    def _assign_field_value_with_receiver(
        self,
        receiver: Expr,
        receiver_value: AbstractValue,
        field_name: str,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        storage_type = self._field_assignment_storage_type(receiver_value, field_name, value)
        self._check_assignable(storage_type, value)
        root_name = self._field_assignment_root_name(receiver)
        if root_name is not None:
            self._record_param_mutation(root_name)
        stored = AbstractValue.from_type_set(
            value.type_set,
            storage_type=storage_type,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            param_ref_targets=value.param_ref_targets,
            callable_ids=value.callable_ids,
            origin=f"field {field_name}",
        )
        if value.const_value is not UNKNOWN_CONST:
            stored = replace(stored, const_value=value.const_value)
        env = self._record_param_index_field_write_fact(receiver, field_name, stored, env)
        if isinstance(receiver, Name):
            return env.with_field(receiver.name, field_name, stored)
        return env.with_value_field(receiver_value, field_name, stored)

    def _field_assignment_storage_type(self, receiver_value: AbstractValue, field_name: str, value: AbstractValue) -> str:
        try:
            return self._field_storage_type(receiver_value, field_name)
        except TypeFlowError as exc:
            if "is not available for possible type(s)" not in str(exc):
                raise
            if value.storage_type is not None:
                return value.storage_type
            if not value.type_set.is_top and not value.type_set.is_bottom:
                return value.type_set.to_storage_type()
            raise

    def _field_assignment_root_name(self, receiver: Expr) -> str | None:
        return self._lvalue_expr_root_name(receiver)

    def _lvalue_expr_root_name(self, expr: Expr) -> str | None:
        if isinstance(expr, Name):
            return expr.name
        if isinstance(expr, FieldAccess):
            return self._lvalue_expr_root_name(expr.receiver)
        if isinstance(expr, IndexAccess):
            return self._lvalue_expr_root_name(expr.receiver)
        return None

    def _field_path_expr(self, root: Expr, field_path: tuple[str, ...]) -> Expr:
        current = root
        for field_name in field_path:
            current = FieldAccess(current, field_name)
        return current

    def _lvalue_owner_target_for_expr(self, expr: Expr, env: TypeEnv) -> str | tuple[object, ...] | None:
        if isinstance(expr, Name):
            return expr.name
        if isinstance(expr, FieldAccess):
            receiver = self._lvalue_owner_target_for_expr(expr.receiver, env)
            return ("field", receiver, expr.field_name) if receiver is not None else None
        if isinstance(expr, IndexAccess):
            receiver = self._lvalue_owner_target_for_expr(expr.receiver, env)
            if receiver is None:
                return None
            index = self.infer_expr(expr.index, env)
            return self._index_lvalue_target(receiver, index, expr.index)
        return None

    def _assign_index(self, stmt: IndexAssign, env: TypeEnv) -> TypeEnv:
        receiver_value, env = self._infer_expr_for_statement(stmt.receiver, env)
        index_value, env = self._infer_expr_for_statement(stmt.index, env)
        expected = self._index_assignment_expected_value_annotation(
            self._index_assignment_check_receiver(stmt.receiver, receiver_value, env),
            index_value,
        )
        value, env = (
            self._infer_expr_for_statement_with_expected(stmt.value, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(stmt.value, env)
        )
        return self._assign_index_value_with_values(
            stmt.receiver,
            receiver_value,
            stmt.index,
            index_value,
            stmt.value,
            value,
            env,
        )

    def _assign_index_value(
        self,
        receiver_expr: Expr,
        index_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        allow_tuple_index_assignment: bool = False,
    ) -> TypeEnv:
        receiver_value = self.infer_expr(receiver_expr, env)
        index_value = self.infer_expr(index_expr, env)
        return self._assign_index_value_with_values(
            receiver_expr,
            receiver_value,
            index_expr,
            index_value,
            None,
            value,
            env,
            allow_tuple_index_assignment=allow_tuple_index_assignment,
        )

    def _index_assignment_expected_value_annotation(
        self,
        receiver: AbstractValue,
        index: AbstractValue,
    ) -> str | None:
        if receiver.type_set.is_top or self._is_slice_value(index):
            return None
        expected: list[TypeKey] = []
        for typ in receiver.type_set.members:
            if typ.kind in {TypeKind.LIST, TypeKind.ARRAY} and typ.args:
                self._check_int_index(index, f"{typ} index assignment")
                storage = self._single_container_element_storage(receiver, typ.kind)
                expected.extend(self._annotation_members(storage) if storage is not None else (typ.args[0],))
                continue
            if typ.kind == TypeKind.DICT and len(typ.args) == 2:
                key_type_key, value_type_key = self._dict_receiver_key_value_types(receiver, typ)
                if not self._type_set_assignable_to(index.type_set, str(key_type_key)):
                    return None
                expected.append(value_type_key)
                continue
            return None
        if not expected:
            return None
        return TypeSet.from_iterable(expected).to_storage_type()

    def _assign_index_value_with_values(
        self,
        receiver_expr: Expr,
        receiver_value: AbstractValue,
        index_expr: Expr,
        index_value: AbstractValue,
        value_expr: Expr | None,
        value: AbstractValue,
        env: TypeEnv,
        *,
        allow_tuple_index_assignment: bool = False,
    ) -> TypeEnv:
        if isinstance(index_value.const_value, SliceExpr) and self._static_slice_step_is_zero(index_value.const_value):
            raise TypeFlowError("slice step cannot be 0")
        self._check_index_assignable(
            self._index_assignment_check_receiver(receiver_expr, receiver_value, env),
            index_value,
            value,
            allow_tuple_index_assignment=allow_tuple_index_assignment,
        )
        if isinstance(receiver_expr, Name):
            self._record_param_mutation(receiver_expr.name)
        else:
            root_name = self._field_assignment_root_name(receiver_expr)
            if root_name is not None:
                self._record_param_mutation(root_name)
        current = env if value_expr is not None else env.invalidate_value_fields(receiver_value)
        if value_expr is not None:
            current = self._apply_sequence_setitem_effects(
                receiver_expr,
                receiver_value,
                index_expr,
                index_value,
                value_expr,
                value,
                current,
            )
            if self._is_slice_value(index_value) and self._receiver_has_kind(receiver_value, TypeKind.LIST):
                current = self._apply_iterable_consumption_effects(value_expr, value, current)
        current = self._record_param_index_write_fact(receiver_expr, index_expr, index_value, value, current)
        return self._update_static_index_fact(receiver_expr, receiver_value, index_value, value, current)

    def _index_assignment_check_receiver(
        self,
        receiver_expr: Expr,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        if not isinstance(receiver_expr, Name):
            return receiver_value
        binding = env.lookup(receiver_expr.name)
        if binding is None or binding.storage_type in {None, "unknown"}:
            return receiver_value
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(binding.storage_type)),
            storage_type=binding.storage_type,
            object_ids=receiver_value.object_ids,
            contained_object_ids=receiver_value.contained_object_ids,
            ref_targets=receiver_value.ref_targets,
            borrow_targets=receiver_value.borrow_targets,
            lvalue_targets=receiver_value.lvalue_targets,
            local_ref_targets=receiver_value.local_ref_targets,
            callable_ids=receiver_value.callable_ids,
            origin=f"storage receiver {receiver_expr.name}",
        )

    def _update_static_index_fact(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if self._is_slice_value(index):
            if isinstance(index.const_value, SliceExpr):
                updated = self._static_list_slice_assignment(receiver, index.const_value, value)
                if updated is not None:
                    return self._replace_static_container_facts(receiver_expr, receiver, updated, env)
                prefix = self._static_list_prefix_entries(receiver)
                if prefix is not None:
                    updated_prefix = self._static_list_prefix_slice_assignment(prefix, index.const_value, value)
                    if updated_prefix is not None:
                        return self._replace_static_container_facts(
                            receiver_expr,
                            receiver,
                            self._list_prefix_const_preserving_tail(receiver, updated_prefix),
                            env,
                        )
                    if self._list_prefix_tail_slice_assignment_preserves_prefix(prefix, index.const_value):
                        return self._replace_static_container_facts(
                            receiver_expr,
                            receiver,
                            self._list_prefix_const_preserving_tail(receiver, prefix),
                            env,
                            extra_values=(value,),
                        )
                    safe_prefix = self._list_prefix_slice_assignment_safe_prefix_entries(prefix, index.const_value)
                    if safe_prefix is not None:
                        return self._replace_static_container_facts(
                            receiver_expr,
                            receiver,
                            self._list_prefix_const_preserving_tail(receiver, safe_prefix),
                            env,
                            extra_values=(value,),
                        )
            return self._clear_static_container_facts(receiver_expr, receiver, env, extra_values=(value,))
        if self._value_has_type_kind(receiver, TypeKind.TUPLE):
            tuple_entries = self._static_tuple_entries(receiver)
            if tuple_entries is not None and isinstance(index.const_value, int):
                position = index.const_value
                if position < 0:
                    position += len(tuple_entries)
                if position < 0 or position >= len(tuple_entries):
                    raise TypeFlowError(f"tuple index {index.const_value} is out of range")
                updated = list(tuple_entries)
                updated[position] = value
                return self._replace_static_container_facts(receiver_expr, receiver, self._tuple_const_from_values(updated), env)
            tuple_const = self._tuple_runtime_const(receiver)
            if isinstance(tuple_const, tuple) and isinstance(index.const_value, int):
                position = index.const_value
                if position < 0:
                    position += len(tuple_const)
                if position < 0 or position >= len(tuple_const):
                    raise TypeFlowError(f"tuple index {index.const_value} is out of range")
                if value.const_value is not UNKNOWN_CONST:
                    updated_const = list(tuple_const)
                    updated_const[position] = value.const_value
                    return self._replace_static_container_facts(receiver_expr, receiver, tuple(updated_const), env)
                updated_entries = [
                    AbstractValue.of_type(literal_type(item), const_value=item, origin="tuple index")
                    for item in tuple_const
                ]
                updated_entries[position] = value
                return self._replace_static_container_facts(receiver_expr, receiver, self._tuple_const_from_values(updated_entries), env)
        list_entries = self._static_list_entries(receiver)
        if list_entries is not None and isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(list_entries)
            if position < 0 or position >= len(list_entries):
                raise TypeFlowError(f"list index {index.const_value} is out of range")
            updated = list(list_entries)
            updated[position] = value
            return self._replace_static_container_facts(receiver_expr, receiver, tuple(updated), env)
        list_prefix = self._static_list_prefix_entries(receiver)
        if list_prefix is not None and isinstance(index.const_value, int) and index.const_value >= 0:
            position = index.const_value
            if position < len(list_prefix):
                updated = list(list_prefix)
                updated[position] = value
                return self._replace_static_container_facts(
                    receiver_expr,
                    receiver,
                    self._list_prefix_const_preserving_tail(receiver, updated),
                    env,
                )
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix),
                env,
                extra_values=(value,),
            )
        if list_prefix is not None and isinstance(index.const_value, int) and index.const_value < 0:
            keep = max(0, len(list_prefix) + index.const_value)
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                env,
                extra_values=(value,),
            )
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None and _is_static_dict_key(index.const_value):
            updated_dict = [(key, item) for key, item in dict_entries if key != index.const_value]
            updated_dict.append((index.const_value, value))
            return self._replace_static_container_facts(receiver_expr, receiver, tuple(updated_dict), env)
        if dict_entries is not None and index.const_value is UNKNOWN_CONST and not index.type_set.is_bottom:
            updated_dict = _normalize_static_dict_entries((*dict_entries, (_dynamic_dict_key_marker(index), value)))
            return self._replace_static_container_facts(receiver_expr, receiver, updated_dict, env)
        if dict_entries is not None and self._static_dict_dynamic_key_cannot_match(dict_entries, index):
            updated_dict = _normalize_static_dict_entries((*dict_entries, (_dynamic_dict_key_marker(index), value)))
            return self._replace_static_container_facts(receiver_expr, receiver, updated_dict, env)
        return self._clear_static_container_facts(receiver_expr, receiver, env, extra_values=(value,))

    def _static_list_slice_assignment(
        self,
        receiver: AbstractValue,
        slice_expr: SliceExpr,
        value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        entries = self._static_list_entries(receiver)
        replacement = self._static_or_dynamic_sized_iterable_entries(value, "list slice assignment")
        if entries is None or replacement is None or not self._slice_has_constant_bounds(slice_expr):
            return None
        start = _slice_const(slice_expr.start)
        stop = _slice_const(slice_expr.stop)
        step = _slice_const(slice_expr.step)
        updated = list(entries)
        selection = slice(start, stop, step)
        if step is not None and step != 1 and len(updated[selection]) != len(replacement):
            return None
        updated[selection] = list(replacement)
        return tuple(updated)

    def _static_list_prefix_slice_assignment(
        self,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
        value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        replacement = self._static_or_dynamic_sized_iterable_entries(value, "list slice assignment")
        if replacement is None or not self._slice_has_constant_bounds(slice_expr):
            return None
        start = _slice_const(slice_expr.start)
        stop = _slice_const(slice_expr.stop)
        step = _slice_const(slice_expr.step)
        if (
            (isinstance(start, int) and start < 0)
            or not isinstance(stop, int)
            or stop < 0
            or stop > len(prefix)
            or (step is not None and step <= 0)
        ):
            return None
        if isinstance(start, int) and start > len(prefix):
            return None
        selected_indices = tuple(range(len(prefix))[slice(start, stop, step)])
        if step is not None and step != 1 and len(selected_indices) != len(replacement):
            return None
        updated = list(prefix)
        updated[slice(start, stop, step)] = list(replacement)
        return tuple(updated)

    def _list_prefix_tail_slice_assignment_preserves_prefix(
        self,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> bool:
        if not self._slice_has_constant_bounds(slice_expr):
            return False
        start = _slice_const(slice_expr.start)
        step = _slice_const(slice_expr.step)
        return isinstance(start, int) and start >= len(prefix) and (step is None or step > 0)

    def _list_prefix_slice_assignment_safe_prefix_entries(
        self,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> tuple[AbstractValue, ...] | None:
        if not self._slice_has_constant_bounds(slice_expr):
            return None
        start = _slice_const(slice_expr.start)
        step = _slice_const(slice_expr.step)
        if start is None:
            start = 0
        if not isinstance(start, int):
            return None
        if start < 0:
            start = max(0, len(prefix) + start)
        if start <= 0 or start >= len(prefix):
            return None
        if step is not None and step <= 0:
            return None
        return prefix[:start]

    def _clear_static_container_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv:
        return self._replace_static_container_facts(receiver_expr, receiver, UNKNOWN_CONST, env, extra_values=extra_values)

    def _dynamic_static_list_pop_entries(self, entries: tuple[AbstractValue, ...]) -> tuple[AbstractValue, ...]:
        if not entries:
            return ()
        updated: list[AbstractValue] = []
        for position in range(len(entries) - 1):
            possible = AbstractValue.bottom()
            for removed in range(len(entries)):
                if position < removed:
                    source = position
                else:
                    source = position + 1
                possible = possible.join(entries[source], max_members=self.max_variant_members)
            updated.append(possible)
        return tuple(updated)

    def _dynamic_static_list_insert_entries(
        self,
        entries: tuple[AbstractValue, ...],
        item: AbstractValue,
    ) -> tuple[AbstractValue, ...]:
        updated: list[AbstractValue] = []
        for position in range(len(entries) + 1):
            possible = item
            if position < len(entries):
                possible = possible.join(entries[position], max_members=self.max_variant_members)
            if position > 0:
                possible = possible.join(entries[position - 1], max_members=self.max_variant_members)
            updated.append(possible)
        return tuple(updated)

    def _dynamic_list_prefix_insert_entries(
        self,
        prefix: tuple[AbstractValue, ...],
        item: AbstractValue,
    ) -> tuple[AbstractValue, ...]:
        updated: list[AbstractValue] = []
        for position in range(len(prefix)):
            possible = item.join(prefix[position], max_members=self.max_variant_members)
            if position > 0:
                possible = possible.join(prefix[position - 1], max_members=self.max_variant_members)
            updated.append(possible)
        return tuple(updated)

    def _dynamic_static_set_pop_entries(self, entries: tuple[AbstractValue, ...]) -> tuple[AbstractValue, ...]:
        if not entries:
            return ()
        possible = AbstractValue.bottom()
        for entry in entries:
            possible = possible.join(entry, max_members=self.max_variant_members)
        possible = replace(possible, const_value=UNKNOWN_CONST)
        return tuple(possible for _ in range(len(entries) - 1))

    def _normalize_list_insert_index(self, index: int, length: int) -> int:
        if index < 0:
            index += length
        if index < 0:
            return 0
        if index > length:
            return length
        return index

    def _static_list_remove_entries(
        self,
        entries: tuple[AbstractValue, ...],
        target: AbstractValue,
    ) -> tuple[AbstractValue, ...] | tuple[str, tuple[AbstractValue, ...]] | None:
        if target.const_value is UNKNOWN_CONST:
            possible_match_indices = [
                index
                for index, entry in enumerate(entries)
                if self._type_sets_may_overlap(entry.type_set, target.type_set)
            ]
            if not possible_match_indices:
                return entries
            return self._list_prefix_const(entries[: possible_match_indices[0]])
        all_entries_known = True
        for index, entry in enumerate(entries):
            if entry.const_value is UNKNOWN_CONST:
                all_entries_known = False
                continue
            if entry.const_value == target.const_value:
                updated = list(entries)
                updated.pop(index)
                return tuple(updated)
        if all_entries_known:
            return entries
        return None

    def _static_list_sort_entries(
        self,
        entries: tuple[AbstractValue, ...],
        *,
        reverse: bool = False,
    ) -> tuple[AbstractValue, ...] | None:
        if any(entry.const_value is UNKNOWN_CONST for entry in entries):
            return None
        try:
            return tuple(sorted(entries, key=lambda entry: entry.const_value, reverse=reverse))
        except TypeError:
            return None

    def _static_list_sort_entries_by_key(
        self,
        entries: tuple[AbstractValue, ...],
        key: AbstractValue,
        env: TypeEnv,
        *,
        reverse: bool = False,
        call_site: str | None = None,
    ) -> tuple[AbstractValue, ...] | None:
        keyed_entries: list[tuple[AbstractValue, AbstractValue]] = []
        for index, entry in enumerate(entries):
            key_value = self._infer_static_callable_item(
                key,
                [entry],
                env,
                call_site=f"{call_site or 'sort'}:key{index}",
            )
            if key_value.const_value is UNKNOWN_CONST:
                return None
            keyed_entries.append((key_value, entry))
        self._check_orderable_candidates("sort key", tuple(key for key, _ in keyed_entries))
        try:
            return tuple(
                entry
                for _, entry in sorted(
                    keyed_entries,
                    key=lambda item: item[0].const_value,
                    reverse=reverse,
                )
            )
        except TypeError:
            return None

    def _static_list_search_result(
        self,
        name: str,
        receiver: AbstractValue,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        entries = self._static_list_entries(receiver)
        if entries is not None:
            return self._static_sequence_search_result(name, entries, target, bounds)
        prefix = self._static_list_prefix_entries(receiver)
        if prefix is None:
            return None
        return self._static_list_prefix_search_result(name, prefix, target, bounds)

    def _static_list_prefix_search_result(
        self,
        name: str,
        prefix: tuple[AbstractValue, ...],
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        if name != "index":
            return None
        if any(bound < 0 for bound in bounds):
            return None
        if self._list_prefix_search_bounds_within_prefix(prefix, bounds):
            return self._static_sequence_search_result(name, prefix, target, bounds)
        if target.const_value is UNKNOWN_CONST:
            return None
        indices = tuple(range(len(prefix)))
        if bounds:
            start = bounds[0]
            stop = bounds[1] if len(bounds) > 1 else None
            indices = indices[slice(start, stop)]
        possible_prior_match = False
        for index in indices:
            entry = prefix[index]
            if entry.const_value is not UNKNOWN_CONST:
                if entry.const_value == target.const_value:
                    return None if possible_prior_match else index
                continue
            if self._type_sets_may_overlap(entry.type_set, target.type_set):
                possible_prior_match = True
        return None

    def _list_prefix_search_bounds_within_prefix(
        self,
        prefix: tuple[AbstractValue, ...],
        bounds: tuple[int, ...],
    ) -> bool:
        if len(bounds) < 2:
            return False
        start, stop = bounds[:2]
        return start >= 0 and stop >= 0 and stop <= len(prefix)

    def _static_sequence_search_result(
        self,
        name: str,
        entries: tuple[AbstractValue, ...] | None,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        if entries is None:
            return None
        indices = tuple(range(len(entries)))
        if name == "index" and bounds:
            start = bounds[0]
            stop = bounds[1] if len(bounds) > 1 else None
            indices = indices[slice(start, stop)]
        if target.const_value is UNKNOWN_CONST:
            possible_match = any(
                self._type_sets_may_overlap(entries[index].type_set, target.type_set)
                for index in indices
            )
            if possible_match:
                return None
            return 0 if name == "count" else _STATIC_SEARCH_MISSING
        matches = [
            index
            for index in indices
            for entry in (entries[index],)
            if entry.const_value is not UNKNOWN_CONST and entry.const_value == target.const_value
        ]
        if name == "index":
            possible_prior_match = False
            for index in indices:
                entry = entries[index]
                if entry.const_value is not UNKNOWN_CONST:
                    if entry.const_value == target.const_value:
                        return None if possible_prior_match else index
                    continue
                if self._type_sets_may_overlap(entry.type_set, target.type_set):
                    possible_prior_match = True
            return None if possible_prior_match else _STATIC_SEARCH_MISSING
        if name == "count":
            for index in indices:
                entry = entries[index]
                if entry.const_value is UNKNOWN_CONST and self._type_sets_may_overlap(entry.type_set, target.type_set):
                    return None
            return len(matches)
        return None

    def _static_sequence_missing_search_message(self, receiver_name: str, target: AbstractValue) -> str:
        if target.const_value is UNKNOWN_CONST:
            return f"{receiver_name}.index missing value type {target.type_set.to_storage_type()} in static {receiver_name}"
        return f"{receiver_name}.index missing static value {target.const_value!r}"

    def _infer_str_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue:
        if name == "__str__":
            if args:
                raise TypeFlowError("str.__str__ expects 0 arguments")
            return AbstractValue.of_type("str", const_value=receiver.const_value, origin="str.__str__")
        if name == "byte_at":
            if len(args) != 1:
                raise TypeFlowError("str.byte_at expects 1 argument")
            self._check_int_index(args[0], "str.byte_at")
            const_value = self._static_str_byte_at(receiver, args[0])
            return (
                AbstractValue.of_type("uint8", const_value=const_value, origin="str.byte_at")
                if const_value is not None
                else AbstractValue.of_type("uint8", origin="str.byte_at")
            )
        if name == "byte_slice":
            if len(args) != 2:
                raise TypeFlowError("str.byte_slice expects 2 arguments")
            self._check_int_index(args[0], "str.byte_slice start")
            self._check_int_index(args[1], "str.byte_slice stop")
            const_value = self._static_str_byte_slice(receiver, args[0], args[1])
            return (
                AbstractValue.of_type("str", const_value=const_value, origin="str.byte_slice")
                if const_value is not None
                else AbstractValue.of_type("str", origin="str.byte_slice")
            )
        if name == "codepoint_at":
            if len(args) != 1:
                raise TypeFlowError("str.codepoint_at expects 1 argument")
            self._check_int_index(args[0], "str.codepoint_at")
            const_value = self._static_str_codepoint_at(receiver, args[0])
            return (
                AbstractValue.of_type("int64", const_value=const_value, origin="str.codepoint_at")
                if const_value is not None
                else AbstractValue.of_type("int64", origin="str.codepoint_at")
            )
        if name == "codepoint_len":
            if args:
                raise TypeFlowError("str.codepoint_len expects 0 arguments")
            if isinstance(receiver.const_value, str):
                return AbstractValue.of_type("int64", const_value=len(receiver.const_value), origin="str.codepoint_len")
            return AbstractValue.of_type("int64", origin="str.codepoint_len")
        if name == "grapheme_len":
            if args:
                raise TypeFlowError("str.grapheme_len expects 0 arguments")
            const_value = self._static_ascii_grapheme_len(receiver)
            return (
                AbstractValue.of_type("int64", const_value=const_value, origin="str.grapheme_len")
                if const_value is not None
                else AbstractValue.of_type("int64", origin="str.grapheme_len")
            )
        if name in _STR_PREDICATE_METHODS:
            if args:
                raise TypeFlowError(f"str.{name} expects 0 arguments")
            if isinstance(receiver.const_value, str):
                const_value = getattr(receiver.const_value, name)()
                return AbstractValue.of_type("bool", const_value=const_value, origin=f"str.{name}")
            return AbstractValue.of_type("bool", origin=f"str.{name}")
        if name in {"startswith", "endswith", "find", "rfind", "index", "rindex", "count"}:
            if len(args) not in {1, 2, 3}:
                raise TypeFlowError(f"str.{name} expects 1 to 3 arguments")
            self._check_str_argument(args[0], f"str.{name}")
            self._check_optional_str_bounds(args[1:], f"str.{name}")
            bounds = self._static_str_bounds(args[1:])
            if isinstance(receiver.const_value, str) and isinstance(args[0].const_value, str) and bounds is not None:
                if name == "startswith":
                    return AbstractValue.of_type("bool", const_value=receiver.const_value.startswith(args[0].const_value, *bounds), origin="str.startswith")
                if name == "endswith":
                    return AbstractValue.of_type("bool", const_value=receiver.const_value.endswith(args[0].const_value, *bounds), origin="str.endswith")
                if name == "find":
                    return AbstractValue.of_type("int64", const_value=receiver.const_value.find(args[0].const_value, *bounds), origin="str.find")
                if name == "rfind":
                    return AbstractValue.of_type("int64", const_value=receiver.const_value.rfind(args[0].const_value, *bounds), origin="str.rfind")
                if name == "count":
                    return AbstractValue.of_type("int64", const_value=receiver.const_value.count(args[0].const_value, *bounds), origin="str.count")
                if name == "index":
                    position = receiver.const_value.find(args[0].const_value, *bounds)
                    if position >= 0:
                        return AbstractValue.of_type("int64", const_value=position, origin="str.index")
                    raise TypeFlowError(f"str.index missing static substring {args[0].const_value!r}")
                position = receiver.const_value.rfind(args[0].const_value, *bounds)
                if position >= 0:
                    return AbstractValue.of_type("int64", const_value=position, origin="str.rindex")
                raise TypeFlowError(f"str.rindex missing static substring {args[0].const_value!r}")
            return AbstractValue.of_type("bool" if name in {"startswith", "endswith"} else "int64", origin=f"str.{name}")
        if name == "replace":
            if len(args) not in {2, 3}:
                raise TypeFlowError("str.replace expects 2 or 3 arguments")
            self._check_str_argument(args[0], "str.replace")
            self._check_str_argument(args[1], "str.replace")
            if len(args) == 3:
                self._check_int_index(args[2], "str.replace count")
            if (
                isinstance(receiver.const_value, str)
                and isinstance(args[0].const_value, str)
                and isinstance(args[1].const_value, str)
                and (len(args) == 2 or isinstance(args[2].const_value, int))
            ):
                count = args[2].const_value if len(args) == 3 else -1
                return AbstractValue.of_type("str", const_value=receiver.const_value.replace(args[0].const_value, args[1].const_value, count), origin="str.replace")
            return AbstractValue.of_type("str", origin="str.replace")
        if name in {"lower", "upper", "casefold", "capitalize", "title", "swapcase"}:
            if args:
                raise TypeFlowError(f"str.{name} expects 0 arguments")
            if isinstance(receiver.const_value, str):
                value = getattr(receiver.const_value, name)()
                return AbstractValue.of_type("str", const_value=value, origin=f"str.{name}")
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name in {"center", "ljust", "rjust"}:
            if len(args) not in {1, 2}:
                raise TypeFlowError(f"str.{name} expects 1 or 2 arguments")
            self._check_int_index(args[0], f"str.{name} width")
            if len(args) == 2:
                self._check_str_argument(args[1], f"str.{name}")
                if isinstance(args[1].const_value, str) and len(args[1].const_value) != 1:
                    raise TypeFlowError(f"str.{name} fill character must be exactly one Unicode scalar")
            if (
                isinstance(receiver.const_value, str)
                and isinstance(args[0].const_value, int)
                and (len(args) == 1 or isinstance(args[1].const_value, str))
            ):
                fill = args[1].const_value if len(args) == 2 else " "
                value = getattr(receiver.const_value, name)(args[0].const_value, fill)
                return AbstractValue.of_type("str", const_value=value, origin=f"str.{name}")
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name == "zfill":
            if len(args) != 1:
                raise TypeFlowError("str.zfill expects 1 argument")
            self._check_int_index(args[0], "str.zfill width")
            if isinstance(receiver.const_value, str) and isinstance(args[0].const_value, int):
                return AbstractValue.of_type("str", const_value=receiver.const_value.zfill(args[0].const_value), origin="str.zfill")
            return AbstractValue.of_type("str", origin="str.zfill")
        if name == "expandtabs":
            if len(args) > 1:
                raise TypeFlowError("str.expandtabs expects 0 or 1 argument")
            if args:
                self._check_int_index(args[0], "str.expandtabs tabsize")
            if isinstance(receiver.const_value, str) and (not args or isinstance(args[0].const_value, int)):
                tabsize = args[0].const_value if args else 8
                return AbstractValue.of_type("str", const_value=receiver.const_value.expandtabs(tabsize), origin="str.expandtabs")
            return AbstractValue.of_type("str", origin="str.expandtabs")
        if name in {"strip", "lstrip", "rstrip"}:
            if len(args) > 1:
                raise TypeFlowError(f"str.{name} expects 0 or 1 argument")
            if args:
                self._check_str_argument(args[0], f"str.{name}")
            if isinstance(receiver.const_value, str) and (not args or isinstance(args[0].const_value, str)):
                chars = args[0].const_value if args else None
                if name == "strip":
                    value = receiver.const_value.strip(chars)
                elif name == "lstrip":
                    value = receiver.const_value.lstrip(chars)
                else:
                    value = receiver.const_value.rstrip(chars)
                return AbstractValue.of_type("str", const_value=value, origin=f"str.{name}")
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name in {"removeprefix", "removesuffix"}:
            if len(args) != 1:
                raise TypeFlowError(f"str.{name} expects 1 argument")
            self._check_str_argument(args[0], f"str.{name}")
            if isinstance(receiver.const_value, str) and isinstance(args[0].const_value, str):
                value = (
                    receiver.const_value.removeprefix(args[0].const_value)
                    if name == "removeprefix"
                    else receiver.const_value.removesuffix(args[0].const_value)
                )
                return AbstractValue.of_type("str", const_value=value, origin=f"str.{name}")
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name in {"split", "rsplit"}:
            if len(args) > 2:
                raise TypeFlowError(f"str.{name} expects 0 to 2 arguments")
            if args:
                self._check_str_argument(args[0], f"str.{name}")
                self._check_non_empty_static_str_argument(args[0], f"str.{name} separator")
            if len(args) == 2:
                self._check_int_index(args[1], f"str.{name} maxsplit")
            const_value: object = UNKNOWN_CONST
            if (
                isinstance(receiver.const_value, str)
                and (not args or isinstance(args[0].const_value, str))
                and (len(args) < 2 or isinstance(args[1].const_value, int))
            ):
                if not args:
                    parts = getattr(receiver.const_value, name)()
                elif len(args) == 1:
                    parts = getattr(receiver.const_value, name)(args[0].const_value)
                else:
                    parts = getattr(receiver.const_value, name)(args[0].const_value, args[1].const_value)
                const_value = tuple(AbstractValue.of_type("str", const_value=part, origin=f"str.{name} item") for part in parts)
            object_ids = (self._container_site_id(call_expr, "list"),) if call_expr is not None else ()
            return AbstractValue.of_type("list[str]", object_ids=object_ids, const_value=const_value, origin=f"str.{name}")
        if name == "splitlines":
            if len(args) > 1:
                raise TypeFlowError("str.splitlines expects 0 or 1 argument")
            if args:
                self._check_bool_like(args[0], "str.splitlines keepends")
            const_value: object = UNKNOWN_CONST
            if isinstance(receiver.const_value, str) and (not args or isinstance(args[0].const_value, bool)):
                keepends = args[0].const_value if args else False
                parts = receiver.const_value.splitlines(keepends)
                const_value = tuple(AbstractValue.of_type("str", const_value=part, origin="str.splitlines item") for part in parts)
            object_ids = (self._container_site_id(call_expr, "list"),) if call_expr is not None else ()
            return AbstractValue.of_type("list[str]", object_ids=object_ids, const_value=const_value, origin="str.splitlines")
        if name in {"partition", "rpartition"}:
            if len(args) != 1:
                raise TypeFlowError(f"str.{name} expects 1 argument")
            self._check_str_argument(args[0], f"str.{name}")
            self._check_non_empty_static_str_argument(args[0], f"str.{name} separator")
            const_value: object = UNKNOWN_CONST
            if isinstance(receiver.const_value, str) and isinstance(args[0].const_value, str):
                parts = (
                    receiver.const_value.partition(args[0].const_value)
                    if name == "partition"
                    else receiver.const_value.rpartition(args[0].const_value)
                )
                const_value = tuple(AbstractValue.of_type("str", const_value=part, origin=f"str.{name} item") for part in parts)
            return AbstractValue.of_type("tuple[str, str, str]", const_value=const_value, origin=f"str.{name}")
        if name == "join":
            if len(args) != 1:
                raise TypeFlowError("str.join expects 1 argument")
            item = self._iter_element_value_from_storage(args[0], "str.join item")
            if not self._type_set_assignable_to(item.type_set, "str"):
                raise TypeFlowError(f"str.join cannot accept element type {item.type_set.to_storage_type()} for str iterable")
            const_value = self._static_str_join_result(receiver, args[0])
            return (
                AbstractValue.of_type("str", const_value=const_value, origin="str.join")
                if const_value is not None
                else AbstractValue.of_type("str", origin="str.join")
            )
        raise TypeFlowError(f"unsupported str method {name}")

    def _static_str_byte_at(self, receiver: AbstractValue, index: AbstractValue) -> int | None:
        if not isinstance(receiver.const_value, str) or not isinstance(index.const_value, int):
            return None
        data = receiver.const_value.encode("utf-8")
        position = index.const_value
        if position < 0 or position >= len(data):
            return None
        return data[position]

    def _static_str_byte_slice(self, receiver: AbstractValue, start: AbstractValue, stop: AbstractValue) -> str | None:
        if not isinstance(receiver.const_value, str) or not isinstance(start.const_value, int) or not isinstance(stop.const_value, int):
            return None
        data = receiver.const_value.encode("utf-8")
        start_pos = start.const_value
        stop_pos = stop.const_value
        if start_pos < 0 or stop_pos < start_pos or stop_pos > len(data):
            return None
        try:
            return data[start_pos:stop_pos].decode("utf-8")
        except UnicodeDecodeError:
            return None

    def _static_str_codepoint_at(self, receiver: AbstractValue, index: AbstractValue) -> int | None:
        if not isinstance(receiver.const_value, str) or not isinstance(index.const_value, int):
            return None
        byte_offset = index.const_value
        if byte_offset < 0:
            return None
        position = 0
        for char in receiver.const_value:
            if position == byte_offset:
                return ord(char)
            position += len(char.encode("utf-8"))
            if position > byte_offset:
                return None
        return None

    def _static_ascii_grapheme_len(self, receiver: AbstractValue) -> int | None:
        if not isinstance(receiver.const_value, str) or not receiver.const_value.isascii():
            return None
        return len(receiver.const_value) - receiver.const_value.count("\r\n")

    def _static_str_join_result(self, receiver: AbstractValue, iterable: AbstractValue) -> str | None:
        if not isinstance(receiver.const_value, str):
            return None
        entries = self._static_iterable_entries(iterable)
        if entries is None:
            length = self._static_iterable_len(iterable)
            if length == 0:
                return ""
            return None
        parts: list[str] = []
        for entry in entries:
            if not isinstance(entry.const_value, str):
                return None
            parts.append(entry.const_value)
        return receiver.const_value.join(parts)

    def _check_str_argument(self, value: AbstractValue, context: str) -> None:
        if not self._type_set_assignable_to(value.type_set, "str"):
            raise TypeFlowError(f"{context} cannot accept {value.type_set.to_storage_type()} for str argument")

    def _check_non_empty_static_str_argument(self, value: AbstractValue, context: str) -> None:
        if isinstance(value.const_value, str) and value.const_value == "":
            raise TypeFlowError(f"{context} must not be empty")

    def _check_optional_str_bounds(self, args: Sequence[AbstractValue], context: str) -> None:
        for index, arg in enumerate(args):
            self._check_int_index(arg, f"{context} {'start' if index == 0 else 'end'}")

    def _static_str_bounds(self, args: Sequence[AbstractValue]) -> tuple[int, ...] | None:
        bounds: list[int] = []
        for arg in args:
            if not isinstance(arg.const_value, int):
                return None
            bounds.append(arg.const_value)
        return tuple(bounds)

    def _infer_dunder_str_method(self, receiver: AbstractValue, args: list[AbstractValue]) -> AbstractValue | None:
        if args:
            raise TypeFlowError("__str__ expects 0 arguments")
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        if not all(typ.kind == TypeKind.PRIMITIVE for typ in receiver.type_set.members):
            return None
        const_value = str(receiver.const_value) if receiver.const_value is not UNKNOWN_CONST else UNKNOWN_CONST
        return AbstractValue.of_type("str", const_value=const_value, origin="primitive.__str__")

    def _static_str_search_result(
        self,
        name: str,
        receiver: AbstractValue,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        if not isinstance(receiver.const_value, str) or not isinstance(target.const_value, str):
            return None
        if name == "index":
            position = receiver.const_value.find(target.const_value, *bounds)
            return position if position >= 0 else _STATIC_SEARCH_MISSING
        if name == "count":
            return receiver.const_value.count(target.const_value, *bounds)
        return None

    def _static_set_update_entries(
        self,
        base_entries: tuple[AbstractValue, ...],
        update_value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        updates = self._static_or_dynamic_sized_iterable_entries(update_value, "set.update")
        if updates is None:
            return self._static_set_prefix_update_entries(base_entries, update_value)
        updates = tuple(
            self._static_set_maybe_present_entry(item) if item.const_value is UNKNOWN_CONST else item
            for item in updates
        )
        return _join_static_set_entries(base_entries, updates)

    def _static_set_prefix_update_entries(
        self,
        base_entries: tuple[AbstractValue, ...],
        update_value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        prefix = self._static_iterable_prefix_entries(update_value)
        if prefix is None:
            return None
        updates: list[AbstractValue] = [
            self._static_set_maybe_present_entry(item) if item.const_value is UNKNOWN_CONST else item
            for item in prefix
        ]
        tail = self._iter_element_value_from_storage(update_value, "set prefix tail")
        updates.append(self._static_set_maybe_present_entry(tail))
        return _join_static_set_entries(base_entries, tuple(updates))

    def _static_set_binary_entries(
        self,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        left_entries = self._static_list_entries(left)
        if left_entries is None:
            return None
        if name == "union":
            return self._static_set_update_entries(left_entries, right) or None
        right_entries = self._static_or_dynamic_sized_iterable_entries(right, f"set.{name}")
        if right_entries is None:
            return None
        left_values = [entry.const_value for entry in left_entries]
        right_values = [entry.const_value for entry in right_entries]
        if name in {"intersection", "difference"}:
            return self._static_set_filter_entries(name, left_entries, right_entries)
        if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
            if name == "symmetric_difference":
                return self._static_set_symmetric_difference_dynamic_entries(left_entries, right_entries)
            return None
        if name == "symmetric_difference":
            symmetric_values = set(left_values) ^ set(right_values)
            result: list[AbstractValue] = []
            seen: set[object] = set()
            for entry in (*left_entries, *right_entries):
                if entry.const_value in symmetric_values and entry.const_value not in seen:
                    result.append(entry)
                    seen.add(entry.const_value)
            return tuple(result)
        return None

    def _static_set_symmetric_difference_dynamic_entries(
        self,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> tuple[AbstractValue, ...] | None:
        result = list(left_entries)
        for right_entry in right_entries:
            if right_entry.const_value is not UNKNOWN_CONST:
                if any(left_entry.const_value == right_entry.const_value for left_entry in left_entries):
                    return None
                result.append(right_entry)
                continue
            if any(self._type_sets_may_overlap(left_entry.type_set, right_entry.type_set) for left_entry in left_entries):
                return None
            result.append(self._static_set_maybe_present_entry(right_entry))
        return _join_static_set_entries((), tuple(result))

    def _static_set_filter_entries(
        self,
        name: str,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> tuple[AbstractValue, ...] | None:
        result: list[AbstractValue] = []
        for left_entry in left_entries:
            if left_entry.const_value is UNKNOWN_CONST:
                return None
            definite_match = False
            possible_match = False
            for right_entry in right_entries:
                if right_entry.const_value is not UNKNOWN_CONST:
                    if right_entry.const_value != left_entry.const_value:
                        continue
                    if self._static_set_entry_maybe_present(right_entry):
                        possible_match = True
                    else:
                        definite_match = True
                    continue
                if self._type_sets_may_overlap(left_entry.type_set, right_entry.type_set):
                    possible_match = True
            if name == "intersection":
                if definite_match:
                    result.append(left_entry)
                elif possible_match:
                    result.append(self._static_set_maybe_present_entry(left_entry))
                continue
            if name == "difference":
                if definite_match:
                    continue
                result.append(self._static_set_maybe_present_entry(left_entry) if possible_match else left_entry)
                continue
            return None
        return tuple(result)

    def _static_set_multi_entries(
        self,
        name: str,
        receiver: AbstractValue,
        args: Sequence[AbstractValue],
    ) -> tuple[AbstractValue, ...] | None:
        current_entries = self._static_list_entries(receiver)
        if current_entries is None:
            return None
        if not args:
            return current_entries
        current_value = receiver
        for arg in args:
            current_value = replace(current_value, const_value=current_entries)
            next_entries = self._static_set_binary_entries(name, current_value, arg)
            if next_entries is None:
                return None
            current_entries = next_entries
        return current_entries

    def _static_set_relation_result(
        self,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> bool | None:
        left_entries = self._static_list_entries(left)
        right_entries = self._static_or_dynamic_sized_iterable_entries(right, f"set.{name}")
        if left_entries is not None:
            left_values = [entry.const_value for entry in left_entries]
            if not left_values and name in {"issubset", "isdisjoint"}:
                return True
        if right_entries is not None:
            right_values = [entry.const_value for entry in right_entries]
            if not right_values and name in {"issuperset", "isdisjoint"}:
                return True
        if left_entries is None or right_entries is None:
            return None
        if name == "isdisjoint":
            return self._static_set_disjoint_result(left_entries, right_entries)
        if name == "issubset":
            return self._static_set_subset_result(left_entries, right_entries)
        if name == "issuperset":
            return self._static_set_subset_result(right_entries, left_entries)
        return None

    def _static_set_subset_result(
        self,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> bool | None:
        unknown = False
        for left_entry in left_entries:
            if self._static_set_entry_maybe_present(left_entry):
                unknown = True
                continue
            present = self._static_set_entries_value_present(right_entries, left_entry)
            if present is False:
                return False
            if present is None:
                unknown = True
        return None if unknown else True

    def _static_set_disjoint_result(
        self,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> bool | None:
        possible_overlap = False
        for left_entry in left_entries:
            for right_entry in right_entries:
                if left_entry.const_value is not UNKNOWN_CONST and right_entry.const_value is not UNKNOWN_CONST:
                    if left_entry.const_value != right_entry.const_value:
                        continue
                    if self._static_set_entry_maybe_present(left_entry) or self._static_set_entry_maybe_present(right_entry):
                        possible_overlap = True
                        continue
                    return False
                if self._type_sets_may_overlap(left_entry.type_set, right_entry.type_set):
                    possible_overlap = True
        return None if possible_overlap else True

    def _static_set_value_present(self, receiver: AbstractValue, item: AbstractValue) -> bool | None:
        entries = self._static_list_entries(receiver)
        if entries is None:
            return None
        return self._static_set_entries_value_present(entries, item)

    def _static_set_entries_value_present(self, entries: tuple[AbstractValue, ...], item: AbstractValue) -> bool | None:
        possible_match = False
        for entry in entries:
            if item.const_value is not UNKNOWN_CONST and entry.const_value is not UNKNOWN_CONST:
                if entry.const_value != item.const_value:
                    continue
                if self._static_set_entry_maybe_present(entry):
                    possible_match = True
                    continue
                return True
            if self._type_sets_may_overlap(entry.type_set, item.type_set):
                possible_match = True
        return None if possible_match else False

    def _static_set_remove_entries(
        self,
        entries: tuple[AbstractValue, ...],
        item: AbstractValue,
    ) -> tuple[AbstractValue, ...]:
        if item.const_value is not UNKNOWN_CONST:
            return tuple(entry for entry in entries if entry.const_value != item.const_value)
        updated: list[AbstractValue] = []
        for entry in entries:
            if self._type_sets_may_overlap(entry.type_set, item.type_set):
                updated.append(self._static_set_maybe_present_entry(entry))
            else:
                updated.append(entry)
        return tuple(updated)

    def _static_set_maybe_present_entry(self, value: AbstractValue) -> AbstractValue:
        return value.with_type_set(value.type_set, origin=_SET_MAYBE_PRESENT_ORIGIN)

    def _static_set_entry_maybe_present(self, value: AbstractValue) -> bool:
        return any(origin.reason == _SET_MAYBE_PRESENT_ORIGIN for origin in value.origins)

    def _replace_static_container_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv:
        if not env.reachable:
            return env
        ids = receiver.object_ids
        target_names = {
            name
            for name, binding in env.bindings.items()
            if ids and binding.value.object_ids & ids
        }
        if not target_names and isinstance(receiver_expr, Name):
            target_names.add(receiver_expr.name)
        current = env
        for name in sorted(target_names):
            binding = current.lookup(name)
            if binding is None:
                continue
            updated_value = replace(
                binding.value,
                const_value=const_value,
                local_ref_targets=self._updated_container_local_ref_targets(binding.value, const_value, current, extra_values),
                contained_object_ids=self._updated_container_contained_object_ids(binding.value, const_value, current, extra_values),
            )
            current = current.with_binding(
                replace(
                    binding,
                    value=updated_value,
                    version=binding.version + 1,
                )
            )
        if isinstance(receiver_expr, FieldAccess):
            owner_value = self.infer_expr(receiver_expr.receiver, current)
            updated_value = replace(
                receiver,
                const_value=const_value,
                local_ref_targets=self._updated_container_local_ref_targets(receiver, const_value, current, extra_values),
                contained_object_ids=self._updated_container_contained_object_ids(receiver, const_value, current, extra_values),
            )
            current = current.with_value_field(owner_value, receiver_expr.field_name, updated_value)
        elif not isinstance(receiver_expr, Name):
            updated_value = replace(
                receiver,
                const_value=const_value,
                local_ref_targets=self._updated_container_local_ref_targets(receiver, const_value, current, extra_values),
                contained_object_ids=self._updated_container_contained_object_ids(receiver, const_value, current, extra_values),
            )
            try:
                current = self._assign_lvalue_expr_value(receiver_expr, updated_value, current)
            except TypeFlowError:
                pass
        return current

    def _updated_container_local_ref_targets(
        self,
        old_value: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> frozenset[str]:
        if const_value is UNKNOWN_CONST:
            extra_targets = self._values_local_ref_targets(extra_values, env)
            return old_value.local_ref_targets | extra_targets
        updated_value = replace(old_value, const_value=const_value, local_ref_targets=frozenset(), object_ids=frozenset())
        return env.value_local_ref_targets(updated_value) | self._values_local_ref_targets(extra_values, env)

    def _updated_container_contained_object_ids(
        self,
        old_value: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> frozenset[str]:
        if const_value is UNKNOWN_CONST:
            extra_ids = self._values_contained_object_ids(extra_values, env)
            return old_value.contained_object_ids | extra_ids
        updated_value = replace(
            old_value,
            const_value=const_value,
            contained_object_ids=frozenset(),
            object_ids=frozenset(),
        )
        return env.value_contained_object_ids(updated_value) | self._values_contained_object_ids(extra_values, env)

    def _value_has_type_kind(self, value: AbstractValue, kind: TypeKind) -> bool:
        return not value.type_set.is_top and any(member.kind == kind for member in value.type_set.members)

    def _is_list_like_kind(self, kind: TypeKind) -> bool:
        return kind in {TypeKind.LIST, TypeKind.ILIST}

    def _check_index_assignable(
        self,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        *,
        allow_tuple_index_assignment: bool = False,
    ) -> None:
        if receiver.type_set.is_top:
            return
        invalid: list[TypeKey] = []
        for typ in receiver.type_set.members:
            if self._is_slice_value(index):
                if typ.kind == TypeKind.LIST and typ.args:
                    element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                    if not self._iterable_value_assignable_to_storage(value, element_type):
                        element_set = self._iter_element_type_set(value)
                        element_storage = self._iter_element_storage_type(value, element_set)
                        raise TypeFlowError(f"list slice assignment cannot accept element type {element_storage} for list element type {element_type}")
                elif not self._check_sequence_index_assignable(receiver, typ, index, value):
                    raise TypeFlowError(f"slice assignment is not valid for {typ}")
            elif typ.kind in {TypeKind.LIST, TypeKind.ARRAY, TypeKind.REF, TypeKind.VREF, TypeKind.UREF} and typ.args:
                if typ.kind in {TypeKind.REF, TypeKind.VREF, TypeKind.UREF} and self._check_sequence_index_assignable(receiver, typ, index, value):
                    continue
                self._check_int_index(index, f"{typ} index assignment")
                element_type = self._single_container_element_storage(receiver, typ.kind) or str(typ.args[0])
                if not self._value_assignable_to_storage(value, element_type):
                    raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} to indexed element type {element_type}")
            elif typ.kind == TypeKind.CREF:
                raise TypeFlowError("cannot assign through cref index")
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                key_type_key, value_type_key = self._dict_receiver_key_value_types(receiver, typ)
                key_type = str(key_type_key)
                value_type = str(value_type_key)
                if not self._type_set_assignable_to(index.type_set, key_type):
                    raise TypeFlowError(f"dict index assignment expects key type {key_type_key}, got {index.type_set.to_storage_type()}")
                self._check_hashable_value(index, "dict key")
                if not self._value_assignable_to_storage(value, value_type):
                    raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} to dict value type {value_type_key}")
            elif typ.kind == TypeKind.SET and typ.args:
                element_type = self._single_container_element_storage(receiver, TypeKind.SET) or str(typ.args[0])
                if not self._value_assignable_to_storage(value, element_type):
                    raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} to set element type {element_type}")
            elif typ.kind == TypeKind.TUPLE:
                if allow_tuple_index_assignment and self._tuple_index_assignment_is_valid(typ, index, value):
                    continue
                raise TypeFlowError("tuple index assignment is not supported for immutable tuple values")
            else:
                if not self._check_sequence_index_assignable(receiver, typ, index, value):
                    invalid.append(typ)
        if invalid:
            raise TypeFlowError(f"index assignment is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _tuple_index_assignment_is_valid(self, typ: TypeKey, index: AbstractValue, value: AbstractValue) -> bool:
        if not typ.args:
            return False
        if isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(typ.args)
            if position < 0 or position >= len(typ.args):
                return False
            return self._value_assignable_to_storage(value, str(typ.args[position]))
        self._check_int_index(index, f"{typ} index assignment")
        if all(arg == typ.args[0] for arg in typ.args):
            return self._value_assignable_to_storage(value, str(typ.args[0]))
        return False

    def _check_sequence_index_assignable(
        self,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        index: AbstractValue,
        value: AbstractValue,
    ) -> bool:
        if self._is_ref_like_type(receiver_type):
            inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ ref receiver"))
            return any(
                self._check_sequence_index_assignable(inner, inner_type, index, value)
                for inner_type in inner.type_set.members
            )
        narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ receiver")
        for class_def in self._dispatch_classes_for_type(receiver_type):
            setitem = self._lookup_method(class_def, "__setitem__")
            if setitem is not None:
                narrowed = self._narrow_args_for_params(
                    setitem,
                    [narrowed_receiver, index, value],
                    allow_owned_to_ref=True,
                )
                if narrowed is not None:
                    _ = self._solve_prepared_method_summary(class_def, setitem, narrowed)
                    return True
            getitem = self._lookup_method(class_def, "__getitem__")
            if getitem is None:
                continue
            narrowed = self._narrow_args_for_params(getitem, [narrowed_receiver, index])
            if narrowed is None:
                continue
            item_ref = self._solve_method_summary(class_def, getitem, narrowed[0], narrowed[1:])
            item_set = self._writable_ref_value_type_set(item_ref)
            if item_set is None:
                raise TypeFlowError("sequence protocol item assignment requires __getitem__ returning ref[T]")
            if not self._value_assignable_to_storage(value, item_set.to_storage_type()):
                raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} to sequence item type {item_set.to_storage_type()}")
            return True
        return False

    def _writable_ref_value_type_set(self, value: AbstractValue) -> TypeSet | None:
        if value.type_set.is_top:
            return TypeSet.top()
        result = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind not in {TypeKind.REF, TypeKind.VREF, TypeKind.UREF} or not member.args:
                return None
            result = result.join(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])), max_members=self.max_variant_members)
        return result

    def _is_slice_value(self, value: AbstractValue) -> bool:
        return not value.type_set.is_top and parse_type("slice") in value.type_set.members

    def _check_int_index(self, index: AbstractValue, context: str) -> None:
        if index.type_set.is_top:
            return
        if not self._type_set_assignable_to(index.type_set, "int64"):
            raise TypeFlowError(f"{context} expects int64 index, got {index.type_set.to_storage_type()}")

    def _assign_ref(self, stmt: RefAssign, env: TypeEnv) -> TypeEnv:
        ref_value, env = self._infer_expr_for_statement(stmt.ref, env)
        value, env = self._infer_expr_for_statement(stmt.value, env)
        return self._assign_known_ref_value(ref_value, stmt.ref, value, env)

    def _assign_ref_value(self, ref: Expr, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        ref_value, env = self._infer_expr_for_statement(ref, env)
        return self._assign_known_ref_value(ref_value, ref, value, env)

    def _assign_known_ref_value(
        self,
        ref_value: AbstractValue,
        ref: Expr | None,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if any(member.kind == TypeKind.CREF for member in ref_value.type_set.members):
            raise TypeFlowError("cannot assign through cref")
        if not self._is_writable_typed_ref_value(ref_value):
            raise TypeFlowError(f"cannot assign through {ref_value.type_set.to_storage_type()}")
        item_set = self._writable_ref_value_type_set(ref_value)
        stored_value = value
        if item_set is not None and not self._type_set_assignable_to(value.type_set, item_set.to_storage_type()):
            read_value = self._read_ref_like_value(value, env)
            if not self._type_set_assignable_to(read_value.type_set, item_set.to_storage_type()):
                raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} through {ref_value.type_set.to_storage_type()}")
            stored_value = read_value
        if not ref_value.ref_targets and not ref_value.lvalue_targets:
            if isinstance(ref, Name):
                binding = env.lookup(ref.name)
                if binding is not None and binding.scope == "param":
                    return env
            if ref_value.param_ref_targets:
                for target in sorted(ref_value.param_ref_targets):
                    self._record_param_mutation(target)
                return env
            if isinstance(ref, Name) and self._is_current_effect_param(ref.name):
                self._record_param_mutation(ref.name)
                return env
            raise TypeFlowError("reference target is not statically known")
        current = env
        for target in sorted(ref_value.ref_targets):
            self._record_param_mutation(target)
            existing = current.lookup(target)
            if existing is not None and existing.declared_type is not None:
                self._check_assignable(existing.declared_type, stored_value)
            current = current.assign(
                target,
                stored_value,
                declared_type=existing.declared_type if existing else None,
                storage_type=existing.storage_type if existing else stored_value.type_set.to_storage_type(),
                initialized=True,
            )
        for target in sorted(ref_value.lvalue_targets, key=repr):
            current = self._assign_ref_lvalue_target(target, stored_value, current)
        return current

    def _is_current_effect_param(self, name: str) -> bool:
        return bool(self._effect_stack and name in self._effect_stack[-1].param_indices)

    def _assign_ref_lvalue_target(
        self,
        target: tuple[object, ...],
        value: AbstractValue,
        env: TypeEnv,
        *,
        preserve_existing_possible: bool = False,
    ) -> TypeEnv:
        if not target:
            raise TypeFlowError("reference target is not statically known")
        kind = target[0]
        if kind == "field" and len(target) == 3 and isinstance(target[2], str):
            owner_expr = self._lvalue_owner_expr_from_target(target[1])
            if owner_expr is not None:
                owner_value = self.infer_expr(owner_expr, env)
                previous = self._possible_value_field(owner_value, target[2], env)
                current = self._assign_field_value_with_receiver(owner_expr, owner_value, target[2], value, env)
                if preserve_existing_possible and previous is not None:
                    current = current.with_maybe_value_field(owner_value, target[2], previous)
                return current
            owner_value = self._lvalue_owner_value_from_target(target[1], env)
            if owner_value is not None:
                previous = self._possible_value_field(owner_value, target[2], env)
                current = self._assign_value_field(owner_value, target[2], value, env)
                if preserve_existing_possible and previous is not None:
                    current = current.with_maybe_value_field(owner_value, target[2], previous)
                return current
            raise TypeFlowError("reference target is not statically known")
        if kind == "index" and len(target) == 3:
            owner_expr = self._lvalue_owner_expr_from_target(target[1])
            index_value = AbstractValue.of_type(literal_type(target[2]), const_value=target[2], origin="summary lvalue index")
            if owner_expr is not None:
                if preserve_existing_possible:
                    receiver = self.infer_expr(owner_expr, env)
                    current = env.invalidate_value_fields(receiver, preserve_possible=True)
                    return self._clear_static_container_facts(owner_expr, receiver, current, extra_values=(value,))
                return self._assign_index_value(owner_expr, Literal(target[2]), value, env, allow_tuple_index_assignment=True)
            if preserve_existing_possible:
                return self._clear_value_index_lvalue_target(target[1], value, env)
            return self._assign_value_index_lvalue_target(target[1], index_value, value, env)
        if kind == "index_dynamic" and len(target) in {2, 3}:
            owner_expr = self._lvalue_owner_expr_from_target(target[1])
            if owner_expr is None:
                return self._clear_value_index_lvalue_target(target[1], value, env)
            root_name = self._field_assignment_root_name(owner_expr)
            if root_name is not None:
                self._record_param_mutation(root_name)
            receiver = self.infer_expr(owner_expr, env)
            current = env.invalidate_value_fields(receiver)
            return self._clear_static_container_facts(owner_expr, receiver, current)
        raise TypeFlowError("reference target is not statically known")

    def _read_ref_lvalue_target(self, target: tuple[object, ...], env: TypeEnv) -> AbstractValue | None:
        if not target:
            return None
        kind = target[0]
        if kind == "field" and len(target) == 3 and isinstance(target[2], str):
            owner_expr = self._lvalue_owner_expr_from_target(target[1])
            if owner_expr is not None:
                receiver = self.infer_expr(owner_expr, env)
                return self._field_access_with_value(FieldAccess(owner_expr, target[2]), receiver, env)
            owner_value = self._lvalue_owner_value_from_target(target[1], env)
            if owner_value is None:
                return None
            storage_type = self._field_storage_type(owner_value, target[2])
            return self._lookup_value_field(owner_value, target[2], env, storage_type)
        if kind == "index" and len(target) == 3:
            owner_expr = self._lvalue_owner_expr_from_target(target[1])
            index_value = AbstractValue.of_type(literal_type(target[2]), const_value=target[2], origin="summary lvalue index")
            if owner_expr is not None:
                receiver = self.infer_expr(owner_expr, env)
                return self._index_access_with_values(IndexAccess(owner_expr, Literal(target[2])), receiver, index_value)
            owner_value = self._lvalue_owner_value_from_target(target[1], env)
            if owner_value is None:
                return None
            return self._index_access_with_values(IndexAccess(Literal(None), Literal(target[2])), owner_value, index_value)
        return None

    def _lvalue_owner_expr_from_target(self, owner: object) -> Expr | None:
        if isinstance(owner, str):
            return Name(owner)
        if not isinstance(owner, tuple) or not owner:
            return None
        kind = owner[0]
        if kind == "field" and len(owner) == 3 and isinstance(owner[2], str):
            receiver = self._lvalue_owner_expr_from_target(owner[1])
            return FieldAccess(receiver, owner[2]) if receiver is not None else None
        if kind == "index" and len(owner) == 3:
            receiver = self._lvalue_owner_expr_from_target(owner[1])
            return IndexAccess(receiver, Literal(owner[2])) if receiver is not None else None
        if kind == "index_dynamic" and len(owner) == 3:
            receiver = self._lvalue_owner_expr_from_target(owner[1])
            index_expr = self._lvalue_index_expr_from_target_marker(owner[2])
            return IndexAccess(receiver, index_expr) if receiver is not None and index_expr is not None else None
        return None

    def _lvalue_index_expr_from_target_marker(self, marker: object) -> Expr | None:
        if isinstance(marker, Expr):
            return marker
        try:
            hash(marker)
        except TypeError:
            return None
        return Literal(marker)

    def _lvalue_owner_value_from_target(self, owner: object, env: TypeEnv) -> AbstractValue | None:
        if not isinstance(owner, tuple) or not owner:
            return None
        kind = owner[0]
        if kind == "object" and len(owner) == 3 and isinstance(owner[1], tuple):
            storage_type = owner[2] if isinstance(owner[2], str) else None
            object_ids = frozenset(str(item) for item in owner[1])
            recovered = AbstractValue.bottom()
            for binding in env.bindings.values():
                if binding.value.object_ids & object_ids:
                    recovered = recovered.join(binding.value, max_members=self.max_variant_members)
            if not recovered.type_set.is_bottom:
                return recovered
            type_set = (
                TypeSet.from_iterable(type_members_from_storage_type(storage_type))
                if storage_type is not None
                else TypeSet.top()
            )
            return AbstractValue.from_type_set(
                type_set,
                storage_type=storage_type,
                object_ids=object_ids,
                origin="summary lvalue object",
            )
        if kind == "field" and len(owner) == 3 and isinstance(owner[2], str):
            base = self._lvalue_owner_value_from_target(owner[1], env)
            if base is None:
                return None
            storage_type = self._field_storage_type(base, owner[2])
            return self._lookup_value_field(base, owner[2], env, storage_type)
        if kind == "index" and len(owner) == 3:
            base = self._lvalue_owner_value_from_target(owner[1], env)
            if base is None:
                return None
            index = AbstractValue.of_type(literal_type(owner[2]), const_value=owner[2], origin="summary lvalue owner index")
            return self._index_access_with_values(IndexAccess(Literal(None), Literal(owner[2])), base, index)
        return None

    def _assign_value_field(self, receiver_value: AbstractValue, field_name: str, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        storage_type = self._field_assignment_storage_type(receiver_value, field_name, value)
        self._check_assignable(storage_type, value)
        stored = AbstractValue.from_type_set(
            value.type_set,
            storage_type=storage_type,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            param_ref_targets=value.param_ref_targets,
            callable_ids=value.callable_ids,
            origin=f"field {field_name}",
        )
        if value.const_value is not UNKNOWN_CONST:
            stored = replace(stored, const_value=value.const_value)
        return env.with_value_field(receiver_value, field_name, stored)

    def _assign_value_index_lvalue_target(
        self,
        owner: object,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        receiver = self._lvalue_owner_value_from_target(owner, env)
        if receiver is None:
            raise TypeFlowError("reference target is not statically known")
        self._check_index_assignable(receiver, index, value, allow_tuple_index_assignment=True)
        updated_receiver = self._indexed_receiver_value_after_assignment(receiver, index, value, env)
        return self._assign_lvalue_owner_value(owner, updated_receiver, env)

    def _clear_value_index_lvalue_target(self, owner: object, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        receiver = self._lvalue_owner_value_from_target(owner, env)
        if receiver is None:
            raise TypeFlowError("reference target is not statically known")
        updated_receiver = replace(
            receiver,
            const_value=UNKNOWN_CONST,
            local_ref_targets=self._updated_container_local_ref_targets(receiver, UNKNOWN_CONST, env, (value,)),
            contained_object_ids=self._updated_container_contained_object_ids(receiver, UNKNOWN_CONST, env, (value,)),
        )
        return self._assign_lvalue_owner_value(owner, updated_receiver, env)

    def _indexed_receiver_value_after_assignment(
        self,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        temp_name = "__typeflow_summary_lvalue_receiver"
        temp_env = env.assign(
            temp_name,
            receiver,
            declared_type=receiver.storage_type,
            storage_type=receiver.storage_type,
        )
        updated_env = self._update_static_index_fact(Name(temp_name), receiver, index, value, temp_env)
        updated = updated_env.lookup(temp_name)
        return updated.value if updated is not None else receiver

    def _assign_lvalue_owner_value(self, owner: object, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if isinstance(owner, tuple) and owner:
            kind = owner[0]
            if kind == "object" and len(owner) == 3 and isinstance(owner[1], tuple):
                object_ids = frozenset(str(item) for item in owner[1])
                current = env
                for name, binding in sorted(current.bindings.items()):
                    if not binding.value.object_ids & object_ids:
                        continue
                    current = current.with_binding(replace(binding, value=value, version=binding.version + 1))
                return current
            if kind == "field" and len(owner) == 3 and isinstance(owner[2], str):
                owner_value = self._lvalue_owner_value_from_target(owner[1], env)
                if owner_value is None:
                    raise TypeFlowError("reference target is not statically known")
                return self._assign_value_field(owner_value, owner[2], value, env)
            if kind == "index" and len(owner) == 3:
                index = AbstractValue.of_type(literal_type(owner[2]), const_value=owner[2], origin="summary lvalue owner index")
                return self._assign_value_index_lvalue_target(owner[1], index, value, env)
        raise TypeFlowError("reference target is not statically known")

    def _assign_value_field_path(
        self,
        receiver: AbstractValue,
        field_path: tuple[str, ...],
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not field_path:
            return env
        if len(field_path) == 1:
            return self._assign_value_field(receiver, field_path[0], value, env)
        owner = self._lookup_value_field_path(receiver, field_path[:-1], env)
        if owner is None:
            return env
        return self._assign_value_field(owner, field_path[-1], value, env)

    def _delete(self, stmt: Del, env: TypeEnv) -> TypeEnv:
        if isinstance(stmt.target, Name):
            binding = env.lookup(stmt.target.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{stmt.target.name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {stmt.target.name} has already been deleted")
            self._check_deletable_ref(binding.value)
            return env.mark_deleted(stmt.target.name)
        if isinstance(stmt.target, (FieldAccess, IndexAccess)):
            value, current = self._infer_expr_for_statement(stmt.target, env)
            self._check_deletable_ref(value, allow_owned_class_or_array=True)
            current = self._mark_param_child_delete_fact(stmt.target, current)
            self._record_param_child_delete(stmt.target)
            current = self._mark_lvalue_slot_deleted(stmt.target, value, current)
            return self._mark_region_deleted(value, current)
        value, current = self._infer_expr_for_statement(stmt.target, env)
        self._check_deletable_ref(value)
        return current

    def _mark_lvalue_slot_deleted(self, target: Expr, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        deleted = self._deleted_slot_value(value)
        if isinstance(target, FieldAccess):
            receiver_value = self.infer_expr(target.receiver, env)
            return self._assign_value_field(receiver_value, target.field_name, deleted, env)
        if isinstance(target, IndexAccess):
            receiver_value = self.infer_expr(target.receiver, env)
            index_value = self.infer_expr(target.index, env)
            return self._update_static_index_fact(target.receiver, receiver_value, index_value, deleted, env)
        return env

    def _deleted_slot_value(self, value: AbstractValue) -> AbstractValue:
        return replace(
            value,
            const_value=DELETED_CONST,
            object_ids=frozenset(),
            contained_object_ids=frozenset(),
            ref_targets=frozenset(),
            borrow_targets=frozenset(),
            local_ref_targets=frozenset(),
        )

    def _check_deletable_ref(self, value: AbstractValue, *, allow_owned_class_or_array: bool = False) -> None:
        if value.type_set.is_top:
            return
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if allow_owned_class_or_array and member.kind in {TypeKind.CLASS, TypeKind.ARRAY}:
                continue
            if member.kind != TypeKind.REF or not member.args:
                invalid.append(member)
                continue
            target = member.args[0]
            if target.kind not in {TypeKind.CLASS, TypeKind.ARRAY}:
                invalid.append(member)
        if invalid:
            raise TypeFlowError(
                "del target must be ref[class] or ref[array], got possible type(s): "
                + ", ".join(str(item) for item in sorted(invalid))
            )

    def _escape(self, stmt: Escape, env: TypeEnv) -> TypeEnv:
        _, current = self._escape_with_value(stmt, env)
        return current

    def _escape_with_value(self, stmt: Escape, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        value, current = self._infer_expr_for_statement(stmt.value, env)
        if isinstance(stmt.value, Name):
            self._record_param_escape(stmt.value.name)
            current = current.mark_value_escaped(stmt.value.name)
        else:
            root_name = self._lvalue_expr_root_name(stmt.value)
            if root_name is not None:
                self._record_param_escape(root_name)
        return value, self._escape_value(value, current)

    def _expr_stmt(self, stmt: ExprStmt, env: TypeEnv) -> TypeEnv:
        _, next_env = self._infer_expr_for_statement(stmt.expr, env)
        return next_env

    def _bind_for_iter(self, stmt: ForIterBinding, env: TypeEnv) -> TypeEnv:
        iterable, env = self._infer_expr_for_statement(stmt.iterable, env)
        entries = self._static_iterable_entries(iterable)
        if entries == ():
            return TypeEnv.unreachable()
        if not isinstance(stmt.target, tuple):
            current = self._assign_value_to_target(
                stmt.target,
                self._iter_element_value(iterable, origin=f"for {_target_label(stmt.target)}"),
                env,
            )
            return self._advance_static_iterator_expr_by_one(stmt.iterable, iterable, current)
        targets = stmt.target
        target_values = self._iter_tuple_target_values(iterable, len(targets))
        if target_values is not None:
            current = env
            for target, target_value in zip(targets, target_values, strict=True):
                current = self._assign_value_to_target(target, target_value, current)
            return self._advance_static_iterator_expr_by_one(stmt.iterable, iterable, current)
        element_value = self._iter_element_value(iterable, origin="for tuple target")
        element_values = self._tuple_target_element_values(element_value, len(targets))
        current = env
        for target, target_value in zip(targets, element_values, strict=True):
            current = self._assign_value_to_target(
                target,
                target_value.with_type_set(target_value.type_set, origin=f"for {target}"),
                current,
            )
        return self._advance_static_iterator_expr_by_one(stmt.iterable, iterable, current)

    def _iter_element_value(self, iterable: AbstractValue, *, origin: str) -> AbstractValue:
        entries = self._static_iterable_entries(iterable)
        if entries:
            result = AbstractValue.bottom()
            for entry in entries:
                result = result.join(entry, max_members=self.max_variant_members)
            return result
        element_set = self._iter_element_type_set(iterable)
        element_storage = self._iter_element_storage_type(iterable, element_set)
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_storage)),
            storage_type=element_storage,
            object_ids=self._iter_element_contained_object_ids(iterable),
            local_ref_targets=self._iter_element_local_ref_targets(iterable),
            origin=origin,
        )

    def _iter_element_local_ref_targets(self, iterable: AbstractValue) -> frozenset[str]:
        if not iterable.local_ref_targets:
            return frozenset()
        for typ in iterable.type_set.members:
            if typ.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
            }:
                return iterable.local_ref_targets
        return frozenset()

    def _iter_element_contained_object_ids(self, iterable: AbstractValue) -> frozenset[str]:
        if not iterable.contained_object_ids:
            return frozenset()
        for typ in iterable.type_set.members:
            if typ.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
            }:
                return iterable.contained_object_ids
        return frozenset()

    def _iter_tuple_target_values(self, iterable: AbstractValue, arity: int) -> tuple[AbstractValue, ...] | None:
        entries = self._static_iterable_entries(iterable)
        if not entries:
            return None
        values = [AbstractValue.bottom() for _ in range(arity)]
        for entry in entries:
            try:
                entry_values = self._tuple_assignment_values(entry, arity)
            except TypeFlowError:
                return None
            for index, entry_value in enumerate(entry_values):
                values[index] = values[index].join(entry_value, max_members=self.max_variant_members)
        return tuple(values)

    def _tuple_target_element_sets(self, element_set: TypeSet, arity: int, *, context: str = "for") -> tuple[TypeSet, ...]:
        if element_set.is_top:
            return tuple(TypeSet.top() for _ in range(arity))
        if element_set.is_bottom:
            return tuple(TypeSet.bottom() for _ in range(arity))
        result = [TypeSet.bottom() for _ in range(arity)]
        invalid: list[TypeKey] = []
        for typ in element_set.members:
            if typ.kind != TypeKind.TUPLE or len(typ.args) != arity:
                invalid.append(typ)
                continue
            for index, element_type in enumerate(typ.args):
                result[index] = result[index].join(TypeSet.of(element_type), max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(
                f"tuple-target {context} expects tuple[{arity}] element(s), got possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return tuple(result)

    def _tuple_target_element_values(
        self,
        element_value: AbstractValue,
        arity: int,
        *,
        context: str = "for",
    ) -> tuple[AbstractValue, ...]:
        element_sets = self._tuple_target_element_sets(element_value.type_set, arity, context=context)
        values = [
            AbstractValue.from_type_set(element_set, origin=context)
            for element_set in element_sets
        ]
        values = list(self._distribute_tuple_local_ref_targets(element_value, values))
        return self._distribute_tuple_contained_object_ids(element_value, values)

    def _distribute_tuple_local_ref_targets(
        self,
        element_value: AbstractValue,
        values: list[AbstractValue],
    ) -> tuple[AbstractValue, ...]:
        if not element_value.local_ref_targets:
            return tuple(values)
        for typ in element_value.type_set.members:
            if typ.kind != TypeKind.TUPLE or len(typ.args) != len(values):
                continue
            for index, element_type in enumerate(typ.args):
                if not self._type_may_carry_local_ref_target(element_type):
                    continue
                values[index] = replace(
                    values[index],
                    local_ref_targets=values[index].local_ref_targets | element_value.local_ref_targets,
                )
        return tuple(values)

    def _distribute_tuple_contained_object_ids(
        self,
        element_value: AbstractValue,
        values: list[AbstractValue],
    ) -> tuple[AbstractValue, ...]:
        if not element_value.contained_object_ids and not element_value.object_ids:
            return tuple(values)
        contained = element_value.object_ids | element_value.contained_object_ids
        for typ in element_value.type_set.members:
            if typ.kind != TypeKind.TUPLE or len(typ.args) != len(values):
                continue
            for index, element_type in enumerate(typ.args):
                if not self._type_may_carry_local_ref_target(element_type):
                    continue
                values[index] = replace(
                    values[index],
                    object_ids=values[index].object_ids | contained,
                )
        return tuple(values)

    def _type_may_carry_local_ref_target(self, typ: TypeKey) -> bool:
        if typ.kind == TypeKind.PRIMITIVE:
            return False
        if typ.kind in {TypeKind.TYPE_OBJECT, TypeKind.NEVER}:
            return False
        if typ.kind == TypeKind.DICT_KEYS:
            return False
        return True

    def _bind_match_pattern(self, subject: Expr, pattern: MatchPattern, env: TypeEnv) -> TypeEnv:
        value = self.infer_expr(subject, env)
        current = env
        if pattern.bind_name is not None:
            bound_value = self._match_bound_value(value, pattern)
            current = current.assign(pattern.bind_name, bound_value, initialized=True)
        if pattern.kind == "tuple":
            for element in pattern.elements:
                if element.kind == "rest" and element.bind_name is not None:
                    current = current.assign(
                        element.bind_name,
                        self._tuple_rest_bound_value(value, pattern.elements, element),
                        initialized=True,
                    )
            for index, element in self._tuple_pattern_bound_elements(value.type_set, pattern.elements):
                if self._pattern_has_binding(element):
                    current = self._bind_match_pattern(IndexAccess(subject, Literal(index)), element, current)
        elif pattern.kind == "class":
            for field_name, field_pattern in self._class_pattern_fields_for_value(value.type_set, pattern):
                if self._pattern_has_binding(field_pattern):
                    current = self._bind_match_pattern(FieldAccess(subject, field_name), field_pattern, current)
        return current

    def _match_bound_value(self, value: AbstractValue, pattern: MatchPattern) -> AbstractValue:
        if pattern.kind == "type" and pattern.type_name is not None:
            narrowed = self._narrow_type_set_to_annotation(value.type_set, pattern.type_name)
            if not narrowed.is_bottom:
                return value.with_type_set(narrowed, origin=f"match bind {pattern.bind_name}")
        if pattern.kind == "literal" and pattern.literal is not None:
            literal = self.infer_expr(pattern.literal, TypeEnv())
            if not self._literal_pattern_matching_type_set(value.type_set, literal).is_bottom:
                return literal
        if pattern.kind == "class":
            narrowed = self._class_pattern_matching_type_set(value.type_set, pattern)
            if not narrowed.is_bottom:
                return value.with_type_set(narrowed, origin=f"match bind {pattern.bind_name}")
        if pattern.kind == "tuple":
            narrowed = self._tuple_pattern_matching_type_set(value.type_set, pattern.elements)
            if not narrowed.is_bottom:
                return value.with_type_set(narrowed, origin=f"match bind {pattern.bind_name}")
        if pattern.kind == "rest":
            return value
        return value

    def _tuple_rest_bound_value(
        self,
        subject_value: AbstractValue,
        elements: tuple[MatchPattern, ...],
        rest_pattern: MatchPattern,
    ) -> AbstractValue:
        if subject_value.type_set.is_top:
            return AbstractValue.unknown(origin=f"match rest bind {rest_pattern.bind_name}")
        result = TypeSet.bottom()
        const_items: list[object] = []
        local_ref_targets: set[str] = set()
        contained_object_ids: set[str] = set()
        runtime_const = self._tuple_runtime_const(subject_value)
        const_known = runtime_const is not UNKNOWN_CONST
        static_items = self._static_tuple_entries(subject_value)
        for typ in subject_value.type_set.members:
            if typ.kind != TypeKind.TUPLE:
                continue
            indices = self._tuple_pattern_rest_indices(len(typ.args), elements)
            if indices is None:
                continue
            rest_element_types = tuple(typ.args[index] for index in indices)
            rest_type = TypeKey(TypeKind.TUPLE, args=rest_element_types)
            result = result.join(TypeSet.of(rest_type), max_members=self.max_variant_members)
            if static_items is not None and len(static_items) == len(typ.args):
                rest_values = tuple(static_items[index] for index in indices)
                local_ref_targets.update(self._values_local_ref_targets(rest_values))
                contained_object_ids.update(self._values_contained_object_ids(rest_values))
            elif any(self._type_may_carry_local_ref_target(element_type) for element_type in rest_element_types):
                local_ref_targets.update(subject_value.local_ref_targets)
                contained_object_ids.update(subject_value.object_ids | subject_value.contained_object_ids)
            if const_known and isinstance(runtime_const, tuple):
                const_items.extend(runtime_const[index] for index in indices)
        value = AbstractValue.from_type_set(
            result,
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            origin=f"match rest bind {rest_pattern.bind_name}",
        )
        if const_known and not result.is_top and result.is_singleton:
            value = replace(value, const_value=tuple(const_items))
        return value

    def _pattern_has_binding(self, pattern: MatchPattern) -> bool:
        return (
            pattern.bind_name is not None
            or any(self._pattern_has_binding(element) for element in pattern.elements)
            or any(self._pattern_has_binding(field_pattern) for _, field_pattern in pattern.fields)
        )

    def _infer_list_literal(self, expr: ListLiteral, env: TypeEnv) -> AbstractValue:
        return self._list_literal_from_values(expr, [self.infer_expr(element, env) for element in expr.elements], env=env)

    def _list_literal_from_values(self, expr: ListLiteral, element_values: list[AbstractValue], env: TypeEnv | None = None) -> AbstractValue:
        element_set = TypeSet.bottom()
        for element_value in element_values:
            element_set = element_set.join(element_value.type_set, max_members=self.max_variant_members)
        element_storage = "unknown" if element_set.is_bottom or element_set.is_top else element_set.to_storage_type()
        return AbstractValue.of_type(
            f"list[{element_storage}]",
            object_ids=(self._container_site_id(expr, "list"),),
            local_ref_targets=self._values_local_ref_targets(element_values, env),
            contained_object_ids=self._values_contained_object_ids(element_values, env),
            const_value=tuple(element_values),
            origin="list literal",
        )

    def _infer_array_literal(self, expr: ArrayLiteral, env: TypeEnv) -> AbstractValue:
        element_values = tuple(self.infer_expr(element, env) for element in expr.elements)
        return self._array_literal_from_values(expr, element_values, env=env)

    def _array_literal_from_values(self, expr: ArrayLiteral, element_values: tuple[AbstractValue, ...], env: TypeEnv | None = None) -> AbstractValue:
        element_type = self._resolve_annotation(expr.element_type)
        if element_type is None:
            raise TypeFlowError("array element type must be explicit")
        for value in element_values:
            self._check_assignable(element_type, value)
        size = expr.size
        if size in {None, "..."}:
            if expr.default_initialized and size == "...":
                raise TypeFlowError("default-initialized array requires a concrete size")
            size = len(element_values)
        if not isinstance(size, int):
            raise TypeFlowError("array size must be a compile-time integer or inferred from elements")
        if element_values and size != len(element_values):
            raise TypeFlowError(f"array initializer length {len(element_values)} does not match size {size}")
        const_value: object = element_values if element_values else UNKNOWN_CONST
        if expr.default_initialized and not element_values:
            default_value = self._static_default_initialized_array_value(element_type)
            if default_value is not None:
                const_value = tuple(
                    default_value.with_type_set(default_value.type_set, origin="array default item")
                    for _ in range(size)
                )
        return AbstractValue.of_type(
            f"array[{element_type}, {size}]",
            local_ref_targets=self._values_local_ref_targets(element_values, env),
            contained_object_ids=self._values_contained_object_ids(element_values, env),
            const_value=const_value,
            origin="array literal",
        )

    def _static_default_initialized_array_value(self, element_type: str) -> AbstractValue | None:
        typ = parse_type(element_type)
        const_value = self._primitive_zero_const(typ)
        if const_value is UNKNOWN_CONST:
            return None
        return AbstractValue.of_type(element_type, const_value=const_value, origin="array default item")

    def _infer_set_literal(self, expr: SetLiteral, env: TypeEnv) -> AbstractValue:
        return self._set_literal_from_values(expr, [self.infer_expr(element, env) for element in expr.elements], env=env)

    def _set_literal_from_values(self, expr: SetLiteral, element_values: list[AbstractValue], env: TypeEnv | None = None) -> AbstractValue:
        element_set = TypeSet.bottom()
        for element_value in element_values:
            self._check_hashable_value(element_value, "set element")
            element_set = element_set.join(element_value.type_set, max_members=self.max_variant_members)
        element_storage = "unknown" if element_set.is_bottom or element_set.is_top else element_set.to_storage_type()
        static_entries = _join_static_set_entries((), tuple(element_values))
        return AbstractValue.of_type(
            f"set[{element_storage}]",
            object_ids=(self._container_site_id(expr, "set"),),
            local_ref_targets=self._values_local_ref_targets(element_values, env),
            contained_object_ids=self._values_contained_object_ids(element_values, env),
            const_value=static_entries,
            origin="set literal",
        )

    def _infer_tuple_literal(self, expr: TupleLiteral, env: TypeEnv) -> AbstractValue:
        return self._tuple_literal_from_values([self.infer_expr(element, env) for element in expr.elements], env=env)

    def _tuple_literal_from_values(self, element_values: list[AbstractValue], env: TypeEnv | None = None) -> AbstractValue:
        element_types = tuple(value.type_set.to_storage_type() for value in element_values)
        return AbstractValue.of_type(
            f"tuple[{', '.join(element_types)}]",
            local_ref_targets=self._values_local_ref_targets(element_values, env),
            contained_object_ids=self._values_contained_object_ids(element_values, env),
            const_value=self._tuple_const_from_values(element_values),
            origin="tuple literal",
        )

    def _infer_dict_literal(self, expr: DictLiteral, env: TypeEnv) -> AbstractValue:
        return self._dict_literal_from_values(
            expr,
            [(self.infer_expr(key, env), self.infer_expr(value, env)) for key, value in expr.entries],
            env=env,
        )

    def _dict_literal_from_values(self, expr: DictLiteral, entries: list[tuple[AbstractValue, AbstractValue]], env: TypeEnv | None = None) -> AbstractValue:
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        const_entries: list[tuple[object, AbstractValue]] = []
        const_is_static_map = True
        for key_value, item_value in entries:
            self._check_hashable_value(key_value, "dict key")
            key_set = key_set.join(key_value.type_set, max_members=self.max_variant_members)
            value_set = value_set.join(item_value.type_set, max_members=self.max_variant_members)
            if _is_static_dict_key(key_value.const_value):
                const_entries.append((key_value.const_value, item_value))
            else:
                const_is_static_map = False
        key_storage = "unknown" if key_set.is_bottom or key_set.is_top else key_set.to_storage_type()
        value_storage = "unknown" if value_set.is_bottom or value_set.is_top else value_set.to_storage_type()
        const_value = tuple(const_entries) if const_is_static_map else UNKNOWN_CONST
        return AbstractValue.of_type(
            f"dict[{key_storage}, {value_storage}]",
            object_ids=(self._container_site_id(expr, "dict"),),
            local_ref_targets=self._values_local_ref_targets(
                [value for pair in entries for value in pair],
                env,
            ),
            contained_object_ids=self._values_contained_object_ids(
                [value for pair in entries for value in pair],
                env,
            ),
            const_value=const_value,
            origin="dict literal",
        )

    def _check_hashable_value(self, value: AbstractValue, context: str) -> None:
        if value.type_set.is_top:
            return
        invalid: list[str] = []
        for typ in value.type_set.members:
            invalid.extend(self._hashability_errors_for_type(typ, context))
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _check_hashable_type_set(self, type_set: TypeSet, context: str) -> None:
        if type_set.is_top:
            return
        invalid: list[str] = []
        for typ in type_set.members:
            invalid.extend(self._hashability_errors_for_type(typ, context))
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _check_hashable_type(self, typ: TypeKey, context: str) -> None:
        invalid = self._hashability_errors_for_type(typ, context)
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _check_storage_hashability(self, storage: str | None) -> None:
        if storage is None:
            return
        resolved = self._resolve_annotation(storage)
        if resolved is None:
            return
        typ = parse_type(resolved)
        self._check_type_key_class_bounds(typ)
        invalid = self._storage_hashability_errors_for_type(typ)
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _storage_hashability_errors_for_type(self, typ: TypeKey) -> list[str]:
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            errors: list[str] = []
            for member in typ.args:
                errors.extend(self._storage_hashability_errors_for_type(member))
            return errors
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            return (
                self._hashability_errors_for_type(typ.args[0], "dict key")
                + self._storage_hashability_errors_for_type(typ.args[1])
            )
        if typ.kind == TypeKind.SET and typ.args:
            return self._hashability_errors_for_type(typ.args[0], "set element")
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.TUPLE, TypeKind.ARRAY, TypeKind.REF, TypeKind.CREF, TypeKind.VREF}:
            errors: list[str] = []
            for member in typ.args:
                errors.extend(self._storage_hashability_errors_for_type(member))
            return errors
        return []

    def _hashability_errors_for_type(self, typ: TypeKey, context: str) -> list[str]:
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            errors: list[str] = []
            for member in typ.args:
                errors.extend(self._hashability_errors_for_type(member, context))
            return errors
        if typ.kind == TypeKind.CALLABLE:
            return [f"{context} cannot be runtime callable"]
        if typ.kind != TypeKind.CLASS:
            return []
        class_def = self._lookup_class_by_name(str(typ))
        if class_def is None:
            return []
        missing: list[str] = []
        if not self._class_has_hash_method(class_def):
            missing.append("__hash__(self) -> int64")
        if not self._class_has_eq_method(class_def):
            missing.append(f"__eq__(self, other: cref[{class_def.name}]) -> bool")
        if missing:
            return [f"class {class_def.name} used as {context} must define " + " and ".join(missing)]
        return []

    def _class_has_hash_method(self, class_def: ClassDef) -> bool:
        receiver = AbstractValue.of_type(class_def.name, origin=f"{class_def.name} hash receiver")
        for method in self._lookup_methods(class_def, "__hash__"):
            if method.return_annotation is None or not self._type_set_assignable_to(TypeSet.of(method.return_annotation), "int64"):
                continue
            if self._narrow_args_for_params(method, [receiver]) is not None:
                return True
        return False

    def _class_has_eq_method(self, class_def: ClassDef) -> bool:
        receiver = AbstractValue.of_type(class_def.name, origin=f"{class_def.name} eq receiver")
        other = AbstractValue.of_type(f"cref[{class_def.name}]", origin=f"{class_def.name} eq other")
        for method in self._lookup_methods(class_def, "__eq__"):
            if method.return_annotation is None or not self._type_set_assignable_to(TypeSet.of(method.return_annotation), "bool"):
                continue
            if self._narrow_args_for_params(method, [receiver, other]) is not None:
                return True
        return False

    def _values_local_ref_targets(self, values: Iterable[AbstractValue], env: TypeEnv | None = None) -> frozenset[str]:
        if env is None:
            return frozenset(target for value in values for target in value.local_ref_targets)
        return frozenset(target for value in values for target in env.value_local_ref_targets(value))

    def _values_contained_object_ids(self, values: Iterable[AbstractValue], env: TypeEnv | None = None) -> frozenset[str]:
        if env is None:
            return frozenset(
                object_id
                for value in values
                for object_id in (value.object_ids | value.contained_object_ids)
            )
        return frozenset(object_id for value in values for object_id in env.value_contained_object_ids(value))

    def _dict_view_local_ref_targets(
        self,
        name: str,
        entries: Iterable[tuple[object, AbstractValue]],
    ) -> frozenset[str]:
        if name == "keys":
            return frozenset()
        return self._values_local_ref_targets(value for _, value in entries)

    def _dict_view_contained_object_ids(
        self,
        name: str,
        entries: Iterable[tuple[object, AbstractValue]],
        env: TypeEnv | None = None,
    ) -> frozenset[str]:
        if name == "keys":
            return frozenset()
        return self._values_contained_object_ids((value for _, value in entries), env)

    def _value_needs_static_tuple_fact(self, value: AbstractValue) -> bool:
        return bool(value.object_ids or value.contained_object_ids or value.ref_targets or value.local_ref_targets or value.callable_ids)

    def _tuple_const_from_values(self, values: Iterable[AbstractValue]) -> object:
        element_values = tuple(values)
        runtime_const = tuple(value.const_value for value in element_values)
        has_unknown_const = any(value is UNKNOWN_CONST for value in runtime_const)
        if has_unknown_const:
            runtime_const = UNKNOWN_CONST
        if has_unknown_const or any(self._value_needs_static_tuple_fact(value) for value in element_values):
            return ("tuple_static", runtime_const, element_values)
        return runtime_const

    def _container_site_id(self, expr: Expr, prefix: str) -> str:
        site_key = id(expr)
        object_id = self._container_sites.get(site_key)
        if object_id is None:
            object_id = f"{prefix}{self._next_container_site}"
            self._next_container_site += 1
            self._container_sites[site_key] = object_id
        return object_id

    def _infer_lambda(
        self,
        expr: LambdaExpr,
        env: TypeEnv,
        expected_callable: TypeKey | None = None,
    ) -> AbstractValue:
        site_key = id(expr)
        callable_id = self._lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"lambda{self._next_lambda_site}"
            self._next_lambda_site += 1
            self._lambda_sites[site_key] = callable_id
        params = self._callable_params_with_expected(expr.params, expected_callable)
        return_annotation = self._callable_return_annotation_with_expected(expr.return_annotation, expected_callable)
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=return_annotation,
            module=self.current_module,
        )
        self._lambda_defs[callable_id] = (function, env)
        captures = self._lambda_capture_names(expr)
        self._lambda_captures[callable_id] = captures
        param_types = [self._resolve_annotation(param.annotation) or "unknown" for param in params]
        return_type = self._resolve_annotation(return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        return AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=self._lambda_local_capture_targets(
                captures,
                env,
                body=expr.body,
                bound={param.name for param in params},
            ),
            contained_object_ids=self._lambda_contained_object_ids(captures, env),
            origin="lambda",
        )

    def _infer_local_function(
        self,
        expr: LocalFunctionExpr,
        env: TypeEnv,
        expected_callable: TypeKey | None = None,
    ) -> AbstractValue:
        site_key = expr.site_key if expr.site_key is not None else id(expr)
        callable_id = self._lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"{expr.name}${self._next_lambda_site}"
            self._next_lambda_site += 1
            self._lambda_sites[site_key] = callable_id
        params = self._callable_params_with_expected(expr.params, expected_callable)
        return_annotation = self._callable_return_annotation_with_expected(expr.return_annotation, expected_callable)
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=return_annotation,
            module=self.current_module,
        )
        captures = self._local_function_capture_names(expr)
        param_types = [self._resolve_annotation(param.annotation) or "unknown" for param in params]
        return_type = self._resolve_annotation(return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        value = AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=self._lambda_local_capture_targets(
                captures,
                env,
                body=expr.body,
                bound={expr.name, *(param.name for param in params)},
            ),
            contained_object_ids=self._lambda_contained_object_ids(captures, env),
            origin=f"local function {expr.name}",
        )
        captured_env = env.assign(
            expr.name,
            value,
            declared_type=storage,
            storage_type=storage,
            initialized=True,
            scope="local",
        )
        self._lambda_defs[callable_id] = (function, captured_env)
        self._lambda_captures[callable_id] = captures
        return value

    def _callable_params_with_expected(
        self,
        params: tuple[FunctionParam, ...],
        expected_callable: TypeKey | None,
    ) -> tuple[FunctionParam, ...]:
        if expected_callable is None or expected_callable.kind != TypeKind.CALLABLE or not expected_callable.args:
            return tuple(params)
        expected_params = expected_callable.args[:-1]
        if len(expected_params) != len(params):
            return tuple(params)
        return tuple(
            param if param.annotation is not None else replace(param, annotation=str(expected_param))
            for param, expected_param in zip(params, expected_params, strict=True)
        )

    def _callable_return_annotation_with_expected(
        self,
        return_annotation: str | None,
        expected_callable: TypeKey | None,
    ) -> str | None:
        if return_annotation is not None:
            return return_annotation
        if expected_callable is None or expected_callable.kind != TypeKind.CALLABLE or not expected_callable.args:
            return None
        expected_return = expected_callable.args[-1]
        if expected_return.kind == TypeKind.UNKNOWN:
            return None
        return str(expected_return)

    def _lambda_capture_names(self, expr: LambdaExpr) -> frozenset[str]:
        bound = {param.name for param in expr.params}
        return frozenset(self._free_names_in_stmts(expr.body, bound=bound, globals_=set()))

    def _local_function_capture_names(self, expr: LocalFunctionExpr) -> frozenset[str]:
        bound = {expr.name, *(param.name for param in expr.params)}
        return frozenset(self._free_names_in_stmts(expr.body, bound=bound, globals_=set()))

    def _lambda_local_capture_targets(
        self,
        captures: frozenset[str],
        env: TypeEnv,
        *,
        body: tuple[Stmt, ...] = (),
        bound: set[str] | None = None,
    ) -> frozenset[str]:
        targets: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                continue
            targets.update(env.value_local_ref_targets(binding.value))
        if body:
            targets.update(
                self._local_ref_targets_created_from_captures(
                    body,
                    captures,
                    env,
                    bound=set(bound or ()),
                    globals_=set(),
                )
            )
        return frozenset(targets)

    def _local_ref_targets_created_from_captures(
        self,
        stmts: tuple[Stmt, ...] | list[Stmt],
        captures: frozenset[str],
        env: TypeEnv,
        *,
        bound: set[str],
        globals_: set[str],
    ) -> frozenset[str]:
        targets: set[str] = set()
        current_bound = set(bound)
        current_globals = set(globals_)
        for stmt in stmts:
            if isinstance(stmt, GlobalDecl):
                current_globals.update(stmt.names)
                continue
            if isinstance(stmt, NonlocalDecl):
                continue
            targets.update(
                self._local_ref_targets_created_from_capture_stmt(
                    stmt,
                    captures,
                    env,
                    bound=current_bound,
                    globals_=current_globals,
                )
            )
            current_bound.update(self._stmt_bound_names(stmt))
        return frozenset(targets)

    def _local_ref_targets_created_from_capture_stmt(
        self,
        stmt: Stmt,
        captures: frozenset[str],
        env: TypeEnv,
        *,
        bound: set[str],
        globals_: set[str],
    ) -> frozenset[str]:
        targets: set[str] = set()
        if isinstance(stmt, VarDecl):
            if stmt.initializer is not None:
                targets.update(
                    self._local_ref_targets_created_from_capture_expr(
                        stmt.initializer,
                        captures,
                        env,
                        bound=bound,
                        globals_=globals_,
                    )
                )
        elif isinstance(stmt, Assign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, TupleAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, FieldAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.receiver,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, IndexAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.receiver,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.index,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, RefAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.ref,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, Del):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.target,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, Escape):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, ExprStmt):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.expr,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, If):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.condition,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.then_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.else_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, While):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.condition,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, For):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.iterable,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            loop_bound = set(bound) | set(_target_names(stmt.target))
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.body,
                    captures,
                    env,
                    bound=loop_bound,
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, Raise):
            if stmt.value is not None:
                targets.update(
                    self._local_ref_targets_created_from_capture_expr(
                        stmt.value,
                        captures,
                        env,
                        bound=bound,
                        globals_=globals_,
                    )
                )
        elif isinstance(stmt, Try):
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.try_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
            for handler in stmt.handlers:
                handler_bound = set(bound)
                if handler.name is not None:
                    handler_bound.add(handler.name)
                targets.update(
                    self._local_ref_targets_created_from_captures(
                        handler.body,
                        captures,
                        env,
                        bound=handler_bound,
                        globals_=set(globals_),
                    )
                )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.finally_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, Match):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.subject,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            for case in stmt.cases:
                case_bound = set(bound)
                if case.bind_name is not None:
                    case_bound.add(case.bind_name)
                if case.guard is not None:
                    targets.update(
                        self._local_ref_targets_created_from_capture_expr(
                            case.guard,
                            captures,
                            env,
                            bound=case_bound,
                            globals_=globals_,
                        )
                    )
                targets.update(
                    self._local_ref_targets_created_from_captures(
                        case.body,
                        captures,
                        env,
                        bound=case_bound,
                        globals_=set(globals_),
                    )
                )
        elif isinstance(stmt, Return):
            if stmt.value is not None:
                targets.update(
                    self._local_ref_targets_created_from_capture_expr(
                        stmt.value,
                        captures,
                        env,
                        bound=bound,
                        globals_=globals_,
                    )
                )
        return frozenset(targets)

    def _local_ref_targets_created_from_capture_expr(
        self,
        expr: Expr,
        captures: frozenset[str],
        env: TypeEnv,
        *,
        bound: set[str],
        globals_: set[str],
    ) -> frozenset[str]:
        if isinstance(expr, RefOf) and isinstance(expr.target, Name):
            name = expr.target.name
            if name in captures and name not in bound and name not in globals_:
                binding = env.lookup(name)
                if binding is not None and binding.scope == "local":
                    return frozenset({name})
        if isinstance(expr, LambdaExpr):
            return self._local_ref_targets_created_from_captures(
                expr.body,
                captures,
                env,
                bound=set(bound) | {param.name for param in expr.params},
                globals_=set(globals_),
            )
        if isinstance(expr, LocalFunctionExpr):
            return self._local_ref_targets_created_from_captures(
                expr.body,
                captures,
                env,
                bound=set(bound) | {expr.name, *(param.name for param in expr.params)},
                globals_=set(globals_),
            )
        return frozenset(
            target
            for child in self._expr_children(expr)
            for target in self._local_ref_targets_created_from_capture_expr(
                child,
                captures,
                env,
                bound=bound,
                globals_=globals_,
            )
        )

    def _expr_children(self, expr: Expr) -> tuple[Expr, ...]:
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral)):
            return expr.elements
        if isinstance(expr, ArrayLiteral):
            return expr.elements
        if isinstance(expr, DictLiteral):
            return tuple(part for entry in expr.entries for part in entry)
        if isinstance(expr, (IsInstance, TypeOf, TypeIs, HasAttr, VariantCons, UnsafeCast, StarArg, KwStarArg)):
            return (expr.expr,) if hasattr(expr, "expr") else (expr.value,)
        if isinstance(expr, BinOp):
            return (expr.left, expr.right)
        if isinstance(expr, UnaryOp):
            return (expr.operand,)
        if isinstance(expr, ConditionalExpr):
            return (expr.condition, expr.true_expr, expr.false_expr)
        if isinstance(expr, Call):
            return (*expr.args, *(value for _, value in expr.kwargs), *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks))
        if isinstance(expr, Invoke):
            return (
                expr.callable_expr,
                *expr.args,
                *(value for _, value in expr.kwargs),
                *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks),
            )
        if isinstance(expr, NewObject):
            return (*expr.args, *(value for _, value in expr.kwargs), *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks))
        if isinstance(expr, FieldAccess):
            return (expr.receiver,)
        if isinstance(expr, MethodCall):
            return (
                expr.receiver,
                *expr.args,
                *(value for _, value in expr.kwargs),
                *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks),
            )
        if isinstance(expr, IndexAccess):
            return (expr.receiver, expr.index)
        if isinstance(expr, SliceExpr):
            return tuple(part for part in (expr.start, expr.stop, expr.step) if part is not None)
        if isinstance(expr, RefOf):
            return (expr.target,)
        if isinstance(expr, Deref):
            return (expr.ref,)
        if isinstance(expr, TuplePatternMatch):
            return (expr.subject, *self._match_pattern_expr_children(expr.elements))
        if isinstance(expr, ClassPatternMatch):
            return (expr.subject, *self._match_pattern_expr_children((expr.pattern,)))
        if isinstance(expr, LiteralPatternMatch):
            return (expr.subject, expr.literal)
        if isinstance(expr, LambdaExpr):
            return ()
        if isinstance(expr, LocalFunctionExpr):
            return ()
        return ()

    def _match_pattern_expr_children(self, patterns: Iterable[MatchPattern]) -> tuple[Expr, ...]:
        children: list[Expr] = []
        for pattern in patterns:
            if pattern.literal is not None:
                children.append(pattern.literal)
            if pattern.elements:
                children.extend(self._match_pattern_expr_children(pattern.elements))
            if pattern.fields:
                children.extend(self._match_pattern_expr_children(field_pattern for _, field_pattern in pattern.fields))
        return tuple(children)

    def _lambda_contained_object_ids(self, captures: frozenset[str], env: TypeEnv) -> frozenset[str]:
        object_ids: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                continue
            object_ids.update(env.value_contained_object_ids(binding.value))
        return frozenset(object_ids)

    def _free_names_in_stmts(
        self,
        stmts: tuple[Stmt, ...] | list[Stmt],
        *,
        bound: set[str],
        globals_: set[str],
    ) -> set[str]:
        free: set[str] = set()
        current_bound = set(bound)
        current_globals = set(globals_)
        for stmt in stmts:
            if isinstance(stmt, GlobalDecl):
                current_globals.update(stmt.names)
                continue
            if isinstance(stmt, NonlocalDecl):
                free.update(stmt.names)
                continue
            free.update(self._free_names_in_stmt(stmt, bound=current_bound, globals_=current_globals))
            current_bound.update(self._stmt_bound_names(stmt))
        return free - current_bound - current_globals

    def _free_names_in_stmt(self, stmt: Stmt, *, bound: set[str], globals_: set[str]) -> set[str]:
        free: set[str] = set()
        if isinstance(stmt, VarDecl):
            if stmt.initializer is not None:
                free.update(self._free_names_in_expr(stmt.initializer, bound=bound, globals_=globals_))
        elif isinstance(stmt, Assign):
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
            if stmt.name not in bound and stmt.name not in globals_:
                free.add(stmt.name)
        elif isinstance(stmt, TupleAssign):
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
            for target in stmt.targets:
                free.update(self._free_names_in_assignment_target(target, bound=bound, globals_=globals_))
        elif isinstance(stmt, FieldAssign):
            free.update(self._free_names_in_expr(stmt.receiver, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, IndexAssign):
            free.update(self._free_names_in_expr(stmt.receiver, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.index, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, RefAssign):
            free.update(self._free_names_in_expr(stmt.ref, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, Del):
            free.update(self._free_names_in_expr(stmt.target, bound=bound, globals_=globals_))
        elif isinstance(stmt, Escape):
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, ExprStmt):
            free.update(self._free_names_in_expr(stmt.expr, bound=bound, globals_=globals_))
        elif isinstance(stmt, If):
            free.update(self._free_names_in_expr(stmt.condition, bound=bound, globals_=globals_))
            free.update(self._free_names_in_stmts(stmt.then_body, bound=set(bound), globals_=set(globals_)))
            free.update(self._free_names_in_stmts(stmt.else_body, bound=set(bound), globals_=set(globals_)))
        elif isinstance(stmt, While):
            free.update(self._free_names_in_expr(stmt.condition, bound=bound, globals_=globals_))
            free.update(self._free_names_in_stmts(stmt.body, bound=set(bound), globals_=set(globals_)))
        elif isinstance(stmt, For):
            free.update(self._free_names_in_expr(stmt.iterable, bound=bound, globals_=globals_))
            free.update(self._free_names_in_for_target(stmt.target, bound=bound, globals_=globals_))
            loop_bound = set(bound) | set(_target_names(stmt.target))
            free.update(self._free_names_in_stmts(stmt.body, bound=loop_bound, globals_=set(globals_)))
        elif isinstance(stmt, Raise):
            if stmt.value is not None:
                free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, Try):
            free.update(self._free_names_in_stmts(stmt.try_body, bound=set(bound), globals_=set(globals_)))
            for handler in stmt.handlers:
                handler_bound = set(bound)
                if handler.name is not None:
                    handler_bound.add(handler.name)
                free.update(self._free_names_in_stmts(handler.body, bound=handler_bound, globals_=set(globals_)))
            free.update(self._free_names_in_stmts(stmt.finally_body, bound=set(bound), globals_=set(globals_)))
        elif isinstance(stmt, Match):
            free.update(self._free_names_in_expr(stmt.subject, bound=bound, globals_=globals_))
            for case in stmt.cases:
                case_bound = set(bound)
                if case.bind_name is not None:
                    case_bound.add(case.bind_name)
                if case.literal is not None:
                    free.update(self._free_names_in_expr(case.literal, bound=bound, globals_=globals_))
                if case.tuple_pattern is not None:
                    free.update(self._free_names_in_match_patterns(case.tuple_pattern, bound=bound, globals_=globals_))
                if case.class_pattern is not None:
                    free.update(self._free_names_in_match_patterns((case.class_pattern,), bound=bound, globals_=globals_))
                if case.guard is not None:
                    free.update(self._free_names_in_expr(case.guard, bound=case_bound, globals_=globals_))
                free.update(self._free_names_in_stmts(case.body, bound=case_bound, globals_=set(globals_)))
        elif isinstance(stmt, Return):
            if stmt.value is not None:
                free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        return free - bound - globals_

    def _stmt_bound_names(self, stmt: Stmt) -> set[str]:
        if isinstance(stmt, VarDecl):
            return {stmt.name}
        if isinstance(stmt, TupleAssign):
            return set().union(*(_target_names(target) for target in stmt.targets))
        if isinstance(stmt, For):
            return set(_target_names(stmt.target))
        return set()

    def _free_names_in_assignment_target(self, target: AssignmentTarget, *, bound: set[str], globals_: set[str]) -> set[str]:
        if isinstance(target, str):
            return {target} if target not in bound and target not in globals_ else set()
        if isinstance(target, Name):
            return {target.name} if target.name not in bound and target.name not in globals_ else set()
        if isinstance(target, FieldAccess):
            return self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
        if isinstance(target, IndexAccess):
            return (
                self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
                | self._free_names_in_expr(target.index, bound=bound, globals_=globals_)
            )
        if isinstance(target, Deref):
            return self._free_names_in_expr(target.ref, bound=bound, globals_=globals_)
        if isinstance(target, tuple):
            return set().union(
                *(self._free_names_in_assignment_target(item, bound=bound, globals_=globals_) for item in target)
            )
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return set().union(
                *(self._free_names_in_assignment_target(item, bound=bound, globals_=globals_) for item in target.elements)
            )
        return self._free_names_in_expr(target, bound=bound, globals_=globals_)

    def _free_names_in_for_target(self, target: AssignmentTarget, *, bound: set[str], globals_: set[str]) -> set[str]:
        if isinstance(target, (str, Name)):
            return set()
        if isinstance(target, FieldAccess):
            return self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
        if isinstance(target, IndexAccess):
            return (
                self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
                | self._free_names_in_expr(target.index, bound=bound, globals_=globals_)
            )
        if isinstance(target, Deref):
            return self._free_names_in_expr(target.ref, bound=bound, globals_=globals_)
        if isinstance(target, tuple):
            return set().union(*(self._free_names_in_for_target(item, bound=bound, globals_=globals_) for item in target))
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return set().union(*(self._free_names_in_for_target(item, bound=bound, globals_=globals_) for item in target.elements))
        return self._free_names_in_expr(target, bound=bound, globals_=globals_)

    def _free_names_in_expr(self, expr: Expr, *, bound: set[str], globals_: set[str]) -> set[str]:
        if isinstance(expr, Name):
            return {expr.name} if expr.name not in bound and expr.name not in globals_ else set()
        if isinstance(expr, Move):
            return self._free_names_in_expr(expr.target, bound=bound, globals_=globals_)
        if isinstance(expr, LambdaExpr):
            nested_bound = set(bound) | {param.name for param in expr.params}
            return self._free_names_in_stmts(expr.body, bound=nested_bound, globals_=set(globals_))
        if isinstance(expr, LocalFunctionExpr):
            nested_bound = set(bound) | {expr.name} | {param.name for param in expr.params}
            return self._free_names_in_stmts(expr.body, bound=nested_bound, globals_=set(globals_))
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral)):
            return set().union(*(self._free_names_in_expr(item, bound=bound, globals_=globals_) for item in expr.elements))
        if isinstance(expr, ArrayLiteral):
            return set().union(*(self._free_names_in_expr(item, bound=bound, globals_=globals_) for item in expr.elements))
        if isinstance(expr, DictLiteral):
            free: set[str] = set()
            for key, value in expr.entries:
                free.update(self._free_names_in_expr(key, bound=bound, globals_=globals_))
                free.update(self._free_names_in_expr(value, bound=bound, globals_=globals_))
            return free
        if isinstance(expr, (IsInstance, TypeOf, TypeIs, HasAttr)):
            return self._free_names_in_expr(expr.expr, bound=bound, globals_=globals_)
        if isinstance(expr, VariantCons):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, UnsafeCast):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, BinOp):
            return self._free_names_in_expr(expr.left, bound=bound, globals_=globals_) | self._free_names_in_expr(expr.right, bound=bound, globals_=globals_)
        if isinstance(expr, UnaryOp):
            return self._free_names_in_expr(expr.operand, bound=bound, globals_=globals_)
        if isinstance(expr, ConditionalExpr):
            return (
                self._free_names_in_expr(expr.condition, bound=bound, globals_=globals_)
                | self._free_names_in_expr(expr.true_expr, bound=bound, globals_=globals_)
                | self._free_names_in_expr(expr.false_expr, bound=bound, globals_=globals_)
            )
        if isinstance(expr, Call):
            return self._free_names_in_call_parts(expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_)
        if isinstance(expr, StarArg):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, KwStarArg):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, Invoke):
            return self._free_names_in_expr(expr.callable_expr, bound=bound, globals_=globals_) | self._free_names_in_call_parts(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                bound=bound,
                globals_=globals_,
            )
        if isinstance(expr, NewObject):
            return self._free_names_in_call_parts(expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_)
        if isinstance(expr, FieldAccess):
            return self._free_names_in_expr(expr.receiver, bound=bound, globals_=globals_)
        if isinstance(expr, MethodCall):
            return self._free_names_in_expr(expr.receiver, bound=bound, globals_=globals_) | self._free_names_in_call_parts(
                expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_
            )
        if isinstance(expr, IndexAccess):
            return self._free_names_in_expr(expr.receiver, bound=bound, globals_=globals_) | self._free_names_in_expr(expr.index, bound=bound, globals_=globals_)
        if isinstance(expr, SliceExpr):
            parts = [part for part in (expr.start, expr.stop, expr.step) if part is not None]
            return set().union(*(self._free_names_in_expr(part, bound=bound, globals_=globals_) for part in parts))
        if isinstance(expr, RefOf):
            return self._free_names_in_expr(expr.target, bound=bound, globals_=globals_)
        if isinstance(expr, Deref):
            return self._free_names_in_expr(expr.ref, bound=bound, globals_=globals_)
        if isinstance(expr, TuplePatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_) | self._free_names_in_match_patterns(
                expr.elements,
                bound=bound,
                globals_=globals_,
            )
        if isinstance(expr, ClassPatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_) | self._free_names_in_match_patterns(
                (expr.pattern,),
                bound=bound,
                globals_=globals_,
            )
        if isinstance(expr, LiteralPatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_) | self._free_names_in_expr(expr.literal, bound=bound, globals_=globals_)
        return set()

    def _free_names_in_match_patterns(self, patterns: Iterable[MatchPattern], *, bound: set[str], globals_: set[str]) -> set[str]:
        free: set[str] = set()
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                free.update(self._free_names_in_expr(pattern.literal, bound=bound, globals_=globals_))
            if pattern.elements:
                free.update(self._free_names_in_match_patterns(pattern.elements, bound=bound, globals_=globals_))
            if pattern.fields:
                free.update(
                    self._free_names_in_match_patterns(
                        (field_pattern for _, field_pattern in pattern.fields),
                        bound=bound,
                        globals_=globals_,
                    )
                )
        return free

    def _free_names_in_call_parts(
        self,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        *,
        bound: set[str],
        globals_: set[str],
    ) -> set[str]:
        free: set[str] = set()
        for arg in args:
            free.update(self._free_names_in_expr(arg, bound=bound, globals_=globals_))
        for _, value in kwargs:
            free.update(self._free_names_in_expr(value, bound=bound, globals_=globals_))
        for value in kwarg_unpacks:
            free.update(self._free_names_in_expr(_kwstar_value(value), bound=bound, globals_=globals_))
        return free

    def _infer_invoke(self, expr: Invoke, env: TypeEnv) -> AbstractValue:
        callable_value = self.infer_expr(expr.callable_expr, env)
        args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
        kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
        kwarg_exprs = (*kwarg_exprs, *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env))
        return self._infer_invoke_with_values(
            callable_value,
            args,
            tuple(arg_exprs),
            env,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
        )

    def _infer_invoke_with_values(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        kwargs: tuple[tuple[str, AbstractValue], ...] = (),
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        *,
        call_site: str | None = None,
        expected_return: str | None = None,
    ) -> AbstractValue:
        invalid_members = self._non_callable_invoke_members(callable_value)
        if invalid_members:
            raise TypeFlowError(
                f"invoke is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid_members))}"
            )
        if self._is_type_object_value(callable_value):
            return self._infer_type_object_call_named(
                self._type_object_value_name(callable_value),
                callable_value,
                args,
                kwargs,
                env or TypeEnv(),
                arg_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        if callable_value.type_set.is_top and self.policy.unknown_external_calls == "allow":
            return AbstractValue.unknown(origin="invoke")
        if callable_value.callable_ids:
            result = AbstractValue.bottom()
            invalid = False
            missing_definition = False
            for callable_id in sorted(callable_value.callable_ids):
                lambda_def = self._lambda_defs.get(callable_id)
                if lambda_def is None:
                    missing_definition = True
                    continue
                function, captured_env = lambda_def
                ordered = self._complete_call_args(function.params, args, kwargs, env or TypeEnv())
                ordered_exprs = (
                    self._complete_call_exprs(function.params, arg_exprs, kwarg_exprs)
                    if arg_exprs is not None
                    else None
                )
                if ordered is None or (arg_exprs is not None and ordered_exprs is None):
                    invalid = True
                    continue
                result = result.join(
                    self._infer_callable_candidate(
                        function,
                        captured_env,
                        ordered,
                        ordered_exprs,
                        env,
                        materialization_site=call_site,
                    ),
                    max_members=self.max_variant_members,
                )
            if missing_definition:
                if kwargs:
                    raise TypeFlowError("callable storage invoke does not accept keyword arguments")
                result = result.join(
                    self._infer_callable_storage(
                        callable_value,
                        args,
                        arg_exprs,
                        env,
                        expected_return=expected_return,
                    ),
                    max_members=self.max_variant_members,
                )
            if result.type_set.is_bottom and invalid:
                arg_types = ", ".join(
                    [arg.type_set.to_storage_type() for arg in args]
                    + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
                )
                raise TypeFlowError(f"callable invoke does not accept argument type(s): {arg_types}")
            type_object_result = self._infer_mixed_type_object_invoke_members(
                callable_value,
                args,
                kwargs,
                env or TypeEnv(),
                arg_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
            return result.join(type_object_result, max_members=self.max_variant_members)
        type_object_result = self._infer_mixed_type_object_invoke_members(
            callable_value,
            args,
            kwargs,
            env or TypeEnv(),
            arg_exprs,
            kwarg_exprs,
            call_site=call_site,
        )
        if kwargs:
            raise TypeFlowError("callable storage invoke does not accept keyword arguments")
        return self._infer_callable_storage(
            callable_value,
            args,
            arg_exprs,
            env,
            expected_return=expected_return,
        ).join(
            type_object_result,
            max_members=self.max_variant_members,
        )

    def _invoke_expected_annotations(
        self,
        callable_value: AbstractValue,
        expr: Invoke,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        positional_count = self._projected_positional_arg_count(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return None, None
        if self._is_type_object_value(callable_value):
            return self._type_object_constructor_expected_annotations_for_value(
                self._type_object_value_name(callable_value),
                callable_value,
                expr.args,
                projected_kwargs,
                env,
                expected_return=expected_return,
            )
        callable_ids = tuple(sorted(callable_value.callable_ids))
        if callable_ids:
            if len(callable_ids) != 1:
                return None, None
            lambda_def = self._lambda_defs.get(callable_ids[0])
            if lambda_def is None:
                return None, None
            function, _ = lambda_def
            expected = self._call_layout_expected_annotations(
                function,
                function.params,
                positional_count,
                projected_kwargs,
                args=expr.args,
                env=env,
                expected_return=expected_return,
            )
            return expected if expected is not None else (None, None)
        members = self._callable_signature_members(callable_value)
        if projected_kwargs:
            return None, None
        if len(members) != 1:
            return None, None
        signature = members[0]
        if signature.kind != TypeKind.CALLABLE or not signature.args:
            return None, None
        params = signature.args[:-1]
        if len(params) != positional_count:
            return None, None
        bindings: dict[str, TypeSet] = {}
        return_type = signature.args[-1]
        if expected_return is not None and self._callable_type_contains_generic(return_type):
            expected_members = TypeSet.from_iterable(self._annotation_members(expected_return))
            if not self._bind_callable_generic_annotation(return_type, expected_members, bindings):
                return None, None
        storage_bindings = {name: value.to_storage_type() for name, value in bindings.items()}
        positional: list[str | None] = []
        for param in params:
            expected_param = self._substitute_callable_type_key(param, storage_bindings) if storage_bindings else param
            if self._callable_type_contains_generic(expected_param):
                positional.append(None)
                continue
            positional.append(str(expected_param))
        return tuple(positional), {}

    def _non_callable_invoke_members(self, callable_value: AbstractValue) -> tuple[TypeKey, ...]:
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return ()
        invalid: list[TypeKey] = []
        for typ in self._callable_signature_members(callable_value):
            if typ.kind not in {TypeKind.CALLABLE, TypeKind.TYPE_OBJECT}:
                invalid.append(typ)
        return tuple(dict.fromkeys(invalid))

    def _infer_mixed_type_object_invoke_members(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        for typ in self._callable_signature_members(callable_value):
            if typ.kind != TypeKind.TYPE_OBJECT:
                continue
            narrowed = callable_value.with_type_set(TypeSet.of(typ), origin=f"invoke type object {typ}")
            result = result.join(
                self._infer_type_object_call_named(
                    str(typ),
                    narrowed,
                    args,
                    kwargs,
                    env,
                    arg_exprs,
                    kwarg_exprs,
                    call_site=call_site,
                ),
                max_members=self.max_variant_members,
            )
        return result
