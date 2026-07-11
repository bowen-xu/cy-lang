"""CFG 转移、异常边与 expected-context 推导。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    ArrayLiteral,
    Assign,
    BinOp,
    BindingFact,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    ControlFlowGraph,
    Del,
    Deref,
    DictLiteral,
    Escape,
    ExceptionBind,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    ForIterBinding,
    ForIterableNonEmpty,
    GlobalDecl,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    Iterable,
    LambdaExpr,
    ListLiteral,
    LiteralPatternMatch,
    LocalFunctionExpr,
    MatchBind,
    MatchNonExhaustive,
    MatchPattern,
    MatchUnbind,
    MethodCall,
    Name,
    NewObject,
    NonlocalDecl,
    Pass,
    RefAssign,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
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
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
    _BlockResult,
    _STR_PREDICATE_METHODS,
    _escape_subject,
    _is_static_dict_key,
    _join_escape_site_contexts,
    _join_return_site_envs,
    _join_return_site_values,
    _slice_const,
    deque,
    field,
    parse_type,
    replace,
    type_members_from_storage_type,
)


class _ControlFlowMixin:
    """CFG 转移、异常边与 expected-context 推导。"""

    def _analyze_block(self, statements: list[Stmt], env: TypeEnv) -> _BlockResult:
        current = env
        returns = AbstractValue.bottom()
        effect_env = TypeEnv.unreachable()
        return_sites: dict[int, AbstractValue] = {}
        return_site_envs: dict[int, TypeEnv] = {}
        escape_sites: dict[int, tuple[str, AbstractValue, TypeEnv]] = {}
        for stmt in statements:
            if not current.reachable:
                break
            if isinstance(stmt, Return):
                if stmt.value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, current = self._infer_return_expr_for_statement(stmt.value, current)
                returns = returns.join(value, max_members=self.max_variant_members)
                return_sites[id(stmt)] = return_sites.get(id(stmt), AbstractValue.bottom()).join(
                    value,
                    max_members=self.max_variant_members,
                )
                return_site_envs[id(stmt)] = return_site_envs.get(id(stmt), TypeEnv.unreachable()).join(
                    current,
                    max_members=self.max_variant_members,
                )
                effect_env = effect_env.join(current, max_members=self.max_variant_members)
                current = TypeEnv.unreachable()
                break
            stmt_result = self._transfer_stmt(stmt, current)
            current = stmt_result.env
            returns = returns.join(stmt_result.returns, max_members=self.max_variant_members)
            effect_env = effect_env.join(stmt_result.effect_env, max_members=self.max_variant_members)
            return_sites = _join_return_site_values(
                return_sites,
                stmt_result.return_sites,
                max_members=self.max_variant_members,
            )
            return_site_envs = _join_return_site_envs(
                return_site_envs,
                stmt_result.return_site_envs,
                max_members=self.max_variant_members,
            )
            escape_sites = _join_escape_site_contexts(
                escape_sites,
                stmt_result.escape_sites,
                max_members=self.max_variant_members,
            )
        if current.reachable:
            effect_env = effect_env.join(current, max_members=self.max_variant_members)
        return _BlockResult(
            env=current,
            returns=returns,
            effect_env=effect_env,
            return_sites=return_sites,
            return_site_envs=return_site_envs,
            escape_sites=escape_sites,
        )

    def _transfer_stmt(self, stmt: Stmt, env: TypeEnv) -> _BlockResult:
        if isinstance(stmt, Pass):
            return _BlockResult(env)
        if isinstance(stmt, VarDecl):
            return _BlockResult(self._declare(stmt, env))
        if isinstance(stmt, Assign):
            return _BlockResult(self._assign(stmt.name, stmt.value, env))
        if isinstance(stmt, TupleAssign):
            return _BlockResult(self._assign_tuple(stmt, env))
        if isinstance(stmt, (FieldAssign, IndexAssign, RefAssign, ExprStmt)):
            return _BlockResult(self._transfer_linear_stmt(stmt, env))
        if isinstance(stmt, Escape):
            value, current = self._escape_with_value(stmt, env)
            return _BlockResult(
                current,
                escape_sites={id(stmt): (_escape_subject(stmt), value, current)},
            )
        if isinstance(stmt, Del):
            return _BlockResult(self._delete(stmt, env))
        if isinstance(stmt, GlobalDecl):
            return _BlockResult(self._declare_global(stmt, env))
        if isinstance(stmt, NonlocalDecl):
            return _BlockResult(self._declare_nonlocal(stmt, env))
        if isinstance(stmt, If):
            return self._transfer_if(stmt, env)
        if isinstance(stmt, While):
            return self._transfer_while(stmt, env)
        raise TypeFlowError(f"unsupported statement: {stmt!r}")

    def _transfer_linear_stmt(self, stmt: Stmt, env: TypeEnv) -> TypeEnv:
        if isinstance(stmt, Pass):
            return env
        if isinstance(stmt, VarDecl):
            return self._declare(stmt, env)
        if isinstance(stmt, Assign):
            return self._assign(stmt.name, stmt.value, env)
        if isinstance(stmt, TupleAssign):
            return self._assign_tuple(stmt, env)
        if isinstance(stmt, FieldAssign):
            return self._assign_field(stmt, env)
        if isinstance(stmt, IndexAssign):
            return self._assign_index(stmt, env)
        if isinstance(stmt, RefAssign):
            return self._assign_ref(stmt, env)
        if isinstance(stmt, Del):
            return self._delete(stmt, env)
        if isinstance(stmt, Escape):
            return self._escape(stmt, env)
        if isinstance(stmt, GlobalDecl):
            return self._declare_global(stmt, env)
        if isinstance(stmt, NonlocalDecl):
            return self._declare_nonlocal(stmt, env)
        if isinstance(stmt, ExprStmt):
            return self._expr_stmt(stmt, env)
        if isinstance(stmt, ExceptionBind):
            return self._bind_exception(stmt, env)
        if isinstance(stmt, ForIterBinding):
            return self._bind_for_iter(stmt, env)
        if isinstance(stmt, MatchBind):
            return self._bind_match_pattern(stmt.subject, stmt.pattern, env)
        if isinstance(stmt, MatchUnbind):
            return env.without_bindings(stmt.names)
        if isinstance(stmt, MatchNonExhaustive):
            return self._match_non_exhaustive(stmt, env)
        raise TypeFlowError(f"unsupported linear CFG statement: {stmt!r}")

    def _analyze_cfg(self, cfg: ControlFlowGraph, initial_env: TypeEnv) -> _BlockResult:
        in_envs = {block_id: TypeEnv.unreachable() for block_id in cfg.blocks}
        out_envs = {block_id: TypeEnv.unreachable() for block_id in cfg.blocks}
        return_values = {block_id: AbstractValue.bottom() for block_id in cfg.blocks}
        return_site_values: dict[int, AbstractValue] = {}
        return_site_envs: dict[int, TypeEnv] = {}
        escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]] = {}
        effect_envs = {block_id: TypeEnv.unreachable() for block_id in cfg.blocks}
        in_envs[cfg.entry] = initial_env
        worklist: deque[int] = deque([cfg.entry])
        iterations: dict[int, int] = {}

        while worklist:
            block_id = worklist.popleft()
            block = cfg.blocks[block_id]
            iterations[block_id] = iterations.get(block_id, 0) + 1
            env = in_envs[block_id]
            if not env.reachable:
                continue

            for stmt in block.statements:
                if isinstance(stmt, Escape):
                    value, env = self._escape_with_value(stmt, env)
                    escape_site_contexts[id(stmt)] = (
                        _escape_subject(stmt),
                        value,
                        env,
                    )
                else:
                    env = self._transfer_linear_stmt(stmt, env)
                if not env.reachable:
                    break

            if env.reachable and block.raise_value is not None and not self._is_stop_iteration_expr(block.raise_value):
                env = self._infer_raise_value_for_statement(block.raise_value, env)

            if block.returns:
                if block.return_value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, env = self._infer_return_expr_for_statement(block.return_value, env)
                return_values[block_id] = return_values[block_id].join(
                    value,
                    max_members=self.max_variant_members,
                )
                if block.return_stmt is not None:
                    site_key = id(block.return_stmt)
                    return_site_values[site_key] = return_site_values.get(
                        site_key,
                        AbstractValue.bottom(),
                    ).join(value, max_members=self.max_variant_members)
                    return_site_envs[site_key] = return_site_envs.get(site_key, TypeEnv.unreachable()).join(
                        env,
                        max_members=self.max_variant_members,
                    )
                effect_envs[block_id] = effect_envs[block_id].join(env, max_members=self.max_variant_members)
                out_new = TypeEnv.unreachable()
            elif block.raises:
                if block.raise_value is not None and self._is_stop_iteration_expr(block.raise_value):
                    self._record_stop_iteration_raise()
                effect_envs[block_id] = effect_envs[block_id].join(env, max_members=self.max_variant_members)
                out_new = TypeEnv.unreachable()
            else:
                out_new = env

            if iterations[block_id] > self.max_loop_iterations:
                widened = self._widen_env(out_new)
                if self._widening_changes_user_visible_env(out_new, widened):
                    message = f"CFG block {block_id} reached widening limit"
                    if message not in self.diagnostics:
                        self.diagnostics.append(message)
                out_new = widened

            if out_new == out_envs[block_id]:
                continue
            out_envs[block_id] = out_new

            for edge in cfg.successors(block_id):
                edge_env = self._transfer_edge(edge, out_new)
                joined = in_envs[edge.target].join(edge_env, max_members=self.max_variant_members)
                if joined != in_envs[edge.target]:
                    in_envs[edge.target] = joined
                    worklist.append(edge.target)

        returns = AbstractValue.bottom()
        for value in return_values.values():
            returns = returns.join(value, max_members=self.max_variant_members)
        effect_env = in_envs[cfg.exit]
        for env in effect_envs.values():
            effect_env = effect_env.join(env, max_members=self.max_variant_members)
        return _BlockResult(
            env=in_envs[cfg.exit],
            returns=returns,
            effect_env=effect_env,
            return_sites=return_site_values,
            return_site_envs=return_site_envs,
            escape_sites=escape_site_contexts,
        )

    def _transfer_edge(self, edge: object, env: TypeEnv) -> TypeEnv:
        stop_iteration_expr = getattr(edge, "stop_iteration_expr", None)
        stop_iteration_condition = getattr(edge, "stop_iteration_condition", False)
        if stop_iteration_expr is not None and not self._stop_iteration_edge_may_raise_stop_iteration(
            stop_iteration_expr,
            env,
            condition=stop_iteration_condition,
        ):
            return TypeEnv.unreachable()
        if stop_iteration_expr is not None:
            env = self._apply_stop_iteration_edge_prefix_effects(
                stop_iteration_expr,
                env,
                condition=stop_iteration_condition,
            )
            if not env.reachable:
                return env
        env = self._transfer_exception_edge(edge, env)
        if not env.reachable:
            return env
        condition = edge.condition
        truthy = edge.truthy
        if condition is None:
            return env
        if isinstance(condition, ForIterableNonEmpty):
            iterable_value, effect_env = self._infer_expr_for_statement(condition.iterable, env)
            length = self._static_iterable_len(iterable_value)
            nonempty = None if length is None else length > 0
            if nonempty is None:
                prefix_entries = self._static_iterable_prefix_entries(iterable_value)
                if prefix_entries:
                    nonempty = True
            if condition.after_first:
                cursor_nonempty = (
                    nonempty
                    if self._can_assign_static_iterator_expr(condition.iterable)
                    and self._can_rewrite_static_iterator_cursor(iterable_value)
                    else None
                )
                if truthy is True:
                    if cursor_nonempty is False:
                        return TypeEnv.unreachable()
                    return self._apply_for_iteration_repeat_success_effects(condition.iterable, iterable_value, effect_env)
                if cursor_nonempty is True and not self._for_iteration_may_stop(iterable_value, effect_env):
                    return TypeEnv.unreachable()
                return self._apply_for_iteration_repeat_stop_effects(condition.iterable, iterable_value, effect_env)
            if nonempty is True:
                if truthy is True:
                    return self._apply_for_iteration_success_effects(condition.iterable, iterable_value, effect_env)
                if self._for_iteration_may_stop(iterable_value, effect_env):
                    return self._apply_for_iteration_stop_effects(condition.iterable, iterable_value, effect_env)
                return TypeEnv.unreachable()
            if nonempty is False:
                return TypeEnv.unreachable() if truthy is True else effect_env
            if truthy is True:
                return self._apply_for_iteration_success_effects(condition.iterable, iterable_value, effect_env)
            return self._apply_for_iteration_stop_effects(condition.iterable, iterable_value, effect_env)
            return effect_env
        true_env, false_env = self._refine_condition_for_statement(condition, env)
        return true_env if truthy is True else false_env

    def _for_iteration_may_stop(self, iterable_value: AbstractValue, env: TypeEnv) -> bool:
        if iterable_value.lazy_iterator_effects:
            return self._lazy_iterator_next_may_raise_stop_iteration(iterable_value, env)
        iterator = self._explicit_iterator_protocol_value(iterable_value)
        return iterator is not None and self._iterator_next_may_raise_stop_iteration(iterator, env)

    def _apply_for_iteration_repeat_success_effects(self, iterable_expr: Expr, iterable_value: AbstractValue, env: TypeEnv) -> TypeEnv:
        current = env
        if iterable_value.lazy_iterator_effects:
            current = (
                self._apply_lazy_iterator_current_success_effects(iterable_expr, iterable_value, current)
                if self._can_assign_static_iterator_expr(iterable_expr)
                else self._apply_lazy_iterator_remaining_success_effects(iterable_expr, iterable_value, current)
            )
        return current

    def _apply_for_iteration_repeat_stop_effects(self, iterable_expr: Expr, iterable_value: AbstractValue, env: TypeEnv) -> TypeEnv:
        current = env
        if iterable_value.lazy_iterator_effects:
            current = (
                self._apply_lazy_iterator_current_stop_effects(iterable_expr, iterable_value, current)
                if self._can_assign_static_iterator_expr(iterable_expr)
                else self._apply_lazy_iterator_after_first_stop_effects(iterable_expr, iterable_value, current)
            )
        return self._exhaust_static_iterator_expr(iterable_expr, iterable_value, current)

    def _apply_for_iteration_success_effects(self, iterable_expr: Expr, iterable_value: AbstractValue, env: TypeEnv) -> TypeEnv:
        current = env
        if iterable_value.lazy_iterator_effects:
            current = self._apply_lazy_iterator_next_effects(iterable_expr, iterable_value, current)
            return current
        iterator = self._explicit_iterator_protocol_value(iterable_value)
        if iterator is None:
            return current
        return self._apply_iterator_next_effects(iterable_expr, iterator, current)

    def _apply_for_iteration_stop_effects(self, iterable_expr: Expr, iterable_value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if iterable_value.lazy_iterator_effects:
            if not self._lazy_iterator_next_may_raise_stop_iteration(iterable_value, env):
                return self._exhaust_static_iterator_expr(iterable_expr, iterable_value, env)
            current = self._apply_lazy_iterator_next_effects(
                iterable_expr,
                iterable_value,
                env,
                stop_iteration_only=True,
            )
            return self._exhaust_static_iterator_expr(iterable_expr, iterable_value, current)
        if self._can_rewrite_static_iterator_cursor(iterable_value):
            return self._exhaust_static_iterator_expr(iterable_expr, iterable_value, env)
        iterator = self._explicit_iterator_protocol_value(iterable_value)
        if iterator is None:
            return env
        if not self._iterator_next_may_raise_stop_iteration(iterator, env):
            return env
        return self._apply_iterator_next_effects(iterable_expr, iterator, env, stop_iteration_only=True)

    def _transfer_exception_edge(self, edge: object, env: TypeEnv) -> TypeEnv:
        exception_value = getattr(edge, "exception_value", None)
        if exception_value is None:
            return env
        possible = self._exception_value_type_set(exception_value, env)
        if possible is None or possible.is_top:
            return env
        handler_type = getattr(edge, "exception_handler_type", None)
        if handler_type is not None:
            handler_possible = self._exception_type_set_for_handler_edge(
                possible,
                handler_type,
                getattr(edge, "exception_prior_handlers", ()),
            )
            if handler_possible.is_bottom:
                return TypeEnv.unreachable()
            env = self._refine_exception_value_for_handler(exception_value, handler_possible, env)
            return self._bind_exception_value_from_edge(edge, exception_value, env)
        if getattr(edge, "exception_bind_name", None) is not None:
            return self._bind_exception_value_from_edge(edge, exception_value, env)
        handlers = getattr(edge, "exception_unhandled_handlers", None)
        if handlers is not None:
            if not self._exception_type_set_may_be_unhandled(possible, handlers):
                return TypeEnv.unreachable()
            return self._refine_exception_value_for_unhandled(exception_value, handlers, env)
        return env

    def _refine_exception_value_for_handler(self, value: Expr, type_set: TypeSet, env: TypeEnv) -> TypeEnv:
        if not isinstance(value, Name):
            return env
        binding = env.lookup(value.name)
        if binding is None or not binding.initialized:
            return env
        return self._refine_binding(env, binding, type_set, "except handler")

    def _refine_exception_value_for_unhandled(
        self,
        value: Expr,
        handlers: tuple[str | None, ...],
        env: TypeEnv,
    ) -> TypeEnv:
        if not isinstance(value, Name):
            return env
        binding = env.lookup(value.name)
        if binding is None or not binding.initialized:
            return env
        remaining = self._unhandled_exception_type_set(binding.value.type_set, handlers)
        return self._refine_binding(env, binding, remaining, "unhandled exception")

    def _bind_exception_value_from_edge(self, edge: object, value: Expr, env: TypeEnv) -> TypeEnv:
        bind_name = getattr(edge, "exception_bind_name", None)
        if bind_name is None:
            return env
        handler_type = getattr(edge, "exception_handler_type", None)
        binding_annotation = getattr(edge, "exception_bind_annotation", None)
        payload = self._exception_payload_value(value, env, handler_type, binding_annotation)
        annotation = self._resolve_annotation(binding_annotation) or self._resolve_annotation(handler_type)
        return env.assign(
            bind_name,
            payload,
            declared_type=annotation,
            storage_type=annotation or payload.type_set.to_storage_type(),
            initialized=True,
        )

    def _exception_payload_value(
        self,
        value: Expr,
        env: TypeEnv,
        handler_type: str | None,
        binding_annotation: str | None = None,
    ) -> AbstractValue:
        possible = self._exception_value_type_set(value, env)
        annotation = self._resolve_annotation(binding_annotation)
        if annotation is not None:
            annotation_type = parse_type(annotation)
            if self._is_ref_like_type(annotation_type):
                return AbstractValue.of_type(annotation, origin=f"except {binding_annotation}")
            if possible is not None and not possible.is_top:
                return AbstractValue.from_type_set(
                    possible,
                    storage_type=annotation,
                    origin=f"except {binding_annotation}",
                )
            return AbstractValue.of_type(annotation, origin=f"except {binding_annotation}")
        if handler_type is not None:
            annotation = self._resolve_annotation(handler_type)
            if annotation is not None:
                return AbstractValue.of_type(annotation, origin=f"except {handler_type}")
        if isinstance(value, Name):
            binding = env.lookup(value.name)
            if binding is not None and binding.initialized:
                return binding.value
        if possible is not None and not possible.is_top:
            return AbstractValue.from_type_set(possible, origin="except payload")
        return AbstractValue.unknown(origin="except payload")

    def _exception_value_type_set(self, value: Expr, env: TypeEnv) -> TypeSet | None:
        static_types = self._static_exception_types(value)
        if static_types is not None:
            return TypeSet.from_iterable(static_types)
        if isinstance(value, Name):
            binding = env.lookup(value.name)
            if binding is not None and binding.initialized:
                return self._exception_surface_type_set(binding.value.type_set)
        return None

    def _exception_surface_type_set(self, type_set: TypeSet) -> TypeSet:
        if type_set.is_top or type_set.is_bottom:
            return type_set
        result = TypeSet.bottom()
        for typ in type_set.members:
            result = result.join(
                TypeSet.from_iterable(self._exception_surface_members_from_type(typ)),
                max_members=self.max_variant_members,
            )
        return result

    def _exception_surface_members_from_types(self, types: Iterable[TypeKey]) -> tuple[TypeKey, ...]:
        result: list[TypeKey] = []
        for typ in types:
            for member in self._exception_surface_members_from_type(typ):
                if member not in result:
                    result.append(member)
        return tuple(result)

    def _exception_surface_members_from_type(self, typ: TypeKey) -> tuple[TypeKey, ...]:
        if self._is_ref_like_type(typ) and typ.args:
            return tuple(type_members_from_storage_type(typ.args[0]))
        if typ.kind == TypeKind.TYPE_OBJECT and typ.args:
            members = type_members_from_storage_type(typ.args[0])
            exception_members = tuple(
                member
                for member in members
                if member.kind == TypeKind.CLASS and self._lookup_class_by_name(str(member)) is not None
            )
            return exception_members or (typ,)
        return (typ,)

    def _exception_type_set_matches_handler(self, possible: TypeSet, handler_type: str) -> bool:
        if possible.is_bottom:
            return False
        if possible.is_top:
            return True
        expected_members = self._annotation_members(handler_type)
        return any(
            self._type_assignable_to(raised_type, expected)
            for raised_type in possible.members
            for expected in expected_members
        )

    def _exception_type_set_for_handler_edge(
        self,
        possible: TypeSet,
        handler_type: str,
        prior_handlers: tuple[str | None, ...],
    ) -> TypeSet:
        if possible.is_bottom:
            return TypeSet.bottom()
        if possible.is_top:
            return TypeSet.bottom() if any(handler is None for handler in prior_handlers) else possible
        return TypeSet.from_iterable(
            raised_type
            for raised_type in possible.members
            if not self._exception_type_matches_any_handler(raised_type, prior_handlers)
            and any(
                self._type_assignable_to(raised_type, expected)
                for expected in self._annotation_members(handler_type)
            )
        )

    def _exception_type_set_may_be_unhandled(self, possible: TypeSet, handlers: tuple[str | None, ...]) -> bool:
        if possible.is_bottom:
            return False
        if possible.is_top:
            return True
        for raised_type in possible.members:
            if not self._exception_type_matches_any_handler(raised_type, handlers):
                return True
        return False

    def _unhandled_exception_type_set(self, possible: TypeSet, handlers: tuple[str | None, ...]) -> TypeSet:
        if possible.is_bottom or possible.is_top:
            return possible
        return TypeSet.from_iterable(
            raised_type
            for raised_type in possible.members
            if not self._exception_type_matches_any_handler(raised_type, handlers)
        )

    def _exception_type_matches_any_handler(self, raised_type: TypeKey, handlers: tuple[str | None, ...]) -> bool:
        for handler_type in handlers:
            if handler_type is None:
                return True
            for expected in self._annotation_members(handler_type):
                if self._type_assignable_to(raised_type, expected):
                    return True
        return False

    def _declare(self, stmt: VarDecl, env: TypeEnv) -> TypeEnv:
        if stmt.initializer is None:
            annotation = self._resolve_annotation(stmt.annotation)
            self._check_storage_hashability(annotation)
            if self._initializing_module_globals and annotation is not None:
                return env.assign(
                    stmt.name,
                    AbstractValue.of_type(annotation, origin=f"module global {stmt.name}"),
                    declared_type=annotation,
                    storage_type=annotation,
                    initialized=True,
                    scope="global",
                )
            value = AbstractValue.bottom()
            binding = BindingFact(
                name=stmt.name,
                declared_type=annotation,
                storage_type=annotation,
                value=value,
                initialized=False,
                scope="global" if self._initializing_module_globals else "local",
            )
            return env.with_binding(binding)
        annotation = self._resolve_annotation(stmt.annotation)
        value, env = self._infer_decl_initializer_for_statement(stmt.initializer, env, annotation)
        existing = env.lookup(stmt.name)
        if annotation is None and existing is not None and existing.initialized:
            return self._assign_value_to_name(
                stmt.name,
                value,
                env,
                storage_hint=self._explicit_expr_storage_type(stmt.initializer, value),
            )
        if annotation is not None:
            self._check_assignable(annotation, value)
            value = self._coerce_value_for_declared_storage(annotation, value)
            storage_type = annotation
        else:
            storage_type = self._explicit_expr_storage_type(stmt.initializer, value) or value.type_set.to_storage_type()
        return env.assign(
            stmt.name,
            value,
            declared_type=annotation,
            storage_type=storage_type,
            initialized=True,
            scope="global" if self._initializing_module_globals else "local",
        )

    def _infer_decl_initializer_for_statement(
        self,
        initializer: Expr,
        env: TypeEnv,
        annotation: str | None,
    ) -> tuple[AbstractValue, TypeEnv]:
        if annotation is None:
            return self._infer_expr_for_statement(initializer, env)
        return self._infer_expr_for_statement_with_expected(initializer, env, annotation)

    def _infer_invoke_for_statement(
        self,
        expr: Invoke,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[AbstractValue, TypeEnv]:
        current = env
        callable_value, current = self._infer_expr_for_statement(expr.callable_expr, current)
        positional_expected, keyword_expected = self._invoke_expected_annotations(
            callable_value,
            expr,
            current,
            expected_return=expected_return,
        )
        args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            current,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        if expected_return is not None:
            constructor_expr = self._type_object_constructor_expr_for_expected_value(
                self._type_object_value_name(callable_value),
                callable_value,
                expected_return,
            )
            if constructor_expr is not None:
                call_site = f"invoke:{id(expr)}"
                value = self._infer_new_object_with_values(
                    constructor_expr,
                    args,
                    kwargs,
                    current,
                    arg_exprs,
                    kwarg_exprs,
                    allocation_site_key=("type-object-invoke", call_site, constructor_expr.class_name),
                )
                current = self._apply_constructor_effects(
                    constructor_expr,
                    value,
                    arg_exprs,
                    kwarg_exprs,
                    args,
                    kwargs,
                    current,
                )
                return value, current
        value = self._infer_invoke_with_values(
            callable_value,
            args,
            arg_exprs,
            current,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
            expected_return=expected_return,
        )
        return value, self._apply_invoke_effects(
            callable_value,
            arg_exprs,
            args,
            current,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
        )

    def _infer_return_expr_for_statement(self, expr: Expr, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        expected_return = self._current_return_annotation()
        if expected_return is not None:
            return self._infer_expr_for_statement_with_expected(expr, env, expected_return)
        return self._infer_expr_for_statement(expr, env)

    def _current_return_annotation(self) -> str | None:
        return self._return_annotation_stack[-1] if self._return_annotation_stack else None

    def _infer_expr_for_statement_with_expected(
        self,
        expr: Expr,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv]:
        if isinstance(expr, LambdaExpr):
            return self._infer_lambda(expr, env, self._expected_callable_type(expected)), env
        if isinstance(expr, LocalFunctionExpr):
            return self._infer_local_function(expr, env, self._expected_callable_type(expected)), env
        if isinstance(expr, Invoke):
            return self._infer_invoke_for_statement(expr, env, expected_return=expected)
        if isinstance(expr, NewObject):
            expected_expr = self._new_object_expr_with_expected_class(expr, expected)
            if expected_expr is not None:
                return self._infer_new_object_for_statement(expected_expr, env, allocation_site_key=expr)
        if isinstance(expr, RefOf) and not isinstance(expr.target, (Name, FieldAccess, IndexAccess)):
            target_expected = (
                self._resolve_annotation(expr.target_type)
                if expr.target_type is not None
                else self._ref_of_target_expected_annotation(expected, expr.kind)
            )
            if target_expected is not None:
                value, current = self._infer_expr_for_statement_with_expected(expr.target, env, target_expected)
                return self._infer_rvalue_ref_of_with_value(expr, value), current
        if isinstance(expr, Deref):
            ref_expected = self._deref_ref_expected_annotation(expected)
            ref_value, current = self._infer_expr_for_statement_with_expected(expr.ref, env, ref_expected)
            return self._deref_value(ref_value, current), current
        if isinstance(expr, TypeOf):
            subject_expected = self._typeof_subject_expected_annotation(expected)
            if subject_expected is not None:
                value, current = self._infer_expr_for_statement_with_expected(expr.expr, env, subject_expected)
                return self._type_of_value(value, current), current
        if (
            isinstance(expr, Call)
            and expr.name == "type"
            and len(expr.args) == 1
            and not expr.kwargs
            and not expr.kwarg_unpacks
        ):
            subject_expected = self._typeof_subject_expected_annotation(expected)
            if subject_expected is not None:
                value, current = self._infer_expr_for_statement_with_expected(expr.args[0], env, subject_expected)
                return self._type_of_value(value, current), current
        if isinstance(expr, Call):
            value = self._infer_call_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, MethodCall):
            value = self._infer_method_call_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, FieldAccess):
            value = self._infer_field_access_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, UnaryOp):
            operand_expected = self._unary_operand_expected_annotation(expr.op, expected)
            if operand_expected is not None:
                operand, current = self._infer_expr_for_statement_with_expected(expr.operand, env, operand_expected)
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
        if isinstance(expr, BinOp):
            value = self._infer_typeof_comparison_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
            value = self._infer_binop_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, VariantCons):
            value_expected = self._variant_cons_value_expected_annotation(expr)
            if value_expected is not None:
                value, current = self._infer_expr_for_statement_with_expected(expr.value, env, value_expected)
                return self._infer_variant_cons(expr, value), current
        if isinstance(expr, UnsafeCast):
            target = self._resolve_annotation(expr.target_type)
            if target is not None:
                value, current = self._infer_expr_for_statement_with_expected(expr.value, env, target)
                return self._infer_unsafe_cast(expr, value), current
        if isinstance(expr, IsInstance):
            value = self._infer_isinstance_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, TypeIs):
            value = self._infer_type_is_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, LiteralPatternMatch):
            value = self._infer_literal_pattern_match_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, TuplePatternMatch):
            value = self._infer_tuple_pattern_match_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, ClassPatternMatch):
            value = self._infer_class_pattern_match_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, ConditionalExpr):
            return self._infer_conditional_expr_for_statement_with_expected(expr, env, expected)
        if isinstance(expr, IndexAccess):
            value = self._infer_static_index_access_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, TupleLiteral):
            element_expected = self._expected_tuple_element_annotations(expected, len(expr.elements))
            if element_expected is not None:
                current = env
                element_values: list[AbstractValue] = []
                for element, element_annotation in zip(expr.elements, element_expected, strict=True):
                    element_value, current = self._infer_expr_for_statement_with_expected(
                        element,
                        current,
                        element_annotation,
                    )
                    element_values.append(element_value)
                return self._tuple_literal_from_values(element_values, env=current), current
        if isinstance(expr, ListLiteral):
            element_expected = self._expected_container_element_annotation(
                expected,
                {TypeKind.LIST, TypeKind.ILIST},
            )
            if element_expected is not None:
                current = env
                element_values: list[AbstractValue] = []
                for element in expr.elements:
                    element_value, current = self._infer_expr_for_statement_with_expected(
                        element,
                        current,
                        element_expected,
                    )
                    element_values.append(element_value)
                return self._list_literal_from_values(expr, element_values, env=current), current
        if isinstance(expr, ArrayLiteral):
            element_expected = self._expected_container_element_annotation(expected, {TypeKind.ARRAY})
            if element_expected is not None:
                current = env
                element_values: list[AbstractValue] = []
                for element in expr.elements:
                    element_value, current = self._infer_expr_for_statement_with_expected(
                        element,
                        current,
                        element_expected,
                    )
                    element_values.append(element_value)
                return self._array_literal_from_values(expr, tuple(element_values), env=current), current
        if isinstance(expr, SetLiteral):
            element_expected = self._expected_container_element_annotation(expected, {TypeKind.SET})
            if element_expected is not None:
                current = env
                element_values: list[AbstractValue] = []
                for element in expr.elements:
                    element_value, current = self._infer_expr_for_statement_with_expected(
                        element,
                        current,
                        element_expected,
                    )
                    element_values.append(element_value)
                return self._set_literal_from_values(expr, element_values, env=current), current
        if isinstance(expr, DictLiteral):
            dict_expected = self._expected_dict_entry_annotations(expected)
            if dict_expected is not None:
                key_expected, value_expected = dict_expected
                current = env
                entries: list[tuple[AbstractValue, AbstractValue]] = []
                for key_expr, value_expr in expr.entries:
                    key_value, current = self._infer_expr_for_statement_with_expected(
                        key_expr,
                        current,
                        key_expected,
                    )
                    value, current = self._infer_expr_for_statement_with_expected(
                        value_expr,
                        current,
                        value_expected,
                    )
                    entries.append((key_value, value))
                return self._dict_literal_from_values(expr, entries, env=current), current
        return self._infer_expr_for_statement(expr, env)

    def _expected_callable_type(self, expected: str) -> TypeKey | None:
        try:
            members = self._annotation_members(expected)
        except TypeFlowError:
            return None
        if len(members) != 1:
            return None
        member = members[0]
        return member if member.kind == TypeKind.CALLABLE and member.args else None

    def _infer_conditional_expr_for_statement_with_expected(
        self,
        expr: ConditionalExpr,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv]:
        condition_value, condition_env = self._infer_expr_for_statement(expr.condition, env)
        self._check_bool_like(condition_value, "conditional expression")
        true_env, false_env = self._refine_condition_after_statement(expr.condition, condition_value, condition_env)
        true_value, true_out = self._infer_expr_for_statement_with_expected(expr.true_expr, true_env, expected)
        false_value, false_out = self._infer_expr_for_statement_with_expected(expr.false_expr, false_env, expected)
        value = true_value.join(false_value, max_members=self.max_variant_members)
        out = true_out.join(false_out, max_members=self.max_variant_members)
        return value, out

    def _infer_field_access_for_statement_with_expected(
        self,
        expr: FieldAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        receiver_expected = self._field_access_receiver_expected_annotation(expr, env, expected)
        if receiver_expected is None:
            return None
        receiver, current = self._infer_expr_for_statement_with_expected(expr.receiver, env, receiver_expected)
        value = self._field_access_with_value(expr, receiver, current)
        return value, current

    def _field_access_receiver_expected_annotation(
        self,
        expr: FieldAccess,
        env: TypeEnv,
        expected: str,
    ) -> str | None:
        class_name = self._constructor_receiver_candidate_class_name(expr.receiver, env)
        if class_name is None:
            return None
        class_def = self._lookup_class_by_name(class_name)
        if (
            class_def is None
            or not class_def.type_params
            or self._class_type_name_has_explicit_args(class_name, class_def)
        ):
            return None
        field = self._lookup_field(class_def, expr.field_name)
        if field is None:
            return None
        type_params = set(class_def.type_params)
        previous_module = self.current_module
        if class_def.module is not None:
            self.current_module = class_def.module
        try:
            if not self._annotation_contains_generic(field.annotation, type_params):
                return None
            expected_members = TypeSet.from_iterable(self._annotation_members(expected))
            pattern = self._resolve_import_alias_type(
                self.type_resolver.resolve(field.annotation, module=class_def.module or self.current_module)
            )
            bindings: dict[str, TypeSet] = {}
            if not self._bind_generic_annotation(pattern, expected_members, type_params, bindings):
                return None
        except (TypeFlowError, ValueError):
            return None
        finally:
            self.current_module = previous_module
        storage_bindings = {
            name: bindings[name].to_storage_type()
            for name in class_def.type_params
            if name in bindings
        }
        if len(storage_bindings) != len(class_def.type_params):
            return None
        try:
            self._check_class_type_arg_bounds(class_def, storage_bindings, len(class_def.type_params))
        except TypeFlowError:
            return None
        return self._closed_class_value_name(
            self._canonical_class_value_name(class_name, class_def),
            class_def,
            storage_bindings,
        )

    def _constructor_receiver_candidate_class_name(self, receiver: Expr, env: TypeEnv) -> str | None:
        if isinstance(receiver, NewObject):
            return self._resolve_import_alias_name(receiver.class_name)
        if isinstance(receiver, Call):
            if receiver.kwarg_unpacks or any(isinstance(arg, StarArg) for arg in receiver.args):
                return None
            type_object = self._type_object_call_target(receiver.name, env)
            if type_object is None:
                return None
            class_names = self._type_object_constructible_class_names(receiver.name, type_object)
            if len(class_names) != 1:
                return None
            return class_names[0]
        if isinstance(receiver, Invoke):
            if receiver.kwarg_unpacks or any(isinstance(arg, StarArg) for arg in receiver.args):
                return None
            type_object = self._static_expected_binding_value_for_expr(receiver.callable_expr, env)
            if type_object is None or not self._is_type_object_value(type_object):
                return None
            class_names = self._type_object_constructible_class_names(
                self._type_object_value_name(type_object),
                type_object,
            )
            if len(class_names) != 1:
                return None
            return class_names[0]
        return None

    def _infer_static_index_access_for_statement_with_expected(
        self,
        expr: IndexAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        value = self._infer_static_slice_access_for_statement_with_expected(expr, env, expected)
        if value is not None:
            return value
        if isinstance(expr.receiver, DictLiteral):
            return self._infer_static_dict_index_access_for_statement_with_expected(expr, env, expected)
        position = self._static_int_index_position(expr.index, env)
        if position is None:
            return None
        if not isinstance(expr.receiver, (TupleLiteral, ListLiteral)):
            return None
        elements = expr.receiver.elements
        normalized = position + len(elements) if position < 0 else position
        if normalized < 0 or normalized >= len(elements):
            return None
        current = env
        element_values: list[AbstractValue] = []
        for index, element in enumerate(elements):
            if index == normalized:
                element_value, current = self._infer_expr_for_statement_with_expected(element, current, expected)
            else:
                element_value, current = self._infer_expr_for_statement(element, current)
            element_values.append(element_value)
        receiver = (
            self._tuple_literal_from_values(element_values, env=current)
            if isinstance(expr.receiver, TupleLiteral)
            else self._list_literal_from_values(expr.receiver, element_values, env=current)
        )
        index_value, current = self._infer_expr_for_statement(expr.index, current)
        value = self._index_access_with_values(expr, receiver, index_value, current)
        return self._reject_deallocated_region_value(value, current, "index access"), current

    def _infer_static_slice_access_for_statement_with_expected(
        self,
        expr: IndexAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not isinstance(expr.receiver, (TupleLiteral, ListLiteral)):
            return None
        slice_expr = self._static_slice_expr_for_expected_context(expr.index, env)
        if slice_expr is None:
            return None
        selected = self._static_slice_selected_indices(len(expr.receiver.elements), slice_expr)
        if selected is None:
            return None
        expected_by_index = self._static_slice_receiver_expected_annotations(
            expr.receiver,
            selected,
            expected,
        )
        if expected_by_index is None:
            return None
        current = env
        element_values: list[AbstractValue] = []
        for index, element in enumerate(expr.receiver.elements):
            element_expected = expected_by_index.get(index)
            if element_expected is None:
                element_value, current = self._infer_expr_for_statement(element, current)
            else:
                element_value, current = self._infer_expr_for_statement_with_expected(element, current, element_expected)
            element_values.append(element_value)
        receiver = (
            self._tuple_literal_from_values(element_values, env=current)
            if isinstance(expr.receiver, TupleLiteral)
            else self._list_literal_from_values(expr.receiver, element_values, env=current)
        )
        index_value, current = self._infer_expr_for_statement(expr.index, current)
        value = self._index_access_with_values(expr, receiver, index_value, current)
        value = self._static_slice_result_with_expected(value, expected)
        return self._reject_deallocated_region_value(value, current, "index access"), current

    def _static_slice_result_with_expected(self, value: AbstractValue, expected: str) -> AbstractValue:
        try:
            expected_members = self._annotation_members(expected)
        except TypeFlowError:
            return value
        if not expected_members or any(member.kind not in {TypeKind.LIST, TypeKind.ILIST, TypeKind.TUPLE} for member in expected_members):
            return value
        expected_set = TypeSet.from_iterable(expected_members)
        return replace(
            value,
            type_set=expected_set,
            storage_type=expected_set.to_storage_type(),
            current_type=next(iter(expected_set.members)) if expected_set.is_singleton else None,
        )

    def _static_slice_expr_for_expected_context(self, index_expr: Expr, env: TypeEnv) -> SliceExpr | None:
        slice_expr = index_expr if isinstance(index_expr, SliceExpr) else None
        if slice_expr is None:
            index_value = self._static_expected_binding_value_for_expr(index_expr, env)
            if isinstance(index_value, AbstractValue) and isinstance(index_value.const_value, SliceExpr):
                slice_expr = index_value.const_value
        if slice_expr is None or not self._slice_has_constant_bounds(slice_expr):
            return None
        if self._static_slice_step_is_zero(slice_expr):
            return None
        return slice_expr

    def _static_slice_selected_indices(self, length: int, slice_expr: SliceExpr) -> tuple[int, ...] | None:
        if not self._slice_has_constant_bounds(slice_expr):
            return None
        try:
            return tuple(range(length)[slice(_slice_const(slice_expr.start), _slice_const(slice_expr.stop), _slice_const(slice_expr.step))])
        except ValueError:
            return None

    def _static_slice_receiver_expected_annotations(
        self,
        receiver: TupleLiteral | ListLiteral,
        selected: tuple[int, ...],
        expected: str,
    ) -> dict[int, str] | None:
        if isinstance(receiver, ListLiteral):
            element_expected = self._expected_container_element_annotation(
                expected,
                {TypeKind.LIST, TypeKind.ILIST},
            )
            if element_expected is None:
                return None
            return {index: element_expected for index in selected}
        element_expected = self._expected_tuple_element_annotations(expected, len(selected))
        if element_expected is None:
            return None
        return {index: annotation for index, annotation in zip(selected, element_expected, strict=True)}

    def _infer_static_dict_index_access_for_statement_with_expected(
        self,
        expr: IndexAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not isinstance(expr.receiver, DictLiteral):
            return None
        target = self._static_dict_literal_target_entry_index(expr.receiver, expr.index, env)
        if target is None:
            return None
        current = env
        entries: list[tuple[AbstractValue, AbstractValue]] = []
        for index, (key_expr, value_expr) in enumerate(expr.receiver.entries):
            key_value, current = self._infer_expr_for_statement(key_expr, current)
            if index == target:
                value, current = self._infer_expr_for_statement_with_expected(value_expr, current, expected)
            else:
                value, current = self._infer_expr_for_statement(value_expr, current)
            entries.append((key_value, value))
        receiver = self._dict_literal_from_values(expr.receiver, entries, env=current)
        index_value, current = self._infer_expr_for_statement(expr.index, current)
        value = self._index_access_with_values(expr, receiver, index_value, current)
        return self._reject_deallocated_region_value(value, current, "index access"), current

    def _static_dict_literal_target_entry_index(
        self,
        literal: DictLiteral,
        index_expr: Expr,
        env: TypeEnv,
    ) -> int | None:
        index_value = self._static_expected_binding_value_for_expr(index_expr, env)
        if index_value is None or not _is_static_dict_key(index_value.const_value):
            return None
        target = None
        for position, (key_expr, _) in enumerate(literal.entries):
            key_value = self._static_expected_binding_value_for_expr(key_expr, env)
            if key_value is None or not _is_static_dict_key(key_value.const_value):
                return None
            if key_value.const_value == index_value.const_value:
                target = position
        return target

    def _static_int_index_position(self, expr: Expr, env: TypeEnv) -> int | None:
        index = self._static_expected_binding_value_for_expr(expr, env)
        if index is None or isinstance(index.const_value, bool) or not isinstance(index.const_value, int):
            return None
        return index.const_value

    def _infer_new_object_for_statement(
        self,
        expr: NewObject,
        env: TypeEnv,
        *,
        allocation_site_key: object | None = None,
    ) -> tuple[AbstractValue, TypeEnv]:
        positional_expected, keyword_expected = self._constructor_expected_annotations(expr, env)
        args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            env,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        value = self._infer_new_object_with_values(
            expr,
            args,
            kwargs,
            current,
            arg_exprs,
            kwarg_exprs,
            allocation_site_key=allocation_site_key,
        )
        current = self._apply_constructor_effects(expr, value, arg_exprs, kwarg_exprs, args, kwargs, current)
        return value, current

    def _new_object_expr_with_expected_class(self, expr: NewObject, expected: str) -> NewObject | None:
        class_name = self._resolve_import_alias_name(expr.class_name)
        class_def = self._lookup_class_by_name(class_name)
        if (
            class_def is None
            or not class_def.type_params
            or self._class_type_name_has_explicit_args(class_name, class_def)
        ):
            return None
        try:
            expected_members = self._annotation_members(expected)
        except TypeFlowError:
            return None
        candidates: list[str] = []
        for member in expected_members:
            if member.kind != TypeKind.CLASS or member.name is None:
                continue
            expected_name = self._resolve_import_alias_name(member.name)
            expected_class = self._lookup_class_by_name(expected_name)
            if expected_class is not class_def:
                continue
            if class_def.type_params and not self._class_type_name_has_explicit_args(expected_name, class_def):
                continue
            candidates.append(self._canonical_class_value_name(expected_name, class_def))
        candidates = list(dict.fromkeys(candidates))
        if len(candidates) != 1:
            return None
        if candidates[0] == expr.class_name:
            return expr
        return replace(expr, class_name=candidates[0])

    def _infer_call_for_statement_with_expected(
        self,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        builtin_expected = self._builtin_call_expected_annotations(expr, env, expected_return)
        if builtin_expected is None:
            positional_expected, keyword_expected = self._call_expected_annotations(
                expr.name,
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                env,
                expected_return=expected_return,
            )
        else:
            positional_expected, keyword_expected = builtin_expected
        if not self._has_any_call_expected_annotation(positional_expected, keyword_expected):
            return None
        args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            env,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        constructor_expr = self._type_object_constructor_expr_for_expected_call(expr.name, current, expected_return)
        if constructor_expr is not None:
            call_site = f"call:{id(expr)}"
            value = self._infer_new_object_with_values(
                constructor_expr,
                args,
                kwargs,
                current,
                arg_exprs,
                kwarg_exprs,
                allocation_site_key=("type-object-call", call_site, constructor_expr.class_name),
            )
            current = self._apply_constructor_effects(
                constructor_expr,
                value,
                arg_exprs,
                kwarg_exprs,
                args,
                kwargs,
                current,
            )
            return value, current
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

    def _type_object_constructor_expr_for_expected_call(
        self,
        name: str,
        env: TypeEnv,
        expected_return: str,
    ) -> NewObject | None:
        type_object = self._type_object_call_target(name, env)
        if type_object is None:
            return None
        return self._type_object_constructor_expr_for_expected_value(name, type_object, expected_return)

    def _type_object_constructor_expr_for_expected_value(
        self,
        name: str,
        type_object: AbstractValue,
        expected_return: str,
    ) -> NewObject | None:
        class_names = self._type_object_constructible_class_names(name, type_object)
        if len(class_names) != 1:
            return None
        return self._new_object_expr_with_expected_class(NewObject(class_names[0]), expected_return)

    def _infer_method_call_for_statement_with_expected(
        self,
        expr: MethodCall,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        current = env
        receiver_expected = self._method_call_receiver_expected_annotation(expr, current, expected_return)
        if receiver_expected is not None:
            receiver, current = self._infer_expr_for_statement_with_expected(expr.receiver, current, receiver_expected)
        else:
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
        call_receiver = self._method_call_surface_receiver(receiver, current, expr.method_name)
        positional_expected, keyword_expected = self._method_expected_annotations(
            expr,
            call_receiver,
            current,
            expected_return=expected_return,
        )
        if not self._has_any_call_expected_annotation(positional_expected, keyword_expected):
            positional_expected, keyword_expected = None, None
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

    def _method_call_receiver_expected_annotation(self, expr: MethodCall, env: TypeEnv, expected: str) -> str | None:
        builtin_expected = self._builtin_method_receiver_expected_annotation(expr, env, expected)
        if builtin_expected is not None:
            return builtin_expected
        class_name = self._constructor_receiver_candidate_class_name(expr.receiver, env)
        if class_name is None:
            return None
        class_def = self._lookup_class_by_name(class_name)
        if (
            class_def is None
            or not class_def.type_params
            or self._class_type_name_has_explicit_args(class_name, class_def)
        ):
            return None
        layers = self._lookup_method_layers(class_def, expr.method_name)
        if not layers:
            return None
        method_owner, methods = layers[0]
        if method_owner is not class_def or len(methods) != 1:
            return None
        method = methods[0]
        if not self._method_expects_receiver(method) or method.return_annotation is None:
            return None
        type_params = set(class_def.type_params)
        previous_module = self.current_module
        if method.module is not None:
            self.current_module = method.module
        elif class_def.module is not None:
            self.current_module = class_def.module
        try:
            if not self._annotation_contains_generic(method.return_annotation, type_params):
                return None
            expected_members = TypeSet.from_iterable(self._annotation_members(expected))
            pattern = self._resolve_import_alias_type(
                self.type_resolver.resolve(method.return_annotation, module=self.current_module)
            )
            bindings: dict[str, TypeSet] = {}
            if not self._bind_generic_annotation(pattern, expected_members, type_params, bindings):
                return None
        except (TypeFlowError, ValueError):
            return None
        finally:
            self.current_module = previous_module
        storage_bindings = {
            name: bindings[name].to_storage_type()
            for name in class_def.type_params
            if name in bindings
        }
        if len(storage_bindings) != len(class_def.type_params):
            return None
        try:
            self._check_class_type_arg_bounds(class_def, storage_bindings, len(class_def.type_params))
        except TypeFlowError:
            return None
        return self._closed_class_value_name(
            self._canonical_class_value_name(class_name, class_def),
            class_def,
            storage_bindings,
        )

    def _builtin_method_receiver_expected_annotation(self, expr: MethodCall, env: TypeEnv, expected: str) -> str | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if self._class_method_return_may_match_expected(expr.method_name, expected):
            return None
        if expr.method_name == "fromkeys":
            return self._dict_fromkeys_receiver_expected_annotation(expected)
        if expr.method_name in {"keys", "values", "items"}:
            if projected_args or projected_kwargs:
                return None
            return self._dict_view_receiver_expected_annotation(expr.method_name, expected)
        if expr.method_name == "popitem":
            if projected_args or projected_kwargs:
                return None
            return self._dict_popitem_receiver_expected_annotation(expected)
        if expr.method_name == "copy":
            if projected_args or projected_kwargs:
                return None
            return self._container_copy_receiver_expected_annotation(expected)
        if expr.method_name == "pop":
            return self._pop_receiver_expected_annotation(expected, projected_args, projected_kwargs, env)
        if expr.method_name in {"get", "setdefault"}:
            return self._dict_value_method_receiver_expected_annotation(expected, projected_args, projected_kwargs, env)
        str_expected = self._str_method_receiver_expected_annotation(expr.method_name, expected)
        if str_expected is not None:
            return str_expected
        if expr.method_name in {"issubset", "issuperset", "isdisjoint"}:
            return self._set_relation_receiver_expected_annotation(expected, projected_args, projected_kwargs, env)
        if expr.method_name in {"intersection_update", "difference_update", "symmetric_difference_update"}:
            return self._set_inplace_receiver_expected_annotation(expected, projected_args, projected_kwargs, env)
        if expr.method_name in {"union", "intersection", "difference", "symmetric_difference"}:
            return self._set_result_receiver_expected_annotation(expected)
        return None

    def _class_method_return_may_match_expected(self, method_name: str, expected: str) -> bool:
        for class_def in self._class_defs():
            type_params = set(class_def.type_params)
            for method in self._lookup_methods(class_def, method_name):
                if method.return_annotation is None:
                    return True
                if method.type_params or self._annotation_contains_generic(method.return_annotation, type_params):
                    return True
                previous_module = self.current_module
                if method.module is not None:
                    self.current_module = method.module
                elif class_def.module is not None:
                    self.current_module = class_def.module
                try:
                    if self._method_return_annotation_accepts_expected(method, expected):
                        return True
                finally:
                    self.current_module = previous_module
        return False

    def _dict_view_receiver_expected_annotation(self, method_name: str, expected: str) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        if not candidates:
            return None
        key_types: list[TypeKey] = []
        value_types: list[TypeKey] = []
        for candidate in candidates:
            if method_name == "keys":
                if candidate.kind != TypeKind.DICT_KEYS or len(candidate.args) != 1:
                    return None
                key_types.append(candidate.args[0])
                value_types.append(parse_type("unknown"))
            elif method_name == "values":
                if candidate.kind != TypeKind.DICT_VALUES or len(candidate.args) != 1:
                    return None
                key_types.append(parse_type("unknown"))
                value_types.append(candidate.args[0])
            else:
                if candidate.kind != TypeKind.DICT_ITEMS or len(candidate.args) != 2:
                    return None
                key_types.append(candidate.args[0])
                value_types.append(candidate.args[1])
        key_expected = TypeSet.from_iterable(key_types).to_storage_type()
        value_expected = TypeSet.from_iterable(value_types).to_storage_type()
        return f"dict[{key_expected}, {value_expected}]"

    def _dict_fromkeys_receiver_expected_annotation(self, expected: str) -> str | None:
        if self._expected_dict_entry_annotations(expected) is None:
            return None
        return "type[dict]"

    def _dict_popitem_receiver_expected_annotation(self, expected: str) -> str | None:
        element_expected = self._expected_tuple_element_annotations(expected, 2)
        if element_expected is None:
            return None
        key_expected, value_expected = element_expected
        return f"dict[{key_expected}, {value_expected}]"

    def _set_result_receiver_expected_annotation(self, expected: str) -> str | None:
        element_expected = self._expected_container_element_annotation(expected, {TypeKind.SET})
        if element_expected is None:
            return None
        return f"set[{element_expected}]"

    def _set_relation_receiver_expected_annotation(
        self,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        if not self._expected_accepts_bool(expected):
            return None
        if len(projected_args) + len(projected_kwargs) != 1:
            return None
        if projected_args and projected_kwargs:
            return None
        source_expr: Expr
        if projected_args:
            source_expr = projected_args[0]
        else:
            name, source_expr = projected_kwargs[0]
            if name != "iterable":
                return None
        source_value = self._static_expected_binding_value_for_expr(source_expr, env)
        if source_value is None:
            return None
        try:
            element_storage = self._iter_element_storage_type(source_value)
        except TypeFlowError:
            return None
        return f"set[{element_storage}]"

    def _set_inplace_receiver_expected_annotation(
        self,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        if not self._expected_accepts_type(expected, "NoneType"):
            return None
        if projected_args and projected_kwargs:
            return None
        source_exprs: tuple[Expr, ...]
        if projected_kwargs:
            if len(projected_kwargs) != 1 or projected_kwargs[0][0] != "iterable":
                return None
            source_exprs = (projected_kwargs[0][1],)
        else:
            source_exprs = projected_args
        if not source_exprs:
            return None
        element_types = TypeSet.bottom()
        for source_expr in source_exprs:
            source_value = self._static_expected_binding_value_for_expr(source_expr, env)
            if source_value is None:
                return None
            try:
                element_types = element_types.join(
                    TypeSet.from_iterable(type_members_from_storage_type(self._iter_element_storage_type(source_value))),
                    max_members=self.max_variant_members,
                )
            except (TypeFlowError, ValueError):
                return None
        if element_types.is_top or element_types.is_bottom:
            return None
        return f"set[{element_types.to_storage_type()}]"

    def _container_copy_receiver_expected_annotation(self, expected: str) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        if not candidates:
            return None
        receiver_types: list[TypeKey] = []
        for candidate in candidates:
            if candidate.kind == TypeKind.LIST and len(candidate.args) == 1:
                receiver_types.append(TypeKey(TypeKind.LIST, args=candidate.args))
                receiver_types.append(TypeKey(TypeKind.ILIST, args=candidate.args))
            elif candidate.kind in {TypeKind.DICT, TypeKind.SET} and candidate.args:
                receiver_types.append(candidate)
            else:
                return None
        return TypeSet.from_iterable(receiver_types).to_storage_type()

    def _pop_receiver_expected_annotation(
        self,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        keyword_names = tuple(name for name, _ in projected_kwargs)
        if len(set(keyword_names)) != len(keyword_names):
            return None
        if not projected_args and not projected_kwargs:
            return TypeSet.from_iterable(
                (
                    TypeKey(TypeKind.LIST, args=(expected_type,)),
                    TypeKey(TypeKind.SET, args=(expected_type,)),
                )
            ).to_storage_type()
        if not projected_args and keyword_names == ("index",):
            return str(TypeKey(TypeKind.LIST, args=(expected_type,)))
        if any(name not in {"key", "default"} for name in keyword_names):
            return None
        if len(projected_args) == 2 or keyword_names or (len(projected_args) == 1 and "default" in keyword_names):
            key_expected = self._pop_dict_key_expected_annotation(projected_args, projected_kwargs, env)
            if key_expected is None:
                return None
            return str(TypeKey(TypeKind.DICT, args=(parse_type(key_expected), expected_type)))
        return None

    def _pop_dict_key_expected_annotation(
        self,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        key_expr: Expr | None = projected_args[0] if projected_args else None
        for name, value in projected_kwargs:
            if name == "key":
                if key_expr is not None:
                    return None
                key_expr = value
        if key_expr is None:
            return None
        key_value = self._static_expected_binding_value_for_expr(key_expr, env)
        if key_value is None or key_value.type_set.is_top or key_value.type_set.is_bottom:
            return None
        return key_value.type_set.to_storage_type()

    def _dict_value_method_receiver_expected_annotation(
        self,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        keyword_names = tuple(name for name, _ in projected_kwargs)
        if len(set(keyword_names)) != len(keyword_names):
            return None
        if len(projected_args) > 2 or any(name not in {"key", "default"} for name in keyword_names):
            return None
        supplied_default = len(projected_args) >= 2 or any(name == "default" for name in keyword_names)
        if not supplied_default:
            return None
        key_expected = self._pop_dict_key_expected_annotation(projected_args, projected_kwargs, env)
        if key_expected is None:
            return None
        return str(TypeKey(TypeKind.DICT, args=(parse_type(key_expected), expected_type)))

    def _str_method_receiver_expected_annotation(self, method_name: str, expected: str) -> str | None:
        if method_name in {
            "startswith",
            "endswith",
            *_STR_PREDICATE_METHODS,
        }:
            return "str" if self._expected_accepts_bool(expected) else None
        if method_name in {
            "lower",
            "upper",
            "casefold",
            "capitalize",
            "title",
            "swapcase",
            "replace",
            "center",
            "ljust",
            "rjust",
            "zfill",
            "expandtabs",
            "strip",
            "lstrip",
            "rstrip",
            "removeprefix",
            "removesuffix",
            "byte_slice",
        }:
            return "str" if self._expected_accepts_type(expected, "str") else None
        if method_name in {"split", "rsplit", "splitlines"}:
            element = self._expected_container_element_annotation(expected, {TypeKind.LIST})
            return "str" if element == "str" else None
        if method_name in {"partition", "rpartition"}:
            elements = self._expected_tuple_element_annotations(expected, 3)
            return "str" if elements == ("str", "str", "str") else None
        if method_name == "byte_at":
            return "str" if self._expected_accepts_type(expected, "uint8") else None
        if method_name in {"find", "rfind", "rindex", "codepoint_at", "codepoint_len", "grapheme_len"}:
            return "str" if self._expected_accepts_type(expected, "int64") else None
        return None

    def _has_any_call_expected_annotation(
        self,
        positional_expected: tuple[str | None, ...] | None,
        keyword_expected: dict[str, str | None] | None,
    ) -> bool:
        return any(expected is not None for expected in positional_expected or ()) or any(
            expected is not None for expected in (keyword_expected or {}).values()
        )

    def _infer_binop_for_statement_with_expected(
        self,
        expr: BinOp,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if expr.op in {"and", "or"}:
            return None
        left_expected: str | None = None
        right_static = self._static_expected_binding_value_for_expr(expr.right, env)
        if right_static is not None:
            left_expected = self._binop_operand_expected_annotation(expr.op, expected, right_static, known_side="right")
        if left_expected is not None:
            left, current = self._infer_expr_for_statement_with_expected(expr.left, env, left_expected)
        else:
            left, current = self._infer_expr_for_statement(expr.left, env)
        left = self._read_cref_value(left, current)
        right_expected = self._binop_operand_expected_annotation(expr.op, expected, left, known_side="left")
        if right_expected is not None:
            right, current = self._infer_expr_for_statement_with_expected(expr.right, current, right_expected)
        else:
            right, current = self._infer_expr_for_statement(expr.right, current)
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

    def _infer_literal_pattern_match_for_statement_with_expected(
        self,
        expr: LiteralPatternMatch,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not self._expected_accepts_bool(expected):
            return None
        subject_expected = self._literal_pattern_subject_expected_annotation(expr.literal, env)
        if subject_expected is None:
            return None
        subject, current = self._infer_expr_for_statement_with_expected(expr.subject, env, subject_expected)
        literal, current = self._infer_expr_for_statement(expr.literal, current)
        return self._literal_pattern_match_value(subject, literal), current

    def _infer_isinstance_for_statement_with_expected(
        self,
        expr: IsInstance,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not self._expected_accepts_bool(expected):
            return None
        subject_expected = self._isinstance_subject_expected_annotation(expr)
        if subject_expected is None:
            return None
        subject, current = self._infer_expr_for_statement_with_expected(expr.expr, env, subject_expected)
        return self._infer_isinstance_expr(expr, subject, current), current

    def _infer_type_is_for_statement_with_expected(
        self,
        expr: TypeIs,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not self._expected_accepts_bool(expected):
            return None
        subject_expected = self._type_is_subject_expected_annotation(expr)
        if subject_expected is None:
            return None
        subject, current = self._infer_expr_for_statement_with_expected(expr.expr, env, subject_expected)
        return self._infer_type_is_expr(expr, subject, current), current

    def _infer_typeof_comparison_for_statement_with_expected(
        self,
        expr: BinOp,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not self._expected_accepts_bool(expected):
            return None
        if expr.op not in {"==", "!=", "is", "is not", "in", "not in"}:
            return None
        if expr.op in {"in", "not in"}:
            subject = self._typeof_subject_expr(expr.left)
            target_expr = expr.right
            reverse = False
        else:
            subject = self._typeof_subject_expr(expr.left)
            target_expr = expr.right
            reverse = False
            if subject is None:
                subject = self._typeof_subject_expr(expr.right)
                target_expr = expr.left
                reverse = True
        if subject is None:
            return None
        subject_expected = self._typeof_comparison_subject_expected_annotation(target_expr, env)
        if subject_expected is None:
            return None
        subject_value, current = self._infer_expr_for_statement_with_expected(subject, env, subject_expected)
        type_value = self._type_of_value(subject_value, current)
        other_value, current = self._infer_expr_for_statement(target_expr, current)
        left, right = (other_value, type_value) if reverse else (type_value, other_value)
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

    def _typeof_subject_expr(self, expr: Expr) -> Expr | None:
        if isinstance(expr, TypeOf):
            return expr.expr
        if (
            isinstance(expr, Call)
            and expr.name == "type"
            and len(expr.args) == 1
            and not expr.kwargs
            and not expr.kwarg_unpacks
        ):
            return expr.args[0]
        return None

    def _typeof_comparison_subject_expected_annotation(self, type_expr: Expr, env: TypeEnv) -> str | None:
        type_value = self._static_expected_binding_value_for_expr(type_expr, env)
        if type_value is None:
            return None
        try:
            target = self._type_object_target_type_set(type_value, "type comparison", allow_container=True)
        except TypeFlowError:
            return None
        if target is None or target.is_top or target.is_bottom:
            return None
        return target.to_storage_type()

    def _infer_tuple_pattern_match_for_statement_with_expected(
        self,
        expr: TuplePatternMatch,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not self._expected_accepts_bool(expected):
            return None
        subject_expected = self._tuple_pattern_subject_expected_annotation(expr.elements, env)
        if subject_expected is None:
            return None
        subject, current = self._infer_expr_for_statement_with_expected(expr.subject, env, subject_expected)
        current = self._infer_match_pattern_literals_for_statement(expr.elements, current)
        return self._tuple_pattern_match_value(subject, expr.elements), current

    def _infer_class_pattern_match_for_statement_with_expected(
        self,
        expr: ClassPatternMatch,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if not self._expected_accepts_bool(expected):
            return None
        subject_expected = self._class_pattern_subject_expected_annotation(expr.pattern)
        if subject_expected is None:
            return None
        subject, current = self._infer_expr_for_statement_with_expected(expr.subject, env, subject_expected)
        current = self._infer_match_pattern_literals_for_statement((expr.pattern,), current)
        return self._class_pattern_match_value(expr.subject, subject, expr.pattern, current), current

    def _expected_accepts_bool(self, expected: str) -> bool:
        try:
            return self._type_set_assignable_to(TypeSet.of("bool"), expected)
        except (TypeFlowError, ValueError):
            return False

    def _expected_accepts_type(self, expected: str, typ: str) -> bool:
        try:
            return self._type_set_assignable_to(TypeSet.of(typ), expected)
        except (TypeFlowError, ValueError):
            return False

    def _literal_pattern_subject_expected_annotation(self, literal_expr: Expr, env: TypeEnv) -> str | None:
        literal = self._static_expected_binding_value_for_expr(literal_expr, env)
        if literal is None or literal.type_set.is_top or literal.type_set.is_bottom:
            return None
        return literal.type_set.to_storage_type()

    def _tuple_pattern_subject_expected_annotation(
        self,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> str | None:
        if any(element.kind == "rest" for element in elements):
            return None
        element_annotations: list[str] = []
        for element in elements:
            annotation = self._match_pattern_subject_expected_annotation(element, env)
            if annotation is None:
                return None
            element_annotations.append(annotation)
        return f"tuple[{', '.join(element_annotations)}]"

    def _match_pattern_subject_expected_annotation(self, pattern: MatchPattern, env: TypeEnv) -> str | None:
        if pattern.kind == "wildcard":
            return "unknown"
        if pattern.kind == "type":
            return self._resolve_annotation(pattern.type_name) if pattern.type_name is not None else None
        if pattern.kind == "literal":
            if pattern.literal is None:
                return None
            return self._literal_pattern_subject_expected_annotation(pattern.literal, env)
        if pattern.kind == "tuple":
            return self._tuple_pattern_subject_expected_annotation(pattern.elements, env)
        if pattern.kind == "class":
            return self._class_pattern_subject_expected_annotation(pattern)
        return None

    def _class_pattern_subject_expected_annotation(self, pattern: MatchPattern) -> str | None:
        if pattern.kind != "class" or pattern.type_name is None:
            return None
        return self._resolve_annotation(pattern.type_name)

    def _isinstance_subject_expected_annotation(self, expr: IsInstance) -> str | None:
        try:
            target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
            target = self._expand_target_type_set(target)
        except (TypeFlowError, ValueError):
            return None
        return None if target.is_top or target.is_bottom else target.to_storage_type()

    def _isinstance_subject_expected_annotation_from_expr(self, type_expr: Expr, env: TypeEnv) -> str | None:
        type_value = self._static_expected_binding_value_for_expr(type_expr, env)
        if type_value is None:
            return None
        try:
            target = self._type_object_target_type_set(type_value, "isinstance", allow_container=True)
        except TypeFlowError:
            return None
        if target is None or target.is_top or target.is_bottom:
            return None
        target = self._expand_target_type_set(target)
        return None if target.is_top or target.is_bottom else target.to_storage_type()

    def _issubclass_subject_expected_annotation_from_expr(self, type_expr: Expr, env: TypeEnv) -> str | None:
        type_value = self._static_expected_binding_value_for_expr(type_expr, env)
        if type_value is None:
            return None
        try:
            target = self._type_object_target_type_set(type_value, "issubclass", allow_container=True)
        except TypeFlowError:
            return None
        if target is None or target.is_top or target.is_bottom:
            return None
        type_objects = TypeSet.from_iterable(
            TypeKey(TypeKind.TYPE_OBJECT, args=(member,))
            for member in target.members
        )
        return None if type_objects.is_top or type_objects.is_bottom else type_objects.to_storage_type()

    def _type_is_subject_expected_annotation(self, expr: TypeIs) -> str | None:
        try:
            target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
        except (TypeFlowError, ValueError):
            return None
        return None if target.is_top or target.is_bottom else target.to_storage_type()

    def _expected_tuple_element_annotations(self, expected: str, arity: int) -> tuple[str, ...] | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            candidates = expected_type.args
        else:
            candidates = (expected_type,)
        if not candidates:
            return None
        tuple_candidates = [
            candidate
            for candidate in candidates
            if candidate.kind == TypeKind.TUPLE and len(candidate.args) == arity
        ]
        if len(tuple_candidates) != len(candidates):
            return None
        return tuple(
            TypeSet.from_iterable(candidate.args[index] for candidate in tuple_candidates).to_storage_type()
            for index in range(arity)
        )

    def _expected_container_element_annotation(
        self,
        expected: str,
        kinds: set[TypeKind],
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            candidates = expected_type.args
        else:
            candidates = (expected_type,)
        if not candidates:
            return None
        element_types = [
            candidate.args[0]
            for candidate in candidates
            if candidate.kind in kinds and len(candidate.args) == 1
        ]
        if len(element_types) != len(candidates):
            return None
        return TypeSet.from_iterable(element_types).to_storage_type()

    def _expected_dict_entry_annotations(self, expected: str) -> tuple[str, str] | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            candidates = expected_type.args
        else:
            candidates = (expected_type,)
        if not candidates:
            return None
        dict_candidates = [
            candidate
            for candidate in candidates
            if candidate.kind == TypeKind.DICT and len(candidate.args) == 2
        ]
        if len(dict_candidates) != len(candidates):
            return None
        key_type = TypeSet.from_iterable(candidate.args[0] for candidate in dict_candidates).to_storage_type()
        value_type = TypeSet.from_iterable(candidate.args[1] for candidate in dict_candidates).to_storage_type()
        return key_type, value_type

    def _deref_ref_expected_annotation(self, expected: str) -> str:
        members = [f"ref[{expected}]", f"cref[{expected}]", f"uref[{expected}]"]
        vref = f"vref[{expected}]"
        try:
            self._validate_vref_annotation(vref)
        except TypeFlowError:
            pass
        else:
            members.append(vref)
        return f"variant[{', '.join(members)}]"
