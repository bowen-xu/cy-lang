"""调用效果、值构造、模式与方法分派。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    ClassDef,
    ClassPatternMatch,
    DELETED_CONST,
    Deref,
    EffectSet,
    Expr,
    FieldAccess,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    HasAttr,
    IndexAccess,
    IsInstance,
    Iterable,
    Literal,
    LiteralPatternMatch,
    MatchPattern,
    MethodCall,
    Name,
    NewObject,
    PlacementArray,
    PlacementNew,
    RefOf,
    SliceExpr,
    SummaryStatus,
    TuplePatternMatch,
    TypeEnv,
    TypeFlowError,
    TypeIs,
    TypeKey,
    TypeKind,
    TypeOf,
    TypeSet,
    UNKNOWN_CONST,
    UnsafeCast,
    VariantCons,
    _dynamic_dict_key_type_set,
    _dynamic_dict_marker_static_key,
    _dynamic_dict_remove_key_marker,
    _is_dynamic_dict_key_marker,
    _is_dynamic_dict_remove_key_marker,
    _is_static_dict_key,
    _normalize_static_dict_entries,
    _slice_const,
    field,
    literal_type,
    parse_type,
    replace,
    type_members_from_storage_type,
    variant_members_in_source_order,
)


class _ValueInferenceMixin:
    """调用效果、值构造、模式与方法分派。"""

    def _apply_invoke_effects(
        self,
        callable_value: AbstractValue,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        kwargs: tuple[tuple[str, AbstractValue], ...] = (),
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = env
        if self._is_type_object_value(callable_value):
            return self._apply_type_object_call_effects_named(
                self._type_object_value_name(callable_value),
                callable_value,
                arg_exprs,
                kwarg_exprs,
                args,
                kwargs,
                current,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        if callable_value.type_set.is_top and self.policy.unknown_external_calls == "allow":
            keyword_values = tuple(value for _, value in kwargs)
            keyword_expr_values = tuple(expr for _, expr in kwarg_exprs)
            return self._apply_unknown_external_call_effects(
                (*arg_exprs, *keyword_expr_values),
                [*args, *keyword_values],
                current,
            )
        type_object_effect_env = self._apply_mixed_type_object_invoke_effects(
            callable_value,
            arg_exprs,
            kwarg_exprs,
            args,
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        missing_definition = False
        for callable_id in sorted(callable_value.callable_ids):
            lambda_def = self._lambda_defs.get(callable_id)
            if lambda_def is None:
                missing_definition = True
                continue
            function, captured_env = lambda_def
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = self._complete_call_exprs(function.params, arg_exprs, kwarg_exprs)
            if ordered is None or ordered_exprs is None:
                continue
            narrowed_args = self._narrow_or_bind_args_for_params(function, ordered, ordered_exprs, env)
            if narrowed_args is None:
                continue
            specialized = self._specialize_function(function, narrowed_args)
            self._record_generic_specialization(function, specialized, narrowed_args)
            if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                continue
            key = self._function_key(specialized, narrowed_args)
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_callable_candidate(function, captured_env, ordered, ordered_exprs, env)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(summary, ordered_exprs, narrowed_args, current, materialization_site=call_site)
        if missing_definition and not kwargs:
            current = self._apply_callable_storage_effects(
                callable_value,
                arg_exprs,
                args,
                current,
                stop_iteration_only=stop_iteration_only,
            )
        if not callable_value.callable_ids:
            if kwargs:
                return current.join(type_object_effect_env, max_members=self.max_variant_members)
            current = self._apply_callable_storage_effects(
                callable_value,
                arg_exprs,
                args,
                current,
                stop_iteration_only=stop_iteration_only,
            )
        current = current.join(type_object_effect_env, max_members=self.max_variant_members)
        return current

    def _apply_mixed_type_object_invoke_effects(
        self,
        callable_value: AbstractValue,
        arg_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = TypeEnv.unreachable()
        for typ in self._callable_signature_members(callable_value):
            if typ.kind != TypeKind.TYPE_OBJECT:
                continue
            narrowed = callable_value.with_type_set(TypeSet.of(typ), origin=f"invoke type object effects {typ}")
            branch = self._apply_type_object_call_effects_named(
                str(typ),
                narrowed,
                arg_exprs,
                kwarg_exprs,
                args,
                kwargs,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
            current = current.join(branch, max_members=self.max_variant_members)
        return current

    def _is_type_object_value(self, value: AbstractValue) -> bool:
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        return bool(self._type_object_value_members(value))

    def _type_object_value_members(self, value: AbstractValue) -> tuple[TypeKey, ...]:
        if value.type_set.is_top or value.type_set.is_bottom:
            return ()
        members: list[TypeKey] = []
        for member in value.type_set.members:
            if member.kind == TypeKind.TYPE_OBJECT:
                members.append(member)
                continue
            if member.kind == TypeKind.VARIANT and member.args and all(arg.kind == TypeKind.TYPE_OBJECT for arg in member.args):
                members.extend(member.args)
                continue
            return ()
        return tuple(dict.fromkeys(members))

    def _type_object_value_name(self, value: AbstractValue) -> str:
        if value.const_value is not UNKNOWN_CONST:
            return str(value.const_value)
        return value.type_set.to_storage_type()

    def _infer_callable_candidate(
        self,
        function: FunctionDef,
        captured_env: TypeEnv,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        call_env: TypeEnv | None = None,
        *,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        narrowed_args = self._narrow_or_bind_args_for_params(function, args, arg_exprs, call_env)
        if narrowed_args is None:
            raise TypeFlowError(f"callable '{function.name}' does not accept argument type(s): {', '.join(arg.type_set.to_storage_type() for arg in args)}")
        original = function
        function = self._specialize_function(function, narrowed_args)
        self._record_generic_specialization(original, function, narrowed_args)
        key = self._function_key(function, narrowed_args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                narrowed_args,
                env=call_env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                narrowed_args,
                env=call_env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(function, key, narrowed_args, base_env=captured_env)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            narrowed_args,
            env=call_env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _infer_callable_storage(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        *,
        expected_return: str | None = None,
    ) -> AbstractValue:
        if callable_value.type_set.is_top:
            return AbstractValue.unknown(origin="invoke")
        result = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in self._callable_signature_members(callable_value):
            if typ.kind != TypeKind.CALLABLE or not typ.args:
                invalid.append(typ)
                continue
            params = typ.args[:-1]
            return_type = typ.args[-1]
            if len(params) != len(args):
                invalid.append(typ)
                continue
            prepared = self._prepare_callable_storage_args(typ, args, arg_exprs, env)
            if prepared is None:
                invalid.append(typ)
                continue
            _, generic_bindings = prepared
            if expected_return is not None and self._callable_type_contains_generic(return_type):
                expected_members = TypeSet.from_iterable(self._annotation_members(expected_return))
                if not self._bind_callable_generic_annotation(return_type, expected_members, generic_bindings):
                    invalid.append(typ)
                    continue
            substituted = self._substitute_callable_type_key(
                return_type,
                {name: value.to_storage_type() for name, value in generic_bindings.items()},
            )
            result = result.join(TypeSet.from_iterable(type_members_from_storage_type(substituted)), max_members=self.max_variant_members)
        if result.is_bottom and invalid:
            raise TypeFlowError(f"callable invoke is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return AbstractValue.from_type_set(result, origin="invoke")

    def _apply_callable_storage_effects(
        self,
        callable_value: AbstractValue,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if callable_value.type_set.is_top:
            return env
        current = env
        for typ in self._callable_signature_members(callable_value):
            prepared = self._prepare_callable_storage_args(typ, args, arg_exprs, env)
            if prepared is None:
                continue
            prepared_args, _ = prepared
            effects = self._callable_effects(typ)
            if stop_iteration_only and not effects.raises_stop_iteration:
                continue
            current = self._apply_effect_set(effects, arg_exprs, prepared_args, current)
        return current

    def _callable_signature_accepts(self, typ: TypeKey, args: list[AbstractValue]) -> bool:
        return self._prepare_callable_storage_args(typ, args, None, None) is not None

    def _prepare_callable_storage_args(
        self,
        typ: TypeKey,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None,
        env: TypeEnv | None,
    ) -> tuple[list[AbstractValue], dict[str, TypeSet]] | None:
        if typ.kind != TypeKind.CALLABLE or not typ.args:
            return None
        params = typ.args[:-1]
        if len(params) != len(args):
            return None
        generic_bindings: dict[str, TypeSet] = {}
        invariant_generic_bindings: set[str] = set()
        prepared_args: list[AbstractValue] = []
        for index, (param_type, arg) in enumerate(zip(params, args, strict=True)):
            candidate = arg
            if self._callable_type_contains_generic(param_type):
                if not self._bind_callable_generic_annotation(
                    param_type,
                    candidate.type_set,
                    generic_bindings,
                    invariant_generic_bindings,
                ):
                    bound = self._autobind_cref_type_arg(
                        param_type,
                        candidate,
                        arg_exprs[index] if arg_exprs is not None else None,
                        env,
                    )
                    if bound is None:
                        return None
                    trial_bindings = dict(generic_bindings)
                    trial_invariant_bindings = set(invariant_generic_bindings)
                    if not self._bind_callable_generic_annotation(
                        param_type,
                        bound.type_set,
                        trial_bindings,
                        trial_invariant_bindings,
                    ):
                        return None
                    generic_bindings = trial_bindings
                    invariant_generic_bindings = trial_invariant_bindings
                    candidate = bound
                prepared_args.append(candidate)
                continue
            narrowed = self._narrow_type_set_to_annotation(candidate.type_set, str(param_type))
            if narrowed.is_bottom:
                numeric = self._coerce_numeric_value_to_declared_primitive((param_type,), candidate)
                if numeric is not None:
                    prepared_args.append(numeric)
                    continue
                bound = self._autobind_cref_type_arg(
                    param_type,
                    candidate,
                    arg_exprs[index] if arg_exprs is not None else None,
                    env,
                )
                if bound is None:
                    return None
                narrowed = self._narrow_type_set_to_annotation(bound.type_set, str(param_type))
                if narrowed.is_bottom:
                    return None
                candidate = bound
            prepared_args.append(candidate.with_type_set(narrowed, origin="callable invoke") if not narrowed.is_bottom else candidate)
        return prepared_args, generic_bindings

    def _autobind_cref_type_arg(
        self,
        param_type: TypeKey,
        arg: AbstractValue,
        arg_expr: Expr | None,
        env: TypeEnv | None,
    ) -> AbstractValue | None:
        if env is None or arg_expr is None or arg.type_set.is_top:
            return None
        if param_type.kind != TypeKind.CREF or not param_type.args:
            return None
        if not self._is_potential_lvalue_expr(arg_expr):
            return None
        target_type = None if self._callable_type_contains_generic(param_type.args[0]) else str(param_type.args[0])
        try:
            bound = self._infer_ref_of(RefOf(arg_expr, kind="cref", target_type=target_type), env)
            return replace(bound, ref_targets=frozenset())
        except TypeFlowError as exc:
            message = str(exc)
            if (
                "cannot assign" in message
                or "reference target" in message
                or "indexed reference target is not addressable" in message
            ):
                return None
            raise

    def _callable_effects(self, typ: TypeKey) -> EffectSet:
        if typ.kind != TypeKind.CALLABLE or not typ.name:
            return EffectSet.empty()
        mutates: set[int] = set()
        escapes: set[int] = set()
        consumes: set[int] = set()
        deletes: set[int] = set()
        raises_stop_iteration = False
        for item in typ.name.split(";"):
            if not item or "=" not in item:
                continue
            key, raw_values = item.split("=", 1)
            if key == "raises":
                raises_stop_iteration = raises_stop_iteration or raw_values == "StopIteration"
                continue
            target = (
                mutates
                if key == "mutates"
                else escapes
                if key == "escapes"
                else consumes
                if key == "consumes"
                else deletes
                if key == "deletes"
                else None
            )
            if target is None:
                continue
            for raw_value in raw_values.split("|"):
                if raw_value:
                    target.add(int(raw_value))
        return EffectSet(
            mutates_params=frozenset(mutates),
            escapes_params=frozenset(escapes),
            consumes_params=frozenset(consumes),
            deletes_params=frozenset(deletes),
            raises_stop_iteration=raises_stop_iteration,
        )

    def _callable_signature_members(self, callable_value: AbstractValue) -> tuple[TypeKey, ...]:
        members: list[TypeKey] = []
        for typ in callable_value.type_set.members:
            if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                candidates = typ.args
            else:
                candidates = (typ,)
            for candidate in candidates:
                resolved = self._resolve_callable_signature_type(candidate)
                if resolved.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                    members.extend(resolved.args)
                else:
                    members.append(resolved)
        return tuple(members)

    def _resolve_callable_signature_type(self, typ: TypeKey) -> TypeKey:
        aliased = self._resolve_import_alias_type(typ)
        resolved = self.type_resolver.resolve(aliased, module=self.current_module)
        resolved = self._resolve_import_alias_type(resolved)
        return self.type_resolver.resolve(resolved, module=self.current_module)

    def _callable_generic_name(self, typ: TypeKey) -> str | None:
        if typ.kind != TypeKind.CLASS or not typ.name:
            return None
        if typ.name in self.classes or typ.name in self.interfaces:
            return None
        return typ.name if typ.name[:1].isupper() and "." not in typ.name else None

    def _callable_type_contains_generic(self, typ: TypeKey) -> bool:
        if self._callable_generic_name(typ) is not None:
            return True
        return any(self._callable_type_contains_generic(arg) for arg in typ.args)

    def _bind_callable_generic_annotation(
        self,
        pattern: TypeKey,
        actual: TypeSet,
        bindings: dict[str, TypeSet],
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        if actual.is_bottom or actual.is_top:
            return True
        merged = dict(bindings)
        merged_invariant_bindings: set[str] = set(invariant_bindings or ())
        for actual_member in self._generic_actual_members(actual):
            trial = dict(bindings)
            trial_invariant_bindings = set(invariant_bindings or ())
            if not self._bind_callable_generic_member(
                pattern,
                actual_member,
                trial,
                invariant_context=False,
                invariant_bindings=trial_invariant_bindings,
            ):
                return False
            for name, value in trial.items():
                merged[name] = (
                    merged[name].join(value, max_members=self.max_variant_members)
                    if name in merged
                    else value
                )
            merged_invariant_bindings.update(trial_invariant_bindings)
        bindings.update(merged)
        if invariant_bindings is not None:
            invariant_bindings.update(merged_invariant_bindings)
        return True

    def _bind_callable_generic_member(
        self,
        pattern: TypeKey,
        actual: TypeKey,
        bindings: dict[str, TypeSet],
        *,
        invariant_context: bool,
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        generic_name = self._callable_generic_name(pattern)
        if generic_name is not None:
            value = TypeSet.of(actual)
            if (
                (invariant_context or (invariant_bindings is not None and generic_name in invariant_bindings))
                and generic_name in bindings
                and bindings[generic_name] != value
            ):
                return False
            if invariant_context and invariant_bindings is not None:
                invariant_bindings.add(generic_name)
            bindings[generic_name] = (
                bindings[generic_name].join(value, max_members=self.max_variant_members)
                if generic_name in bindings
                else value
            )
            return True
        if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for option in pattern.args:
                trial = dict(bindings)
                trial_invariant_bindings = set(invariant_bindings or ())
                if self._bind_callable_generic_member(
                    option,
                    actual,
                    trial,
                    invariant_context=invariant_context,
                    invariant_bindings=trial_invariant_bindings,
                ):
                    bindings.update(trial)
                    if invariant_bindings is not None:
                        invariant_bindings.update(trial_invariant_bindings)
                    return True
            return False
        if pattern.args:
            if pattern.kind != actual.kind or len(pattern.args) != len(actual.args):
                return False
            nested_invariant = invariant_context or pattern.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.DICT,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.REF,
                TypeKind.UREF,
            }
            for pattern_arg, actual_arg in zip(pattern.args, actual.args, strict=True):
                if not self._bind_callable_generic_member(
                    pattern_arg,
                    actual_arg,
                    bindings,
                    invariant_context=nested_invariant,
                    invariant_bindings=invariant_bindings,
                ):
                    return False
            return True
        return self._type_assignable_to(actual, pattern)

    def _substitute_callable_type_key(self, typ: TypeKey, bindings: dict[str, str]) -> TypeKey:
        generic_name = self._callable_generic_name(typ)
        if generic_name is not None:
            return parse_type(bindings[generic_name]) if generic_name in bindings else parse_type("unknown")
        if not typ.args:
            return typ
        return TypeKey(
            typ.kind,
            name=typ.name,
            args=tuple(self._substitute_callable_type_key(arg, bindings) for arg in typ.args),
            module=typ.module,
        )

    def _infer_slice_expr(self, expr: SliceExpr, env: TypeEnv) -> AbstractValue:
        for part_name, part in (("start", expr.start), ("stop", expr.stop), ("step", expr.step)):
            if part is None:
                continue
            value = self.infer_expr(part, env)
            self._check_int_index(value, f"slice {part_name}")
        return AbstractValue.of_type("slice", const_value=expr if self._slice_has_constant_bounds(expr) else UNKNOWN_CONST, origin="slice")

    def _infer_index_access(self, expr: IndexAccess, env: TypeEnv) -> AbstractValue:
        receiver = self.infer_expr(expr.receiver, env)
        index = self.infer_expr(expr.index, env)
        value = self._index_access_with_values(expr, receiver, index, env)
        return self._reject_deallocated_region_value(value, env, "index access")

    def _index_access_with_values(
        self,
        expr: IndexAccess,
        receiver: AbstractValue,
        index: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        if receiver.type_set.is_top:
            return AbstractValue.unknown(origin="index")
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        slice_expr = self._index_slice_expr(expr, index)
        if slice_expr is not None and self._static_slice_step_is_zero(slice_expr):
            raise TypeFlowError("slice step cannot be 0")
        index_has_slice = slice_expr is not None or self._is_slice_value(index)
        index_only_slice = (
            not index.type_set.is_top
            and not index.type_set.is_bottom
            and index.type_set.members == frozenset({parse_type("slice")})
        )
        for typ in receiver.type_set.members:
            if index_has_slice:
                sliced = self._slice_result_type(receiver, typ, slice_expr) if slice_expr is not None else self._dynamic_slice_result_type(receiver, typ)
                if sliced is None:
                    sequence_value = self._infer_sequence_getitem(receiver, typ, index, env)
                    if sequence_value is None:
                        invalid.append(typ)
                    else:
                        result = result.join(sequence_value, max_members=self.max_variant_members)
                else:
                    slice_value = (
                        self._slice_access_value(expr, typ, receiver, slice_expr, sliced)
                        if slice_expr is not None
                        else self._dynamic_slice_access_value(expr, typ, receiver, sliced)
                    )
                    result = result.join(slice_value, max_members=self.max_variant_members)
                if index_only_slice:
                    continue
            if typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and typ.args:
                inner = self._read_ref_like_value(
                    receiver.with_type_set(TypeSet.of(typ), origin="index ref-like receiver")
                )
                if self._value_may_support_index_access(inner):
                    result = result.join(
                        self._index_access_with_values(expr, inner, index, env),
                        max_members=self.max_variant_members,
                    )
                else:
                    storage_members = type_members_from_storage_type(typ.args[0])
                    result = result.join(
                        AbstractValue.from_type_set(
                            TypeSet.from_iterable(storage_members),
                            object_ids=receiver.contained_object_ids,
                            local_ref_targets=(
                                receiver.local_ref_targets
                                if any(self._is_ref_like_type(member) for member in storage_members)
                                else frozenset()
                            ),
                            origin="index",
                        ),
                        max_members=self.max_variant_members,
                    )
            elif typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY} and typ.args:
                precise = self._static_list_index_value(receiver, index) if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY} else None
                if precise is not None:
                    result = result.join(precise.with_type_set(precise.type_set, origin="index"), max_members=self.max_variant_members)
                else:
                    element_type = self._single_container_element_storage(receiver, typ.kind) or str(typ.args[0])
                    result = result.join(
                        AbstractValue.from_type_set(
                            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
                            object_ids=receiver.contained_object_ids,
                            local_ref_targets=receiver.local_ref_targets,
                            origin="index",
                        ),
                        max_members=self.max_variant_members,
                    )
            elif typ.kind == TypeKind.TUPLE:
                if isinstance(index.const_value, int):
                    position = index.const_value
                    if position < 0:
                        position += len(typ.args)
                    if position < 0 or position >= len(typ.args):
                        raise TypeFlowError(f"tuple index {index.const_value} is out of range for {typ}")
                    precise = self._static_tuple_index_value(receiver, position)
                    if precise is not None:
                        result = result.join(
                            precise.with_type_set(
                                TypeSet.from_iterable(type_members_from_storage_type(typ.args[position])),
                                origin="index",
                            ),
                            max_members=self.max_variant_members,
                        )
                        continue
                    result = result.join(
                        AbstractValue.from_type_set(
                            TypeSet.from_iterable(type_members_from_storage_type(typ.args[position])),
                            object_ids=self._tuple_index_contained_object_ids(receiver, (typ.args[position],)),
                            local_ref_targets=self._tuple_index_local_ref_targets(receiver, (typ.args[position],)),
                            origin="index",
                        ),
                        max_members=self.max_variant_members,
                    )
                else:
                    result = result.join(
                        AbstractValue.from_type_set(
                            TypeSet.from_iterable(typ.args),
                            object_ids=receiver.contained_object_ids,
                            local_ref_targets=self._tuple_index_local_ref_targets(receiver, typ.args),
                            origin="index",
                        ),
                        max_members=self.max_variant_members,
                    )
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                key_type_key, value_type_key = self._dict_receiver_key_value_types(receiver, typ)
                key_type = str(key_type_key)
                value_type = str(value_type_key)
                if not self._type_set_assignable_to(index.type_set, key_type):
                    raise TypeFlowError(f"dict index expects key type {key_type_key}, got {index.type_set.to_storage_type()}")
                self._check_hashable_value(index, "dict key")
                precise = self._static_dict_key_value(receiver, index)
                if precise is not None:
                    result = result.join(precise.with_type_set(precise.type_set, origin="index"), max_members=self.max_variant_members)
                else:
                    result = result.join(self._dict_possible_read_value(receiver, value_type, "index", index), max_members=self.max_variant_members)
            else:
                sequence_value = self._infer_sequence_getitem(receiver, typ, index, env)
                if sequence_value is None:
                    invalid.append(typ)
                else:
                    result = result.join(sequence_value, max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"index access is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        self._reject_deleted_slot_value(result, "index slot")
        return result

    def _value_may_support_index_access(self, value: AbstractValue) -> bool:
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        return any(self._type_may_support_index_access(member) for member in value.type_set.members)

    def _type_may_support_index_access(self, typ: TypeKey) -> bool:
        if self._is_ref_like_type(typ):
            return any(self._type_may_support_index_access(member) for member in type_members_from_storage_type(typ.args[0]))
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY, TypeKind.TUPLE, TypeKind.DICT}:
            return True
        return any(self._lookup_method(class_def, "__getitem__") is not None for class_def in self._dispatch_classes_for_type(typ))

    def _index_slice_expr(self, expr: IndexAccess, index: AbstractValue) -> SliceExpr | None:
        if isinstance(expr.index, SliceExpr):
            return expr.index
        if isinstance(index.const_value, SliceExpr):
            return index.const_value
        return None

    def _static_slice_step_is_zero(self, expr: SliceExpr) -> bool:
        return isinstance(expr.step, Literal) and isinstance(expr.step.value, int) and expr.step.value == 0

    def _static_dict_key_value(self, receiver: AbstractValue, index: AbstractValue) -> AbstractValue | None:
        entries = self._static_dict_entries(receiver)
        if entries is None or index.const_value is UNKNOWN_CONST:
            return None
        if not _is_static_dict_key(index.const_value):
            return None
        for key, value in reversed(entries):
            if _is_dynamic_dict_key_marker(key):
                if self._type_sets_may_overlap(
                    _dynamic_dict_key_type_set(key),
                    TypeSet.of(literal_type(index.const_value)),
                ):
                    return None
                continue
            if key == index.const_value:
                return value
        return None

    def _static_dict_key_present(self, receiver: AbstractValue, index: AbstractValue) -> bool | None:
        entries = self._static_dict_entries(receiver)
        if entries is None or index.const_value is UNKNOWN_CONST:
            return None
        if not _is_static_dict_key(index.const_value):
            return None
        state: bool | None = False
        index_type = TypeSet.of(literal_type(index.const_value))
        for key, _ in entries:
            if _is_dynamic_dict_key_marker(key):
                marker_static_key = _dynamic_dict_marker_static_key(key)
                if marker_static_key is not UNKNOWN_CONST and marker_static_key != index.const_value:
                    continue
                if not self._type_sets_may_overlap(_dynamic_dict_key_type_set(key), index_type):
                    continue
                if _is_dynamic_dict_remove_key_marker(key):
                    if state is True or state is None:
                        state = None
                else:
                    if state is False:
                        state = None
                continue
            if key == index.const_value:
                state = True
        return state

    def _static_dict_dynamic_key_cannot_match(self, entries: tuple[tuple[object, AbstractValue], ...], index: AbstractValue) -> bool:
        if index.const_value is not UNKNOWN_CONST:
            return False
        if index.type_set.is_top or index.type_set.is_bottom:
            return False
        for key, _ in entries:
            key_type = _dynamic_dict_key_type_set(key) if _is_dynamic_dict_key_marker(key) else TypeSet.of(literal_type(key))
            if self._type_sets_may_overlap(key_type, index.type_set):
                return False
        return True

    def _static_dict_dynamic_value_cannot_match(self, entries: tuple[tuple[object, AbstractValue], ...], value: AbstractValue) -> bool:
        if value.const_value is not UNKNOWN_CONST:
            return False
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        for _, entry in entries:
            if self._type_sets_may_overlap(entry.type_set, value.type_set):
                return False
        return True

    def _static_dict_entry_key_may_match(self, key: object, key_value: AbstractValue) -> bool:
        if key_value.const_value is not UNKNOWN_CONST:
            if not _is_static_dict_key(key_value.const_value):
                return False
            if _is_dynamic_dict_key_marker(key):
                marker_static_key = _dynamic_dict_marker_static_key(key)
                if marker_static_key is not UNKNOWN_CONST:
                    return marker_static_key == key_value.const_value
                return self._type_sets_may_overlap(
                    _dynamic_dict_key_type_set(key),
                    TypeSet.of(literal_type(key_value.const_value)),
                )
            return key == key_value.const_value
        if key_value.type_set.is_top or key_value.type_set.is_bottom:
            return False
        key_type = _dynamic_dict_key_type_set(key) if _is_dynamic_dict_key_marker(key) else TypeSet.of(literal_type(key))
        return self._type_sets_may_overlap(key_type, key_value.type_set)

    def _static_dict_dynamic_remove_entries(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        key_value: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        if key_value.const_value is not UNKNOWN_CONST or key_value.type_set.is_top or key_value.type_set.is_bottom:
            return None
        possible = AbstractValue.bottom()
        for key, value in entries:
            key_type = _dynamic_dict_key_type_set(key) if _is_dynamic_dict_key_marker(key) else TypeSet.of(literal_type(key))
            if self._type_sets_may_overlap(key_type, key_value.type_set):
                possible = possible.join(value, max_members=self.max_variant_members)
        if possible.type_set.is_bottom:
            return entries
        marker_value = possible.with_type_set(possible.type_set, origin="dict dynamic remove value")
        return _normalize_static_dict_entries((*entries, (_dynamic_dict_remove_key_marker(key_value), marker_value)))

    def _static_dict_possible_values(self, receiver: AbstractValue, key_value: AbstractValue | None = None) -> AbstractValue | None:
        entries = self._static_dict_entries(receiver)
        if entries is None:
            return None
        if key_value is not None:
            if (
                (key_value.const_value is not UNKNOWN_CONST and not _is_static_dict_key(key_value.const_value))
                or (key_value.const_value is UNKNOWN_CONST and (key_value.type_set.is_top or key_value.type_set.is_bottom))
            ):
                return None
            latest_by_key = {}
            for key, value in entries:
                if not self._static_dict_entry_key_may_match(key, key_value):
                    continue
                if key_value.const_value is UNKNOWN_CONST or _is_dynamic_dict_key_marker(key):
                    value = replace(value, const_value=UNKNOWN_CONST)
                latest_by_key[key] = value
        else:
            latest_by_key = {}
            for key, value in entries:
                latest_by_key[key] = value
        result = AbstractValue.bottom()
        for value in latest_by_key.values():
            result = result.join(value, max_members=self.max_variant_members)
        return result if not result.type_set.is_bottom else None

    def _static_dict_popitem_value(
        self,
        receiver: AbstractValue,
        key_storage_type: str,
        value_storage_type: str,
    ) -> AbstractValue:
        result_type = f"tuple[{key_storage_type}, {value_storage_type}]"
        entries = self._static_dict_entries(receiver)
        if entries:
            key, value = entries[-1]
            if _is_dynamic_dict_key_marker(key):
                return AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(result_type)),
                    local_ref_targets=receiver.local_ref_targets | value.local_ref_targets,
                    contained_object_ids=receiver.contained_object_ids | value.contained_object_ids,
                    origin="dict.popitem",
                )
            key_value = AbstractValue.of_type(key_storage_type, const_value=key, origin="dict.popitem key")
            tuple_entries = (key_value, value.with_type_set(value.type_set, origin="dict.popitem value"))
            return AbstractValue.of_type(
                result_type,
                const_value=self._tuple_const_from_values(tuple_entries),
                local_ref_targets=self._values_local_ref_targets(tuple_entries) | receiver.local_ref_targets,
                contained_object_ids=self._values_contained_object_ids(tuple_entries) | receiver.contained_object_ids,
                origin="dict.popitem",
            )
        if entries == ():
            raise TypeFlowError("dict.popitem on statically empty dict")
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(result_type)),
            object_ids=receiver.contained_object_ids,
            contained_object_ids=receiver.contained_object_ids,
            local_ref_targets=receiver.local_ref_targets,
            origin="dict.popitem",
        )

    def _dict_possible_read_value(
        self,
        receiver: AbstractValue,
        value_storage_type: str,
        origin: str,
        key_value: AbstractValue | None = None,
    ) -> AbstractValue:
        possible = self._static_dict_possible_values(receiver, key_value)
        if possible is None:
            return AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(value_storage_type)),
                object_ids=receiver.contained_object_ids,
                local_ref_targets=receiver.local_ref_targets,
                origin=origin,
            )
        if receiver.local_ref_targets:
            possible = replace(
                possible,
                local_ref_targets=possible.local_ref_targets | receiver.local_ref_targets,
            )
        if receiver.contained_object_ids:
            possible = replace(
                possible,
                object_ids=possible.object_ids | receiver.contained_object_ids,
            )
        return possible.with_type_set(possible.type_set, origin=origin)

    def _static_tuple_index_value(self, receiver: AbstractValue, position: int) -> AbstractValue | None:
        entries = self._static_tuple_entries(receiver)
        if entries is not None:
            if position < 0 or position >= len(entries):
                return None
            return entries[position]
        const_tuple = self._tuple_runtime_const(receiver)
        if isinstance(const_tuple, tuple) and 0 <= position < len(const_tuple):
            return AbstractValue.of_type(literal_type(const_tuple[position]), const_value=const_tuple[position], origin="tuple index")
        if position < 0:
            return None
        return None

    def _static_tuple_entries(self, receiver: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if not isinstance(receiver.const_value, tuple) or len(receiver.const_value) != 3:
            return None
        marker, _, entries = receiver.const_value
        if marker != "tuple_static" or not isinstance(entries, tuple):
            return None
        if not all(isinstance(entry, AbstractValue) for entry in entries):
            return None
        return entries

    def _static_tuple_search_entries(self, receiver: AbstractValue, typ: TypeKey) -> tuple[AbstractValue, ...] | None:
        entries = self._static_tuple_entries(receiver)
        if entries is not None:
            return entries
        const_tuple = self._tuple_runtime_const(receiver)
        if not isinstance(const_tuple, tuple) or len(const_tuple) != len(typ.args):
            return None
        return tuple(
            AbstractValue.of_type(str(element_type), const_value=item, origin="tuple search item")
            for element_type, item in zip(typ.args, const_tuple, strict=True)
        )

    def _tuple_runtime_const(self, receiver: AbstractValue) -> object:
        if not isinstance(receiver.const_value, tuple):
            return receiver.const_value
        if len(receiver.const_value) == 3 and receiver.const_value[0] == "tuple_static":
            return receiver.const_value[1]
        return receiver.const_value

    def _static_list_index_value(self, receiver: AbstractValue, index: AbstractValue) -> AbstractValue | None:
        entries = self._static_list_entries(receiver)
        if not isinstance(index.const_value, int):
            return None
        if entries is not None:
            position = index.const_value
            if position < 0:
                position += len(entries)
            if position < 0 or position >= len(entries):
                raise TypeFlowError(f"list index {index.const_value} is out of range")
            return entries[position]
        prefix = self._static_list_prefix_entries(receiver)
        if prefix is not None and index.const_value >= 0 and index.const_value < len(prefix):
            return prefix[index.const_value]
        return None

    def _static_list_pop_value(
        self,
        receiver: AbstractValue,
        args: list[AbstractValue],
        element_type: str,
    ) -> AbstractValue:
        entries = self._static_list_entries(receiver)
        if entries:
            if not args:
                return entries[-1].with_type_set(entries[-1].type_set, origin="list.pop")
            if len(args) == 1 and isinstance(args[0].const_value, int):
                position = args[0].const_value
                if position < 0:
                    position += len(entries)
                if position < 0 or position >= len(entries):
                    raise TypeFlowError(f"list index {args[0].const_value} is out of range")
                return entries[position].with_type_set(entries[position].type_set, origin="list.pop")
            if len(args) == 1 and self._type_set_assignable_to(args[0].type_set, "int64"):
                value = AbstractValue.bottom()
                for entry in entries:
                    value = value.join(entry, max_members=self.max_variant_members)
                return value.with_type_set(value.type_set, origin="list.pop")
        if entries == ():
            raise TypeFlowError("list.pop on statically empty list")
        prefix = self._static_list_prefix_entries(receiver)
        if prefix is not None and len(args) == 1 and isinstance(args[0].const_value, int):
            position = args[0].const_value
            if position >= 0 and position < len(prefix):
                return prefix[position].with_type_set(prefix[position].type_set, origin="list.pop")
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
            object_ids=receiver.contained_object_ids,
            local_ref_targets=receiver.local_ref_targets,
            origin="list.pop",
        )

    def _static_set_pop_value(self, receiver: AbstractValue, element_type: str) -> AbstractValue:
        entries = self._static_list_entries(receiver)
        if entries:
            value = AbstractValue.bottom()
            for entry in entries:
                value = value.join(entry, max_members=self.max_variant_members)
            return value.with_type_set(value.type_set, origin="set.pop")
        if entries == ():
            raise TypeFlowError("set.pop on statically empty set")
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
            object_ids=receiver.contained_object_ids,
            local_ref_targets=receiver.local_ref_targets,
            origin="set.pop",
        )

    def _static_list_entries(self, receiver: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if receiver.const_value is UNKNOWN_CONST or not isinstance(receiver.const_value, tuple):
            return None
        entries: list[AbstractValue] = []
        for item in receiver.const_value:
            if not isinstance(item, AbstractValue):
                return None
            entries.append(item)
        return tuple(entries)

    def _list_prefix_const(
        self,
        entries: Iterable[AbstractValue],
        *,
        tail_local_ref_targets: frozenset[str] = frozenset(),
        tail_contained_object_ids: frozenset[str] = frozenset(),
        tail_child_facts_known: bool = False,
    ) -> tuple[str, tuple[AbstractValue, ...]] | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]:
        prefix = tuple(entries)
        if tail_child_facts_known or tail_local_ref_targets or tail_contained_object_ids:
            return ("list_prefix", prefix, tail_local_ref_targets, tail_contained_object_ids)
        return ("list_prefix", prefix)

    def _static_list_prefix_entries(self, receiver: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if not isinstance(receiver.const_value, tuple) or len(receiver.const_value) not in {2, 4}:
            return None
        marker, entries = receiver.const_value[:2]
        if marker != "list_prefix" or not isinstance(entries, tuple):
            return None
        for item in entries:
            if not isinstance(item, AbstractValue):
                return None
        return entries

    def _static_list_prefix_tail_child_facts(
        self,
        receiver: AbstractValue,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        if not isinstance(receiver.const_value, tuple) or len(receiver.const_value) != 4:
            return None
        marker, entries, local_ref_targets, contained_object_ids = receiver.const_value
        if marker != "list_prefix" or not isinstance(entries, tuple):
            return None
        if not isinstance(local_ref_targets, frozenset) or not isinstance(contained_object_ids, frozenset):
            return None
        return local_ref_targets, contained_object_ids

    def _list_prefix_const_preserving_tail(
        self,
        receiver: AbstractValue,
        entries: Iterable[AbstractValue],
    ) -> tuple[str, tuple[AbstractValue, ...]] | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]:
        tail_facts = self._static_list_prefix_tail_child_facts(receiver)
        if tail_facts is None:
            return self._list_prefix_const(entries)
        tail_local_ref_targets, tail_contained_object_ids = tail_facts
        return self._list_prefix_const(
            entries,
            tail_local_ref_targets=tail_local_ref_targets,
            tail_contained_object_ids=tail_contained_object_ids,
            tail_child_facts_known=True,
        )

    def _receiver_has_kind(self, receiver: AbstractValue, kind: TypeKind) -> bool:
        return any(member.kind == kind for member in receiver.type_set.members)

    def _static_dict_entries(self, receiver: AbstractValue) -> tuple[tuple[object, AbstractValue], ...] | None:
        if receiver.const_value is UNKNOWN_CONST or not isinstance(receiver.const_value, tuple):
            return None
        entries: list[tuple[object, AbstractValue]] = []
        for item in receiver.const_value:
            if not isinstance(item, tuple) or len(item) != 2:
                return None
            key, value = item
            if not (_is_static_dict_key(key) or _is_dynamic_dict_key_marker(key)) or not isinstance(value, AbstractValue):
                return None
            entries.append((key, value))
        return _normalize_static_dict_entries(tuple(entries))

    def _infer_sequence_getitem(
        self,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        index: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue | None:
        raw = self._infer_sequence_getitem_raw(receiver, receiver_type, index, env)
        return self._read_sequence_item_value(raw) if raw is not None else None

    def _infer_sequence_getitem_raw(
        self,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        index: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue | None:
        if self._is_ref_like_type(receiver_type):
            inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __getitem__ ref receiver"))
            result = AbstractValue.bottom()
            matched = False
            for inner_type in inner.type_set.members:
                item = self._infer_sequence_getitem_raw(inner, inner_type, index, env)
                if item is None:
                    continue
                matched = True
                result = result.join(item, max_members=self.max_variant_members)
            return result if matched else None
        result = AbstractValue.bottom()
        matched = False
        narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __getitem__ receiver")
        for class_def in self._dispatch_classes_for_type(receiver_type):
            method = self._lookup_method(class_def, "__getitem__")
            if method is None:
                continue
            narrowed = self._narrow_args_for_params(method, [narrowed_receiver, index])
            if narrowed is None:
                continue
            matched = True
            item = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:], env=env)
            result = result.join(item, max_members=self.max_variant_members)
        return result if matched else None

    def _sequence_getitem_may_raise_stop_iteration(self, receiver: AbstractValue, index: AbstractValue, env: TypeEnv | None) -> bool:
        if receiver.type_set.is_top:
            return True
        current = env or TypeEnv()
        saw_applicable = False
        for receiver_type in receiver.type_set.members:
            if self._is_builtin_indexable_type(receiver_type):
                saw_applicable = True
                continue
            if self._is_ref_like_type(receiver_type):
                inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __getitem__ ref receiver"))
                inner_result = self._sequence_getitem_may_raise_stop_iteration(inner, index, env)
                saw_applicable = saw_applicable or inner_result or self._value_may_support_index_access(inner)
                if inner_result:
                    return True
                continue
            receiver_value = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __getitem__ receiver")
            for class_def in self._dispatch_classes_for_type(receiver_type):
                for method in self._lookup_methods(class_def, "__getitem__"):
                    prepared = self._prepare_method_call(method, receiver_value, [index], (None,), current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, _, _ = prepared
                    saw_applicable = True
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
        return env is None and not saw_applicable

    def _apply_sequence_getitem_effects(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index_expr: Expr,
        index: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                current = self._apply_unknown_external_call_effects((index_expr,), [index], current)
            return current
        current = env
        for receiver_type in receiver.type_set.members:
            if self._is_builtin_indexable_type(receiver_type):
                continue
            if self._is_ref_like_type(receiver_type):
                inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __getitem__ ref receiver"))
                current = self._apply_sequence_getitem_effects(
                    receiver_expr,
                    inner,
                    index_expr,
                    index,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            receiver_value = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __getitem__ receiver")
            for class_def in self._dispatch_classes_for_type(receiver_type):
                for method in self._lookup_methods(class_def, "__getitem__"):
                    prepared = self._prepare_method_call(method, receiver_value, [index], (index_expr,), current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, narrowed_tail = prepared
                    if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                        continue
                    call_args = [narrowed_receiver, *narrowed_tail]
                    key = FunctionKey(
                        name=f"{class_def.name}.{specialized.name}",
                        arg_storage_types=self._arg_storage_signature(call_args),
                        module=specialized.module,
                        param_signature=tuple(param.annotation for param in specialized.params),
                    )
                    summary = self._summaries.get(key)
                    if summary is None:
                        self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_tail)
                        summary = self._summaries.get(key)
                    if summary is not None:
                        current = self._apply_summary_effects(
                            summary,
                            (receiver_expr, index_expr),
                            call_args,
                            current,
                            materialization_site=f"getitem:{id(receiver_expr)}:{id(index_expr)}",
                        )
        return current

    def _sequence_setitem_may_raise_stop_iteration(
        self,
        receiver: AbstractValue,
        index: AbstractValue,
        value: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        if receiver.type_set.is_top:
            return True
        current = env or TypeEnv()
        saw_applicable = False
        for receiver_type in receiver.type_set.members:
            if self._is_builtin_indexable_type(receiver_type):
                saw_applicable = True
                continue
            if self._is_ref_like_type(receiver_type):
                inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ ref receiver"))
                inner_result = self._sequence_setitem_may_raise_stop_iteration(inner, index, value, env)
                saw_applicable = saw_applicable or inner_result or self._value_may_support_index_access(inner)
                if inner_result:
                    return True
                continue
            receiver_value = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ receiver")
            for class_def in self._dispatch_classes_for_type(receiver_type):
                for method in self._lookup_methods(class_def, "__setitem__"):
                    prepared = self._prepare_method_call(method, receiver_value, [index, value], None, current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, _, _ = prepared
                    saw_applicable = True
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
                for method in self._lookup_methods(class_def, "__getitem__"):
                    prepared = self._prepare_method_call(method, receiver_value, [index], None, current, class_def=class_def)
                    if prepared is None:
                        continue
                    saw_applicable = True
                    specialized, _, _ = prepared
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
        return env is None and not saw_applicable

    def _apply_sequence_setitem_effects(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index_expr: Expr,
        index: AbstractValue,
        value_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                current = self._apply_unknown_external_call_effects((index_expr, value_expr), [index, value], current)
            return current
        current = env
        for receiver_type in receiver.type_set.members:
            if self._is_builtin_indexable_type(receiver_type):
                continue
            if self._is_ref_like_type(receiver_type):
                inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ ref receiver"))
                current = self._apply_sequence_setitem_effects(receiver_expr, inner, index_expr, index, value_expr, value, current)
                continue
            receiver_value = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ receiver")
            for class_def in self._dispatch_classes_for_type(receiver_type):
                matched_setitem = False
                for method in self._lookup_methods(class_def, "__setitem__"):
                    prepared = self._prepare_method_call(
                        method,
                        receiver_value,
                        [index, value],
                        (index_expr, value_expr),
                        current,
                        class_def=class_def,
                    )
                    if prepared is None:
                        continue
                    matched_setitem = True
                    specialized, narrowed_receiver, narrowed_tail = prepared
                    current = self._apply_prepared_protocol_method_effects(
                        class_def,
                        specialized,
                        [narrowed_receiver, *narrowed_tail],
                        (receiver_expr, index_expr, value_expr),
                        current,
                        materialization_site=f"setitem:{id(receiver_expr)}:{id(index_expr)}:{id(value_expr)}",
                    )
                if matched_setitem:
                    continue
                for method in self._lookup_methods(class_def, "__getitem__"):
                    prepared = self._prepare_method_call(method, receiver_value, [index], (index_expr,), current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, narrowed_tail = prepared
                    call_args = [narrowed_receiver, *narrowed_tail]
                    call_exprs = (receiver_expr, index_expr)
                    current = self._apply_prepared_protocol_method_effects(
                        class_def,
                        specialized,
                        call_args,
                        call_exprs,
                        current,
                        materialization_site=f"getitem:setitem:{id(receiver_expr)}:{id(index_expr)}",
                    )
                    current = self._assign_sequence_getitem_ref_return(
                        class_def,
                        specialized,
                        call_args,
                        call_exprs,
                        value,
                        current,
                        materialization_site=f"getitem:setitem:{id(receiver_expr)}:{id(index_expr)}",
                    )
        return current

    def _assign_sequence_getitem_ref_return(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        value: AbstractValue,
        env: TypeEnv,
        *,
        materialization_site: str,
    ) -> TypeEnv:
        key = FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=self._arg_storage_signature(call_args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )
        summary = self._summaries.get(key)
        if summary is None:
            self._solve_prepared_method_summary(class_def, method, call_args)
            summary = self._summaries.get(key)
        if summary is None:
            return env
        ref_value = self._materialize_summary_return(
            summary.return_value,
            key,
            call_args,
            materialization_site=materialization_site,
        )
        if self._writable_ref_value_type_set(ref_value) is None:
            return env
        current = env
        handled = False
        param_exprs = {
            param.name: arg_exprs[index]
            for index, param in enumerate(method.params[: len(arg_exprs)])
        }
        param_values = {
            param.name: call_args[index]
            for index, param in enumerate(method.params[: len(call_args)])
        }
        for target in sorted(summary.return_value.ref_targets):
            target_expr = param_exprs.get(target)
            if target_expr is None:
                continue
            current = self._assign_lvalue_expr_value(target_expr, value, current)
            handled = True
        for target in sorted(summary.return_value.lvalue_targets, key=repr):
            next_env = self._assign_mapped_summary_lvalue_target(target, param_exprs, param_values, value, current)
            if next_env is current:
                continue
            current = next_env
            handled = True
        if handled:
            return current
        return self._assign_known_ref_value(ref_value, None, value, current)

    def _assign_mapped_summary_lvalue_target(
        self,
        target: tuple[object, ...],
        param_exprs: dict[str, Expr],
        param_values: dict[str, AbstractValue],
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not target:
            return env
        kind = target[0]
        if kind == "field" and len(target) == 3 and isinstance(target[2], str):
            receiver_expr = self._mapped_summary_lvalue_owner_expr(target[1], param_exprs)
            return self._assign_field_value(receiver_expr, target[2], value, env) if receiver_expr is not None else env
        if kind == "index" and len(target) == 3:
            receiver_expr = self._mapped_summary_lvalue_owner_expr(target[1], param_exprs)
            if receiver_expr is None:
                return env
            return self._assign_index_value(
                receiver_expr,
                Literal(target[2]),
                value,
                env,
                allow_tuple_index_assignment=True,
            )
        if kind == "index_dynamic" and len(target) in {2, 3}:
            receiver_expr = self._mapped_summary_lvalue_owner_expr(target[1], param_exprs)
            if receiver_expr is None:
                return env
            if len(target) == 3:
                index_value = self._mapped_summary_dynamic_index_value(target[2], param_values)
                if index_value is not None:
                    return self._assign_index_value(
                        receiver_expr,
                        Literal(index_value.const_value),
                        value,
                        env,
                        allow_tuple_index_assignment=True,
                    )
            receiver = self.infer_expr(receiver_expr, env)
            current = env.invalidate_value_fields(receiver)
            return self._clear_static_container_facts(receiver_expr, receiver, current, extra_values=(value,))
        return env

    def _mapped_summary_dynamic_index_value(
        self,
        marker: object,
        param_values: dict[str, AbstractValue],
    ) -> AbstractValue | None:
        if isinstance(marker, Name):
            value = param_values.get(marker.name)
            if value is None or value.const_value is UNKNOWN_CONST:
                return None
            try:
                hash(value.const_value)
            except TypeError:
                return None
            return value
        if isinstance(marker, Literal):
            try:
                hash(marker.value)
            except TypeError:
                return None
            return AbstractValue.of_type(literal_type(marker.value), const_value=marker.value, origin="summary dynamic index")
        return None

    def _mapped_summary_lvalue_owner_expr(self, owner: object, param_exprs: dict[str, Expr]) -> Expr | None:
        if isinstance(owner, str):
            return param_exprs.get(owner)
        if not isinstance(owner, tuple) or not owner:
            return None
        kind = owner[0]
        if kind == "field" and len(owner) == 3 and isinstance(owner[2], str):
            receiver = self._mapped_summary_lvalue_owner_expr(owner[1], param_exprs)
            return FieldAccess(receiver, owner[2]) if receiver is not None else None
        if kind == "index" and len(owner) == 3:
            receiver = self._mapped_summary_lvalue_owner_expr(owner[1], param_exprs)
            return IndexAccess(receiver, Literal(owner[2])) if receiver is not None else None
        return None

    def _assign_lvalue_expr_value(self, target: Expr, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if isinstance(target, Name):
            existing = env.lookup(target.name)
            if existing is not None and existing.declared_type is not None:
                self._check_assignable(existing.declared_type, value)
            return env.assign(
                target.name,
                value,
                declared_type=existing.declared_type if existing else None,
                storage_type=existing.storage_type if existing else value.type_set.to_storage_type(),
                initialized=True,
            )
        if isinstance(target, FieldAccess):
            return self._assign_field_value(target.receiver, target.field_name, value, env)
        if isinstance(target, IndexAccess):
            return self._assign_index_value(target.receiver, target.index, value, env, allow_tuple_index_assignment=True)
        if isinstance(target, Deref):
            return self._assign_ref_value(target.ref, value, env)
        return env

    def _apply_sequence_setitem_stop_iteration_prefix_effects(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index_expr: Expr,
        index: AbstractValue,
        value_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                current = self._apply_unknown_external_call_effects((index_expr, value_expr), [index, value], current)
            return current
        current = env
        for receiver_type in receiver.type_set.members:
            if self._is_builtin_indexable_type(receiver_type):
                continue
            if self._is_ref_like_type(receiver_type):
                inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ ref receiver"))
                current = self._apply_sequence_setitem_stop_iteration_prefix_effects(
                    receiver_expr,
                    inner,
                    index_expr,
                    index,
                    value_expr,
                    value,
                    current,
                )
                continue
            receiver_value = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ receiver")
            for class_def in self._dispatch_classes_for_type(receiver_type):
                matched_setitem = False
                for method in self._lookup_methods(class_def, "__setitem__"):
                    prepared = self._prepare_method_call(
                        method,
                        receiver_value,
                        [index, value],
                        (index_expr, value_expr),
                        current,
                        class_def=class_def,
                    )
                    if prepared is None:
                        continue
                    matched_setitem = True
                    specialized, narrowed_receiver, narrowed_tail = prepared
                    if not self._function_may_raise_stop_iteration(specialized):
                        continue
                    current = self._apply_prepared_protocol_method_effects(
                        class_def,
                        specialized,
                        [narrowed_receiver, *narrowed_tail],
                        (receiver_expr, index_expr, value_expr),
                        current,
                        materialization_site=f"setitem:stop:{id(receiver_expr)}:{id(index_expr)}:{id(value_expr)}",
                    )
                if matched_setitem:
                    continue
                for method in self._lookup_methods(class_def, "__getitem__"):
                    prepared = self._prepare_method_call(method, receiver_value, [index], (index_expr,), current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, narrowed_tail = prepared
                    if not self._function_may_raise_stop_iteration(specialized):
                        continue
                    current = self._apply_prepared_protocol_method_effects(
                        class_def,
                        specialized,
                        [narrowed_receiver, *narrowed_tail],
                        (receiver_expr, index_expr),
                        current,
                        materialization_site=f"getitem:setitem:stop:{id(receiver_expr)}:{id(index_expr)}",
                    )
        return current

    def _apply_prepared_protocol_method_effects(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        env: TypeEnv,
        *,
        materialization_site: str,
    ) -> TypeEnv:
        key = FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=self._arg_storage_signature(call_args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )
        summary = self._summaries.get(key)
        if summary is None:
            self._solve_prepared_method_summary(class_def, method, call_args)
            summary = self._summaries.get(key)
        if summary is None:
            return env
        return self._apply_summary_effects(
            summary,
            arg_exprs,
            call_args,
            env,
            materialization_site=materialization_site,
        )

    def _is_builtin_indexable_type(self, typ: TypeKey) -> bool:
        return typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY, TypeKind.TUPLE, TypeKind.DICT}

    def _read_sequence_item_value(self, value: AbstractValue) -> AbstractValue:
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="sequence __getitem__")
        read_set = TypeSet.bottom()
        saw_ref_like = False
        for member in value.type_set.members:
            if member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and member.args:
                saw_ref_like = True
                read_set = read_set.join(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])), max_members=self.max_variant_members)
            else:
                read_set = read_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        if not saw_ref_like:
            return value.with_type_set(read_set, origin="sequence __getitem__")
        return AbstractValue.from_type_set(read_set, origin="sequence __getitem__")

    def _slice_result_type(self, receiver: AbstractValue, typ: TypeKey, expr: SliceExpr) -> str | None:
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            return self._list_like_result_storage_from_receiver(receiver, typ)
        if typ.kind == TypeKind.ARRAY and typ.args:
            return self._list_like_result_storage_from_receiver(receiver, typ)
        if typ.kind == TypeKind.TUPLE:
            if self._slice_has_constant_bounds(expr):
                return str(TypeKey(TypeKind.TUPLE, args=typ.args[slice(_slice_const(expr.start), _slice_const(expr.stop), _slice_const(expr.step))]))
            return str(TypeKey(TypeKind.TUPLE, args=typ.args))
        return None

    def _dynamic_slice_result_type(self, receiver: AbstractValue, typ: TypeKey) -> str | None:
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            return self._list_like_result_storage_from_receiver(receiver, typ)
        if typ.kind == TypeKind.ARRAY and typ.args:
            return self._list_like_result_storage_from_receiver(receiver, typ)
        if typ.kind == TypeKind.TUPLE:
            return str(TypeKey(TypeKind.TUPLE, args=typ.args))
        return None

    def _list_like_result_storage_from_receiver(self, receiver: AbstractValue, typ: TypeKey) -> str:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind in {TypeKind.LIST, TypeKind.ILIST} and storage.args:
                return str(TypeKey(TypeKind.LIST, args=storage.args))
            if storage.kind == TypeKind.ARRAY and storage.args:
                return str(TypeKey(TypeKind.LIST, args=(storage.args[0],)))
        return f"list[{typ.args[0]}]"

    def _dynamic_slice_access_value(
        self,
        access_expr: IndexAccess,
        typ: TypeKey,
        receiver: AbstractValue,
        storage_type: str,
    ) -> AbstractValue:
        object_ids: tuple[str, ...] = ()
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            object_ids = (self._container_site_id(access_expr, "list"),)
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(storage_type)),
            storage_type=storage_type,
            object_ids=object_ids,
            local_ref_targets=receiver.local_ref_targets,
            contained_object_ids=receiver.contained_object_ids,
            origin="index",
        )

    def _slice_access_value(
        self,
        access_expr: IndexAccess,
        typ: TypeKey,
        receiver: AbstractValue,
        slice_expr: SliceExpr,
        storage_type: str,
    ) -> AbstractValue:
        type_set = TypeSet.from_iterable(type_members_from_storage_type(storage_type))
        if self._slice_has_constant_bounds(slice_expr):
            selection = slice(_slice_const(slice_expr.start), _slice_const(slice_expr.stop), _slice_const(slice_expr.step))
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
                entries = self._static_list_entries(receiver)
                if entries is not None:
                    sliced_entries = tuple(entries[selection])
                    sliced_storage_type = storage_type
                    if receiver.storage_type is None:
                        sliced_element_set = TypeSet.bottom()
                        for entry in sliced_entries:
                            sliced_element_set = sliced_element_set.join(entry.type_set, max_members=self.max_variant_members)
                        sliced_element_storage = (
                            "unknown"
                            if sliced_element_set.is_bottom or sliced_element_set.is_top
                            else sliced_element_set.to_storage_type()
                        )
                        sliced_storage_type = f"list[{sliced_element_storage}]"
                    return AbstractValue.of_type(
                        sliced_storage_type,
                        object_ids=(self._container_site_id(access_expr, "list"),),
                        local_ref_targets=self._values_local_ref_targets(sliced_entries),
                        contained_object_ids=self._values_contained_object_ids(sliced_entries),
                        const_value=sliced_entries,
                        origin="index",
                    )
                prefix = self._static_list_prefix_entries(receiver)
                if prefix is not None:
                    selected = self._list_prefix_static_slice_entries(prefix, slice_expr)
                    if selected is not None:
                        sliced_storage_type = storage_type
                        if receiver.storage_type is None:
                            sliced_element_set = TypeSet.bottom()
                            for entry in selected:
                                sliced_element_set = sliced_element_set.join(entry.type_set, max_members=self.max_variant_members)
                            sliced_element_storage = (
                                "unknown"
                                if sliced_element_set.is_bottom or sliced_element_set.is_top
                                else sliced_element_set.to_storage_type()
                            )
                            sliced_storage_type = f"list[{sliced_element_storage}]"
                        return AbstractValue.of_type(
                            sliced_storage_type,
                            object_ids=(self._container_site_id(access_expr, "list"),),
                            local_ref_targets=self._values_local_ref_targets(selected),
                            contained_object_ids=self._values_contained_object_ids(selected),
                            const_value=selected,
                            origin="index",
                        )
                    selected_prefix = self._list_prefix_static_slice_prefix_entries(prefix, slice_expr)
                    if selected_prefix is not None:
                        return AbstractValue.of_type(
                            storage_type,
                            object_ids=(self._container_site_id(access_expr, "list"),),
                            local_ref_targets=receiver.local_ref_targets | self._values_local_ref_targets(selected_prefix),
                            contained_object_ids=receiver.contained_object_ids | self._values_contained_object_ids(selected_prefix),
                            const_value=self._list_prefix_const_preserving_tail(receiver, selected_prefix),
                            origin="index",
                        )
            if typ.kind == TypeKind.TUPLE:
                entries = self._static_tuple_entries(receiver)
                if entries is not None:
                    sliced_entries = tuple(entries[selection])
                    return AbstractValue.of_type(
                        storage_type,
                        local_ref_targets=self._values_local_ref_targets(sliced_entries),
                        contained_object_ids=self._values_contained_object_ids(sliced_entries),
                        const_value=self._tuple_const_from_values(sliced_entries),
                        origin="index",
                    )
                const_tuple = self._tuple_runtime_const(receiver)
                if isinstance(const_tuple, tuple):
                    return AbstractValue.of_type(
                        storage_type,
                        const_value=const_tuple[selection],
                        origin="index",
                    )
        object_ids: tuple[str, ...] = ()
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            object_ids = (self._container_site_id(access_expr, "list"),)
        return AbstractValue.from_type_set(
            type_set,
            storage_type=storage_type,
            object_ids=object_ids,
            local_ref_targets=receiver.local_ref_targets,
            contained_object_ids=receiver.contained_object_ids,
            origin="index",
        )

    def _slice_has_constant_bounds(self, expr: SliceExpr) -> bool:
        return all(part is None or isinstance(part, Literal) and isinstance(part.value, int) for part in (expr.start, expr.stop, expr.step))

    def _list_prefix_static_slice_entries(
        self,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> tuple[AbstractValue, ...] | None:
        if not self._slice_has_constant_bounds(slice_expr):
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
        return tuple(prefix[index] for index in selected_indices)

    def _list_prefix_static_slice_prefix_entries(
        self,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> tuple[AbstractValue, ...] | None:
        if not self._slice_has_constant_bounds(slice_expr):
            return None
        start = _slice_const(slice_expr.start)
        stop = _slice_const(slice_expr.stop)
        step = _slice_const(slice_expr.step)
        if (
            (isinstance(start, int) and start < 0)
            or (step is not None and step <= 0)
        ):
            return None
        safe_stop = stop
        if isinstance(stop, int) and stop < 0:
            safe_stop = max(0, len(prefix) + stop)
        if isinstance(start, int) and start >= len(prefix):
            return None
        if isinstance(safe_stop, int) and safe_stop <= len(prefix) and not (isinstance(stop, int) and stop < 0):
            return None
        selected_indices = tuple(range(len(prefix))[slice(start, safe_stop, step)])
        if not selected_indices:
            return None
        return tuple(prefix[index] for index in selected_indices)

    def _infer_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue:
        if isinstance(expr.target, FieldAccess):
            return self._infer_field_ref_of(expr, env)
        if isinstance(expr.target, IndexAccess):
            return self._infer_index_ref_of(expr, env)
        if not isinstance(expr.target, Name):
            if expr.kind in {"ref", "cref", "vref"}:
                return self._infer_rvalue_ref_of(expr, env)
            raise TypeFlowError("reference target must be a name, field, or index lvalue")
        binding = env.lookup(expr.target.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.target.name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {expr.target.name} has already been deleted")
        kind = expr.kind
        if kind not in {"ref", "cref", "vref", "uref"}:
            raise TypeFlowError(f"unknown reference kind '{kind}'")
        target_type = self._resolve_annotation(expr.target_type) if expr.target_type is not None else None
        if target_type is not None:
            if not (kind == "vref" and self._vref_interface_target_allows_runtime_value(target_type, binding.value)):
                self._check_assignable(target_type, binding.value)
        storage_target = target_type or binding.storage_type or binding.value.type_set.to_storage_type()
        storage = "uref" if kind == "uref" else f"{kind}[{storage_target}]"
        if kind == "vref":
            self._validate_vref_annotation(storage)
        ref_value = AbstractValue.of_type(
            storage,
            ref_targets=(expr.target.name,),
            borrow_targets=(expr.target.name,),
            local_ref_targets=(expr.target.name,) if binding.scope == "local" else (),
            origin=f"{kind} {expr.target.name}",
        )
        if kind == "cref" and binding.value.const_value is not UNKNOWN_CONST:
            ref_value = replace(ref_value, const_value=binding.value.const_value)
        return ref_value

    def _infer_rvalue_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue:
        value = self.infer_expr(expr.target, env)
        return self._infer_rvalue_ref_of_with_value(expr, value)

    def _infer_rvalue_ref_of_with_value(self, expr: RefOf, value: AbstractValue) -> AbstractValue:
        target_type = self._resolve_annotation(expr.target_type) if expr.target_type is not None else value.type_set.to_storage_type()
        if not (expr.kind == "vref" and self._vref_interface_target_allows_runtime_value(target_type, value)):
            self._check_assignable(target_type, value)
        storage = f"{expr.kind}[{target_type}]"
        if expr.kind == "vref":
            self._validate_vref_annotation(storage)
        ref_value = AbstractValue.of_type(
            storage,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            local_ref_targets=value.local_ref_targets,
            param_ref_targets=value.param_ref_targets,
            origin=f"{expr.kind} temporary",
        )
        if expr.kind == "cref" and value.const_value is not UNKNOWN_CONST:
            ref_value = replace(ref_value, const_value=value.const_value)
        return ref_value

    def _infer_field_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue:
        if not isinstance(expr.target, FieldAccess):
            raise TypeFlowError("field reference target requires a named receiver")
        receiver_value = self.infer_expr(expr.target.receiver, env)
        return self._infer_field_ref_of_with_value(expr, receiver_value, env)

    def _infer_field_ref_of_with_value(
        self,
        expr: RefOf,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        if not isinstance(expr.target, FieldAccess):
            raise TypeFlowError("field reference target requires a named receiver")
        receiver_name = self._lvalue_expr_root_name(expr.target.receiver)
        lvalue_owner = self._lvalue_owner_target_for_expr(expr.target.receiver, env)
        return self._infer_field_ref_of_with_lvalue(expr, receiver_value, receiver_name, lvalue_owner, env)

    def _infer_field_ref_of_with_lvalue(
        self,
        expr: RefOf,
        receiver_value: AbstractValue,
        receiver_name: str | None,
        lvalue_owner: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        if not isinstance(expr.target, FieldAccess):
            raise TypeFlowError("field reference target requires a named receiver")
        if receiver_name is None or lvalue_owner is None:
            raise TypeFlowError("field reference target requires a named receiver")
        binding = env.lookup(receiver_name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{receiver_name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {receiver_name} has already been deleted")
        field_type = self._field_storage_type(receiver_value, expr.target.field_name)
        return self._ref_value_for_lvalue(
            kind=expr.kind,
            target_type=expr.target_type,
            actual_value=AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(field_type)),
                storage_type=field_type,
                origin=f"field {expr.target.field_name}",
            ),
            owner_name=receiver_name,
            owner_scope=binding.scope,
            lvalue_target=("field", lvalue_owner, expr.target.field_name),
            origin=f"{expr.kind} {receiver_name}.{expr.target.field_name}",
        )

    def _infer_index_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue:
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        index = self.infer_expr(expr.target.index, env)
        return self._infer_index_ref_of_with_index(expr, index, env)

    def _infer_index_ref_of_with_index(self, expr: RefOf, index: AbstractValue, env: TypeEnv) -> AbstractValue:
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        receiver_expr = expr.target.receiver
        receiver = self.infer_expr(receiver_expr, env)
        return self._infer_index_ref_of_with_values(expr, receiver, index, env)

    def _infer_index_ref_of_with_values(
        self,
        expr: RefOf,
        receiver: AbstractValue,
        index: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        receiver_expr = expr.target.receiver
        receiver_name = self._lvalue_expr_root_name(receiver_expr)
        lvalue_owner = self._lvalue_owner_target_for_expr(receiver_expr, env)
        return self._infer_index_ref_of_with_lvalue(expr, receiver, index, receiver_name, lvalue_owner, env)

    def _infer_index_ref_of_with_lvalue(
        self,
        expr: RefOf,
        receiver: AbstractValue,
        index: AbstractValue,
        receiver_name: str | None,
        lvalue_owner: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        if receiver_name is None or lvalue_owner is None:
            raise TypeFlowError("indexed reference target requires a named receiver")
        binding = env.lookup(receiver_name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{receiver_name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {receiver_name} has already been deleted")
        if self._is_slice_value(index):
            raise TypeFlowError("slice reference targets are not supported")
        if not self._index_reference_target_is_addressable(receiver, index):
            raise TypeFlowError("indexed reference target is not addressable")
        item_value = self._index_access_with_values(expr.target, receiver, index)
        return self._ref_value_for_lvalue(
            kind=expr.kind,
            target_type=expr.target_type,
            actual_value=item_value,
            owner_name=receiver_name,
            owner_scope=binding.scope,
            lvalue_target=self._index_lvalue_target(lvalue_owner, index, expr.target.index),
            origin=f"{expr.kind} {receiver_name}[]",
        )

    def _infer_lvalue_expr_for_statement(
        self,
        expr: Expr,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None]:
        if isinstance(expr, Name):
            value, current = self._infer_expr_for_statement(expr, env)
            return value, current, expr.name, expr.name
        if isinstance(expr, FieldAccess):
            receiver, current, root_name, owner = self._infer_lvalue_expr_for_statement(expr.receiver, env)
            value = self._field_access_with_value(expr, receiver, current)
            return value, current, root_name, ("field", owner, expr.field_name) if owner is not None else None
        if isinstance(expr, IndexAccess):
            receiver, current, root_name, owner = self._infer_lvalue_expr_for_statement(expr.receiver, env)
            index, current = self._infer_expr_for_statement(expr.index, current)
            value = self._index_access_with_values(expr, receiver, index)
            current = self._apply_sequence_getitem_effects(expr.receiver, receiver, expr.index, index, current)
            value = self._reject_deallocated_region_value(value, current, "index access")
            return value, current, root_name, self._index_lvalue_target(owner, index, expr.index) if owner is not None else None
        value, current = self._infer_expr_for_statement(expr, env)
        return value, current, None, None

    def _ref_value_for_lvalue(
        self,
        *,
        kind: str,
        target_type: str | None,
        actual_value: AbstractValue,
        owner_name: str,
        owner_scope: str,
        lvalue_target: tuple[object, ...],
        origin: str,
    ) -> AbstractValue:
        if kind not in {"ref", "cref", "vref", "uref"}:
            raise TypeFlowError(f"unknown reference kind '{kind}'")
        resolved_target = self._resolve_annotation(target_type) if target_type is not None else None
        if resolved_target is not None:
            if not (kind == "vref" and self._vref_interface_target_allows_runtime_value(resolved_target, actual_value)):
                self._check_assignable(resolved_target, actual_value)
        storage = "uref" if kind == "uref" else f"{kind}[{resolved_target or actual_value.type_set.to_storage_type()}]"
        if kind == "vref":
            self._validate_vref_annotation(storage)
        local_targets = (owner_name,) if owner_scope == "local" else ()
        return AbstractValue.of_type(
            storage,
            borrow_targets=(owner_name,),
            lvalue_targets=(lvalue_target,),
            local_ref_targets=local_targets,
            origin=origin,
        )

    def _vref_interface_target_allows_runtime_value(self, target_type: str, value: AbstractValue) -> bool:
        target_members = self._annotation_members(target_type)
        if len(target_members) != 1:
            return False
        target_name, _ = self._interface_constraint(str(target_members[0]))
        target_class = self._lookup_class_by_name(target_name)
        target_interface = self._lookup_interface_by_name(target_name)
        target_soft_interface = self._lookup_soft_interface_class_by_name(target_name)
        if target_class is None and target_interface is None and target_soft_interface is None:
            return False
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        runtime_types = tuple(self._vref_runtime_value_type(member) for member in value.type_set.members)
        if any(runtime_type is None for runtime_type in runtime_types):
            return False
        return all(
            self._vref_runtime_type_assignable_to_target(runtime_type, target_members[0])
            for runtime_type in runtime_types
            if runtime_type is not None
        )

    def _vref_runtime_value_type(self, member: TypeKey) -> TypeKey | None:
        if member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and member.args:
            return member.args[0]
        return member

    def _vref_runtime_type_assignable_to_target(self, runtime_type: TypeKey, target_type: TypeKey) -> bool:
        if runtime_type.kind != TypeKind.CLASS or target_type.kind != TypeKind.CLASS:
            return False
        if self._type_assignable_to(runtime_type, target_type):
            return True
        target_name = str(target_type)
        class_def = self._lookup_class_by_name(str(runtime_type))
        if class_def is None:
            return False
        interface_name, _ = self._interface_constraint(target_name)
        if self._lookup_interface_by_name(interface_name) is not None:
            return self._class_satisfies_interface(class_def, target_name, class_name=str(runtime_type))
        soft_interface = self._lookup_soft_interface_class_by_name(target_name)
        if soft_interface is not None:
            return True
        return False

    def _index_lvalue_target(
        self,
        owner: str | tuple[object, ...],
        index: AbstractValue,
        index_expr: Expr | None = None,
    ) -> tuple[object, ...]:
        if index.const_value is not UNKNOWN_CONST:
            try:
                hash(index.const_value)
            except TypeError:
                pass
            else:
                return ("index", owner, index.const_value)
        if index_expr is not None:
            return ("index_dynamic", owner, index_expr)
        return ("index_dynamic", owner)

    def _index_reference_target_is_addressable(self, receiver: AbstractValue, index: AbstractValue) -> bool:
        if receiver.type_set.is_top:
            return True
        if receiver.type_set.is_bottom:
            return False
        for member in receiver.type_set.members:
            if member.kind == TypeKind.REF and member.args:
                continue
            if member.kind in {TypeKind.LIST, TypeKind.DICT, TypeKind.ARRAY}:
                continue
            sequence_item = self._infer_sequence_getitem_raw(receiver, member, index)
            if sequence_item is not None and self._writable_ref_value_type_set(sequence_item) is not None:
                continue
            if member.kind == TypeKind.TUPLE:
                if isinstance(index.const_value, int):
                    continue
                if member.args and all(arg == member.args[0] for arg in member.args):
                    continue
            return False
        return True

    def _infer_deref(self, expr: Deref, env: TypeEnv) -> AbstractValue:
        ref_value = self.infer_expr(expr.ref, env)
        return self._deref_value(ref_value, env)

    def _deref_value(self, ref_value: AbstractValue, env: TypeEnv) -> AbstractValue:
        self._reject_deallocated_region_value(ref_value, env, "deref")
        if ref_value.ref_targets and self._has_derefable_ref_type(ref_value):
            value = AbstractValue.bottom()
            for target in sorted(ref_value.ref_targets):
                binding = env.lookup(target)
                if binding is None or not binding.initialized:
                    raise TypeFlowError(f"reference target '{target}' is not definitely initialized")
                if binding.deleted:
                    raise TypeFlowError(f"ref variable {target} has already been deleted")
                if binding.moved:
                    raise TypeFlowError(f"binding '{target}' has been moved")
                checked = self._reject_deallocated_region_value(binding.value, env, f"reference target '{target}'")
                value = value.join(checked, max_members=self.max_variant_members)
            return self._reject_deallocated_region_value(value, env, "deref")
        if ref_value.lvalue_targets and self._has_derefable_ref_type(ref_value):
            value = AbstractValue.bottom()
            for target in sorted(ref_value.lvalue_targets, key=repr):
                checked = self._read_ref_lvalue_target(target, env)
                if checked is not None:
                    value = value.join(checked, max_members=self.max_variant_members)
            if not value.type_set.is_bottom:
                return self._reject_deallocated_region_value(value, env, "deref")
        if ref_value.type_set.is_top:
            return AbstractValue.unknown(origin="deref")
        value = self._deref_storage_value(ref_value)
        return self._reject_deallocated_region_value(value, env, "deref")

    def _deref_storage_value(self, ref_value: AbstractValue) -> AbstractValue:
        result = TypeSet.bottom()
        invalid: list[TypeKey] = []
        propagate_local_ref_targets = False
        for member in ref_value.type_set.members:
            if member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and member.args:
                target_members = type_members_from_storage_type(member.args[0])
                propagate_local_ref_targets = propagate_local_ref_targets or any(
                    self._is_ref_like_type(target_member)
                    for target_member in target_members
                )
                result = result.join(
                    TypeSet.from_iterable(target_members),
                    max_members=self.max_variant_members,
                )
            else:
                invalid.append(member)
        if invalid:
            raise TypeFlowError(f"deref is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        value = AbstractValue.from_type_set(
            result,
            object_ids=ref_value.object_ids,
            local_ref_targets=ref_value.local_ref_targets if propagate_local_ref_targets else (),
            param_ref_targets=ref_value.param_ref_targets,
            callable_ids=ref_value.callable_ids,
            origin="deref",
        )
        return replace(value, const_value=ref_value.const_value)

    def _has_derefable_ref_type(self, value: AbstractValue) -> bool:
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        return all(self._is_ref_like_type(member) for member in value.type_set.members)

    def _is_writable_typed_ref_value(self, value: AbstractValue) -> bool:
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        return all(member.kind in {TypeKind.REF, TypeKind.VREF, TypeKind.UREF} and bool(member.args) for member in value.type_set.members)

    def _is_ref_like_type(self, typ: TypeKey) -> bool:
        return typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and bool(typ.args)

    def _read_ref_like_value(self, value: AbstractValue, env: TypeEnv | None = None) -> AbstractValue:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value
        if not any(self._is_ref_like_type(member) for member in value.type_set.members):
            return value
        if env is not None and value.ref_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.ref_targets):
                binding = env.lookup(target)
                if binding is not None and binding.initialized and not binding.deleted:
                    checked = self._reject_deallocated_region_value(binding.value, env, f"reference target '{target}'")
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        if env is not None and value.lvalue_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.lvalue_targets, key=repr):
                checked = self._read_ref_lvalue_target(target, env)
                if checked is not None:
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        result_set = TypeSet.bottom()
        for member in value.type_set.members:
            if self._is_ref_like_type(member):
                result_set = result_set.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                    max_members=self.max_variant_members,
                )
            else:
                result_set = result_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        result = AbstractValue.from_type_set(result_set, origin="ref-like read")
        if value.const_value is not UNKNOWN_CONST:
            result = replace(result, const_value=value.const_value)
        return self._reject_deallocated_region_value(result, env, "ref-like read") if env is not None else result

    def _read_cref_value(self, value: AbstractValue, env: TypeEnv | None = None) -> AbstractValue:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value
        if not any(member.kind == TypeKind.CREF and member.args for member in value.type_set.members):
            return value
        if env is not None and value.ref_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.ref_targets):
                binding = env.lookup(target)
                if binding is not None and binding.initialized and not binding.deleted:
                    checked = self._reject_deallocated_region_value(binding.value, env, f"reference target '{target}'")
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        if env is not None and value.lvalue_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.lvalue_targets, key=repr):
                checked = self._read_ref_lvalue_target(target, env)
                if checked is not None:
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        result_set = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.CREF and member.args:
                result_set = result_set.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                    max_members=self.max_variant_members,
                )
            else:
                result_set = result_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        result = AbstractValue.from_type_set(result_set, origin="cref read")
        if value.const_value is not UNKNOWN_CONST:
            result = replace(result, const_value=value.const_value)
        return self._reject_deallocated_region_value(result, env, "cref read") if env is not None else result

    def _read_vref_surface_value(self, value: AbstractValue) -> AbstractValue:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value
        result_set = TypeSet.bottom()
        matched = False
        for member in value.type_set.members:
            if member.kind == TypeKind.VREF and member.args:
                matched = True
                result_set = result_set.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                    max_members=self.max_variant_members,
                )
            else:
                result_set = result_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        if not matched:
            return value
        return AbstractValue.from_type_set(
            result_set,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            callable_ids=value.callable_ids,
            origin="vref surface",
        )

    def _iter_element_type_set(self, value: AbstractValue) -> TypeSet:
        if value.type_set.is_top:
            return TypeSet.top()
        element_set = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in value.type_set.members:
            if typ.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
            } and typ.args:
                element_set = element_set.join(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    max_members=self.max_variant_members,
                )
            elif typ.kind == TypeKind.DICT_ITEMS and len(typ.args) == 2:
                element_set = element_set.join(
                    TypeSet.of(TypeKey(TypeKind.TUPLE, args=(typ.args[0], typ.args[1]))),
                    max_members=self.max_variant_members,
                )
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                element_set = element_set.join(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    max_members=self.max_variant_members,
                )
            elif self._is_ref_like_type(typ):
                inner = AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    origin="ref-like iterable",
                )
                element_set = element_set.join(self._iter_element_type_set(inner), max_members=self.max_variant_members)
            elif typ.kind == TypeKind.TUPLE:
                element_set = element_set.join(TypeSet.from_iterable(typ.args), max_members=self.max_variant_members)
            elif typ == parse_type("str"):
                element_set = element_set.join(TypeSet.of("str"), max_members=self.max_variant_members)
            elif typ == parse_type("range"):
                element_set = element_set.join(TypeSet.of("int64"), max_members=self.max_variant_members)
            else:
                sequence_element_set = self._sequence_protocol_element_type_set(value, typ)
                if sequence_element_set is None:
                    iterator_element_set = self._iterator_protocol_element_type_set(value, typ)
                    if iterator_element_set is None:
                        invalid.append(typ)
                    else:
                        element_set = element_set.join(iterator_element_set, max_members=self.max_variant_members)
                else:
                    element_set = element_set.join(sequence_element_set, max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"for-loop iterable has non-iterable possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return element_set if not element_set.is_bottom else TypeSet.top()

    def _sequence_protocol_element_type_set(self, receiver: AbstractValue, receiver_type: TypeKey) -> TypeSet | None:
        if self._infer_sequence_len(receiver, receiver_type) is None:
            return None
        index = AbstractValue.of_type("int64", origin="sequence protocol index")
        item = self._infer_sequence_getitem(receiver, receiver_type, index)
        return item.type_set if item is not None else None

    def _iterator_protocol_element_type_set(self, receiver: AbstractValue, receiver_type: TypeKey) -> TypeSet | None:
        iterator = self._iterator_protocol_iter_value(receiver, receiver_type)
        if iterator is None:
            return None
        element_set = TypeSet.bottom()
        for iterator_type in iterator.type_set.members:
            next_set = self._iterator_next_type_set(iterator, iterator_type)
            if next_set is None:
                return None
            element_set = element_set.join(next_set, max_members=self.max_variant_members)
        return element_set

    def _iterator_protocol_iter_value(self, receiver: AbstractValue, receiver_type: TypeKey) -> AbstractValue | None:
        narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="iterator __iter__ receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(receiver_type):
            method = self._lookup_method(class_def, "__iter__")
            if method is None:
                continue
            narrowed = self._narrow_args_for_params(method, [narrowed_receiver])
            if narrowed is None:
                continue
            matched = True
            iterator = self._solve_method_summary(class_def, method, narrowed[0], [])
            result = result.join(iterator, max_members=self.max_variant_members)
        return result if matched else None

    def _apply_iterator_iter_effects(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = env
        for receiver_type in receiver.type_set.members:
            narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="iterator __iter__ receiver")
            for class_def in self._dispatch_classes_for_type(receiver_type):
                for method in self._lookup_methods(class_def, "__iter__"):
                    prepared = self._prepare_method_call(method, narrowed_receiver, [], (), current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, prepared_receiver, _ = prepared
                    if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                        continue
                    call_args = [prepared_receiver]
                    key = self._method_key(class_def, specialized, call_args)
                    summary = self._summaries.get(key)
                    if summary is None:
                        self._solve_method_summary(class_def, specialized, prepared_receiver, [])
                        summary = self._summaries.get(key)
                    if summary is not None:
                        current = self._apply_summary_effects(
                            summary,
                            (receiver_expr,),
                            call_args,
                            current,
                            materialization_site=f"iter:{id(receiver_expr)}",
                        )
        return current

    def _iterator_next_type_set(self, iterator: AbstractValue, iterator_type: TypeKey) -> TypeSet | None:
        value = self._infer_iterator_next_value(iterator, iterator_type)
        return value.type_set if value is not None else None

    def _infer_iterator_next_value(
        self,
        iterator: AbstractValue,
        iterator_type: TypeKey,
        env: TypeEnv | None = None,
    ) -> AbstractValue | None:
        narrowed_iterator = iterator.with_type_set(TypeSet.of(iterator_type), origin="iterator __next__ receiver")
        dispatch_receiver = self._read_ref_like_value(narrowed_iterator)
        result = AbstractValue.bottom()
        matched = False
        for dispatch_type in dispatch_receiver.type_set.members:
            receiver_value = dispatch_receiver.with_type_set(TypeSet.of(dispatch_type), origin="iterator __next__ receiver")
            for class_def in self._dispatch_classes_for_type(dispatch_type):
                method = self._lookup_method(class_def, "__next__")
                if method is None:
                    continue
                narrowed = self._narrow_args_for_params(method, [receiver_value])
                if narrowed is None:
                    continue
                matched = True
                item = self._solve_method_summary(class_def, method, narrowed[0], [], env=env)
                item = self._read_sequence_item_value(item)
                result = result.join(item, max_members=self.max_variant_members)
        return result if matched else None

    def _infer_new_object_with_values(
        self,
        expr: NewObject,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        allocation_site_key: object | None = None,
    ) -> AbstractValue:
        class_name = self._resolve_import_alias_name(expr.class_name)
        self._check_type_visible(parse_type(class_name))
        class_def = self._lookup_class_by_name(class_name)
        if class_def is None:
            raise TypeFlowError(f"unknown class '{expr.class_name}'")
        class_name = self._canonical_class_value_name(class_name, class_def)
        class_type_bindings = self._class_type_arg_bindings(class_name, class_def)
        class_name = self._closed_class_value_name(class_name, class_def, class_type_bindings)
        site_key = id(expr) if allocation_site_key is None else allocation_site_key
        object_id = self._allocation_sites.get(site_key)
        if object_id is None:
            object_id = f"obj{self._next_allocation_site}"
            self._next_allocation_site += 1
            self._allocation_sites[site_key] = object_id
        value = AbstractValue.of_type(class_name, object_ids=(object_id,), origin=f"new {class_name}")
        inits = self._lookup_methods(class_def, "__init__")
        if not inits:
            if args or kwargs:
                raise TypeFlowError(f"constructor '{expr.class_name}' does not accept arguments")
            return value
        saw_matching_arity = False
        for init in inits:
            candidate = self._substitute_function_annotations(init, class_type_bindings) if class_type_bindings else init
            ordered_tail = self._complete_call_args(candidate.params[1:], args, kwargs, env)
            ordered_tail_exprs = (
                self._complete_call_exprs(candidate.params[1:], positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            if ordered_tail is None or (positional_exprs is not None and ordered_tail_exprs is None):
                continue
            saw_matching_arity = True
            prepared_candidates = self._prepare_method_call_candidates(
                candidate,
                value,
                ordered_tail,
                ordered_tail_exprs,
                env,
                class_def=class_def,
            )
            if not prepared_candidates:
                continue
            for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                _ = self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_tail)
            return value
        if not saw_matching_arity:
            raise TypeFlowError(f"constructor '{expr.class_name}' does not accept argument type(s)")
        arg_types = ", ".join(
            [arg.type_set.to_storage_type() for arg in args]
            + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
        )
        raise TypeFlowError(f"constructor '{expr.class_name}' does not accept argument type(s): {arg_types}")

    def _infer_placement_new(self, expr: PlacementNew, env: TypeEnv) -> AbstractValue:
        current = env
        args, arg_exprs = self._infer_call_args_and_exprs(expr.args, current)
        kwargs = tuple((name, self.infer_expr(value, current)) for name, value in expr.kwargs)
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, current))
        kwarg_exprs = (*kwarg_exprs, *self._kwarg_unpack_exprs(expr.kwarg_unpacks, current))
        new_expr = NewObject(expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks)
        _ = self._infer_new_object_with_values(
            new_expr,
            args,
            kwargs,
            current,
            tuple(arg_exprs),
            kwarg_exprs,
            allocation_site_key=("placement", id(expr)),
        )
        return self._placement_new_ref_value(expr, current)

    def _infer_placement_new_for_statement(self, expr: PlacementNew, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        current = env
        args: list[AbstractValue] = []
        arg_exprs: list[Expr] = []
        for arg_expr in expr.args:
            expanded, expanded_exprs, current = self._infer_call_arg_for_statement(arg_expr, current)
            args.extend(expanded)
            arg_exprs.extend(expanded_exprs)
        kwargs: list[tuple[str, AbstractValue]] = []
        kwarg_exprs: list[tuple[str, Expr]] = []
        for name, kwarg_expr in expr.kwargs:
            name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(name, kwarg_expr, current)
            kwargs.append((name, arg))
            kwarg_exprs.append((name, stable_expr))
        for kwarg_unpack in expr.kwarg_unpacks:
            expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
            kwargs.extend(expanded)
            kwarg_exprs.extend(expanded_exprs)
        new_expr = NewObject(expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks)
        value = self._infer_new_object_with_values(
            new_expr,
            args,
            tuple(kwargs),
            current,
            tuple(arg_exprs),
            tuple(kwarg_exprs),
            allocation_site_key=("placement", id(expr)),
        )
        current = self._apply_constructor_effects(new_expr, value, tuple(arg_exprs), tuple(kwarg_exprs), args, tuple(kwargs), current)
        placement_value, current, root_name, lvalue_target = self._infer_placement_target_for_statement(expr.placement, current)
        current = self._assign_placement_target_value(expr.placement, placement_value, root_name, lvalue_target, value, current)
        return self._placement_new_ref_value_from_target(expr, placement_value, root_name, lvalue_target, current), current

    def _assign_placement_new_target(self, expr: PlacementNew, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        placement_value = self.infer_expr(expr.placement, env)
        root_name = self._lvalue_expr_root_name(expr.placement)
        lvalue_target = self._lvalue_owner_target_for_expr(expr.placement, env)
        return self._assign_placement_target_value(expr.placement, placement_value, root_name, lvalue_target, value, env)

    def _placement_new_ref_value(self, expr: PlacementNew, env: TypeEnv) -> AbstractValue:
        class_name = self._resolve_import_alias_name(expr.class_name)
        placement_value = self.infer_expr(expr.placement, env)
        root_name = self._lvalue_expr_root_name(expr.placement)
        lvalue_target = self._lvalue_owner_target_for_expr(expr.placement, env)
        return self._placement_new_ref_value_from_target(expr, placement_value, root_name, lvalue_target, env)

    def _placement_new_ref_value_from_target(
        self,
        expr: PlacementNew,
        placement_value: AbstractValue,
        root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        class_name = self._resolve_import_alias_name(expr.class_name)
        return self._placement_ref_value_from_target(
            expr.placement,
            placement_value,
            root_name,
            lvalue_target,
            class_name,
            env,
            origin=f"placement new {class_name}",
            error_message="placement new target must be ref[T] or writable T lvalue",
        )

    def _placement_target_is_ref_value(self, value: AbstractValue) -> bool:
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        if not any(self._is_ref_like_type(member) for member in value.type_set.members):
            return False
        if all(member.kind == TypeKind.REF and bool(member.args) for member in value.type_set.members):
            return True
        raise TypeFlowError("placement new target must be ref[T] or writable T lvalue")

    def _infer_placement_target_for_statement(
        self,
        target: Expr,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None]:
        return self._infer_lvalue_expr_for_statement(target, env)

    def _assign_placement_target_value(
        self,
        target: Expr,
        placement_value: AbstractValue,
        root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if self._placement_target_is_ref_value(placement_value):
            if not placement_value.ref_targets and not placement_value.lvalue_targets:
                for target_name in sorted(placement_value.param_ref_targets):
                    self._record_param_mutation(target_name)
                if isinstance(target, Name) and self._is_current_effect_param(target.name):
                    self._record_param_mutation(target.name)
                return env
            return self._assign_known_ref_value(placement_value, target, value, env)
        if isinstance(lvalue_target, str):
            return self._assign_lvalue_expr_value(Name(lvalue_target), value, env)
        if isinstance(lvalue_target, tuple):
            return self._assign_ref_lvalue_target(lvalue_target, value, env)
        return self._assign_value_to_target(target, value, env)

    def _placement_ref_value_from_target(
        self,
        target: Expr,
        placement_value: AbstractValue,
        root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        target_type: str,
        env: TypeEnv,
        *,
        origin: str,
        error_message: str,
    ) -> AbstractValue:
        if self._placement_target_is_ref_value(placement_value):
            self._check_assignable(f"ref[{target_type}]", placement_value)
            return placement_value.with_type_set(TypeSet.of(f"ref[{target_type}]"), origin=origin)
        if not isinstance(target, (Name, FieldAccess, IndexAccess)):
            raise TypeFlowError(error_message)
        if isinstance(lvalue_target, str):
            binding = env.lookup(lvalue_target)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{lvalue_target}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {lvalue_target} has already been deleted")
            self._check_assignable(target_type, placement_value)
            return AbstractValue.of_type(
                f"ref[{target_type}]",
                ref_targets=(lvalue_target,),
                borrow_targets=(lvalue_target,),
                local_ref_targets=(lvalue_target,) if binding.scope == "local" else (),
                origin=origin,
            )
        if isinstance(lvalue_target, tuple) and root_name is not None:
            binding = env.lookup(root_name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{root_name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {root_name} has already been deleted")
            return self._ref_value_for_lvalue(
                kind="ref",
                target_type=target_type,
                actual_value=placement_value,
                owner_name=root_name,
                owner_scope=binding.scope,
                lvalue_target=lvalue_target,
                origin=origin,
            )
        raise TypeFlowError(error_message)

    def _infer_placement_array(self, expr: PlacementArray, env: TypeEnv) -> AbstractValue:
        array_value = self._infer_array_literal(expr.array, env)
        return self._placement_array_ref_value(expr, array_value, env)

    def _infer_placement_array_for_statement(self, expr: PlacementArray, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        array_value, current = self._infer_expr_for_statement(expr.array, env)
        placement_value, current, root_name, lvalue_target = self._infer_placement_target_for_statement(expr.placement, current)
        current = self._assign_placement_target_value(expr.placement, placement_value, root_name, lvalue_target, array_value, current)
        return self._placement_array_ref_value_from_target(expr, array_value, placement_value, root_name, lvalue_target, current), current

    def _assign_placement_array_target(self, expr: PlacementArray, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        placement_value = self.infer_expr(expr.placement, env)
        root_name = self._lvalue_expr_root_name(expr.placement)
        lvalue_target = self._lvalue_owner_target_for_expr(expr.placement, env)
        return self._assign_placement_target_value(expr.placement, placement_value, root_name, lvalue_target, value, env)

    def _placement_array_ref_value(self, expr: PlacementArray, value: AbstractValue, env: TypeEnv) -> AbstractValue:
        array_type = value.storage_type or value.type_set.to_storage_type()
        placement_value = self.infer_expr(expr.placement, env)
        root_name = self._lvalue_expr_root_name(expr.placement)
        lvalue_target = self._lvalue_owner_target_for_expr(expr.placement, env)
        return self._placement_array_ref_value_from_target(expr, value, placement_value, root_name, lvalue_target, env)

    def _placement_array_ref_value_from_target(
        self,
        expr: PlacementArray,
        value: AbstractValue,
        placement_value: AbstractValue,
        root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        array_type = value.storage_type or value.type_set.to_storage_type()
        return self._placement_ref_value_from_target(
            expr.placement,
            placement_value,
            root_name,
            lvalue_target,
            array_type,
            env,
            origin=f"placement new {array_type}",
            error_message="placement array target must be ref[array[T, N]] or writable array lvalue",
        )

    def _class_type_arg_bindings(self, class_name: str, class_def: ClassDef) -> dict[str, str]:
        if not class_def.type_params:
            return {}
        args: tuple[str, ...] = ()
        if "[" in class_name and class_name.endswith("]"):
            base, raw_args = class_name.split("[", 1)
            if self._class_type_base_matches(base, class_def):
                args = self._split_constraint_items(raw_args[:-1])
        elif "__" in class_name:
            base, raw_args = class_name.split("__", 1)
            if self._class_type_base_matches(base, class_def):
                args = tuple(part for part in raw_args.split("__") if part)
                if len(args) != len(class_def.type_params):
                    split_args = self._split_mangled_class_type_args(raw_args, len(class_def.type_params))
                    if split_args:
                        args = split_args
        if len(args) > len(class_def.type_params):
            return {}
        explicit_count = len(args)
        bindings = {
            name: self._resolve_annotation(arg) or arg
            for name, arg in zip(class_def.type_params, args, strict=False)
        }
        defaults = class_def.type_param_defaults or {}
        for name in class_def.type_params[len(args):]:
            default = defaults.get(name)
            if default is None:
                return {}
            bindings[name] = self._substitute_annotation(default, bindings) or default
        if len(bindings) != len(class_def.type_params):
            return {}
        self._check_class_type_arg_bounds(class_def, bindings, explicit_count)
        return bindings

    def _closed_type_literal_name(self, type_name: str) -> str:
        typ = parse_type(type_name)
        if typ.kind != TypeKind.CLASS or not typ.name:
            return type_name
        class_def = self._lookup_class_by_name(typ.name)
        if class_def is None or not class_def.type_params:
            return type_name
        class_name = self._canonical_class_value_name(typ.name, class_def)
        bindings = self._class_type_arg_bindings(class_name, class_def)
        return self._closed_class_value_name(class_name, class_def, bindings)

    def _closed_class_value_name(
        self,
        class_name: str,
        class_def: ClassDef,
        bindings: dict[str, str],
    ) -> str:
        if not class_def.type_params or len(bindings) != len(class_def.type_params):
            return class_name
        qualified = self._qualified_class_name(class_def)
        args = ", ".join(bindings[name] for name in class_def.type_params)
        return f"{qualified}[{args}]"

    def _check_class_type_arg_bounds(
        self,
        class_def: ClassDef,
        storage_bindings: dict[str, str],
        explicit_count: int,
    ) -> None:
        bounds = class_def.type_param_bounds or {}
        for index, generic_name in enumerate(class_def.type_params):
            bound = bounds.get(generic_name)
            binding = storage_bindings.get(generic_name)
            if bound is None or binding is None:
                continue
            resolved_bound = self._substitute_annotation(bound, storage_bindings) or bound
            binding_set = TypeSet.from_iterable(self._annotation_members(binding))
            if self._type_set_assignable_to(binding_set, resolved_bound):
                continue
            source = "class type argument" if index < explicit_count else "class generic default"
            raise TypeFlowError(f"{source} {generic_name}={binding} does not satisfy bound {resolved_bound}")

    def _split_mangled_class_type_args(self, raw_args: str, expected_count: int) -> tuple[str, ...]:
        if expected_count <= 1:
            return (raw_args,) if raw_args else ()
        parts = raw_args.split("_")
        if len(parts) < expected_count:
            return ()
        candidates = self._partition_mangled_type_args(parts, expected_count)
        return candidates[0] if candidates else ()

    def _partition_mangled_type_args(self, parts: list[str], count: int) -> list[tuple[str, ...]]:
        if count == 1:
            candidate = "_".join(parts)
            return [(candidate,)] if self._mangled_type_arg_is_plausible(candidate) else []
        result: list[tuple[str, ...]] = []
        for end in range(1, len(parts) - count + 2):
            head = "_".join(parts[:end])
            if not self._mangled_type_arg_is_plausible(head):
                continue
            for tail in self._partition_mangled_type_args(parts[end:], count - 1):
                result.append((head, *tail))
        return result

    def _mangled_type_arg_is_plausible(self, value: str) -> bool:
        try:
            parse_type(self._resolve_annotation(value) or value)
            return True
        except ValueError:
            return self._lookup_class_by_name(value) is not None

    def _substitute_function_annotations(self, function: FunctionDef, bindings: dict[str, str]) -> FunctionDef:
        if not bindings:
            return function
        return replace(
            function,
            params=tuple(
                replace(param, annotation=self._substitute_annotation(param.annotation, bindings))
                for param in function.params
            ),
            body=tuple(self._substitute_ir_type_annotations(stmt, bindings) for stmt in function.body),
            return_annotation=self._substitute_annotation(function.return_annotation, bindings),
            generic_bindings={**function.generic_bindings, **bindings},
            declared_param_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_param_field_writes,
                bindings,
            ),
            declared_maybe_param_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_maybe_param_field_writes,
                bindings,
            ),
            declared_param_index_writes=self._substitute_declared_index_write_annotations(
                function.declared_param_index_writes,
                bindings,
            ),
            declared_maybe_param_index_writes=self._substitute_declared_index_write_annotations(
                function.declared_maybe_param_index_writes,
                bindings,
            ),
            declared_param_field_index_writes=self._substitute_declared_write_annotations(
                function.declared_param_field_index_writes,
                bindings,
            ),
            declared_maybe_param_field_index_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_writes,
                bindings,
            ),
            declared_param_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_param_index_field_writes,
                bindings,
            ),
            declared_maybe_param_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_index_field_writes,
                bindings,
            ),
            declared_param_field_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_param_field_index_field_writes,
                bindings,
            ),
            declared_maybe_param_field_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_field_writes,
                bindings,
            ),
            declared_param_contained_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_param_contained_field_writes,
                bindings,
            ),
            declared_maybe_param_contained_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_maybe_param_contained_field_writes,
                bindings,
            ),
            declared_return_field_writes=self._substitute_declared_return_field_specs(
                function.declared_return_field_writes,
                bindings,
            ),
            declared_maybe_return_field_writes=self._substitute_declared_return_field_specs(
                function.declared_maybe_return_field_writes,
                bindings,
            ),
            declared_global_writes=self._substitute_declared_global_write_annotations(
                function.declared_global_writes,
                bindings,
            ),
            declared_maybe_global_writes=self._substitute_declared_global_write_annotations(
                function.declared_maybe_global_writes,
                bindings,
            ),
        )

    def _substitute_method_for_receiver_type(
        self,
        method: FunctionDef,
        receiver_type: TypeKey,
        class_def: ClassDef,
    ) -> FunctionDef:
        candidate = receiver_type
        if self._is_ref_like_type(candidate) and candidate.args:
            candidate = candidate.args[0]
        bindings = self._class_type_arg_bindings(str(candidate), class_def)
        if not bindings:
            return method
        return self._substitute_function_annotations(method, bindings)

    def _apply_constructor_effects(
        self,
        expr: NewObject,
        receiver: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        class_def = self._lookup_class_by_name(self._resolve_import_alias_name(expr.class_name))
        if class_def is None:
            return env
        methods = self._lookup_methods(class_def, "__init__")
        if not methods:
            return env
        current = TypeEnv.unreachable()
        matched = False
        for init in methods:
            ordered_tail = self._complete_call_args(init.params[1:], args, kwargs, env)
            ordered_tail_exprs = self._complete_call_exprs(init.params[1:], positional_exprs, kwarg_exprs)
            if ordered_tail is None or ordered_tail_exprs is None:
                continue
            prepared_candidates = self._prepare_method_call_candidates(
                init,
                receiver,
                ordered_tail,
                ordered_tail_exprs,
                env,
                class_def=class_def,
            )
            if not prepared_candidates:
                continue
            for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                call_args = [narrowed_receiver, *narrowed_tail]
                key = self._method_key(class_def, specialized, call_args)
                summary = self._summaries.get(key)
                if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                    continue
                if summary is None:
                    self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_tail)
                    summary = self._summaries.get(key)
                if summary is not None:
                    branch = self._apply_summary_effects(summary, (expr, *ordered_tail_exprs), call_args, env)
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _infer_variant_cons(self, expr: VariantCons, value: AbstractValue) -> AbstractValue:
        variant_type = self._resolve_annotation(expr.variant_type)
        if variant_type is None:
            raise TypeFlowError("variant constructor requires an explicit variant type")
        storage = parse_type(variant_type)
        if storage.kind != TypeKind.VARIANT:
            raise TypeFlowError(f"variant constructor target must be variant storage, got {variant_type}")
        selected_type = None
        if expr.selected_index is not None:
            source_order_members = variant_members_in_source_order(expr.variant_type) or storage.args
            if expr.selected_index < 0 or expr.selected_index >= len(source_order_members):
                raise TypeFlowError(f"variant constructor selected index {expr.selected_index} is out of range for {variant_type}")
            selected_type = self._resolve_annotation(str(source_order_members[expr.selected_index])) or source_order_members[expr.selected_index]
            selected_type = parse_type(selected_type)
            if self._type_set_assignable_to(value.type_set, str(selected_type), allow_storage_container_variance=True):
                active_set = self._narrow_type_set_to_annotation(value.type_set, str(selected_type))
            elif self._variant_selected_ref_storage_upcast_assignable(value, selected_type):
                active_set = TypeSet.of(selected_type)
            else:
                self._check_assignable(str(selected_type), value)
                active_set = self._narrow_type_set_to_annotation(value.type_set, str(selected_type))
        else:
            self._check_assignable(variant_type, value)
            active_set = self._narrow_type_set_to_annotation(value.type_set, variant_type)
        if active_set.is_bottom:
            target = str(selected_type) if selected_type is not None else variant_type
            raise TypeFlowError(f"cannot construct {variant_type} from {value.type_set.to_storage_type()} for {target}")
        constructed = AbstractValue.from_type_set(
            active_set,
            storage_type=variant_type,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            callable_ids=value.callable_ids,
            origin=f"variant constructor {variant_type}",
        )
        return replace(constructed, const_value=value.const_value)

    def _variant_selected_ref_storage_upcast_assignable(self, value: AbstractValue, selected_type: TypeKey) -> bool:
        if selected_type.kind not in {TypeKind.REF, TypeKind.CREF} or not selected_type.args:
            return False
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        for member in value.type_set.members:
            if member.kind != selected_type.kind or not member.args:
                return False
            if not self._type_assignable_to(member.args[0], selected_type.args[0]):
                return False
        return True

    def _infer_unsafe_cast(self, expr: UnsafeCast, value: AbstractValue) -> AbstractValue:
        target = self._resolve_annotation(expr.target_type)
        if target is None:
            raise TypeFlowError("unsafe_cast target type must be explicit")
        target_type = parse_type(target)
        if target_type.kind == TypeKind.UREF and target_type.args:
            target = "uref"
            target_type = parse_type(target)
        if target_type.kind == TypeKind.UREF and value.type_set.is_top:
            return AbstractValue.of_type(target, origin=f"unsafe_cast {target}")
        if target_type.kind == TypeKind.UREF:
            if not self._unsafe_cast_source_can_be_reference(value):
                raise TypeFlowError(f"cannot unsafe_cast {value.type_set.to_storage_type()} to uref")
            return AbstractValue.of_type(
                target,
                object_ids=value.object_ids,
                contained_object_ids=value.contained_object_ids,
                ref_targets=value.ref_targets,
                borrow_targets=value.borrow_targets,
                lvalue_targets=value.lvalue_targets,
                local_ref_targets=value.local_ref_targets,
                param_ref_targets=value.param_ref_targets,
                origin=f"unsafe_cast {target}",
            )
        if target_type.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} and target_type.args:
            if not self._unsafe_cast_source_can_be_reference(value):
                raise TypeFlowError(f"cannot unsafe_cast {value.type_set.to_storage_type()} to {target}")
            if target_type.kind == TypeKind.VREF:
                self._validate_vref_annotation(target)
            return AbstractValue.of_type(
                target,
                object_ids=value.object_ids,
                contained_object_ids=value.contained_object_ids,
                ref_targets=value.ref_targets,
                borrow_targets=value.borrow_targets,
                lvalue_targets=value.lvalue_targets,
                local_ref_targets=value.local_ref_targets,
                param_ref_targets=value.param_ref_targets,
                origin=f"unsafe_cast {target}",
            )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(target)),
            storage_type=target,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            callable_ids=value.callable_ids,
            origin=f"unsafe_cast {target}",
        )

    def _unsafe_cast_source_can_be_reference(self, value: AbstractValue) -> bool:
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return True
        return all(
            member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
            for member in value.type_set.members
        )

    def _infer_type_of(self, expr: TypeOf, env: TypeEnv) -> AbstractValue:
        value = self.infer_expr(expr.expr, env)
        return self._type_of_value(value, env)

    def _infer_type_is_expr(self, expr: TypeIs, value: AbstractValue, env: TypeEnv | None = None) -> AbstractValue:
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin=f"type is {expr.type_name}")
        target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
        if target.is_bottom:
            return AbstractValue.bottom()
        current = self._type_is_subject_type_set(value, env)
        if current.meet(target) == current:
            return AbstractValue.of_type("bool", const_value=True, origin=f"type is {expr.type_name}")
        if current.meet(target).is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin=f"type is {expr.type_name}")
        return AbstractValue.of_type("bool", origin=f"type is {expr.type_name}")

    def _type_is_subject_type_set(self, value: AbstractValue, env: TypeEnv | None) -> TypeSet:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value.type_set
        reflected = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.VARIANT and member.args:
                reflected = reflected.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member)),
                    max_members=self.max_variant_members,
                )
                continue
            if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
                reflected = reflected.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                    max_members=self.max_variant_members,
                )
                continue
            if member.kind == TypeKind.VREF and member.args:
                target_set = self._vref_runtime_target_type_set(value, env)
                reflected = reflected.join(
                    target_set or TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                    max_members=self.max_variant_members,
                )
                continue
            reflected = reflected.join(TypeSet.of(member), max_members=self.max_variant_members)
        return reflected

    def _type_of_value(self, value: AbstractValue, env: TypeEnv | None = None) -> AbstractValue:
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="type(...)")
        reflected = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.VARIANT and member.args:
                reflected = reflected.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member)),
                    max_members=self.max_variant_members,
                )
                continue
            if member.kind == TypeKind.TYPE_OBJECT:
                reflected = reflected.join(TypeSet.of(member), max_members=self.max_variant_members)
                continue
            if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
                reflected = reflected.join(TypeSet.of(member.args[0]), max_members=self.max_variant_members)
                continue
            if member.kind == TypeKind.VREF and member.args:
                target_set = self._vref_runtime_target_type_set(value, env)
                reflected = reflected.join(target_set or TypeSet.of(member.args[0]), max_members=self.max_variant_members)
                continue
            reflected = reflected.join(TypeSet.of(member), max_members=self.max_variant_members)
        if reflected.is_top:
            return AbstractValue.unknown(origin="type(...)")
        type_objects = tuple(TypeKey(TypeKind.TYPE_OBJECT, args=(member,)) for member in reflected.members)
        result = AbstractValue.from_type_set(TypeSet.from_iterable(type_objects), origin="type(...)")
        if len(type_objects) == 1:
            return replace(result, const_value=str(type_objects[0].args[0]))
        return result

    def _vref_runtime_target_type_set(self, value: AbstractValue, env: TypeEnv | None) -> TypeSet | None:
        if env is None or not value.ref_targets:
            return None
        result = TypeSet.bottom()
        for target in sorted(value.ref_targets):
            binding = env.lookup(target)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                continue
            result = result.join(binding.value.type_set, max_members=self.max_variant_members)
        return None if result.is_bottom else result

    def _infer_has_attr(self, expr: HasAttr, env: TypeEnv) -> AbstractValue:
        value = self.infer_expr(expr.expr, env)
        return self._has_attr_value(value, expr.attr_name)

    def _infer_isinstance_call(self, args: list[AbstractValue], env: TypeEnv) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("isinstance(...) expects value and type object")
        value, type_arg = args
        target = self._type_object_target_type_set(type_arg, "isinstance", allow_container=True)
        if target is None:
            return AbstractValue.of_type("bool", origin="isinstance")
        if target.is_bottom:
            return AbstractValue.bottom()
        true_set, false_set = self._isinstance_refined_type_sets(value, target, env)
        if true_set.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="isinstance")
        if false_set.is_bottom:
            return AbstractValue.of_type("bool", const_value=True, origin="isinstance")
        return AbstractValue.of_type("bool", origin="isinstance")

    def _infer_isinstance_expr(self, expr: IsInstance, value: AbstractValue, env: TypeEnv) -> AbstractValue:
        target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
        target = self._expand_target_type_set(target)
        if target.is_bottom:
            return AbstractValue.bottom()
        true_set, false_set = self._isinstance_refined_type_sets(value, target, env)
        if true_set.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin=f"isinstance({expr.type_name})")
        if false_set.is_bottom:
            return AbstractValue.of_type("bool", const_value=True, origin=f"isinstance({expr.type_name})")
        return AbstractValue.of_type("bool", origin=f"isinstance({expr.type_name})")

    def _isinstance_target_type_set(self, type_arg: AbstractValue) -> TypeSet | None:
        return self._type_object_target_type_set(type_arg, "isinstance", allow_container=True)

    def _type_object_target_type_set(
        self,
        type_arg: AbstractValue,
        call_name: str,
        *,
        allow_container: bool = False,
    ) -> TypeSet | None:
        if type_arg.type_set.is_top:
            return None
        if type_arg.type_set.is_bottom:
            return TypeSet.bottom()
        if allow_container:
            container_target = self._static_type_object_container_target_type_set(type_arg)
            if container_target is not None:
                return container_target
        invalid = [
            member
            for member in type_arg.type_set.members
            if member.kind != TypeKind.TYPE_OBJECT or not member.args
        ]
        if invalid:
            raise TypeFlowError(
                f"{call_name}(...) expects a statically known type object, got "
                + ", ".join(str(item) for item in sorted(invalid))
            )
        return TypeSet.from_iterable(member.args[0] for member in type_arg.type_set.members)

    def _static_type_object_container_target_type_set(self, container: AbstractValue) -> TypeSet | None:
        entries = self._static_classinfo_container_entries(container)
        if entries is None:
            return None
        target = TypeSet.bottom()
        for entry in entries:
            entry_target = self._type_object_target_type_set_if_known(entry)
            if entry_target is None:
                return None
            target = target.join(entry_target, max_members=self.max_variant_members)
        return target

    def _static_classinfo_container_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if value.type_set.is_top or value.type_set.is_bottom or len(value.type_set.members) != 1:
            return None
        typ = next(iter(value.type_set.members))
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY}:
            entries = self._static_list_entries(value)
            return entries if self._static_entries_within_limit(entries) else None
        if typ.kind == TypeKind.TUPLE:
            entries = self._static_tuple_entries(value)
            if entries is not None:
                return entries if self._static_entries_within_limit(entries) else None
            runtime_const = self._tuple_runtime_const(value)
            if isinstance(runtime_const, tuple) and len(runtime_const) == len(typ.args):
                if len(runtime_const) > self.max_static_iter_entries:
                    return None
                return tuple(
                    AbstractValue.of_type(str(arg_type), const_value=item, origin="tuple classinfo item")
                    for arg_type, item in zip(typ.args, runtime_const, strict=True)
                )
        return None

    def _infer_issubclass_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("issubclass(...) expects type object and type object")
        actual = self._type_object_target_type_set(args[0], "issubclass")
        expected = self._type_object_target_type_set(args[1], "issubclass", allow_container=True)
        if actual is None or expected is None:
            return AbstractValue.of_type("bool", origin="issubclass")
        if actual.is_bottom or expected.is_bottom:
            return AbstractValue.bottom()
        states = tuple(
            any(self._static_subclass_relation(actual_type, expected_type) for expected_type in expected.members)
            for actual_type in actual.members
        )
        if all(states):
            return AbstractValue.of_type("bool", const_value=True, origin="issubclass")
        if not any(states):
            return AbstractValue.of_type("bool", const_value=False, origin="issubclass")
        return AbstractValue.of_type("bool", origin="issubclass")

    def _issubclass_refined_type_object_sets(self, value: AbstractValue, expected: TypeSet) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom or expected.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        invalid = [
            member
            for member in value.type_set.members
            if member.kind != TypeKind.TYPE_OBJECT or not member.args
        ]
        if invalid:
            raise TypeFlowError(
                "issubclass(...) expects a statically known type object, got "
                + ", ".join(str(item) for item in sorted(invalid))
            )
        for member in value.type_set.members:
            actual_type = member.args[0]
            if any(self._static_subclass_relation(actual_type, expected_type) for expected_type in expected.members):
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
            else:
                false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return true_set, false_set

    def _static_subclass_relation(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        if self._type_assignable_to(actual_type, expected_type):
            return True
        actual_name, _ = self._interface_constraint(str(actual_type))
        expected_name, _ = self._interface_constraint(str(expected_type))
        if (
            self._lookup_interface_by_name(actual_name) is not None
            and self._lookup_interface_by_name(expected_name) is not None
            and self._interface_satisfies(actual_name, expected_name)
        ):
            return True
        actual_class = self._lookup_class_by_name(str(actual_type))
        if actual_class is not None:
            if self._class_satisfies_interface(actual_class, str(expected_type), class_name=str(actual_type)):
                return True
            expected_class = self._lookup_class_by_name(str(expected_type))
            if expected_class is not None and self._is_soft_interface_class(expected_class):
                return self._class_satisfies_soft_interface(actual_class, expected_class, str(expected_type), {})
        return False

    def _infer_callable_builtin_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("callable(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="callable")
        states = tuple(self._type_member_callable_state(member) for member in value.type_set.members)
        if all(state is True for state in states):
            return AbstractValue.of_type("bool", const_value=True, origin="callable")
        if all(state is False for state in states):
            return AbstractValue.of_type("bool", const_value=False, origin="callable")
        return AbstractValue.of_type("bool", origin="callable")

    def _callable_refined_type_sets(self, value: AbstractValue) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        for storage_member in value.type_set.members:
            members = type_members_from_storage_type(storage_member)
            if not members:
                members = (storage_member,)
            for member in members:
                state = self._type_member_callable_state(member)
                if state is True:
                    true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                elif state is False:
                    false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                else:
                    true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                    false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return true_set, false_set

    def _type_member_callable_state(self, typ: TypeKey) -> bool | None:
        if typ.kind in {TypeKind.CALLABLE, TypeKind.TYPE_OBJECT}:
            return True
        if typ.kind != TypeKind.VARIANT or not typ.args:
            return False
        states = tuple(self._type_member_callable_state(member) for member in typ.args)
        if all(state is True for state in states):
            return True
        if all(state is False for state in states):
            return False
        return None

    def _infer_hash_call(self, args: list[AbstractValue], env: TypeEnv | None = None) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("hash(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        self._check_hashable_value(value, "hash argument")
        if value.type_set.is_top:
            return AbstractValue.of_type("int64", origin="hash")
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.CLASS:
                result = result.join(
                    self._infer_class_hash_call(value.with_type_set(TypeSet.of(member), origin="hash receiver"), member, env),
                    max_members=self.max_variant_members,
                )
            else:
                result = result.join(AbstractValue.of_type("int64", origin="hash"), max_members=self.max_variant_members)
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_class_hash_call(self, receiver: AbstractValue, receiver_type: TypeKey, env: TypeEnv | None) -> AbstractValue:
        class_def = self._lookup_class_by_name(str(receiver_type))
        if class_def is None:
            return AbstractValue.of_type("int64", origin="hash")
        result = AbstractValue.bottom()
        matched = False
        for method in self._lookup_methods(class_def, "__hash__"):
            narrowed = self._narrow_args_for_params(method, [receiver])
            if narrowed is None:
                continue
            matched = True
            value = self._solve_method_summary(class_def, method, narrowed[0], [], env=env)
            if not self._type_set_assignable_to(value.type_set, "int64"):
                raise TypeFlowError(
                    f"hash(...) method '__hash__' must return int64, got {value.type_set.to_storage_type()}"
                )
            result = result.join(
                self._coerce_value_for_declared_storage("int64", value).with_type_set(TypeSet.of("int64"), origin="hash"),
                max_members=self.max_variant_members,
            )
        if not matched:
            raise TypeFlowError(f"class {class_def.name} used as hash argument must define __hash__(self) -> int64")
        return result

    def _has_attr_value(self, value: AbstractValue, attr_name: str) -> AbstractValue:
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin=f"hasattr({attr_name})")
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        states = tuple(self._type_has_attr_state(member, attr_name) for member in self._runtime_storage_candidate_members(value.type_set))
        if all(state is True for state in states):
            return AbstractValue.of_type("bool", const_value=True, origin=f"hasattr({attr_name})")
        if all(state is False for state in states):
            return AbstractValue.of_type("bool", const_value=False, origin=f"hasattr({attr_name})")
        return AbstractValue.of_type("bool", origin=f"hasattr({attr_name})")

    def _infer_literal_pattern_match(self, expr: LiteralPatternMatch, env: TypeEnv) -> AbstractValue:
        subject = self.infer_expr(expr.subject, env)
        literal = self.infer_expr(expr.literal, env)
        return self._literal_pattern_match_value(subject, literal)

    def _literal_pattern_match_value(self, subject: AbstractValue, literal: AbstractValue) -> AbstractValue:
        if subject.type_set.is_bottom or literal.type_set.is_bottom:
            return AbstractValue.bottom()
        if subject.const_value is not UNKNOWN_CONST and literal.const_value is not UNKNOWN_CONST:
            return AbstractValue.of_type("bool", const_value=subject.const_value == literal.const_value, origin="literal match")
        matching = self._literal_pattern_matching_type_set(subject.type_set, literal)
        if matching.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="literal match")
        return AbstractValue.of_type("bool", origin="literal match")

    def _literal_pattern_matching_type_set(self, subject: TypeSet, literal: AbstractValue) -> TypeSet:
        if subject.is_bottom or literal.type_set.is_bottom:
            return TypeSet.bottom()
        if subject.is_top or literal.type_set.is_top:
            return subject
        return TypeSet.from_iterable(
            member
            for member in subject.members
            if self._type_assignable_to_any(member, tuple(literal.type_set.members))
            or self._type_set_assignable_to(literal.type_set, str(member))
        )

    def _literal_pattern_excludes_whole_type_on_false(self, literal: AbstractValue, matching: TypeSet) -> bool:
        if matching.is_bottom or matching.is_top:
            return False
        if literal.const_value is None:
            return matching.members == frozenset({parse_type("NoneType")})
        return False

    def _infer_tuple_pattern_match(self, expr: TuplePatternMatch, env: TypeEnv) -> AbstractValue:
        value = self.infer_expr(expr.subject, env)
        return self._tuple_pattern_match_value(value, expr.elements)

    def _tuple_pattern_match_value(self, value: AbstractValue, elements: tuple[MatchPattern, ...]) -> AbstractValue:
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="tuple match")
        candidates = TypeSet.from_iterable(self._runtime_storage_candidate_members(value.type_set))
        matching = self._tuple_pattern_matching_type_set(candidates, elements)
        if matching.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="tuple match")
        if matching == candidates:
            runtime_const = self._tuple_runtime_const(value)
            if runtime_const is not UNKNOWN_CONST:
                const_result = self._tuple_pattern_matches_const(runtime_const, elements)
                if const_result is not None:
                    return AbstractValue.of_type("bool", const_value=const_result, origin="tuple match")
            return AbstractValue.of_type("bool", origin="tuple match")
        return AbstractValue.of_type("bool", origin="tuple match")

    def _tuple_pattern_matching_type_set(self, type_set: TypeSet, elements: tuple[MatchPattern, ...]) -> TypeSet:
        if type_set.is_bottom:
            return TypeSet.bottom()
        if type_set.is_top:
            return TypeSet.top()
        return TypeSet.from_iterable(
            member for member in type_set.members if self._tuple_type_matches_pattern(member, elements)
        )

    def _tuple_type_matches_pattern(self, typ: TypeKey, elements: tuple[MatchPattern, ...]) -> bool:
        if typ.kind != TypeKind.TUPLE:
            return False
        slots = self._tuple_pattern_slots(len(typ.args), elements)
        if slots is None:
            return False
        return all(
            self._tuple_element_type_matches_pattern(typ.args[index], pattern)
            for index, pattern in slots
        )

    def _tuple_element_type_matches_pattern(self, typ: TypeKey, pattern: MatchPattern) -> bool:
        if pattern.kind == "wildcard":
            return True
        if pattern.kind == "type":
            if pattern.type_name is None:
                return False
            return not self._narrow_type_set_to_annotation(TypeSet.of(typ), pattern.type_name).is_bottom
        if pattern.kind == "literal":
            if pattern.literal is None:
                return False
            literal_value = self.infer_expr(pattern.literal, TypeEnv())
            return not self._literal_pattern_matching_type_set(TypeSet.of(typ), literal_value).is_bottom
        if pattern.kind == "tuple":
            return self._tuple_type_matches_pattern(typ, pattern.elements)
        return False

    def _tuple_pattern_matches_const(self, value: object, elements: tuple[MatchPattern, ...]) -> bool | None:
        if not isinstance(value, tuple):
            return False
        slots = self._tuple_pattern_slots(len(value), elements)
        if slots is None:
            return False
        for index, pattern in slots:
            matched = self._tuple_const_item_matches_pattern(value[index], pattern)
            if matched is None:
                return None
            if not matched:
                return False
        return True

    def _tuple_pattern_slots(self, tuple_len: int, elements: tuple[MatchPattern, ...]) -> tuple[tuple[int, MatchPattern], ...] | None:
        rest_indices = [index for index, element in enumerate(elements) if element.kind == "rest"]
        if len(rest_indices) > 1:
            return None
        if not rest_indices:
            if tuple_len != len(elements):
                return None
            return tuple((index, element) for index, element in enumerate(elements))

        rest_index = rest_indices[0]
        prefix = elements[:rest_index]
        suffix = elements[rest_index + 1:]
        if tuple_len < len(prefix) + len(suffix):
            return None
        slots: list[tuple[int, MatchPattern]] = []
        slots.extend((index, element) for index, element in enumerate(prefix))
        suffix_start = tuple_len - len(suffix)
        slots.extend((suffix_start + index, element) for index, element in enumerate(suffix))
        return tuple(slots)

    def _tuple_pattern_rest_indices(self, tuple_len: int, elements: tuple[MatchPattern, ...]) -> tuple[int, ...] | None:
        rest_indices = [index for index, element in enumerate(elements) if element.kind == "rest"]
        if len(rest_indices) != 1:
            return ()
        rest_index = rest_indices[0]
        prefix_len = rest_index
        suffix_len = len(elements) - rest_index - 1
        if tuple_len < prefix_len + suffix_len:
            return None
        return tuple(range(prefix_len, tuple_len - suffix_len))

    def _tuple_pattern_bound_elements(self, type_set: TypeSet, elements: tuple[MatchPattern, ...]) -> tuple[tuple[int, MatchPattern], ...]:
        if type_set.is_top or type_set.is_bottom:
            return tuple(
                (index, pattern)
                for index, pattern in enumerate(elements)
                if pattern.kind != "rest"
            )
        slots: list[tuple[int, MatchPattern]] = []
        for typ in type_set.members:
            if typ.kind != TypeKind.TUPLE:
                continue
            mapped = self._tuple_pattern_slots(len(typ.args), elements)
            if mapped is not None:
                slots.extend(mapped)
        deduped: dict[tuple[int, int], tuple[int, MatchPattern]] = {}
        for index, pattern in slots:
            deduped[(index, id(pattern))] = (index, pattern)
        return tuple(deduped.values())

    def _tuple_const_item_matches_pattern(self, value: object, pattern: MatchPattern) -> bool | None:
        if pattern.kind == "wildcard":
            return True
        if pattern.kind == "literal":
            if pattern.literal is None:
                return False
            literal_value = self.infer_expr(pattern.literal, TypeEnv())
            return None if literal_value.const_value is UNKNOWN_CONST else value == literal_value.const_value
        if pattern.kind == "tuple":
            return self._tuple_pattern_matches_const(value, pattern.elements)
        if pattern.kind == "type":
            if pattern.type_name is None:
                return False
            value_type = TypeSet.of(literal_type(value))
            return not self._narrow_type_set_to_annotation(value_type, pattern.type_name).is_bottom
        return False

    def _infer_class_pattern_match(self, expr: ClassPatternMatch, env: TypeEnv) -> AbstractValue:
        value = self.infer_expr(expr.subject, env)
        return self._class_pattern_match_value(expr.subject, value, expr.pattern, env)

    def _class_pattern_match_value(
        self,
        subject: Expr,
        value: AbstractValue,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> AbstractValue:
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="class match")
        candidates = TypeSet.from_iterable(self._runtime_storage_candidate_members(value.type_set))
        matching = self._class_pattern_matching_type_set(candidates, pattern)
        if matching.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="class match")
        if matching == candidates:
            known = self._class_pattern_known_match(subject, value, pattern, env)
            if known is not None:
                return AbstractValue.of_type("bool", const_value=known, origin="class match")
        return AbstractValue.of_type("bool", origin="class match")

    def _class_pattern_matching_type_set(self, type_set: TypeSet, pattern: MatchPattern) -> TypeSet:
        if pattern.kind != "class" or pattern.type_name is None:
            return TypeSet.bottom()
        if type_set.is_bottom:
            return TypeSet.bottom()
        if type_set.is_top:
            return TypeSet.top()
        return TypeSet.from_iterable(
            member for member in type_set.members if self._type_matches_class_pattern(member, pattern)
        )

    def _type_matches_class_pattern(self, typ: TypeKey, pattern: MatchPattern) -> bool:
        surface = self._class_pattern_surface_type(typ)
        if surface is None or pattern.type_name is None:
            return False
        target = self._resolve_import_alias_type(self.type_resolver.resolve(pattern.type_name, module=self.current_module))
        if not self._type_assignable_to(surface, target):
            return False
        return all(
            self._class_field_pattern_may_match(surface, field_name, field_pattern)
            for field_name, field_pattern in self._class_pattern_fields(surface, pattern)
        )

    def _class_pattern_surface_type(self, typ: TypeKey) -> TypeKey | None:
        if typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} and typ.args:
            return typ.args[0]
        return typ

    def _class_pattern_fields(self, surface: TypeKey, pattern: MatchPattern) -> tuple[tuple[str, MatchPattern], ...]:
        field_patterns = list(pattern.fields)
        if pattern.elements:
            positional = self._class_pattern_positional_fields(surface, pattern)
            if len(pattern.elements) > len(positional):
                return tuple(field_patterns) + tuple(
                    (f"__missing_positional_{index}", element)
                    for index, element in enumerate(pattern.elements)
                )
            field_patterns.extend(zip(positional, pattern.elements, strict=False))
        return tuple(field_patterns)

    def _class_pattern_positional_fields(self, surface: TypeKey, pattern: MatchPattern) -> tuple[str, ...]:
        class_name = pattern.type_name or str(surface)
        class_def = self._lookup_class_by_name(class_name) or self._lookup_class_by_name(str(surface))
        if class_def is None:
            return ()
        fields: list[str] = []
        seen: set[str] = set()
        for current in reversed(self._class_mro(class_def)):
            for field in current.fields:
                if field.name not in seen:
                    fields.append(field.name)
                    seen.add(field.name)
        return tuple(fields)

    def _class_field_pattern_may_match(self, surface: TypeKey, field_name: str, pattern: MatchPattern) -> bool:
        field_value = self._static_class_field_value(TypeSet.of(surface), field_name)
        if field_value is None:
            return False
        return self._pattern_may_match_value(field_value, pattern)

    def _class_pattern_known_match(
        self,
        subject: Expr,
        value: AbstractValue,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> bool | None:
        matching = self._class_pattern_matching_type_set(value.type_set, pattern)
        if matching.is_bottom:
            return False
        if matching != value.type_set:
            return None
        for field_name, field_pattern in self._class_pattern_fields_for_value(value.type_set, pattern):
            field_value = self._class_pattern_field_value(subject, value, field_name, env)
            if field_value is None:
                return False
            matched = self._pattern_known_match_value(field_value, field_pattern, env)
            if matched is False:
                return False
            if matched is None:
                return None
        return True

    def _class_pattern_fields_for_value(self, type_set: TypeSet, pattern: MatchPattern) -> tuple[tuple[str, MatchPattern], ...]:
        if type_set.is_top or type_set.is_bottom:
            return pattern.fields
        fields: list[tuple[str, MatchPattern]] = list(pattern.fields)
        if pattern.elements:
            field_names: tuple[str, ...] = ()
            for member in type_set.members:
                surface = self._class_pattern_surface_type(member)
                if surface is None:
                    continue
                candidate = self._class_pattern_positional_fields(surface, pattern)
                if not field_names or len(candidate) < len(field_names):
                    field_names = candidate
            fields.extend(zip(field_names, pattern.elements, strict=False))
        return tuple(fields)

    def _class_pattern_field_value(
        self,
        subject: Expr,
        value: AbstractValue,
        field_name: str,
        env: TypeEnv,
    ) -> AbstractValue | None:
        try:
            return self._field_access_with_value(FieldAccess(subject, field_name), value, env)
        except TypeFlowError:
            return None

    def _static_class_field_value(self, type_set: TypeSet, field_name: str) -> AbstractValue | None:
        if type_set.is_bottom:
            return AbstractValue.bottom()
        if type_set.is_top:
            return AbstractValue.unknown(origin=f"field {field_name}")
        result = TypeSet.bottom()
        for typ in type_set.members:
            surface = self._class_pattern_surface_type(typ)
            class_def = self._lookup_class_by_name(str(surface)) if surface is not None else None
            field = self._lookup_field(class_def, field_name) if class_def is not None else None
            if field is None:
                return None
            result = result.join(
                TypeSet.from_iterable(self._annotation_members(field.annotation)),
                max_members=self.max_variant_members,
            )
        return AbstractValue.from_type_set(result, origin=f"field {field_name}")

    def _pattern_may_match_value(self, value: AbstractValue, pattern: MatchPattern) -> bool:
        matched = self._pattern_known_match_value(value, pattern, TypeEnv())
        if matched is not None:
            return matched
        if pattern.kind == "tuple":
            return not self._tuple_pattern_matching_type_set(value.type_set, pattern.elements).is_bottom
        if pattern.kind == "class":
            return not self._class_pattern_matching_type_set(value.type_set, pattern).is_bottom
        return True

    def _pattern_known_match_value(self, value: AbstractValue, pattern: MatchPattern, env: TypeEnv) -> bool | None:
        if pattern.kind == "wildcard":
            return True
        if pattern.kind == "type":
            if pattern.type_name is None:
                return False
            narrowed = self._narrow_type_set_to_annotation(value.type_set, pattern.type_name)
            if narrowed.is_bottom:
                return False
            return True if narrowed == value.type_set else None
        if pattern.kind == "literal":
            if pattern.literal is None:
                return False
            literal_value = self.infer_expr(pattern.literal, env)
            if value.const_value is not UNKNOWN_CONST and literal_value.const_value is not UNKNOWN_CONST:
                return value.const_value == literal_value.const_value
            return False if self._literal_pattern_matching_type_set(value.type_set, literal_value).is_bottom else None
        if pattern.kind == "tuple":
            matching = self._tuple_pattern_matching_type_set(value.type_set, pattern.elements)
            if matching.is_bottom:
                return False
            runtime_const = self._tuple_runtime_const(value)
            if runtime_const is not UNKNOWN_CONST:
                return self._tuple_pattern_matches_const(runtime_const, pattern.elements)
            return True if matching == value.type_set and self._pattern_is_type_total(pattern) else None
        if pattern.kind == "class":
            matching = self._class_pattern_matching_type_set(value.type_set, pattern)
            if matching.is_bottom:
                return False
            if matching != value.type_set:
                return None
            return True if self._pattern_is_type_total(pattern) else None
        return False

    def _pattern_is_type_total(self, pattern: MatchPattern) -> bool:
        if pattern.kind in {"wildcard", "type"}:
            return True
        if pattern.kind == "tuple":
            return all(self._pattern_is_type_total(element) for element in pattern.elements)
        if pattern.kind == "class":
            return all(
                self._pattern_is_type_total(field_pattern)
                for _, field_pattern in pattern.fields
            ) and all(self._pattern_is_type_total(element) for element in pattern.elements)
        return False

    def _infer_field_access(self, expr: FieldAccess, env: TypeEnv) -> AbstractValue:
        if isinstance(expr.receiver, Name):
            binding = env.lookup(expr.receiver.name)
            if binding is None or not binding.initialized:
                module_attr = self._module_namespace_attr_value(expr.receiver.name, expr.field_name)
                if module_attr is not None:
                    return module_attr
                raise TypeFlowError(f"name '{expr.receiver.name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {expr.receiver.name} has already been deleted")
            if binding.moved:
                raise TypeFlowError(f"binding '{expr.receiver.name}' has been moved")
            existing = env.lookup_field(expr.receiver.name, expr.field_name)
            if existing is not None:
                self._reject_deleted_slot_value(existing, f"field {expr.field_name}")
                return self._reject_deallocated_region_value(existing, env, f"field {expr.field_name}")
        receiver_value = self.infer_expr(expr.receiver, env)
        return self._field_access_with_value(expr, receiver_value, env)

    def _field_access_with_value(self, expr: FieldAccess, receiver_value: AbstractValue, env: TypeEnv) -> AbstractValue:
        if isinstance(expr.receiver, Name):
            existing = env.lookup_field(expr.receiver.name, expr.field_name)
            if existing is not None:
                self._reject_deleted_slot_value(existing, f"field {expr.field_name}")
                return self._reject_deallocated_region_value(existing, env, f"field {expr.field_name}")
        storage_type = self._field_storage_type(receiver_value, expr.field_name)
        slice_value = self._slice_field_value(receiver_value, expr.field_name, storage_type)
        if slice_value is not None:
            return slice_value
        existing = self._lookup_value_field(receiver_value, expr.field_name, env, storage_type)
        if existing is not None:
            self._reject_deleted_slot_value(existing, f"field {expr.field_name}")
            return self._reject_deallocated_region_value(existing, env, f"field {expr.field_name}")
        value = AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(storage_type)),
            storage_type=storage_type,
            origin=f"field {expr.field_name}",
        )
        return self._reject_deallocated_region_value(value, env, f"field {expr.field_name}")

    def _module_namespace_attr_value(self, receiver_name: str, field_name: str) -> AbstractValue | None:
        module_name = self._module_namespace_import_name(receiver_name)
        if module_name is None:
            return None
        qualified = f"{module_name}.{field_name}"
        function_value = self._static_function_value(qualified)
        if function_value is not None:
            return function_value
        class_def = self._lookup_class_by_name(qualified)
        if class_def is None:
            return None
        class_name = self._canonical_class_value_name(qualified, class_def)
        return AbstractValue.of_type(
            f"type[{class_name}]",
            const_value=class_name,
            origin=f"module type {qualified}",
        )

    def _module_namespace_import_name(self, receiver_name: str) -> str | None:
        if self.current_module is None:
            return None
        current = self.modules.get(self.current_module)
        if current is None:
            return None
        alias = current.import_aliases.get(receiver_name)
        if alias is not None:
            return alias
        if receiver_name in self._module_dependencies(current):
            return receiver_name
        return None

    def _lookup_value_field(
        self,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
        storage_type: str,
    ) -> AbstractValue | None:
        if not receiver_value.object_ids:
            return None
        result = AbstractValue.bottom()
        missing = False
        for object_id in sorted(receiver_value.object_ids):
            value = env.field_facts.get((object_id, field_name))
            if value is None:
                missing = True
                continue
            result = result.join(value, max_members=self.max_variant_members)
        if result.type_set.is_bottom:
            return None
        if missing:
            fallback = AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(storage_type)),
                storage_type=storage_type,
                origin=f"field {field_name}",
            )
            result = result.join(fallback, max_members=self.max_variant_members)
        return result

    def _reject_deleted_slot_value(self, value: AbstractValue, context: str) -> None:
        if value.const_value is DELETED_CONST:
            raise TypeFlowError(f"{context} has been deleted")

    def _lookup_value_field_path(
        self,
        receiver_value: AbstractValue,
        field_path: tuple[str, ...],
        env: TypeEnv,
    ) -> AbstractValue | None:
        if not field_path:
            return receiver_value
        current = receiver_value
        for field_name in field_path:
            storage_type = self._field_storage_type(current, field_name)
            field_value = self._lookup_value_field(current, field_name, env, storage_type)
            if field_value is None:
                field_value = AbstractValue.from_type_set(
                    TypeSet.from_iterable(self._annotation_members(storage_type)),
                    storage_type=storage_type,
                    origin=f"field {field_name}",
                )
            current = field_value
        return current

    def _contained_field_storage_type(
        self,
        receiver_value: AbstractValue,
        field_name: str,
        *,
        fallback_storage: str | None = None,
    ) -> str:
        owner = self._contained_object_owner_value(receiver_value)
        if owner is None:
            return fallback_storage or "unknown"
        try:
            return self._field_storage_type(owner, field_name)
        except TypeFlowError:
            return fallback_storage or "unknown"

    def _contained_object_owner_value(self, receiver_value: AbstractValue) -> AbstractValue | None:
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None
        members: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY, TypeKind.SET} and typ.args:
                storage = self._single_container_element_storage(receiver_value, typ.kind) or str(typ.args[0])
                members.extend(type_members_from_storage_type(storage))
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                _, value_type = self._dict_receiver_key_value_types(receiver_value, typ)
                members.extend(type_members_from_storage_type(value_type))
            elif typ.kind == TypeKind.TUPLE:
                members.extend(typ.args)
        if not members:
            return None
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(members),
            storage_type=TypeSet.from_iterable(members).to_storage_type(),
            object_ids=receiver_value.contained_object_ids,
            origin="contained field owner",
        )

    def _lookup_contained_value_field(
        self,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
        storage_type: str,
    ) -> AbstractValue | None:
        if not receiver_value.contained_object_ids:
            return None
        possible_facts = env.possible_field_facts()
        result = AbstractValue.bottom()
        missing = False
        for object_id in sorted(receiver_value.contained_object_ids):
            key = (object_id, field_name)
            value = possible_facts.get(key)
            if value is None:
                missing = True
                continue
            result = result.join(value, max_members=self.max_variant_members)
            if key not in env.field_facts:
                missing = True
        if result.type_set.is_bottom:
            return None
        if missing:
            fallback = AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(storage_type)),
                storage_type=storage_type,
                origin=f"contained field {field_name}",
            )
            result = result.join(fallback, max_members=self.max_variant_members)
        return result

    def _possible_value_field(
        self,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
    ) -> AbstractValue | None:
        if not receiver_value.object_ids:
            return None
        result = AbstractValue.bottom()
        for object_id in sorted(receiver_value.object_ids):
            value = env.possible_field_facts().get((object_id, field_name))
            if value is None:
                continue
            result = result.join(value, max_members=self.max_variant_members)
        if result.type_set.is_bottom:
            return None
        return result

    def _infer_method_call(self, expr: MethodCall, env: TypeEnv) -> AbstractValue:
        receiver_value = self.infer_expr(expr.receiver, env)
        args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
        kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
        kwarg_exprs = (*kwarg_exprs, *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env))
        if receiver_value.type_set.is_top:
            return AbstractValue.unknown(origin=f"method {expr.method_name}")
        call_receiver = self._method_call_surface_receiver(receiver_value, env, expr.method_name)
        if kwargs:
            return self._infer_method_call_named(
                expr,
                call_receiver,
                args,
                kwargs,
                env,
                tuple(arg_exprs),
                kwarg_exprs,
                    readonly_receiver=self._has_cref_receiver(receiver_value),
                    call_site=f"method:{id(expr)}",
                )
        return self._infer_method_call_with_values(
            expr,
            call_receiver,
            args,
            env,
            tuple(arg_exprs),
            readonly_receiver=self._has_cref_receiver(receiver_value),
            call_site=f"method:{id(expr)}",
        )

    def _infer_method_call_with_values(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None = None,
        *,
        readonly_receiver: bool = False,
        call_site: str | None = None,
    ) -> AbstractValue:
        builtin = self._infer_builtin_method(expr.method_name, receiver_value, args, expr)
        if builtin is not None:
            if readonly_receiver and self._builtin_method_mutates_receiver(expr.method_name, receiver_value):
                raise TypeFlowError(f"cannot call mutating method '{expr.method_name}' through cref receiver")
            return builtin
        if self._is_type_object_value(receiver_value):
            return self._infer_type_object_method_call(
                expr.method_name,
                receiver_value,
                args,
                (),
                env,
                arg_exprs,
                (),
                call_site=call_site,
            )
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        readonly_blocked = False
        for typ in self._method_receiver_dispatch_types(receiver_value):
            member_receiver = receiver_value.with_type_set(TypeSet.of(typ), origin=f"builtin method dispatch {typ}")
            member_builtin = self._infer_builtin_method(expr.method_name, member_receiver, args, expr)
            if member_builtin is not None:
                if readonly_receiver and self._builtin_method_mutates_receiver(expr.method_name, member_receiver):
                    readonly_blocked = True
                    continue
                result = result.join(member_builtin, max_members=self.max_variant_members)
                continue
            if self._is_interface_type(typ) and not self._interface_type_has_method(typ, expr.method_name):
                invalid.append(typ)
                continue
            dispatch_classes = self._dispatch_classes_for_type(typ)
            if not dispatch_classes:
                interface_slot = self._infer_interface_slot_method_call(
                    typ,
                    expr.method_name,
                    args,
                    (),
                    env,
                    arg_exprs,
                    (),
                )
                if interface_slot is not None:
                    result = result.join(interface_slot, max_members=self.max_variant_members)
                    continue
                invalid.append(typ)
                continue
            dispatched = False
            for class_def in dispatch_classes:
                for method_owner, methods in self._lookup_method_layers(class_def, expr.method_name):
                    layer_dispatched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, typ, method_owner)
                        if not self._method_expects_receiver(method):
                            ordered = self._complete_call_args(method.params, args, (), env)
                            ordered_exprs = (
                                self._complete_call_exprs(method.params, arg_exprs, ())
                                if arg_exprs is not None
                                else None
                            )
                            if ordered is None:
                                continue
                            for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, env):
                                specialized = self._specialize_function(method, narrowed_args)
                                self._record_generic_specialization(
                                    method,
                                    specialized,
                                    narrowed_args,
                                    owner_name=self._method_specialization_owner(method_owner, method),
                                )
                                summary_value = self._solve_static_method_summary(
                                    method_owner,
                                    specialized,
                                    narrowed_args,
                                    env=None if readonly_receiver else env,
                                    materialization_site=call_site,
                                )
                                dispatched = True
                                layer_dispatched = True
                                result = result.join(summary_value, max_members=self.max_variant_members)
                            continue
                        ordered = self._complete_call_args(method.params[1:], args, (), env)
                        ordered_exprs = (
                            self._complete_call_exprs(method.params[1:], arg_exprs, ())
                            if arg_exprs is not None
                            else None
                        )
                        if ordered is None:
                            continue
                        dispatch_receiver = receiver_value.with_type_set(TypeSet.of(typ), origin=f"method dispatch {typ}")
                        if self._is_interface_type(typ):
                            dispatch_receiver = receiver_value.with_type_set(TypeSet.of(class_def.name), origin=f"interface dispatch {typ}")
                        prepared_candidates = self._prepare_method_call_candidates(
                            method,
                            dispatch_receiver,
                            ordered,
                            ordered_exprs,
                            env,
                            class_def=method_owner,
                        )
                        for specialized, narrowed_receiver, narrowed_args in prepared_candidates:
                            summary_value = self._solve_method_summary(
                                method_owner,
                                specialized,
                                narrowed_receiver,
                                narrowed_args,
                                env=None if readonly_receiver else env,
                                materialization_site=call_site,
                            )
                            if self._readonly_receiver_method_mutates(
                                readonly_receiver,
                                method_owner,
                                specialized,
                                [narrowed_receiver, *narrowed_args],
                            ):
                                readonly_blocked = True
                                continue
                            dispatched = True
                            layer_dispatched = True
                            result = result.join(summary_value, max_members=self.max_variant_members)
                    if layer_dispatched:
                        break
            if not dispatched:
                interface_slot = self._infer_interface_slot_method_call(
                    typ,
                    expr.method_name,
                    args,
                    (),
                    env,
                    arg_exprs,
                    (),
                )
                if interface_slot is not None:
                    dispatched = True
                    result = result.join(interface_slot, max_members=self.max_variant_members)
                    continue
                invalid.append(typ)
        if result.type_set.is_bottom and readonly_blocked:
            raise TypeFlowError(f"cannot call mutating method '{expr.method_name}' through cref receiver")
        if invalid:
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return result

    def _infer_method_call_named(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        *,
        readonly_receiver: bool = False,
        call_site: str | None = None,
    ) -> AbstractValue:
        builtin_args = self._normalize_builtin_method_kwargs(expr.method_name, receiver_value, args, kwargs)
        if builtin_args is not None:
            return self._infer_method_call_with_values(
                expr,
                receiver_value,
                builtin_args,
                env,
                positional_exprs,
                readonly_receiver=readonly_receiver,
                call_site=call_site,
            )
        if self._is_type_object_value(receiver_value):
            return self._infer_type_object_method_call(
                expr.method_name,
                receiver_value,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        matched = False
        readonly_blocked = False
        for typ in self._method_receiver_dispatch_types(receiver_value):
            member_receiver = receiver_value.with_type_set(TypeSet.of(typ), origin=f"builtin method dispatch {typ}")
            member_builtin_args = self._normalize_builtin_method_kwargs(expr.method_name, member_receiver, args, kwargs)
            if member_builtin_args is not None:
                member_builtin = self._infer_builtin_method(expr.method_name, member_receiver, member_builtin_args, expr)
                if member_builtin is not None:
                    if readonly_receiver and self._builtin_method_mutates_receiver(expr.method_name, member_receiver):
                        readonly_blocked = True
                        continue
                    matched = True
                    result = result.join(member_builtin, max_members=self.max_variant_members)
                    continue
            if self._is_interface_type(typ) and not self._interface_type_has_method(typ, expr.method_name):
                invalid.append(typ)
                continue
            dispatch_classes = self._dispatch_classes_for_type(typ)
            if not dispatch_classes:
                interface_slot = self._infer_interface_slot_method_call(
                    typ,
                    expr.method_name,
                    args,
                    kwargs,
                    env,
                    positional_exprs,
                    kwarg_exprs,
                )
                if interface_slot is not None:
                    matched = True
                    result = result.join(interface_slot, max_members=self.max_variant_members)
                    continue
                invalid.append(typ)
                continue
            dispatched = False
            for class_def in dispatch_classes:
                for method_owner, methods in self._lookup_method_layers(class_def, expr.method_name):
                    layer_dispatched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, typ, method_owner)
                        if not self._method_expects_receiver(method):
                            ordered = self._complete_call_args(method.params, args, kwargs, env)
                            ordered_exprs = (
                                self._complete_call_exprs(method.params, positional_exprs, kwarg_exprs)
                                if positional_exprs is not None
                                else None
                            )
                            if ordered is None:
                                continue
                            for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, env):
                                specialized = self._specialize_function(method, narrowed_args)
                                self._record_generic_specialization(
                                    method,
                                    specialized,
                                    narrowed_args,
                                    owner_name=self._method_specialization_owner(method_owner, method),
                                )
                                summary_value = self._solve_static_method_summary(
                                    method_owner,
                                    specialized,
                                    narrowed_args,
                                    env=None if readonly_receiver else env,
                                    materialization_site=call_site,
                                )
                                dispatched = True
                                matched = True
                                layer_dispatched = True
                                result = result.join(summary_value, max_members=self.max_variant_members)
                            continue
                        ordered = self._complete_call_args(method.params[1:], args, kwargs, env)
                        ordered_exprs = (
                            self._complete_call_exprs(method.params[1:], positional_exprs, kwarg_exprs)
                            if positional_exprs is not None
                            else None
                        )
                        if ordered is None:
                            continue
                        dispatch_receiver = receiver_value.with_type_set(TypeSet.of(typ), origin=f"method dispatch {typ}")
                        if self._is_interface_type(typ):
                            dispatch_receiver = receiver_value.with_type_set(TypeSet.of(class_def.name), origin=f"interface dispatch {typ}")
                        prepared_candidates = self._prepare_method_call_candidates(
                            method,
                            dispatch_receiver,
                            ordered,
                            ordered_exprs,
                            env,
                            class_def=method_owner,
                        )
                        for specialized, narrowed_receiver, narrowed_args in prepared_candidates:
                            summary_value = self._solve_method_summary(
                                method_owner,
                                specialized,
                                narrowed_receiver,
                                narrowed_args,
                                env=None if readonly_receiver else env,
                                materialization_site=call_site,
                            )
                            if self._readonly_receiver_method_mutates(
                                readonly_receiver,
                                method_owner,
                                specialized,
                                [narrowed_receiver, *narrowed_args],
                            ):
                                readonly_blocked = True
                                continue
                            dispatched = True
                            matched = True
                            layer_dispatched = True
                            result = result.join(summary_value, max_members=self.max_variant_members)
                    if layer_dispatched:
                        break
            if not dispatched:
                interface_slot = self._infer_interface_slot_method_call(
                    typ,
                    expr.method_name,
                    args,
                    kwargs,
                    env,
                    positional_exprs,
                    kwarg_exprs,
                )
                if interface_slot is not None:
                    dispatched = True
                    matched = True
                    result = result.join(interface_slot, max_members=self.max_variant_members)
                    continue
                invalid.append(typ)
        if invalid:
            if readonly_blocked:
                raise TypeFlowError(f"cannot call mutating method '{expr.method_name}' through cref receiver")
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        if result.type_set.is_bottom:
            if readonly_blocked:
                raise TypeFlowError(f"cannot call mutating method '{expr.method_name}' through cref receiver")
            raise TypeFlowError(f"method '{expr.method_name}' does not accept keyword argument layout")
        return result

    def _method_receiver_dispatch_types(self, receiver_value: AbstractValue) -> tuple[TypeKey, ...]:
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return ()
        members: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                members.extend(typ.args)
            else:
                members.append(typ)
        return tuple(dict.fromkeys(members))

    def _infer_type_object_method_call(
        self,
        method_name: str,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for typ in self._type_object_value_members(receiver_value):
            if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
                invalid.append(typ)
                continue
            target = typ.args[0]
            if self._is_interface_type(target) and not self._interface_type_has_method(target, method_name):
                invalid.append(typ)
                continue
            dispatch_classes = self._type_object_dispatch_classes_for_target(target)
            if not dispatch_classes:
                invalid.append(typ)
                continue
            dispatched = False
            for class_def in dispatch_classes:
                for method_owner, methods in self._lookup_method_layers(class_def, method_name):
                    layer_dispatched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, target, method_owner)
                        if self._method_expects_receiver(method):
                            continue
                        ordered = self._complete_call_args(method.params, args, kwargs, env)
                        ordered_exprs = (
                            self._complete_call_exprs(method.params, positional_exprs, kwarg_exprs)
                            if positional_exprs is not None
                            else None
                        )
                        if ordered is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, env):
                            specialized = self._specialize_function(method, narrowed_args)
                            self._record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=self._method_specialization_owner(method_owner, method),
                            )
                            summary_value = self._solve_static_method_summary(
                                method_owner,
                                specialized,
                                narrowed_args,
                                env=env,
                                materialization_site=call_site,
                            )
                            dispatched = True
                            layer_dispatched = True
                            result = result.join(summary_value, max_members=self.max_variant_members)
                    if layer_dispatched:
                        break
            if not dispatched:
                invalid.append(typ)
        if invalid:
            raise TypeFlowError(
                f"method '{method_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return result

    def _type_object_dispatch_classes_for_target(self, target: TypeKey) -> tuple[ClassDef, ...]:
        if self._is_interface_type(target):
            return self._dispatch_classes_for_type(target)
        class_def = self._lookup_class_by_name(str(target))
        if class_def is not None:
            return (class_def,)
        return ()
