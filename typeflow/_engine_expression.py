"""表达式与调用期望类型推导。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Call,
    ClassDef,
    ClassPatternMatch,
    ConditionalExpr,
    Deref,
    DictLiteral,
    Expr,
    FieldAccess,
    FunctionDef,
    FunctionParam,
    HasAttr,
    IndexAccess,
    Invoke,
    IsInstance,
    Iterable,
    LambdaExpr,
    LazyIteratorEffect,
    ListLiteral,
    Literal,
    LiteralPatternMatch,
    LocalFunctionExpr,
    MethodCall,
    Move,
    Name,
    NewObject,
    PlacementArray,
    PlacementNew,
    RefOf,
    SetLiteral,
    SliceExpr,
    StarArg,
    TupleLiteral,
    TuplePatternMatch,
    TypeEnv,
    TypeFlowError,
    TypeIs,
    TypeKey,
    TypeKind,
    TypeLiteral,
    TypeOf,
    TypeSet,
    UNKNOWN_CONST,
    UnaryOp,
    UnsafeCast,
    VariantCons,
    _DYNAMIC_KWARGS_NAME,
    _FLOAT_PRIMITIVES,
    _INTEGER_LIKE_PRIMITIVES,
    _INTEGER_PRIMITIVES,
    _STR_PREDICATE_METHODS,
    _dynamic_dict_key_type_set,
    _is_dynamic_dict_key_marker,
    _kwstar_value,
    literal_type,
    parse_type,
    replace,
    type_members_from_storage_type,
)


class _ExpressionInferenceMixin:
    """表达式与调用期望类型推导。"""

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        if not env.reachable:
            return AbstractValue.bottom()
        if isinstance(expr, BoolLiteral):
            return AbstractValue.of_type("bool", const_value=expr.value, origin=str(expr))
        if isinstance(expr, ListLiteral):
            return self._infer_list_literal(expr, env)
        if isinstance(expr, ArrayLiteral):
            return self._infer_array_literal(expr, env)
        if isinstance(expr, SetLiteral):
            return self._infer_set_literal(expr, env)
        if isinstance(expr, TupleLiteral):
            return self._infer_tuple_literal(expr, env)
        if isinstance(expr, DictLiteral):
            return self._infer_dict_literal(expr, env)
        if isinstance(expr, TuplePatternMatch):
            return self._infer_tuple_pattern_match(expr, env)
        if isinstance(expr, ClassPatternMatch):
            return self._infer_class_pattern_match(expr, env)
        if isinstance(expr, LiteralPatternMatch):
            return self._infer_literal_pattern_match(expr, env)
        if isinstance(expr, LambdaExpr):
            return self._infer_lambda(expr, env)
        if isinstance(expr, LocalFunctionExpr):
            return self._infer_local_function(expr, env)
        if isinstance(expr, Literal):
            return AbstractValue.of_type(literal_type(expr.value), const_value=expr.value, origin=str(expr))
        if isinstance(expr, NewObject):
            args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
            kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
            kwarg_exprs = tuple(expr.kwargs)
            kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
            kwarg_exprs = (*kwarg_exprs, *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env))
            return self._infer_new_object_with_values(expr, args, kwargs, env, tuple(arg_exprs), kwarg_exprs)
        if isinstance(expr, PlacementNew):
            return self._infer_placement_new(expr, env)
        if isinstance(expr, PlacementArray):
            return self._infer_placement_array(expr, env)
        if isinstance(expr, FieldAccess):
            return self._infer_field_access(expr, env)
        if isinstance(expr, MethodCall):
            return self._infer_method_call(expr, env)
        if isinstance(expr, IndexAccess):
            return self._infer_index_access(expr, env)
        if isinstance(expr, SliceExpr):
            return self._infer_slice_expr(expr, env)
        if isinstance(expr, Invoke):
            return self._infer_invoke(expr, env)
        if isinstance(expr, RefOf):
            return self._infer_ref_of(expr, env)
        if isinstance(expr, Deref):
            return self._infer_deref(expr, env)
        if isinstance(expr, Name):
            binding = env.lookup(expr.name)
            if binding is None or not binding.initialized:
                function_value = self._static_function_value(expr.name)
                if function_value is not None:
                    return function_value
                raise TypeFlowError(f"name '{expr.name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {expr.name} has already been deleted")
            if binding.moved:
                raise TypeFlowError(f"binding '{expr.name}' has been moved")
            return self._reject_deallocated_region_value(binding.value, env, f"name '{expr.name}'")
        if isinstance(expr, Move):
            raise TypeFlowError("move expression requires statement context")
        if isinstance(expr, TypeOf):
            return self._infer_type_of(expr, env)
        if isinstance(expr, TypeLiteral):
            resolved = self._resolve_annotation(expr.type_name)
            self._check_type_visible(parse_type(resolved))
            resolved = self._closed_type_literal_name(resolved)
            return AbstractValue.of_type(f"type[{resolved}]", const_value=resolved, origin=f"type literal {resolved}")
        if isinstance(expr, VariantCons):
            return self._infer_variant_cons(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, UnsafeCast):
            return self._infer_unsafe_cast(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, TypeIs):
            return self._infer_type_is_expr(expr, self.infer_expr(expr.expr, env), env)
        if isinstance(expr, HasAttr):
            return self._infer_has_attr(expr, env)
        if isinstance(expr, IsInstance):
            return self._infer_isinstance_expr(expr, self.infer_expr(expr.expr, env), env)
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                return self._infer_short_circuit_boolop(expr, env)
            left = self.infer_expr(expr.left, env)
            right = self.infer_expr(expr.right, env)
            left = self._read_cref_value(left, env)
            right = self._read_cref_value(right, env)
            if expr.op in {"in", "not in"}:
                right = self._read_ref_like_value(right, env)
            return self._infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
        if isinstance(expr, UnaryOp):
            operand = self.infer_expr(expr.operand, env)
            operand = self._read_cref_value(operand, env)
            return self._infer_unaryop(expr.op, operand)
        if isinstance(expr, ConditionalExpr):
            return self._infer_conditional_expr(expr, env)
        if isinstance(expr, Call):
            args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
            kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
            kwarg_exprs = tuple(expr.kwargs)
            kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
            kwarg_exprs = (*kwarg_exprs, *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env))
            return self._infer_call_named(expr.name, args, kwargs, env, tuple(arg_exprs), kwarg_exprs, call_site=f"call:{id(expr)}")
        raise TypeFlowError(f"unsupported expression: {expr!r}")

    def _infer_expr_for_statement(self, expr: Expr, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        if not env.reachable:
            return AbstractValue.bottom(), env
        if isinstance(expr, ConditionalExpr):
            return self._infer_conditional_expr_for_statement(expr, env)
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            return self._infer_short_circuit_boolop_for_statement(expr, env)
        if isinstance(expr, Call):
            positional_expected, keyword_expected = self._call_expected_annotations(
                expr.name,
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                env,
            )
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                env,
                positional_expected=positional_expected,
                keyword_expected=keyword_expected,
            )
            value = self._infer_call_named(
                expr.name,
                args,
                kwargs,
                current,
                arg_exprs,
                kwarg_exprs,
                call_site=f"call:{id(expr)}",
            )
            if self._next_call_is_definitely_exhausted(expr, args, kwargs):
                return value, TypeEnv.unreachable()
            current = self._advance_static_next_iterator(expr, current, arg_exprs, kwarg_exprs)
            current = self._advance_alloc_generations_for_call(expr.name, args, current, call_site=f"call:{id(expr)}")
            return value, self._apply_call_effects_named(
                expr.name,
                arg_exprs,
                kwarg_exprs,
                args,
                kwargs,
                current,
                call_site=f"call:{id(expr)}",
            )
        if isinstance(expr, MethodCall):
            current = env
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
            call_receiver = self._method_call_surface_receiver(receiver, current, expr.method_name)
            positional_expected, keyword_expected = self._method_expected_annotations(
                expr,
                call_receiver,
                current,
            )
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
                positional_expected=positional_expected,
                keyword_expected=keyword_expected,
            )
            if receiver.type_set.is_top:
                value = AbstractValue.unknown(origin=f"method {expr.method_name}")
            elif kwargs:
                value = self._infer_method_call_named(
                    expr,
                    call_receiver,
                    args,
                    kwargs,
                    current,
                    arg_exprs,
                    kwarg_exprs,
                    readonly_receiver=self._has_cref_receiver(receiver),
                    call_site=f"method:{id(expr)}",
                )
            else:
                value = self._infer_method_call_with_values(
                    expr,
                    call_receiver,
                    args,
                    current,
                    arg_exprs,
                    readonly_receiver=self._has_cref_receiver(receiver),
                    call_site=f"method:{id(expr)}",
                )
            return value, self._apply_method_call_effects_named(
                expr,
                arg_exprs,
                kwarg_exprs,
                [call_receiver, *args],
                kwargs,
                current,
                call_site=f"method:{id(expr)}",
            )
        if isinstance(expr, Invoke):
            return self._infer_invoke_for_statement(expr, env)
        if isinstance(expr, Move):
            return self._infer_move_for_statement(expr, env)
        if isinstance(expr, NewObject):
            return self._infer_new_object_for_statement(expr, env)
        if isinstance(expr, PlacementNew):
            return self._infer_placement_new_for_statement(expr, env)
        if isinstance(expr, PlacementArray):
            return self._infer_placement_array_for_statement(expr, env)
        if isinstance(expr, ListLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._list_literal_from_values(expr, element_values, env=current), current
        if isinstance(expr, ArrayLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._array_literal_from_values(expr, tuple(element_values), env=current), current
        if isinstance(expr, SetLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._set_literal_from_values(expr, element_values, env=current), current
        if isinstance(expr, TupleLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._tuple_literal_from_values(element_values, env=current), current
        if isinstance(expr, DictLiteral):
            current = env
            entries: list[tuple[AbstractValue, AbstractValue]] = []
            for key_expr, value_expr in expr.entries:
                key_value, current = self._infer_expr_for_statement(key_expr, current)
                item_value, current = self._infer_expr_for_statement(value_expr, current)
                entries.append((key_value, item_value))
            return self._dict_literal_from_values(expr, entries, env=current), current
        if isinstance(expr, BinOp):
            left, current = self._infer_expr_for_statement(expr.left, env)
            right, current = self._infer_expr_for_statement(expr.right, current)
            left = self._read_cref_value(left, current)
            right = self._read_cref_value(right, current)
            if expr.op in {"in", "not in"}:
                right = self._read_ref_like_value(right, current)
            value = self._infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
            current = self._apply_binop_effects(
                expr.op,
                expr.left,
                left,
                expr.right,
                right,
                current,
                call_site=f"binop:{id(expr)}",
            )
            return value, current
        if isinstance(expr, UnaryOp):
            operand, current = self._infer_expr_for_statement(expr.operand, env)
            operand = self._read_cref_value(operand, current)
            value = self._infer_unaryop(expr.op, operand)
            current = self._apply_unaryop_effects(
                expr.op,
                expr.operand,
                operand,
                current,
                call_site=f"unaryop:{id(expr)}",
            )
            return value, current
        if isinstance(expr, FieldAccess):
            if isinstance(expr.receiver, Name):
                binding = env.lookup(expr.receiver.name)
                if binding is None or not binding.initialized:
                    module_attr = self._module_namespace_attr_value(expr.receiver.name, expr.field_name)
                    if module_attr is not None:
                        return module_attr, env
            receiver, current = self._infer_expr_for_statement(expr.receiver, env)
            return self._field_access_with_value(expr, receiver, current), current
        if isinstance(expr, IndexAccess):
            receiver, current = self._infer_expr_for_statement(expr.receiver, env)
            index, current = self._infer_expr_for_statement(expr.index, current)
            value = self._index_access_with_values(expr, receiver, index, current)
            current = self._apply_sequence_getitem_effects(expr.receiver, receiver, expr.index, index, current)
            return self._reject_deallocated_region_value(value, current, "index access"), current
        if isinstance(expr, SliceExpr):
            current = env
            for part_name, part in (("start", expr.start), ("stop", expr.stop), ("step", expr.step)):
                if part is None:
                    continue
                value, current = self._infer_expr_for_statement(part, current)
                self._check_int_index(value, f"slice {part_name}")
            return AbstractValue.of_type("slice", const_value=expr if self._slice_has_constant_bounds(expr) else UNKNOWN_CONST, origin="slice"), current
        if isinstance(expr, Deref):
            ref_value, current = self._infer_expr_for_statement(expr.ref, env)
            return self._deref_value(ref_value, current), current
        if isinstance(expr, RefOf):
            if isinstance(expr.target, IndexAccess):
                current = env
                receiver, current, receiver_name, lvalue_owner = self._infer_lvalue_expr_for_statement(expr.target.receiver, current)
                index, current = self._infer_expr_for_statement(expr.target.index, current)
                value = self._infer_index_ref_of_with_lvalue(
                    expr,
                    receiver,
                    index,
                    receiver_name,
                    lvalue_owner,
                    current,
                )
                current = self._apply_sequence_getitem_effects(expr.target.receiver, receiver, expr.target.index, index, current)
                return value, current
            if isinstance(expr.target, FieldAccess):
                receiver, current, receiver_name, lvalue_owner = self._infer_lvalue_expr_for_statement(expr.target.receiver, env)
                return self._infer_field_ref_of_with_lvalue(expr, receiver, receiver_name, lvalue_owner, current), current
            if isinstance(expr.target, Name):
                return self._infer_ref_of(expr, env), env
            if expr.kind in {"ref", "cref", "vref"}:
                value, current = self._infer_expr_for_statement(expr.target, env)
                return self._infer_rvalue_ref_of_with_value(expr, value), current
            raise TypeFlowError("reference target must be a name, field, or index lvalue")
        if isinstance(expr, TypeOf):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._type_of_value(value, current), current
        if isinstance(expr, TypeIs):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._infer_type_is_expr(expr, value, current), current
        if isinstance(expr, VariantCons):
            value, current = self._infer_expr_for_statement(expr.value, env)
            return self._infer_variant_cons(expr, value), current
        if isinstance(expr, UnsafeCast):
            value, current = self._infer_expr_for_statement(expr.value, env)
            return self._infer_unsafe_cast(expr, value), current
        if isinstance(expr, IsInstance):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._infer_isinstance_expr(expr, value, current), current
        if isinstance(expr, HasAttr):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._has_attr_value(value, expr.attr_name), current
        if isinstance(expr, LiteralPatternMatch):
            subject, current = self._infer_expr_for_statement(expr.subject, env)
            literal, current = self._infer_expr_for_statement(expr.literal, current)
            return self._literal_pattern_match_value(subject, literal), current
        if isinstance(expr, TuplePatternMatch):
            value, current = self._infer_expr_for_statement(expr.subject, env)
            current = self._infer_match_pattern_literals_for_statement(expr.elements, current)
            return self._tuple_pattern_match_value(value, expr.elements), current
        if isinstance(expr, ClassPatternMatch):
            value, current = self._infer_expr_for_statement(expr.subject, env)
            current = self._infer_match_pattern_literals_for_statement((expr.pattern,), current)
            return self._class_pattern_match_value(expr.subject, value, expr.pattern, current), current
        value = self.infer_expr(expr, env)
        return value, env

    def _infer_raise_value_for_statement(self, expr: Expr, env: TypeEnv) -> TypeEnv:
        if isinstance(expr, Name) and self._lookup_class_by_name(expr.name) is not None:
            _, env = self._infer_expr_for_statement(NewObject(expr.name), env)
            return env
        if isinstance(expr, Call) and self._lookup_class_by_name(expr.name) is not None:
            _, env = self._infer_expr_for_statement(
                NewObject(expr.name, expr.args, expr.kwargs, expr.kwarg_unpacks),
                env,
            )
            return env
        _, env = self._infer_expr_for_statement(expr, env)
        return env

    def _infer_call_args(self, arg_exprs: tuple[Expr, ...], env: TypeEnv) -> list[AbstractValue]:
        args: list[AbstractValue] = []
        for arg_expr in arg_exprs:
            if isinstance(arg_expr, StarArg):
                args.extend(self._expand_star_arg(self.infer_expr(arg_expr.value, env)))
            else:
                args.append(self.infer_expr(arg_expr, env))
        return args

    def _infer_call_args_and_exprs(self, arg_exprs: tuple[Expr, ...], env: TypeEnv) -> tuple[list[AbstractValue], list[Expr]]:
        args: list[AbstractValue] = []
        expanded_exprs: list[Expr] = []
        for arg_expr in arg_exprs:
            if isinstance(arg_expr, StarArg):
                source_expr = arg_expr.value
                value = self.infer_expr(source_expr, env)
                expanded = self._expand_star_arg(value)
                args.extend(expanded)
                expanded_exprs.extend(self._star_arg_source_exprs(source_expr, len(expanded)))
            else:
                args.append(self.infer_expr(arg_expr, env))
                expanded_exprs.append(arg_expr)
        return args, expanded_exprs

    def _infer_call_arg_for_statement(self, arg_expr: Expr, env: TypeEnv) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        return self._infer_call_arg_for_statement_with_expected(arg_expr, env, None)

    def _infer_call_arg_for_statement_with_expected(
        self,
        arg_expr: Expr,
        env: TypeEnv,
        expected: str | tuple[str | None, ...] | None,
    ) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        if isinstance(arg_expr, StarArg):
            literal_elements = self._star_arg_literal_elements(arg_expr.value)
            if literal_elements is not None:
                return self._infer_static_star_arg_literal_for_statement(literal_elements, env, expected)
            value, env = self._infer_expr_for_statement(arg_expr.value, env)
            expanded = self._expand_star_arg(value)
            env = self._apply_iterable_consumption_effects(arg_expr.value, value, env)
            return expanded, self._star_arg_source_exprs(arg_expr.value, len(expanded)), env
        if self._is_potential_lvalue_expr(arg_expr):
            value, env, _, lvalue_target = self._infer_lvalue_expr_for_statement(arg_expr, env)
            stable_expr = self._lvalue_owner_expr_from_target(lvalue_target)
            return [value], [stable_expr or arg_expr], env
        value, env = (
            self._infer_expr_for_statement_with_expected(arg_expr, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(arg_expr, env)
        )
        return [value], [arg_expr], env

    def _star_arg_source_exprs(self, source_expr: Expr, count: int) -> list[Expr]:
        literal_elements = self._star_arg_literal_elements(source_expr)
        if literal_elements is None or len(literal_elements) != count:
            return [source_expr] * count
        return list(literal_elements)

    def _star_arg_literal_elements(self, source_expr: Expr) -> tuple[Expr, ...] | None:
        if isinstance(source_expr, (TupleLiteral, ListLiteral)):
            return source_expr.elements
        return None

    def _infer_static_star_arg_literal_for_statement(
        self,
        elements: tuple[Expr, ...],
        env: TypeEnv,
        expected: str | tuple[str | None, ...] | None = None,
    ) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        current = env
        values: list[AbstractValue] = []
        exprs: list[Expr] = []
        if isinstance(expected, tuple):
            expected_elements = expected if len(expected) == len(elements) else None
        else:
            expected_elements = self._expected_tuple_element_annotations(expected, len(elements)) if expected is not None else None
        for index, element in enumerate(elements):
            if self._is_potential_lvalue_expr(element):
                value, current, _, lvalue_target = self._infer_lvalue_expr_for_statement(element, current)
                stable_expr = self._lvalue_owner_expr_from_target(lvalue_target)
                values.append(value)
                exprs.append(stable_expr or element)
                continue
            element_expected = expected_elements[index] if expected_elements is not None else None
            value, current = (
                self._infer_expr_for_statement_with_expected(element, current, element_expected)
                if element_expected is not None
                else self._infer_expr_for_statement(element, current)
            )
            values.append(value)
            exprs.append(element)
        return values, exprs, current

    def _infer_call_parts_for_statement(
        self,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
        *,
        positional_expected: tuple[str | None, ...] | None = None,
        keyword_expected: dict[str, str | None] | None = None,
    ) -> tuple[list[AbstractValue], tuple[Expr, ...], tuple[tuple[str, AbstractValue], ...], tuple[tuple[str, Expr], ...], TypeEnv]:
        current = env
        positional_values: list[AbstractValue] = []
        positional_exprs: list[Expr] = []
        expanded_position = 0
        for arg_expr in args:
            expected = self._positional_expected_for_arg_expr(arg_expr, positional_expected, expanded_position)
            expanded, expanded_exprs, current = self._infer_call_arg_for_statement_with_expected(
                arg_expr,
                current,
                expected,
            )
            expanded_position += len(expanded)
            positional_values.extend(expanded)
            positional_exprs.extend(expanded_exprs)
        keyword_values: list[tuple[str, AbstractValue]] = []
        keyword_exprs: list[tuple[str, Expr]] = []
        for name, value_expr in kwargs:
            expected = keyword_expected.get(name) if keyword_expected is not None else None
            name, value, stable_expr, current = self._infer_call_kwarg_for_statement(
                name,
                value_expr,
                current,
                expected,
            )
            keyword_values.append((name, value))
            keyword_exprs.append((name, stable_expr))
        for kwarg_unpack in kwarg_unpacks:
            expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(
                kwarg_unpack,
                current,
                keyword_expected,
            )
            keyword_values.extend(expanded)
            keyword_exprs.extend(expanded_exprs)
        return positional_values, tuple(positional_exprs), tuple(keyword_values), tuple(keyword_exprs), current

    def _positional_expected_for_arg_expr(
        self,
        arg_expr: Expr,
        positional_expected: tuple[str | None, ...] | None,
        expanded_position: int,
    ) -> str | tuple[str | None, ...] | None:
        if positional_expected is None or expanded_position >= len(positional_expected):
            return None
        if not isinstance(arg_expr, StarArg):
            return positional_expected[expanded_position]
        literal_elements = self._star_arg_literal_elements(arg_expr.value)
        if literal_elements is None:
            return None
        expected_slice = positional_expected[expanded_position : expanded_position + len(literal_elements)]
        if len(expected_slice) != len(literal_elements) or all(expected is None for expected in expected_slice):
            return None
        if any(expected is None for expected in expected_slice):
            return expected_slice
        return f"tuple[{', '.join(expected for expected in expected_slice if expected is not None)}]"

    def _projected_positional_arg_count(self, args: tuple[Expr, ...]) -> int | None:
        count = 0
        for arg in args:
            if not isinstance(arg, StarArg):
                count += 1
                continue
            literal_elements = self._star_arg_literal_elements(arg.value)
            if literal_elements is None:
                return None
            count += len(literal_elements)
        return count

    def _projected_call_kwargs(
        self,
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
    ) -> tuple[tuple[str, Expr], ...] | None:
        projected = list(kwargs)
        seen = {name for name, _ in kwargs}
        for kwarg_unpack in kwarg_unpacks:
            source_expr = _kwstar_value(kwarg_unpack)
            if not isinstance(source_expr, DictLiteral):
                return None
            for key_expr, value_expr in source_expr.entries:
                if not isinstance(key_expr, Literal) or not isinstance(key_expr.value, str):
                    return None
                if key_expr.value in seen:
                    return None
                seen.add(key_expr.value)
                projected.append((key_expr.value, value_expr))
        return tuple(projected)

    def _projected_positional_arg_exprs(self, args: tuple[Expr, ...]) -> tuple[Expr, ...] | None:
        projected: list[Expr] = []
        for arg in args:
            if not isinstance(arg, StarArg):
                projected.append(arg)
                continue
            literal_elements = self._star_arg_literal_elements(arg.value)
            if literal_elements is None:
                return None
            projected.extend(literal_elements)
        return tuple(projected)

    def _builtin_call_expected_annotations(
        self,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if self._direct_primitive_constructor_type(expr.name) is not None:
            return self._direct_primitive_constructor_call_expected_annotations(expr, expected_return)
        if expr.name == "next":
            return self._next_call_expected_annotations(expr, expected_return)
        if expr.name == "sum":
            return self._sum_call_expected_annotations(expr, expected_return)
        if expr.name in {"min", "max"}:
            return self._min_max_call_expected_annotations(expr, expected_return)
        if expr.name == "map":
            return self._map_call_expected_annotations(expr, env, expected_return)
        if expr.name == "filter":
            return self._filter_call_expected_annotations(expr, expected_return)
        if expr.name == "zip":
            return self._zip_call_expected_annotations(expr, expected_return)
        if expr.name == "iter":
            return self._iter_call_expected_annotations(expr, expected_return)
        if expr.name == "enumerate":
            return self._enumerate_call_expected_annotations(expr, expected_return)
        if expr.name in {"all", "any"}:
            return self._iterable_bool_reduction_call_expected_annotations(expr, expected_return)
        if expr.name == "hasattr":
            return self._hasattr_call_expected_annotations(expr, expected_return)
        if expr.name == "print":
            return self._print_call_expected_annotations(expr, expected_return)
        if expr.name == "str":
            return self._str_call_expected_annotations(expr, expected_return)
        if expr.name in {"repr", "ascii"}:
            if not self._expected_accepts_type(expected_return, "str"):
                return None
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("obj",),
                {"obj": None},
                required_count=1,
            )
        if expr.name == "round":
            return self._round_call_expected_annotations(expr, expected_return)
        if expr.name == "pow":
            return self._pow_call_expected_annotations(expr, expected_return)
        if expr.name == "divmod":
            return self._divmod_call_expected_annotations(expr, expected_return)
        if expr.name == "alloc":
            return self._alloc_call_expected_annotations(expr, expected_return)
        if expr.name == "dealloc":
            return self._dealloc_call_expected_annotations(expr, expected_return)
        if expr.name == "abs":
            return self._abs_call_expected_annotations(expr, expected_return)
        if expr.name == "hash":
            return self._hash_call_expected_annotations(expr, expected_return)
        if expr.name == "len":
            return self._len_call_expected_annotations(expr, expected_return)
        if expr.name == "type":
            return self._type_call_expected_annotations(expr, expected_return)
        if expr.name in {"range", "slice", "ord", "chr"}:
            return self._fixed_builtin_call_expected_annotations(expr, expected_return)
        if expr.name in {"list", "set", "tuple"}:
            return self._container_constructor_call_expected_annotations(expr, expected_return)
        if expr.name in {"sorted", "reversed"}:
            return self._iterable_to_list_call_expected_annotations(expr, expected_return)
        if expr.name == "dict":
            return self._dict_call_expected_annotations(expr, env, expected_return)
        if expr.name not in {"isinstance", "issubclass"} or not self._expected_accepts_bool(expected_return):
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 2:
            return None
        subject_name = "obj" if expr.name == "isinstance" else "cls"
        keyword_map = {name: value for name, value in projected_kwargs}
        if any(name not in {subject_name, "type"} for name in keyword_map):
            return None
        subject_expr: Expr | None = None
        type_expr: Expr | None = None
        if projected_args:
            subject_expr = projected_args[0]
        if len(projected_args) == 2:
            type_expr = projected_args[1]
        if subject_name in keyword_map:
            if subject_expr is not None:
                return None
            subject_expr = keyword_map[subject_name]
        if "type" in keyword_map:
            if type_expr is not None:
                return None
            type_expr = keyword_map["type"]
        if subject_expr is None or type_expr is None:
            return None
        if expr.name == "isinstance":
            subject_expected = self._isinstance_subject_expected_annotation_from_expr(type_expr, env)
        else:
            subject_expected = self._issubclass_subject_expected_annotation_from_expr(type_expr, env)
        if subject_expected is None:
            return None
        positional_expected = [None for _ in projected_args]
        keyword_expected: dict[str, str | None] = {name: None for name in keyword_map}
        if projected_args and subject_expr is projected_args[0]:
            positional_expected[0] = subject_expected
        else:
            keyword_expected[subject_name] = subject_expected
        return tuple(positional_expected), keyword_expected

    def _next_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("iterator", "default"),
            projected_args,
            projected_kwargs,
            {"default": expected_return},
        )

    def _sum_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if any(name not in {"iterable", "start"} for name in keyword_map):
            return None
        if len(projected_args) > 2:
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if "start" in keyword_map and len(projected_args) >= 2:
            return None
        source_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("iterable")
        if source_expr is None:
            return None
        source_expected = self._iterable_source_expected_annotation(source_expr, expected_return)
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            positional_expected.append(source_expected if index == 0 else expected_return)
        keyword_expected = {
            name: source_expected if name == "iterable" else expected_return
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected

    def _min_max_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if any(name not in {"iterable", "key", "default"} for name in keyword_map):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if "default" in keyword_map and len(projected_args) > 1:
            return None
        source_expr: Expr | None = projected_args[0] if len(projected_args) == 1 else keyword_map.get("iterable")
        source_expected = (
            self._iterable_source_expected_annotation(source_expr, expected_return)
            if source_expr is not None
            else None
        )
        key_param_expected = f"callable[[{expected_return}], unknown]"
        positional_expected: list[str | None]
        if len(projected_args) == 1:
            if source_expected is None:
                return None
            positional_expected = [source_expected]
        elif len(projected_args) > 1:
            positional_expected = [expected_return for _ in projected_args]
        elif "iterable" in keyword_map:
            if source_expected is None:
                return None
            positional_expected = []
        else:
            return None
        keyword_expected = {
            name: (
                source_expected
                if name == "iterable"
                else expected_return if name == "default" else key_param_expected if name == "key" else None
            )
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected

    def _map_call_expected_annotations(
        self,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        item_expected = self._expected_container_element_annotation(expected_return, {TypeKind.ITER})
        if item_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if not projected_kwargs:
            if len(projected_args) < 2:
                return None
            callback_expr = projected_args[0]
            iterable_exprs = projected_args[1:]
            param_expected = self._callable_param_expected_annotations_from_expr(
                callback_expr,
                env,
                len(iterable_exprs),
            )
            if param_expected is None:
                return None
            callback_expected = self._callable_expected_annotation(param_expected, item_expected)
            positional_expected = [
                callback_expected,
                *(
                    self._iterable_source_expected_annotation(iterable_expr, expected)
                    for iterable_expr, expected in zip(iterable_exprs, param_expected, strict=True)
                ),
            ]
            return tuple(positional_expected), {}
        if len(projected_args) > 2:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(name not in {"function", "iterable"} for name in keyword_map):
            return None
        callback_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("function")
        iterable_expr: Expr | None = None
        if len(projected_args) == 2:
            iterable_expr = projected_args[1]
        elif "iterable" in keyword_map:
            iterable_expr = keyword_map["iterable"]
        if callback_expr is None or iterable_expr is None:
            return None
        if "function" in keyword_map and projected_args:
            return None
        if "iterable" in keyword_map and len(projected_args) >= 2:
            return None
        param_expected = self._callable_param_expected_annotations_from_expr(callback_expr, env, 1)
        if param_expected is None:
            return None
        callback_expected = self._callable_expected_annotation(param_expected, item_expected)
        iterable_expected = self._iterable_source_expected_annotation(iterable_expr, param_expected[0])
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            positional_expected.append(callback_expected if index == 0 else iterable_expected)
        keyword_expected = {
            name: callback_expected if name == "function" else iterable_expected
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected

    def _filter_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        item_expected = self._expected_container_element_annotation(expected_return, {TypeKind.ITER})
        if item_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 2:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(name not in {"predicate", "iterable"} for name in keyword_map):
            return None
        predicate_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("predicate")
        iterable_expr: Expr | None = None
        if len(projected_args) == 2:
            iterable_expr = projected_args[1]
        elif "iterable" in keyword_map:
            iterable_expr = keyword_map["iterable"]
        if predicate_expr is None or iterable_expr is None:
            return None
        if "predicate" in keyword_map and projected_args:
            return None
        if "iterable" in keyword_map and len(projected_args) >= 2:
            return None
        predicate_expected = (
            None
            if isinstance(predicate_expr, Literal) and predicate_expr.value is None
            else self._callable_expected_annotation((item_expected,), "bool")
        )
        iterable_expected = self._iterable_source_expected_annotation(iterable_expr, item_expected)
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            positional_expected.append(predicate_expected if index == 0 else iterable_expected)
        keyword_expected = {
            name: predicate_expected if name == "predicate" else iterable_expected
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected

    def _zip_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        item_expected = self._expected_container_element_annotation(expected_return, {TypeKind.ITER})
        if item_expected is None:
            return None
        try:
            item_type = parse_type(item_expected)
        except ValueError:
            return None
        if item_type.kind != TypeKind.TUPLE:
            return None
        element_expected = tuple(str(arg) for arg in item_type.args)
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map: dict[str, Expr] = {}
        original_keyword_names: dict[str, str] = {}
        for name, value in projected_kwargs:
            normalized_name = self._builtin_call_keyword_aliases("zip").get(name, name)
            if normalized_name not in {"obj", "strict"} or normalized_name in keyword_map:
                return None
            keyword_map[normalized_name] = value
            original_keyword_names[normalized_name] = name
        if "obj" in keyword_map and projected_args:
            return None
        source_exprs = [*projected_args]
        if "obj" in keyword_map:
            source_exprs.append(keyword_map["obj"])
        if len(source_exprs) != len(element_expected):
            return None
        source_expected = [
            self._iterable_source_expected_annotation(source_expr, expected)
            for source_expr, expected in zip(source_exprs, element_expected, strict=True)
        ]
        positional_expected = tuple(source_expected[: len(projected_args)])
        keyword_expected = {name: None for name, _ in projected_kwargs}
        if "obj" in keyword_map:
            keyword_expected[original_keyword_names["obj"]] = source_expected[-1]
        if "strict" in keyword_map:
            keyword_expected[original_keyword_names["strict"]] = "bool"
        return positional_expected, keyword_expected

    def _iter_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        item_expected = self._expected_container_element_annotation(expected_return, {TypeKind.ITER})
        if item_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        keyword_map: dict[str, Expr] = {}
        original_keyword_names: dict[str, str] = {}
        for name, value in projected_kwargs:
            normalized_name = self._builtin_call_keyword_aliases("iter").get(name, name)
            if normalized_name != "obj" or normalized_name in keyword_map:
                return None
            keyword_map[normalized_name] = value
            original_keyword_names[normalized_name] = name
        if "obj" in keyword_map and projected_args:
            return None
        source_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("obj")
        if source_expr is None:
            return None
        source_expected = self._iterable_source_expected_annotation(source_expr, item_expected)
        positional_expected = (source_expected,) if projected_args else ()
        keyword_expected = {name: None for name, _ in projected_kwargs}
        if "obj" in keyword_map:
            keyword_expected[original_keyword_names["obj"]] = source_expected
        return positional_expected, keyword_expected

    def _enumerate_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        item_expected = self._expected_container_element_annotation(expected_return, {TypeKind.ITER})
        if item_expected is None:
            return None
        try:
            item_type = parse_type(item_expected)
        except ValueError:
            return None
        if item_type.kind != TypeKind.TUPLE or len(item_type.args) != 2:
            return None
        index_expected, source_item_expected = (str(arg) for arg in item_type.args)
        if not self._type_set_assignable_to(TypeSet.of(index_expected), "int64"):
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 2:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(name not in {"iterable", "start"} for name in keyword_map):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if "start" in keyword_map and len(projected_args) >= 2:
            return None
        source_expr = projected_args[0] if projected_args else keyword_map.get("iterable")
        if source_expr is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("iterable", "start"),
            projected_args,
            projected_kwargs,
            {
                "iterable": self._iterable_source_expected_annotation(source_expr, source_item_expected),
                "start": "int64",
            },
        )

    def _iterable_bool_reduction_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_bool(expected_return):
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        keyword_map: dict[str, Expr] = {}
        original_keyword_names: dict[str, str] = {}
        for name, value in projected_kwargs:
            normalized_name = self._builtin_call_keyword_aliases(expr.name).get(name, name)
            if normalized_name != "obj" or normalized_name in keyword_map:
                return None
            keyword_map[normalized_name] = value
            original_keyword_names[normalized_name] = name
        if "obj" in keyword_map and projected_args:
            return None
        source_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("obj")
        if source_expr is None:
            return None
        source_expected = self._iterable_source_expected_annotation(source_expr, "bool")
        positional_expected = (source_expected,) if projected_args else ()
        keyword_expected = {name: None for name, _ in projected_kwargs}
        if "obj" in keyword_map:
            keyword_expected[original_keyword_names["obj"]] = source_expected
        return positional_expected, keyword_expected

    def _round_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(name not in {"number", "ndigits"} for name in keyword_map):
            return None
        if len(projected_args) > 2:
            return None
        if "number" in keyword_map and projected_args:
            return None
        if "ndigits" in keyword_map and len(projected_args) >= 2:
            return None
        if not projected_args and "number" not in keyword_map:
            return None
        has_ndigits = len(projected_args) == 2 or "ndigits" in keyword_map
        number_expected = self._round_number_expected_annotation(expected_return, has_ndigits=has_ndigits)
        if number_expected is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("number", "ndigits"),
            projected_args,
            projected_kwargs,
            {"number": number_expected, "ndigits": "int64" if has_ndigits else None},
        )

    def _round_number_expected_annotation(self, expected_return: str, *, has_ndigits: bool) -> str | None:
        candidates = [
            typ
            for typ in self._numeric_primitive_expected_candidates()
            if self._expected_accepts_type(
                expected_return,
                self._round_result_type(typ, has_ndigits=has_ndigits),
            )
        ]
        return self._type_candidates_expected_annotation(candidates)

    def _pow_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) + len(projected_kwargs) != 3:
            return None
        operand_expected = self._pow_mod_operand_expected_annotations(expected_return)
        if operand_expected is None:
            return None
        base_expected, exp_expected, mod_expected = operand_expected
        return self._call_layout_expected_annotations_from_param_map(
            ("base", "exp", "mod"),
            projected_args,
            projected_kwargs,
            {"base": base_expected, "exp": exp_expected, "mod": mod_expected},
        )

    def _pow_mod_operand_expected_annotations(self, expected_return: str) -> tuple[str, str, str] | None:
        integer_types = self._integer_primitive_expected_candidates()
        exp_expected = self._type_candidates_expected_annotation(integer_types)
        base_candidates: set[TypeKey] = set()
        mod_candidates: set[TypeKey] = set()
        exp_type = parse_type("int64")
        for base_type in integer_types:
            for mod_type in integer_types:
                result_type = self._pow_mod_result_type(base_type, exp_type, mod_type)
                if result_type is None or not self._expected_accepts_type(expected_return, result_type):
                    continue
                base_candidates.add(base_type)
                mod_candidates.add(mod_type)
        base_expected = self._type_candidates_expected_annotation(base_candidates)
        mod_expected = self._type_candidates_expected_annotation(mod_candidates)
        if base_expected is None or exp_expected is None or mod_expected is None:
            return None
        return base_expected, exp_expected, mod_expected

    def _divmod_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) + len(projected_kwargs) != 2:
            return None
        tuple_expected = self._expected_tuple_element_annotations(expected_return, 2)
        if tuple_expected is None:
            return None
        left_expected, right_expected = self._divmod_operand_expected_annotations(*tuple_expected)
        if left_expected is None or right_expected is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("x", "y"),
            projected_args,
            projected_kwargs,
            {"x": left_expected, "y": right_expected},
        )

    def _divmod_operand_expected_annotations(
        self,
        quotient_expected: str,
        remainder_expected: str,
    ) -> tuple[str | None, str | None]:
        left_candidates: set[TypeKey] = set()
        right_candidates: set[TypeKey] = set()
        for left_type in self._integer_primitive_expected_candidates():
            for right_type in self._integer_primitive_expected_candidates():
                quotient_type = self._binop_result_type("//", left_type, right_type)
                remainder_type = self._modulo_result_type(left_type, right_type)
                if quotient_type is None or remainder_type is None:
                    continue
                if not self._expected_accepts_type(quotient_expected, quotient_type):
                    continue
                if not self._expected_accepts_type(remainder_expected, remainder_type):
                    continue
                left_candidates.add(left_type)
                right_candidates.add(right_type)
        return (
            self._type_candidates_expected_annotation(left_candidates),
            self._type_candidates_expected_annotation(right_candidates),
        )

    def _alloc_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        type_expected = self._alloc_type_arg_expected_annotation(expected_return)
        if type_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("type", "count"),
            projected_args,
            projected_kwargs,
            {"type": type_expected, "count": "int64"},
        )

    def _alloc_type_arg_expected_annotation(self, expected_return: str) -> str | None:
        try:
            expected_type = parse_type(expected_return)
        except ValueError:
            return None
        candidates = expected_type.args if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} else (expected_type,)
        if not candidates:
            return None
        type_object_candidates: list[TypeKey] = []
        for candidate in candidates:
            if candidate.kind != TypeKind.REF or not candidate.args:
                return None
            type_object_candidates.append(TypeKey(TypeKind.TYPE_OBJECT, args=(candidate.args[0],)))
        return TypeSet.from_iterable(type_object_candidates).to_storage_type()

    def _dealloc_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_type(expected_return, "NoneType"):
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("ptr",),
            projected_args,
            projected_kwargs,
            {"ptr": "variant[ref[unknown], uref]"},
        )

    def _abs_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        arg_expected = self._abs_argument_expected_annotation(expected_return)
        if arg_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": arg_expected},
        )

    def _abs_argument_expected_annotation(self, expected_return: str) -> str | None:
        candidates: list[TypeKey] = [
            typ
            for typ in self._numeric_primitive_expected_candidates()
            if self._expected_accepts_type(expected_return, str(typ))
        ]
        candidates.extend(self._abs_overload_class_expected_candidates(expected_return))
        return self._type_candidates_expected_annotation(candidates)

    def _abs_overload_class_expected_candidates(self, expected_return: str) -> tuple[TypeKey, ...]:
        candidates: list[TypeKey] = []
        for class_def in self._class_defs():
            if self._is_soft_interface_class(class_def):
                continue
            methods = self._lookup_methods(class_def, "__abs__")
            if not methods:
                continue
            if not any(self._method_return_annotation_accepts_expected(method, expected_return) for method in methods):
                continue
            candidates.append(parse_type(self._qualified_class_name(class_def)))
        return tuple(candidates)

    def _hash_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_type(expected_return, "int64"):
            return None
        arg_expected = self._hash_argument_expected_annotation()
        if arg_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": arg_expected},
        )

    def _hash_argument_expected_annotation(self) -> str | None:
        candidates: list[TypeKey] = [
            *self._numeric_primitive_expected_candidates(),
            parse_type("str"),
            parse_type("NoneType"),
        ]
        for class_def in self._class_defs():
            if self._is_soft_interface_class(class_def):
                continue
            if not self._class_has_hash_method(class_def) or not self._class_has_eq_method(class_def):
                continue
            candidates.append(parse_type(self._qualified_class_name(class_def)))
        return self._type_candidates_expected_annotation(candidates)

    def _len_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_type(expected_return, "int64"):
            return None
        obj_expected = self._len_argument_expected_annotation()
        if obj_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": obj_expected},
        )

    def _len_argument_expected_annotation(self) -> str | None:
        candidates: list[TypeKey] = [
            parse_type("array[unknown]"),
            parse_type("dict[unknown, unknown]"),
            parse_type("dict_items[unknown, unknown]"),
            parse_type("dict_keys[unknown]"),
            parse_type("dict_values[unknown]"),
            parse_type("ilist[unknown]"),
            parse_type("iter[unknown]"),
            parse_type("list[unknown]"),
            parse_type("range"),
            parse_type("set[unknown]"),
            parse_type("str"),
        ]
        for class_def in self._class_defs():
            if self._is_soft_interface_class(class_def):
                continue
            if not self._class_has_len_method(class_def):
                continue
            candidates.append(parse_type(self._qualified_class_name(class_def)))
        return self._type_candidates_expected_annotation(candidates)

    def _class_has_len_method(self, class_def: ClassDef) -> bool:
        receiver = AbstractValue.of_type(self._qualified_class_name(class_def), origin=f"{class_def.name} len receiver")
        for method in self._lookup_methods(class_def, "__len__"):
            if method.return_annotation is None or not self._type_set_assignable_to(TypeSet.of(method.return_annotation), "int64"):
                continue
            if self._narrow_args_for_params(method, [receiver]) is not None:
                return True
        return False

    def _str_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_type(expected_return, "str"):
            return None
        value_expected = self._str_argument_expected_annotation()
        if value_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if not projected_args and not projected_kwargs:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("value",),
            projected_args,
            projected_kwargs,
            {"value": value_expected},
        )

    def _str_argument_expected_annotation(self) -> str | None:
        candidates: list[TypeKey] = [
            *self._numeric_primitive_expected_candidates(),
            parse_type("NoneType"),
            parse_type("str"),
        ]
        for class_def in self._class_defs():
            if self._is_soft_interface_class(class_def):
                continue
            if not self._class_has_str_method(class_def):
                continue
            candidates.append(parse_type(self._qualified_class_name(class_def)))
        return self._type_candidates_expected_annotation(candidates)

    def _class_has_str_method(self, class_def: ClassDef) -> bool:
        receiver = AbstractValue.of_type(self._qualified_class_name(class_def), origin=f"{class_def.name} str receiver")
        for method in self._lookup_methods(class_def, "__str__"):
            if method.return_annotation is None or not self._type_set_assignable_to(TypeSet.of(method.return_annotation), "str"):
                continue
            if self._narrow_args_for_params(method, [receiver]) is not None:
                return True
        return False

    def _method_return_annotation_accepts_expected(self, method: FunctionDef, expected_return: str) -> bool:
        if method.return_annotation is None:
            return False
        if method.type_params and self._annotation_contains_generic(method.return_annotation, set(method.type_params)):
            return False
        try:
            resolved = self._resolve_annotation(method.return_annotation)
        except TypeFlowError as exc:
            if "cannot use type 'Self." in str(exc):
                return False
            raise
        if resolved is None:
            return False
        try:
            return self._type_set_assignable_to(TypeSet.from_iterable(self._annotation_members(resolved)), expected_return)
        except (TypeFlowError, ValueError):
            return False

    def _direct_primitive_constructor_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        typ = self._direct_primitive_constructor_type(expr.name)
        if typ is None or not self._expected_accepts_type(expected_return, str(typ)):
            return None
        value_expected = self._direct_primitive_constructor_arg_expected_annotation(typ)
        if value_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if not projected_args and not projected_kwargs:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("value",),
            projected_args,
            projected_kwargs,
            {"value": value_expected},
        )

    def _direct_primitive_constructor_arg_expected_annotation(self, typ: TypeKey) -> str | None:
        if typ == parse_type("bool"):
            candidates = [
                *self._numeric_primitive_expected_candidates(),
                *self._bool_overload_class_expected_candidates(),
            ]
            return self._type_candidates_expected_annotation(candidates)
        if typ in _INTEGER_PRIMITIVES or typ in _FLOAT_PRIMITIVES:
            return self._type_candidates_expected_annotation(self._numeric_primitive_expected_candidates())
        return None

    def _bool_overload_class_expected_candidates(self) -> tuple[TypeKey, ...]:
        candidates: list[TypeKey] = []
        for class_def in self._class_defs():
            if self._is_soft_interface_class(class_def):
                continue
            methods = self._lookup_methods(class_def, "__bool__")
            if not methods:
                continue
            if not any(self._method_return_annotation_accepts_expected(method, "bool") for method in methods):
                continue
            candidates.append(parse_type(self._qualified_class_name(class_def)))
        return tuple(candidates)

    def _type_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        subject_expected = self._type_call_subject_expected_annotation(expected_return)
        if subject_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": subject_expected},
        )

    def _type_call_subject_expected_annotation(self, expected_return: str) -> str | None:
        try:
            expected_type = parse_type(expected_return)
        except ValueError:
            return None
        candidates = expected_type.args if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} else (expected_type,)
        if not candidates:
            return None
        subject_candidates: list[TypeKey] = []
        for candidate in candidates:
            if candidate.kind != TypeKind.TYPE_OBJECT or not candidate.args:
                return None
            subject_candidates.extend(type_members_from_storage_type(candidate.args[0]))
        return TypeSet.from_iterable(subject_candidates).to_storage_type()

    def _numeric_primitive_expected_candidates(self) -> tuple[TypeKey, ...]:
        return tuple(sorted((*_INTEGER_LIKE_PRIMITIVES, *_FLOAT_PRIMITIVES)))

    def _integer_primitive_expected_candidates(self) -> tuple[TypeKey, ...]:
        return tuple(sorted(_INTEGER_PRIMITIVES))

    def _type_candidates_expected_annotation(self, candidates: Iterable[TypeKey]) -> str | None:
        candidates = tuple(candidates)
        if not candidates:
            return None
        return TypeSet.from_iterable(candidates).to_storage_type()

    def _fixed_builtin_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if expr.name == "range":
            if not self._expected_accepts_type(expected_return, "range"):
                return None
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("start", "stop", "step"),
                {"start": "int64", "stop": "int64", "step": "int64"},
                required_count=1,
            )
        if expr.name == "slice":
            if not self._expected_accepts_type(expected_return, "slice"):
                return None
            bound = "variant[int64, NoneType]"
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("start", "stop", "step"),
                {"start": bound, "stop": bound, "step": bound},
                required_count=1,
            )
        if expr.name == "ord":
            if not self._expected_accepts_type(expected_return, "int64"):
                return None
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("value",),
                {"value": "str"},
                required_count=1,
            )
        if expr.name == "chr":
            if not self._expected_accepts_type(expected_return, "str"):
                return None
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("value",),
                {"value": "int64"},
                required_count=1,
            )
        return None

    def _print_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_type(expected_return, "NoneType"):
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        value_expected = self._str_argument_expected_annotation()
        keyword_expected = {
            name: "variant[str, NoneType]" if name in {"sep", "end"} else None
            for name, _ in projected_kwargs
        }
        positional_expected = tuple(value_expected for _ in projected_args)
        if not any(expected is not None for expected in positional_expected) and not any(expected is not None for expected in keyword_expected.values()):
            return None
        return positional_expected, keyword_expected

    def _hasattr_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_bool(expected_return):
            return None
        return self._fixed_builtin_param_expected_annotations(
            expr,
            ("obj", "name"),
            {"obj": None, "name": "str"},
            required_count=2,
        )

    def _fixed_builtin_param_expected_annotations(
        self,
        expr: Call,
        param_names: tuple[str, ...],
        param_expected: dict[str, str | None],
        *,
        required_count: int,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        layout = self._call_layout_expected_annotations_from_param_map(
            param_names,
            projected_args,
            projected_kwargs,
            param_expected,
        )
        if layout is None:
            return None
        positional_expected, keyword_expected = layout
        if len(projected_args) + len(projected_kwargs) < required_count:
            return None
        return positional_expected, keyword_expected

    def _callable_param_expected_annotations_from_expr(
        self,
        expr: Expr,
        env: TypeEnv,
        arity: int,
    ) -> tuple[str, ...] | None:
        if isinstance(expr, LambdaExpr):
            params = expr.params
        elif isinstance(expr, LocalFunctionExpr):
            params = expr.params
        else:
            value = self._static_expected_binding_value_for_expr(expr, env)
            if value is None or value.storage_type is None:
                return None
            try:
                typ = parse_type(value.storage_type)
            except ValueError:
                return None
            if typ.kind != TypeKind.CALLABLE or len(typ.args) != arity + 1:
                return None
            return tuple(str(arg) for arg in typ.args[:-1])
        if len(params) != arity:
            return None
        return tuple(param.annotation or "unknown" for param in params)

    def _callable_expected_annotation(self, params: tuple[str, ...], return_annotation: str) -> str:
        return f"callable[[{', '.join(params)}], {return_annotation}]"

    def _dict_call_expected_annotations(
        self,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        dict_expected = self._expected_dict_entry_annotations(expected_return)
        if dict_expected is None:
            return None
        key_expected, value_expected = dict_expected
        try:
            if not self._type_set_assignable_to(TypeSet.of("str"), key_expected):
                return None
        except (TypeFlowError, ValueError):
            return None
        source_expected = (
            self._dict_constructor_source_expected_annotation(projected_args[0], env, key_expected, value_expected)
            if projected_args
            else None
        )
        positional_expected = tuple(source_expected for _ in projected_args)
        keyword_expected: dict[str, str | None] = {}
        for name, value in projected_kwargs:
            is_source_keyword = name == "source" and not projected_args and len(projected_kwargs) == 1
            keyword_expected[name] = (
                self._dict_constructor_source_expected_annotation(value, env, key_expected, value_expected)
                if is_source_keyword
                else value_expected
            )
        if not positional_expected and not any(expected is not None for expected in keyword_expected.values()):
            return None
        return positional_expected, keyword_expected

    def _dict_constructor_source_expected_annotation(
        self,
        source_expr: Expr,
        env: TypeEnv,
        key_expected: str,
        value_expected: str,
    ) -> str:
        if isinstance(source_expr, DictLiteral):
            return f"dict[{key_expected}, {value_expected}]"
        source_value = self._static_expected_binding_value_for_expr(source_expr, env)
        if source_value is not None:
            source_storage = source_value.storage_type or source_value.type_set.to_storage_type()
            try:
                source_type = parse_type(source_storage)
            except ValueError:
                source_type = None
            if source_type is not None and source_type.kind == TypeKind.DICT and len(source_type.args) == 2:
                return f"dict[{key_expected}, {value_expected}]"
        pair_expected = f"tuple[{key_expected}, {value_expected}]"
        return self._iterable_source_expected_annotation(source_expr, pair_expected)

    def _container_constructor_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if any(name != "value" for name in keyword_map):
            return None
        if len(projected_args) > 1 or ("value" in keyword_map and projected_args):
            return None
        source_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("value")
        if source_expr is None:
            return None
        source_expected = self._container_constructor_source_expected_annotation(
            expr.name,
            expected_return,
            source_expr,
        )
        if source_expected is None:
            return None
        positional_expected = tuple(source_expected for _ in projected_args)
        keyword_expected = {name: source_expected for name in keyword_map}
        return positional_expected, keyword_expected

    def _container_constructor_source_expected_annotation(
        self,
        name: str,
        expected_return: str,
        source_expr: Expr,
    ) -> str | None:
        if name == "list":
            element_expected = self._expected_container_element_annotation(expected_return, {TypeKind.LIST})
            if element_expected is None:
                return None
            return self._iterable_source_expected_annotation(source_expr, element_expected)
        if name == "set":
            element_expected = self._expected_container_element_annotation(expected_return, {TypeKind.SET})
            if element_expected is None:
                return None
            return self._iterable_source_expected_annotation(source_expr, element_expected)
        if name == "tuple":
            return self._tuple_constructor_source_expected_annotation(expected_return, source_expr)
        return None

    def _iterable_source_expected_annotation(self, source_expr: Expr, element_expected: str) -> str:
        if isinstance(source_expr, TupleLiteral):
            return f"tuple[{', '.join(element_expected for _ in source_expr.elements)}]"
        if isinstance(source_expr, ListLiteral):
            return f"list[{element_expected}]"
        if isinstance(source_expr, SetLiteral):
            return f"set[{element_expected}]"
        if isinstance(source_expr, DictLiteral):
            return f"dict[{element_expected}, unknown]"
        return f"iter[{element_expected}]"

    def _tuple_constructor_source_expected_annotation(self, expected_return: str, source_expr: Expr) -> str | None:
        literal_elements: tuple[Expr, ...] | None = None
        if isinstance(source_expr, (TupleLiteral, ListLiteral, SetLiteral)):
            literal_elements = source_expr.elements
        if literal_elements is None:
            return self._expected_tuple_storage_annotation(expected_return)
        element_expected = self._expected_tuple_element_annotations(expected_return, len(literal_elements))
        if element_expected is None:
            return None
        if isinstance(source_expr, TupleLiteral):
            return f"tuple[{', '.join(element_expected)}]"
        joined = self._join_expected_annotations(element_expected)
        if joined is None:
            return None
        if isinstance(source_expr, ListLiteral):
            return f"list[{joined}]"
        return f"set[{joined}]"

    def _expected_tuple_storage_annotation(self, expected: str) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = expected_type.args if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} else (expected_type,)
        if not candidates or any(candidate.kind != TypeKind.TUPLE for candidate in candidates):
            return None
        return expected

    def _join_expected_annotations(self, annotations: Iterable[str]) -> str | None:
        try:
            return TypeSet.from_iterable(parse_type(annotation) for annotation in annotations).to_storage_type()
        except ValueError:
            return None

    def _iterable_to_list_call_expected_annotations(
        self,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        element_expected = self._expected_container_element_annotation(expected_return, {TypeKind.LIST})
        if element_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        max_args = 3 if expr.name == "sorted" else 1
        allowed_keywords = {"obj", "iterable", "key", "reverse"} if expr.name == "sorted" else {"obj", "iterable"}
        if len(projected_args) > max_args:
            return None
        normalized_keywords: list[tuple[str, str, Expr]] = []
        seen: set[str] = set()
        for name, value in projected_kwargs:
            if name not in allowed_keywords:
                return None
            normalized = "obj" if name == "iterable" else name
            if normalized in seen:
                return None
            seen.add(normalized)
            normalized_keywords.append((name, normalized, value))
        source_expr: Expr | None = projected_args[0] if projected_args else None
        if any(normalized == "obj" for _, normalized, _ in normalized_keywords):
            if source_expr is not None:
                return None
            source_expr = next(value for _, normalized, value in normalized_keywords if normalized == "obj")
        if source_expr is None:
            return None
        source_expected = self._iterable_source_expected_annotation(source_expr, element_expected)
        positional_expected = [None for _ in projected_args]
        if projected_args:
            positional_expected[0] = source_expected
        key_expected = f"callable[[{element_expected}], unknown]" if expr.name == "sorted" else None
        if expr.name == "sorted":
            if len(positional_expected) >= 2:
                positional_expected[1] = key_expected
            if len(positional_expected) >= 3:
                positional_expected[2] = "bool"
        keyword_expected = {
            name: source_expected if normalized == "obj" else "bool" if normalized == "reverse" else key_expected if normalized == "key" else None
            for name, normalized, _ in normalized_keywords
        }
        return tuple(positional_expected), keyword_expected

    def _call_expected_annotations(
        self,
        name: str,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        positional_count = self._projected_positional_arg_count(args)
        projected_kwargs = self._projected_call_kwargs(kwargs, kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is None:
            return self._type_object_call_expected_annotations(
                name,
                args,
                projected_kwargs,
                (),
                env,
                expected_return=expected_return,
            )
        candidates: list[tuple[tuple[str | None, ...], dict[str, str | None]]] = []
        for function in self.functions[lookup_name]:
            expected = self._call_layout_expected_annotations(
                function,
                function.params,
                positional_count,
                projected_kwargs,
                args=args,
                env=env,
                expected_return=expected_return,
            )
            if expected is not None:
                candidates.append(expected)
        if len(candidates) != 1:
            return None, None
        return candidates[0]

    def _type_object_call_expected_annotations(
        self,
        name: str,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        if kwarg_unpacks or any(isinstance(arg, StarArg) for arg in args):
            return None, None
        type_object = self._type_object_call_target(name, env)
        if type_object is None:
            return None, None
        return self._type_object_constructor_expected_annotations_for_value(
            name,
            type_object,
            args,
            kwargs,
            env,
            expected_return=expected_return,
        )

    def _type_object_constructor_expected_annotations_for_value(
        self,
        name: str,
        type_object: AbstractValue,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        class_names = self._type_object_constructible_class_names(name, type_object)
        if len(class_names) != 1:
            return None, None
        new_expr = NewObject(class_names[0], args, kwargs)
        if expected_return is not None:
            expected_expr = self._new_object_expr_with_expected_class(new_expr, expected_return)
            if expected_expr is not None:
                new_expr = expected_expr
        return self._constructor_expected_annotations(new_expr, env)

    def _constructor_expected_annotations(
        self,
        expr: NewObject,
        env: TypeEnv,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        positional_count = self._projected_positional_arg_count(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        class_name = self._resolve_import_alias_name(expr.class_name)
        class_def = self._lookup_class_by_name(class_name)
        if class_def is None:
            return None, None
        class_name = self._canonical_class_value_name(class_name, class_def)
        class_type_bindings = self._class_type_arg_bindings(class_name, class_def)
        inits = self._lookup_methods(class_def, "__init__")
        candidates: list[tuple[tuple[str | None, ...], dict[str, str | None]]] = []
        for init in inits:
            candidate = self._substitute_function_annotations(init, class_type_bindings) if class_type_bindings else init
            expected = self._call_layout_expected_annotations(
                candidate,
                candidate.params[1:],
                positional_count,
                projected_kwargs,
                args=expr.args,
                env=env,
            )
            if expected is not None:
                candidates.append(expected)
        if len(candidates) != 1:
            return None, None
        return candidates[0]

    def _method_expected_annotations(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        builtin_expected = self._builtin_method_expected_annotations(
            expr,
            receiver_value,
            env,
            expected_return=expected_return,
        )
        if builtin_expected is not None:
            return builtin_expected
        positional_count = self._projected_positional_arg_count(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None, None
        candidates: list[tuple[tuple[str | None, ...], dict[str, str | None]]] = []
        for typ in self._method_receiver_dispatch_types(receiver_value):
            dispatch_classes = self._dispatch_classes_for_type(typ)
            if len(dispatch_classes) != 1:
                return None, None
            class_def = dispatch_classes[0]
            layers = self._lookup_method_layers(class_def, expr.method_name)
            if not layers:
                return None, None
            method_owner, methods = layers[0]
            for method in methods:
                method = self._substitute_method_for_receiver_type(method, typ, method_owner)
                params = method.params[1:] if self._method_expects_receiver(method) else method.params
                expected = self._call_layout_expected_annotations(
                    method,
                    params,
                    positional_count,
                    projected_kwargs,
                    args=expr.args,
                    env=env,
                    expected_return=expected_return,
                )
                if expected is not None:
                    candidates.append(expected)
        if len(candidates) != 1:
            return None, None
        return candidates[0]

    def _builtin_method_expected_annotations(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if expr.method_name == "update" and self._receiver_has_only_dict_types(receiver_value):
            return self._dict_update_method_expected_annotations(expr, receiver_value, env)
        if expr.method_name == "fromkeys" and self._is_dict_type_object_value(receiver_value):
            return self._dict_fromkeys_method_expected_annotations(expr, expected_return)
        if expr.method_name == "join" and self._receiver_has_only_str_types(receiver_value):
            return self._single_iterable_source_method_expected_annotations(expr, "str")
        if expr.method_name == "extend" and self._receiver_has_only_list_types(receiver_value):
            return self._iterable_source_method_expected_annotations(expr, receiver_value, TypeKind.LIST)
        if expr.method_name in {
            "update",
            "intersection_update",
            "difference_update",
            "symmetric_difference_update",
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
            "issubset",
            "issuperset",
            "isdisjoint",
        } and self._receiver_has_only_set_types(receiver_value):
            return self._iterable_source_method_expected_annotations(expr, receiver_value, TypeKind.SET)
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        signature = self._builtin_method_keyword_signature(receiver_value, expr.method_name)
        if signature is None:
            return None
        param_names, _ = signature
        param_expected = self._builtin_method_param_expected_annotations(
            receiver_value,
            expr.method_name,
            expected_return=expected_return,
        )
        if not param_expected:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            param_names,
            projected_args,
            projected_kwargs,
            param_expected,
        )

    def _dict_fromkeys_method_expected_annotations(
        self,
        expr: MethodCall,
        expected_return: str | None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        dict_expected = self._expected_dict_entry_annotations(expected_return) if expected_return is not None else None
        if dict_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None or len(projected_args) > 2:
            return None
        param_names = ("iterable", "value")
        supplied: dict[str, Expr] = {}
        for index, arg in enumerate(projected_args):
            supplied[param_names[index]] = arg
        for name, value in projected_kwargs:
            if name not in param_names or name in supplied:
                return None
            supplied[name] = value
        iterable_expr = supplied.get("iterable")
        if iterable_expr is None:
            return None
        key_expected, value_expected = dict_expected
        source_expected = self._iterable_source_expected_annotation(iterable_expr, key_expected)
        return self._call_layout_expected_annotations_from_param_map(
            param_names,
            projected_args,
            projected_kwargs,
            {"iterable": source_expected, "value": value_expected},
        )

    def _dict_update_method_expected_annotations(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        entry_expected = self._dict_receiver_expected_entry_annotations(receiver_value)
        if entry_expected is None:
            return None
        key_expected, value_expected = entry_expected
        source_expected = (
            self._dict_constructor_source_expected_annotation(projected_args[0], env, key_expected, value_expected)
            if projected_args
            else None
        )
        positional_expected = tuple(source_expected for _ in projected_args)
        keyword_expected: dict[str, str | None] = {}
        for name, value in projected_kwargs:
            is_source_keyword = name == "source" and not projected_args and len(projected_kwargs) == 1
            keyword_expected[name] = (
                self._dict_constructor_source_expected_annotation(value, env, key_expected, value_expected)
                if is_source_keyword
                else value_expected
            )
        if not positional_expected and not any(expected is not None for expected in keyword_expected.values()):
            return None
        return positional_expected, keyword_expected

    def _iterable_source_method_expected_annotations(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        container_kind: TypeKind,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        element_expected = self._receiver_single_container_element_annotation(receiver_value, container_kind)
        if element_expected is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(name != "iterable" for name in keyword_map):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if container_kind == TypeKind.LIST and len(projected_args) > 1:
            return None
        positional_expected = tuple(
            self._iterable_source_expected_annotation(arg, element_expected)
            for arg in projected_args
        )
        keyword_expected = {
            name: self._iterable_source_expected_annotation(value, element_expected)
            for name, value in keyword_map.items()
        }
        if not positional_expected and not keyword_expected:
            return None
        return positional_expected, keyword_expected

    def _single_iterable_source_method_expected_annotations(
        self,
        expr: MethodCall,
        element_expected: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(name != "iterable" for name in keyword_map):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        source_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("iterable")
        if source_expr is None:
            return None
        source_expected = self._iterable_source_expected_annotation(source_expr, element_expected)
        positional_expected = (source_expected,) if projected_args else ()
        keyword_expected = {
            name: source_expected
            for name in keyword_map
        }
        return positional_expected, keyword_expected

    def _receiver_single_container_element_annotation(
        self,
        receiver_value: AbstractValue,
        container_kind: TypeKind,
    ) -> str | None:
        element_types: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if typ.kind != container_kind or not typ.args:
                return None
            storage_element = self._single_container_element_storage(receiver_value, container_kind)
            if storage_element is not None:
                try:
                    element_types.extend(type_members_from_storage_type(storage_element))
                except ValueError:
                    return storage_element
                continue
            element_types.append(typ.args[0])
        if not element_types:
            return None
        return TypeSet.from_iterable(element_types).to_storage_type()

    def _dict_receiver_expected_value_annotation(self, receiver_value: AbstractValue) -> str | None:
        entry_expected = self._dict_receiver_expected_entry_annotations(receiver_value)
        if entry_expected is None:
            return None
        return entry_expected[1]

    def _dict_receiver_expected_entry_annotations(self, receiver_value: AbstractValue) -> tuple[str, str] | None:
        key_types: list[TypeKey] = []
        value_types: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                return None
            key_type, value_type = self._dict_receiver_key_value_types(receiver_value, typ)
            key_types.append(key_type)
            value_types.append(value_type)
        if not key_types or not value_types:
            return None
        return TypeSet.from_iterable(key_types).to_storage_type(), TypeSet.from_iterable(value_types).to_storage_type()

    def _call_layout_expected_annotations_from_param_map(
        self,
        param_names: tuple[str, ...],
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        param_expected: dict[str, str | None],
    ) -> tuple[tuple[str | None, ...], dict[str, str | None]] | None:
        if len(projected_args) > len(param_names):
            return None
        name_to_index = {name: index for index, name in enumerate(param_names)}
        supplied: set[str] = set()
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            name = param_names[index]
            supplied.add(name)
            positional_expected.append(param_expected.get(name))
        keyword_expected: dict[str, str | None] = {}
        for name, _ in projected_kwargs:
            if name in supplied:
                return None
            if name not in name_to_index:
                return None
            supplied.add(name)
            keyword_expected[name] = param_expected.get(name)
        return tuple(positional_expected), keyword_expected

    def _builtin_method_param_expected_annotations(
        self,
        receiver_value: AbstractValue,
        method_name: str,
        *,
        expected_return: str | None = None,
    ) -> dict[str, str | None] | None:
        merged: dict[str, str | None] = {}
        saw_expected = False
        for typ in self._method_receiver_dispatch_types(receiver_value):
            expected = self._builtin_method_param_expected_annotations_for_type(
                receiver_value,
                typ,
                method_name,
                expected_return=expected_return,
            )
            if expected is None:
                return None
            for name, annotation in expected.items():
                existing = merged.get(name)
                if existing is not None and annotation is not None and existing != annotation:
                    return None
                if name in merged and merged[name] != annotation:
                    return None
                merged[name] = annotation
                saw_expected = saw_expected or annotation is not None
        return merged if saw_expected else None

    def _builtin_method_param_expected_annotations_for_type(
        self,
        receiver_value: AbstractValue,
        typ: TypeKey,
        method_name: str,
        *,
        expected_return: str | None = None,
    ) -> dict[str, str | None] | None:
        contains_expected = self._builtin_contains_value_expected_annotation(receiver_value, typ)
        if method_name == "contains" and contains_expected is not None:
            return {"value": contains_expected}
        if typ == parse_type("str"):
            if method_name in {
                "__str__",
                "codepoint_len",
                "grapheme_len",
                "lower",
                "upper",
                "casefold",
                "capitalize",
                "title",
                "swapcase",
                *_STR_PREDICATE_METHODS,
            }:
                return {}
            if method_name == "startswith":
                return {"prefix": "str", "start": "int64", "end": "int64"}
            if method_name == "endswith":
                return {"suffix": "str", "start": "int64", "end": "int64"}
            if method_name in {"find", "rfind", "index", "rindex", "count"}:
                return {"sub": "str", "start": "int64", "end": "int64"}
            if method_name == "replace":
                return {"old": "str", "new": "str", "count": "int64"}
            if method_name in {"center", "ljust", "rjust"}:
                return {"width": "int64", "fillchar": "str"}
            if method_name == "zfill":
                return {"width": "int64"}
            if method_name == "expandtabs":
                return {"tabsize": "int64"}
            if method_name in {"strip", "lstrip", "rstrip"}:
                return {"chars": "str"}
            if method_name == "removeprefix":
                return {"prefix": "str"}
            if method_name == "removesuffix":
                return {"suffix": "str"}
            if method_name in {"split", "rsplit"}:
                return {"sep": "str", "maxsplit": "int64"}
            if method_name == "splitlines":
                return {"keepends": "bool"}
            if method_name in {"partition", "rpartition"}:
                return {"sep": "str"}
            if method_name in {"byte_at", "codepoint_at"}:
                return {"index": "int64"}
            if method_name == "byte_slice":
                return {"start": "int64", "stop": "int64"}
            return {}
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            element = self._single_container_element_storage(receiver_value, typ.kind) or str(typ.args[0])
            if method_name in {"append", "remove", "index", "count"}:
                return {"value": element}
            if method_name == "insert":
                return {"index": "int64", "value": element}
            if method_name == "pop":
                return {"index": "int64"}
            if method_name == "sort":
                return {"key": f"callable[[{element}], unknown]", "reverse": "bool"}
            return {}
        if typ.kind == TypeKind.TUPLE:
            element = TypeSet.from_iterable(typ.args).to_storage_type() if typ.args else "never"
            if method_name in {"index", "count"}:
                return {"value": element, "start": "int64", "end": "int64"} if method_name == "index" else {"value": element}
            return {}
        if typ.kind == TypeKind.ARRAY and typ.args:
            element = str(typ.args[0])
            if method_name == "index":
                return {"value": element, "start": "int64", "end": "int64"}
            if method_name == "count":
                return {"value": element}
            return {}
        if typ == parse_type("range") and method_name in {"index", "count"}:
            return {"value": "int64"}
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            key_type, value_type = self._dict_receiver_key_value_types(receiver_value, typ)
            key = str(key_type)
            value = str(value_type)
            if method_name in {"get", "pop"}:
                return {"key": key, "default": expected_return}
            if method_name == "setdefault":
                return {"key": key, "default": value}
            if method_name == "remove":
                return {"key": key}
            return {}
        if typ.kind == TypeKind.SET and typ.args:
            element = self._single_container_element_storage(receiver_value, TypeKind.SET) or str(typ.args[0])
            if method_name in {"add", "remove", "discard"}:
                return {"value": element}
            return {}
        return {}

    def _builtin_contains_value_expected_annotation(self, receiver_value: AbstractValue, typ: TypeKey) -> str | None:
        if typ == parse_type("str"):
            return "str"
        if typ == parse_type("range"):
            return "int64"
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ITER, TypeKind.ARRAY} and typ.args:
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET}:
                return self._single_container_element_storage(receiver_value, typ.kind) or str(typ.args[0])
            return str(typ.args[0])
        if typ.kind == TypeKind.TUPLE:
            return TypeSet.from_iterable(typ.args).to_storage_type() if typ.args else "never"
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            key_type, _ = self._dict_receiver_key_value_types(receiver_value, typ)
            return str(key_type)
        if typ.kind in {TypeKind.DICT_KEYS, TypeKind.DICT_VALUES} and typ.args:
            return str(typ.args[0])
        if typ.kind == TypeKind.DICT_ITEMS and len(typ.args) == 2:
            return f"tuple[{typ.args[0]}, {typ.args[1]}]"
        return None

    def _call_layout_expected_annotations(
        self,
        function: FunctionDef,
        params: tuple[FunctionParam, ...],
        positional_count: int,
        kwargs: tuple[tuple[str, Expr], ...],
        *,
        args: tuple[Expr, ...] = (),
        env: TypeEnv | None = None,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...], dict[str, str | None]] | None:
        if any(param.is_args or param.is_kwargs for param in params):
            return None
        if positional_count > len(params):
            return None
        supplied = {param.name for param in params[:positional_count]}
        name_to_param = {param.name: param for param in params}
        keyword_expected: dict[str, str | None] = {}
        for name, _ in kwargs:
            if name == _DYNAMIC_KWARGS_NAME or name in supplied:
                return None
            param = name_to_param.get(name)
            if param is None:
                return None
            supplied.add(name)
            keyword_expected[name] = self._function_param_expected_annotation(function, param)
        for param in params:
            if param.name not in supplied and param.default is None:
                return None
        generic_bindings = self._generic_expected_bindings_from_static_args(function, params, args, kwargs, env)
        self._bind_expected_generics_from_return_annotation(function, expected_return, generic_bindings)
        positional_expected = tuple(
            self._function_param_expected_annotation(function, param, generic_bindings)
            for param in params[:positional_count]
        )
        keyword_expected = {
            name: self._function_param_expected_annotation(function, name_to_param[name], generic_bindings)
            for name in keyword_expected
        }
        return positional_expected, keyword_expected

    def _bind_expected_generics_from_return_annotation(
        self,
        function: FunctionDef,
        expected_return: str | None,
        bindings: dict[str, TypeSet],
    ) -> None:
        if expected_return is None or not function.type_params or function.return_annotation is None:
            return
        type_params = set(function.type_params)
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            if not self._annotation_contains_generic(function.return_annotation, type_params):
                return
            pattern = self._resolve_import_alias_type(
                self.type_resolver.resolve(function.return_annotation, module=self.current_module)
            )
            expected_members = TypeSet.from_iterable(self._annotation_members(expected_return))
            self._bind_generic_annotation(pattern, expected_members, type_params, bindings)
        except (TypeFlowError, ValueError):
            return
        finally:
            self.current_module = previous_module

    def _generic_expected_bindings_from_static_args(
        self,
        function: FunctionDef,
        params: tuple[FunctionParam, ...],
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv | None,
    ) -> dict[str, TypeSet]:
        if env is None or not function.type_params:
            return {}
        type_params = set(function.type_params)
        bindings: dict[str, TypeSet] = {}
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            for param, arg_expr in zip(params, args, strict=False):
                self._bind_expected_generic_from_static_expr(function, param, arg_expr, env, type_params, bindings)
            name_to_param = {param.name: param for param in params}
            for name, value_expr in kwargs:
                param = name_to_param.get(name)
                if param is not None:
                    self._bind_expected_generic_from_static_expr(function, param, value_expr, env, type_params, bindings)
        finally:
            self.current_module = previous_module
        return bindings

    def _bind_expected_generic_from_static_expr(
        self,
        function: FunctionDef,
        param: FunctionParam,
        expr: Expr,
        env: TypeEnv,
        type_params: set[str],
        bindings: dict[str, TypeSet],
    ) -> None:
        param_annotation = self._effective_param_annotation(param, AbstractValue.unknown())
        if param_annotation is None:
            return
        try:
            if not self._annotation_contains_generic(param_annotation, type_params):
                return
            value = self._static_expected_binding_value_for_expr(expr, env)
            if value is None:
                return
            pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param_annotation, module=self.current_module))
            self._bind_generic_annotation(pattern, value.type_set, type_params, bindings)
        except (TypeFlowError, ValueError):
            return

    def _static_expected_binding_value_for_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue | None:
        if isinstance(expr, BoolLiteral):
            return AbstractValue.of_type("bool", const_value=expr.value, origin=str(expr))
        if isinstance(expr, Literal):
            return AbstractValue.of_type(literal_type(expr.value), const_value=expr.value, origin=str(expr))
        if isinstance(expr, TypeLiteral):
            resolved = self._resolve_annotation(expr.type_name)
            self._check_type_visible(parse_type(resolved))
            resolved = self._closed_type_literal_name(resolved)
            return AbstractValue.of_type(f"type[{resolved}]", const_value=resolved, origin=f"type literal {resolved}")
        if isinstance(expr, TypeOf):
            value = self._static_expected_binding_value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                return self._type_of_value(value, env)
            except TypeFlowError:
                return None
        if isinstance(expr, IsInstance):
            value = self._static_expected_binding_value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                return self._infer_isinstance_expr(expr, value, env)
            except TypeFlowError:
                return None
        if isinstance(expr, TypeIs):
            value = self._static_expected_binding_value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                return self._infer_type_is_expr(expr, value, env)
            except TypeFlowError:
                return None
        if isinstance(expr, HasAttr):
            value = self._static_expected_binding_value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                return self._has_attr_value(value, expr.attr_name)
            except TypeFlowError:
                return None
        if isinstance(expr, Name):
            binding = env.lookup(expr.name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                return None
            return binding.value
        if isinstance(expr, FieldAccess):
            receiver = self._static_expected_binding_value_for_expr(expr.receiver, env)
            if receiver is None:
                return None
            try:
                return self._field_access_with_value(expr, receiver, env)
            except TypeFlowError:
                return None
        if isinstance(expr, IndexAccess):
            receiver = self._static_expected_binding_value_for_expr(expr.receiver, env)
            index = self._static_expected_binding_value_for_expr(expr.index, env)
            if receiver is None or index is None:
                return None
            try:
                return self._index_access_with_values(expr, receiver, index, env)
            except TypeFlowError:
                return None
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                return self._static_expected_binding_value_for_boolop(expr, env)
            left = self._static_expected_binding_value_for_expr(expr.left, env)
            right = self._static_expected_binding_value_for_expr(expr.right, env)
            if left is None or right is None:
                return None
            if self._static_expected_binding_value_has_operator_overload_risk(left) or self._static_expected_binding_value_has_operator_overload_risk(right):
                return None
            try:
                return self._infer_binop(expr.op, left, right, site_key=f"static-expected-binop:{id(expr)}")
            except TypeFlowError:
                return None
        if isinstance(expr, UnaryOp):
            operand = self._static_expected_binding_value_for_expr(expr.operand, env)
            if operand is None or self._static_expected_binding_value_has_operator_overload_risk(operand):
                return None
            try:
                return self._infer_unaryop(expr.op, operand)
            except TypeFlowError:
                return None
        if isinstance(expr, ConditionalExpr):
            condition = self._static_expected_binding_value_for_expr(expr.condition, env)
            if not self._static_expected_binding_is_bool_value(condition):
                return None
            if condition.const_value is True:
                true_env, _ = self._refine_condition(expr.condition, env)
                return self._static_expected_binding_value_for_expr(expr.true_expr, true_env)
            if condition.const_value is False:
                _, false_env = self._refine_condition(expr.condition, env)
                return self._static_expected_binding_value_for_expr(expr.false_expr, false_env)
            true_env, false_env = self._refine_condition(expr.condition, env)
            true_value = self._static_expected_binding_value_for_expr(expr.true_expr, true_env)
            false_value = self._static_expected_binding_value_for_expr(expr.false_expr, false_env)
            if true_value is None or false_value is None:
                return None
            return true_value.join(false_value, max_members=self.max_variant_members)
        if isinstance(expr, TupleLiteral):
            values = tuple(self._static_expected_binding_value_for_expr(element, env) for element in expr.elements)
            if any(value is None for value in values):
                return None
            return self._tuple_literal_from_values([value for value in values if value is not None], env=env)
        if isinstance(expr, ArrayLiteral):
            values = tuple(self._static_expected_binding_value_for_expr(element, env) for element in expr.elements)
            if any(value is None for value in values):
                return None
            try:
                return self._array_literal_from_values(expr, tuple(value for value in values if value is not None), env=env)
            except TypeFlowError:
                return None
        if isinstance(expr, ListLiteral):
            values = tuple(self._static_expected_binding_value_for_expr(element, env) for element in expr.elements)
            if any(value is None for value in values):
                return None
            return self._list_literal_from_values(expr, [value for value in values if value is not None], env=env)
        if isinstance(expr, SetLiteral):
            values = tuple(self._static_expected_binding_value_for_expr(element, env) for element in expr.elements)
            if any(value is None for value in values):
                return None
            return self._set_literal_from_values(expr, [value for value in values if value is not None], env=env)
        if isinstance(expr, DictLiteral):
            entries: list[tuple[AbstractValue, AbstractValue]] = []
            for key_expr, value_expr in expr.entries:
                key = self._static_expected_binding_value_for_expr(key_expr, env)
                value = self._static_expected_binding_value_for_expr(value_expr, env)
                if key is None or value is None:
                    return None
                entries.append((key, value))
            return self._dict_literal_from_values(expr, entries, env=env)
        if isinstance(expr, SliceExpr):
            for part_name, part in (("start", expr.start), ("stop", expr.stop), ("step", expr.step)):
                if part is None:
                    continue
                value = self._static_expected_binding_value_for_expr(part, env)
                if value is None:
                    return None
                try:
                    self._check_int_index(value, f"slice {part_name}")
                except TypeFlowError:
                    return None
            return AbstractValue.of_type("slice", const_value=expr if self._slice_has_constant_bounds(expr) else UNKNOWN_CONST, origin="slice")
        if isinstance(expr, VariantCons):
            value = self._static_expected_binding_value_for_expr(expr.value, env)
            if value is None:
                return None
            try:
                return self._infer_variant_cons(expr, value)
            except TypeFlowError:
                return None
        if isinstance(expr, UnsafeCast):
            value = self._static_expected_binding_value_for_expr(expr.value, env)
            if value is None:
                return None
            try:
                return self._infer_unsafe_cast(expr, value)
            except TypeFlowError:
                return None
        return None

    def _static_expected_binding_value_has_operator_overload_risk(self, value: AbstractValue) -> bool:
        return any(
            candidate.kind == TypeKind.CLASS
            for member in value.type_set.members
            for candidate in self._binop_candidate_types(member)
        )

    def _static_expected_binding_is_bool_value(self, value: AbstractValue | None) -> bool:
        if value is None or value.type_set != TypeSet.of(parse_type("bool")):
            return False
        return value.const_value is UNKNOWN_CONST or isinstance(value.const_value, bool)

    def _static_expected_binding_value_for_boolop(self, expr: BinOp, env: TypeEnv) -> AbstractValue | None:
        left = self._static_expected_binding_value_for_expr(expr.left, env)
        if not self._static_expected_binding_is_bool_value(left):
            return None
        assert left is not None
        if expr.op == "and":
            if left.const_value is False:
                return AbstractValue.of_type("bool", const_value=False, origin="static expected and")
            if left.const_value is True:
                right = self._static_expected_binding_value_for_expr(expr.right, env)
                return right if self._static_expected_binding_is_bool_value(right) else None
            right = self._static_expected_binding_value_for_expr(expr.right, env)
            if not self._static_expected_binding_is_bool_value(right):
                return None
            const_value = False if right is not None and right.const_value is False else UNKNOWN_CONST
            return AbstractValue.of_type("bool", const_value=const_value, origin="static expected and")
        if expr.op == "or":
            if left.const_value is True:
                return AbstractValue.of_type("bool", const_value=True, origin="static expected or")
            if left.const_value is False:
                right = self._static_expected_binding_value_for_expr(expr.right, env)
                return right if self._static_expected_binding_is_bool_value(right) else None
            right = self._static_expected_binding_value_for_expr(expr.right, env)
            if not self._static_expected_binding_is_bool_value(right):
                return None
            const_value = True if right is not None and right.const_value is True else UNKNOWN_CONST
            return AbstractValue.of_type("bool", const_value=const_value, origin="static expected or")
        return None

    def _function_param_expected_annotation(
        self,
        function: FunctionDef,
        param: FunctionParam,
        generic_bindings: dict[str, TypeSet] | None = None,
    ) -> str | None:
        if param.annotation is None:
            return None
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            annotation = param.annotation
            if generic_bindings:
                storage_bindings = {name: binding.to_storage_type() for name, binding in generic_bindings.items()}
                annotation = self._substitute_annotation(annotation, storage_bindings) or annotation
            return self._resolve_annotation(annotation)
        finally:
            self.current_module = previous_module

    def _infer_call_kwarg_for_statement(
        self,
        name: str,
        value_expr: Expr,
        env: TypeEnv,
        expected: str | None = None,
    ) -> tuple[str, AbstractValue, Expr, TypeEnv]:
        if self._is_potential_lvalue_expr(value_expr):
            value, env, _, lvalue_target = self._infer_lvalue_expr_for_statement(value_expr, env)
            stable_expr = self._lvalue_owner_expr_from_target(lvalue_target)
            return name, value, stable_expr or value_expr, env
        value, env = (
            self._infer_expr_for_statement_with_expected(value_expr, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(value_expr, env)
        )
        return name, value, value_expr, env

    def _expand_star_arg(self, value: AbstractValue) -> list[AbstractValue]:
        if value.type_set.is_top:
            raise TypeFlowError("dynamic *args requires a statically known tuple/list value")
        static_entries = self._static_star_arg_entries(value)
        if static_entries is not None:
            return [entry.with_type_set(entry.type_set, origin="*args") for entry in static_entries]
        declared_tuple_members = self._declared_star_arg_tuple_members(value)
        if declared_tuple_members is not None:
            tuple_members = declared_tuple_members
        else:
            tuple_members = tuple(member for member in value.type_set.members if member.kind == TypeKind.TUPLE)
            if len(tuple_members) != len(value.type_set.members):
                dynamic_entries = self._dynamic_tuple_entries_from_sized_iterable(value)
                if dynamic_entries is not None:
                    return [entry.with_type_set(entry.type_set, origin="*args") for entry in dynamic_entries]
                raise TypeFlowError(f"*args expects tuple value, got {value.type_set.to_storage_type()}")
        arities = {len(member.args) for member in tuple_members}
        if len(arities) != 1:
            raise TypeFlowError("*args tuple arity must be statically known")
        arity = next(iter(arities), 0)
        args = [TypeSet.bottom() for _ in range(arity)]
        for member in tuple_members:
            for index, element_type in enumerate(member.args):
                args[index] = args[index].join(
                    TypeSet.from_iterable(type_members_from_storage_type(element_type)),
                    max_members=self.max_variant_members,
                )
        return [AbstractValue.from_type_set(arg_set, storage_type=arg_set.to_storage_type(), origin="*args") for arg_set in args]

    def _declared_star_arg_tuple_members(self, value: AbstractValue) -> tuple[TypeKey, ...] | None:
        current_storage = value.type_set.to_storage_type() if not value.type_set.is_top and not value.type_set.is_bottom else None
        if value.storage_type in {None, "unknown"} or value.storage_type == current_storage:
            return None
        members = type_members_from_storage_type(value.storage_type)
        tuple_members = tuple(member for member in members if member.kind == TypeKind.TUPLE)
        if len(tuple_members) != len(members):
            raise TypeFlowError(f"*args expects tuple value, got {value.storage_type}")
        return tuple_members

    def _static_star_arg_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if value.type_set.is_bottom or len(value.type_set.members) != 1:
            return None
        typ = next(iter(value.type_set.members))
        if typ.kind == TypeKind.TUPLE:
            entries = self._static_tuple_entries(value)
            if entries is not None and self._static_entries_within_limit(entries):
                return entries
            runtime_const = self._tuple_runtime_const(value)
            if isinstance(runtime_const, tuple) and len(runtime_const) == len(typ.args):
                if len(runtime_const) > self.max_static_iter_entries:
                    return None
                return tuple(
                    AbstractValue.of_type(str(arg_type), const_value=item, origin="*args")
                    for arg_type, item in zip(typ.args, runtime_const, strict=True)
                )
            return None
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            entries = self._static_list_entries(value)
            if entries is not None and self._static_entries_within_limit(entries):
                return entries
        return None

    def _advance_static_next_iterator(
        self,
        expr: Call,
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
    ) -> TypeEnv:
        if expr.name != "next":
            return env
        ordered_exprs = self._normalize_builtin_call_expr_kwargs("next", positional_exprs, kwarg_exprs)
        if ordered_exprs is None or len(ordered_exprs) not in {1, 2}:
            return env
        iterator_expr = ordered_exprs[0]
        if isinstance(iterator_expr, Name):
            binding = env.lookup(iterator_expr.name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                return env
            iterator_value = binding.value
        elif isinstance(iterator_expr, (FieldAccess, IndexAccess, Deref)):
            iterator_value = self.infer_expr(iterator_expr, env)
        else:
            return env
        return self._advance_static_iterator_expr_by_one(iterator_expr, iterator_value, env)

    def _exhaust_static_iterator_expr(
        self,
        iterator_expr: Expr,
        iterator_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not self._is_saved_iterator_value(iterator_value):
            return env
        exhausted = replace(
            iterator_value,
            const_value=("iter_static", ()),
            local_ref_targets=frozenset(),
            contained_object_ids=frozenset(),
            lazy_iterator_effects=(),
        )
        return self._assign_static_iterator_expr(iterator_expr, exhausted, env)

    def _is_saved_iterator_value(self, iterator_value: AbstractValue) -> bool:
        if iterator_value.type_set.is_top or iterator_value.type_set.is_bottom:
            return False
        return all(member.kind == TypeKind.ITER for member in iterator_value.type_set.members)

    def _advance_static_iterator_expr_by_one(
        self,
        iterator_expr: Expr,
        iterator_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not self._can_rewrite_static_iterator_cursor(iterator_value):
            return env
        entries = self._static_iter_entries(iterator_value)
        if entries is not None:
            if not entries:
                return env
            remaining = entries[1:]
            advanced = replace(
                iterator_value,
                const_value=("iter_static", remaining),
                local_ref_targets=self._values_local_ref_targets(remaining),
                contained_object_ids=self._values_contained_object_ids(remaining),
                lazy_iterator_effects=self._advance_lazy_iterator_effects(iterator_value.lazy_iterator_effects),
            )
            return self._assign_static_iterator_expr(iterator_expr, advanced, env)
        prefix_entries = self._static_iter_prefix_entries(iterator_value)
        if prefix_entries is not None:
            if not prefix_entries:
                return env
            remaining_prefix = prefix_entries[1:]
            advanced = self._replace_iter_prefix_value(
                iterator_value,
                remaining_prefix,
                lazy_iterator_effects=self._advance_lazy_iterator_effects(iterator_value.lazy_iterator_effects),
            )
            return self._assign_static_iterator_expr(iterator_expr, advanced, env)
        length = self._static_iter_len_value(iterator_value)
        if length is None or length <= 0:
            return env
        remaining_len = length - 1
        advanced = replace(
            iterator_value,
            const_value=("iter_len", remaining_len),
            local_ref_targets=frozenset(),
            contained_object_ids=frozenset(),
            lazy_iterator_effects=self._advance_lazy_iterator_effects(iterator_value.lazy_iterator_effects),
        )
        return self._assign_static_iterator_expr(iterator_expr, advanced, env)

    def _can_rewrite_static_iterator_cursor(self, iterator_value: AbstractValue) -> bool:
        if iterator_value.type_set.is_top or iterator_value.type_set.is_bottom:
            return False
        if any(member.kind != TypeKind.ITER for member in iterator_value.type_set.members):
            return False
        return (
            self._static_iter_entries(iterator_value) is not None
            or self._static_iter_prefix_entries(iterator_value) is not None
            or self._static_iter_len_value(iterator_value) is not None
            or bool(iterator_value.lazy_iterator_effects)
        )

    def _assign_static_iterator_expr(
        self,
        iterator_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if isinstance(iterator_expr, Name):
            binding = env.lookup(iterator_expr.name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                return env
            return env.assign(
                iterator_expr.name,
                value,
                declared_type=binding.declared_type,
                storage_type=binding.storage_type,
                scope=binding.scope,
            )
        if isinstance(iterator_expr, FieldAccess):
            return self._assign_field_value(iterator_expr.receiver, iterator_expr.field_name, value, env)
        if isinstance(iterator_expr, Deref):
            return self._assign_ref_value(iterator_expr.ref, value, env)
        if isinstance(iterator_expr, IndexAccess):
            return self._assign_index_value(iterator_expr.receiver, iterator_expr.index, value, env)
        return env

    def _can_assign_static_iterator_expr(self, iterator_expr: Expr) -> bool:
        return isinstance(iterator_expr, (Name, FieldAccess, IndexAccess, Deref))

    def _next_call_is_definitely_exhausted(
        self,
        expr: Call,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> bool:
        if expr.name != "next":
            return False
        ordered_args = self._normalize_builtin_call_kwargs("next", args, kwargs) if kwargs else args
        if ordered_args is None or len(ordered_args) != 1:
            return False
        return self._static_iter_entries(ordered_args[0]) == () or self._static_iter_len_value(ordered_args[0]) == 0

    def _advance_lazy_iterator_effects(
        self,
        effects: tuple[LazyIteratorEffect, ...],
    ) -> tuple[LazyIteratorEffect, ...]:
        advanced: list[LazyIteratorEffect] = []
        for effect in effects:
            updates: dict[str, object] = {}
            if effect.arg_groups:
                drop = len(effect.arg_group_batches[0]) if effect.arg_group_batches else 1
                if not effect.arg_group_batches and effect.pending_arg_groups:
                    drop = len(effect.pending_arg_groups)
                updates["arg_groups"] = effect.arg_groups[drop:]
            if effect.arg_group_batches:
                updates["arg_group_batches"] = effect.arg_group_batches[1:]
            elif effect.pending_arg_groups:
                updates["pending_arg_groups"] = ()
            advanced.append(replace(effect, **updates) if updates else effect)
        return tuple(advanced)

    def _infer_kwarg_unpacks(self, kwarg_unpacks: tuple[Expr, ...], env: TypeEnv) -> tuple[tuple[str, AbstractValue], ...]:
        kwargs: list[tuple[str, AbstractValue]] = []
        for kwarg_unpack in kwarg_unpacks:
            kwargs.extend(self._expand_kwstar_arg(self.infer_expr(_kwstar_value(kwarg_unpack), env)))
        return tuple(kwargs)

    def _kwarg_unpack_exprs(self, kwarg_unpacks: tuple[Expr, ...], env: TypeEnv) -> tuple[tuple[str, Expr], ...]:
        exprs: list[tuple[str, Expr]] = []
        for kwarg_unpack in kwarg_unpacks:
            source_expr = _kwstar_value(kwarg_unpack)
            expanded = self._expand_kwstar_arg(self.infer_expr(source_expr, env))
            literal_exprs = self._kwstar_literal_value_exprs(source_expr)
            for name, _ in expanded:
                exprs.append((name, literal_exprs.get(name, source_expr)))
        return tuple(exprs)

    def _infer_kwarg_unpack_for_statement(
        self,
        kwarg_unpack: Expr,
        env: TypeEnv,
        keyword_expected: dict[str, str | None] | None = None,
    ) -> tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]:
        source_expr = _kwstar_value(kwarg_unpack)
        if isinstance(source_expr, DictLiteral):
            return self._infer_static_kwarg_unpack_literal_for_statement(source_expr, env, keyword_expected)
        value, env = self._infer_expr_for_statement(source_expr, env)
        expanded = self._expand_kwstar_arg(value)
        literal_exprs = self._kwstar_literal_value_exprs(source_expr)
        return expanded, [(name, literal_exprs.get(name, source_expr)) for name, _ in expanded], env

    def _infer_static_kwarg_unpack_literal_for_statement(
        self,
        source_expr: DictLiteral,
        env: TypeEnv,
        keyword_expected: dict[str, str | None] | None = None,
    ) -> tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]:
        current = env
        entries: list[tuple[AbstractValue, AbstractValue]] = []
        literal_exprs: dict[str, Expr] = {}
        for key_expr, value_expr in source_expr.entries:
            key_value, current = self._infer_expr_for_statement(key_expr, current)
            if self._is_potential_lvalue_expr(value_expr):
                value, current, _, lvalue_target = self._infer_lvalue_expr_for_statement(value_expr, current)
                stable_expr = self._lvalue_owner_expr_from_target(lvalue_target)
            else:
                expected = (
                    keyword_expected.get(key_value.const_value)
                    if keyword_expected is not None and isinstance(key_value.const_value, str)
                    else None
                )
                value, current = (
                    self._infer_expr_for_statement_with_expected(value_expr, current, expected)
                    if expected is not None
                    else self._infer_expr_for_statement(value_expr, current)
                )
                stable_expr = value_expr
            entries.append((key_value, value))
            if isinstance(key_value.const_value, str):
                literal_exprs[key_value.const_value] = stable_expr or value_expr
        value = self._dict_literal_from_values(source_expr, entries, env=current)
        expanded = self._expand_kwstar_arg(value)
        return expanded, [(name, literal_exprs.get(name, source_expr)) for name, _ in expanded], current

    def _kwstar_literal_value_exprs(self, source_expr: Expr) -> dict[str, Expr]:
        if not isinstance(source_expr, DictLiteral):
            return {}
        result: dict[str, Expr] = {}
        for key_expr, value_expr in source_expr.entries:
            if isinstance(key_expr, Literal) and isinstance(key_expr.value, str):
                result[key_expr.value] = value_expr
        return result

    def _expand_kwstar_arg(self, value: AbstractValue) -> list[tuple[str, AbstractValue]]:
        if value.type_set.is_top:
            raise TypeFlowError("dynamic **kwargs requires dict[str, T] or a statically known string-key dict literal")
        if any(member.kind != TypeKind.DICT for member in value.type_set.members):
            raise TypeFlowError(f"**kwargs expects dict value, got {value.type_set.to_storage_type()}")
        if value.const_value is UNKNOWN_CONST:
            return [(_DYNAMIC_KWARGS_NAME, self._dynamic_kwstar_value(value))]
        if not isinstance(value.const_value, tuple):
            raise TypeFlowError("dynamic **kwargs requires a statically known string-key dict literal")
        kwargs: list[tuple[str, AbstractValue]] = []
        seen: set[str] = set()
        for item in value.const_value:
            if (
                not isinstance(item, tuple)
                or len(item) != 2
                or not isinstance(item[1], AbstractValue)
            ):
                raise TypeFlowError("dynamic **kwargs requires a statically known string-key dict literal")
            name, arg = item
            if _is_dynamic_dict_key_marker(name):
                key_set = _dynamic_dict_key_type_set(name)
                if not self._type_set_assignable_to(key_set, "str"):
                    raise TypeFlowError("dynamic **kwargs requires a statically known string-key dict literal")
                kwargs.append((_DYNAMIC_KWARGS_NAME, arg))
                continue
            if not isinstance(name, str):
                raise TypeFlowError("dynamic **kwargs requires a statically known string-key dict literal")
            if name in seen:
                raise TypeFlowError(f"duplicate **kwargs key '{name}'")
            seen.add(name)
            kwargs.append((name, arg))
        return kwargs

    def _dynamic_kwstar_value(self, value: AbstractValue) -> AbstractValue:
        current_storage = value.type_set.to_storage_type() if not value.type_set.is_top and not value.type_set.is_bottom else None
        if value.storage_type not in {None, "unknown"} and value.storage_type != current_storage:
            storage = parse_type(value.storage_type)
            if storage.kind != TypeKind.DICT or len(storage.args) != 2 or storage.args[0] != parse_type("str"):
                raise TypeFlowError("dynamic **kwargs requires dict[str, T] or a statically known string-key dict literal")
            return AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(storage.args[1])),
                storage_type=str(storage.args[1]),
                object_ids=value.contained_object_ids,
                contained_object_ids=value.contained_object_ids,
                local_ref_targets=value.local_ref_targets,
                origin="dynamic **kwargs",
            )
        result = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind != TypeKind.DICT or len(member.args) != 2 or member.args[0] != parse_type("str"):
                raise TypeFlowError("dynamic **kwargs requires dict[str, T] or a statically known string-key dict literal")
            result = result.join(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[1])),
                max_members=self.max_variant_members,
            )
        return AbstractValue.from_type_set(
            result,
            object_ids=value.contained_object_ids,
            contained_object_ids=value.contained_object_ids,
            local_ref_targets=value.local_ref_targets,
            origin="dynamic **kwargs",
        )

    def _infer_conditional_expr(self, expr: ConditionalExpr, env: TypeEnv) -> AbstractValue:
        true_env, false_env = self._refine_condition(expr.condition, env)
        true_value = self.infer_expr(expr.true_expr, true_env)
        false_value = self.infer_expr(expr.false_expr, false_env)
        return true_value.join(false_value, max_members=self.max_variant_members)

    def _infer_conditional_expr_for_statement(self, expr: ConditionalExpr, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        condition_value, condition_env = self._infer_expr_for_statement(expr.condition, env)
        self._check_bool_like(condition_value, "conditional expression")
        true_env, false_env = self._refine_condition_after_statement(expr.condition, condition_value, condition_env)
        true_value, true_out = self._infer_expr_for_statement(expr.true_expr, true_env)
        false_value, false_out = self._infer_expr_for_statement(expr.false_expr, false_env)
        value = true_value.join(false_value, max_members=self.max_variant_members)
        out = true_out.join(false_out, max_members=self.max_variant_members)
        return value, out

    def _infer_short_circuit_boolop(self, expr: BinOp, env: TypeEnv) -> AbstractValue:
        left = self.infer_expr(expr.left, env)
        self._check_bool_like(left, f"operator {expr.op}")
        if expr.op == "and":
            right_env, skipped_env = self._refine_condition(expr.left, env)
        else:
            skipped_env, right_env = self._refine_condition(expr.left, env)
        right = AbstractValue.bottom()
        if right_env.reachable:
            right = self.infer_expr(expr.right, right_env)
            self._check_bool_like(right, f"operator {expr.op}")
        const_value = UNKNOWN_CONST
        if expr.op == "and":
            if not right_env.reachable:
                const_value = False
            elif left.const_value is True and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is False:
                const_value = False
        else:
            if not right_env.reachable:
                const_value = True
            elif left.const_value is False and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is True:
                const_value = True
        if not skipped_env.reachable and right.const_value is not UNKNOWN_CONST:
            const_value = right.const_value
        return AbstractValue.of_type("bool", const_value=const_value, origin=f"short-circuit {expr.op}")

    def _infer_short_circuit_boolop_for_statement(self, expr: BinOp, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        left, left_out = self._infer_expr_for_statement(expr.left, env)
        self._check_bool_like(left, f"operator {expr.op}")
        if expr.op == "and":
            right_env, skipped_env = self._refine_condition_after_statement(expr.left, left, left_out)
        else:
            skipped_env, right_env = self._refine_condition_after_statement(expr.left, left, left_out)
        right = AbstractValue.bottom()
        right_out = TypeEnv.unreachable()
        if right_env.reachable:
            right, right_out = self._infer_expr_for_statement(expr.right, right_env)
            self._check_bool_like(right, f"operator {expr.op}")
        out = skipped_env.join(right_out, max_members=self.max_variant_members)
        const_value = UNKNOWN_CONST
        if expr.op == "and":
            if not right_env.reachable:
                const_value = False
            elif left.const_value is True and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is False:
                const_value = False
        else:
            if not right_env.reachable:
                const_value = True
            elif left.const_value is False and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is True:
                const_value = True
        if not skipped_env.reachable and right.const_value is not UNKNOWN_CONST:
            const_value = right.const_value
        return AbstractValue.of_type("bool", const_value=const_value, origin=f"short-circuit {expr.op}"), out
