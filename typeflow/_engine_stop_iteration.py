"""StopIteration 传播与惰性迭代器效果。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    ArrayLiteral,
    Assign,
    BinOp,
    BoolLiteral,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Del,
    Deref,
    DictLiteral,
    Escape,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    FunctionDef,
    FunctionKey,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    Iterable,
    KwStarArg,
    LazyIteratorEffect,
    ListLiteral,
    Literal,
    LiteralPatternMatch,
    Match,
    MatchPattern,
    MethodCall,
    Move,
    Name,
    NewObject,
    PlacementArray,
    PlacementNew,
    Raise,
    RefAssign,
    RefOf,
    Return,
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
    _INTEGER_LIKE_PRIMITIVES,
    _kwstar_value,
    _operator_method_names,
    _reflected_operator_method_names,
    _unary_operator_method_name,
    parse_type,
    replace,
)


class _StopIterationMixin:
    """StopIteration 传播与惰性迭代器效果。"""

    def _stop_iteration_carrier_may_raise_stop_iteration(self, carrier: Expr | Stmt, env: TypeEnv | None = None) -> bool:
        if isinstance(carrier, FieldAssign):
            return self._field_assign_may_raise_stop_iteration(carrier, env)
        if isinstance(carrier, IndexAssign):
            return self._index_assign_may_raise_stop_iteration(carrier, env)
        if isinstance(carrier, RefAssign):
            return self._ref_assign_may_raise_stop_iteration(carrier, env)
        return self._expr_may_raise_stop_iteration(carrier, env)

    def _stop_iteration_edge_may_raise_stop_iteration(
        self,
        carrier: Expr | Stmt,
        env: TypeEnv,
        *,
        condition: bool,
    ) -> bool:
        if condition and isinstance(carrier, Expr):
            return self._condition_may_raise_stop_iteration(carrier, env)
        return self._stop_iteration_carrier_may_raise_stop_iteration(carrier, env)

    def _apply_stop_iteration_edge_prefix_effects(
        self,
        carrier: Expr | Stmt,
        env: TypeEnv,
        *,
        condition: bool,
    ) -> TypeEnv:
        if condition and isinstance(carrier, Expr):
            return self._apply_condition_stop_iteration_prefix_effects(carrier, env)
        return self._apply_stop_iteration_prefix_effects(carrier, env)

    def _condition_may_raise_stop_iteration(self, expr: Expr, env: TypeEnv | None = None) -> bool:
        if self._expr_may_raise_stop_iteration(expr, env):
            return True
        if env is None:
            return not isinstance(expr, (BoolLiteral, Literal))
        try:
            value, current = self._infer_expr_for_statement(expr, env)
        except TypeFlowError:
            return False
        return self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", value, current)

    def _expr_may_raise_stop_iteration(self, expr: Expr, env: TypeEnv | None = None) -> bool:
        if isinstance(expr, Call):
            if any(self._expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(self._expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(self._expr_may_raise_stop_iteration(_kwstar_value(value), env) for value in expr.kwarg_unpacks):
                return True
            if self._len_call_may_raise_stop_iteration(expr, env):
                return True
            if self._next_call_may_raise_stop_iteration(expr, env):
                return True
            if self._dunder_backed_builtin_call_may_raise_stop_iteration(expr, env):
                return True
            if self._print_call_may_raise_stop_iteration(expr, env):
                return True
            if self._builtin_iterable_consumption_call_may_raise_stop_iteration(expr, env):
                return True
            lookup_name = self._resolve_function_lookup(expr.name)
            if lookup_name is not None:
                return self._function_call_may_raise_stop_iteration(lookup_name, expr, env)
            return self._type_object_call_may_raise_stop_iteration(expr, env)
        if isinstance(expr, MethodCall):
            return (
                self._expr_may_raise_stop_iteration(expr.receiver, env)
                or any(self._expr_may_raise_stop_iteration(arg, env) for arg in expr.args)
                or any(self._expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs)
                or any(self._expr_may_raise_stop_iteration(_kwstar_value(value), env) for value in expr.kwarg_unpacks)
                or self._method_call_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, Invoke):
            return (
                self._expr_may_raise_stop_iteration(expr.callable_expr, env)
                or any(self._expr_may_raise_stop_iteration(arg, env) for arg in expr.args)
                or any(self._expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs)
                or any(self._expr_may_raise_stop_iteration(_kwstar_value(value), env) for value in expr.kwarg_unpacks)
                or self._invoke_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, NewObject):
            if any(self._expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(self._expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(self._expr_may_raise_stop_iteration(_kwstar_value(value), env) for value in expr.kwarg_unpacks):
                return True
            return self._new_object_constructor_may_raise_stop_iteration(expr, env)
        if isinstance(expr, PlacementNew):
            if any(self._expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(self._expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(self._expr_may_raise_stop_iteration(_kwstar_value(value), env) for value in expr.kwarg_unpacks):
                return True
            if self._new_object_constructor_may_raise_stop_iteration(
                NewObject(expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks),
                env,
            ):
                return True
            return self._expr_may_raise_stop_iteration(expr.placement, env)
        if isinstance(expr, PlacementArray):
            return self._expr_may_raise_stop_iteration(expr.array, env) or self._expr_may_raise_stop_iteration(expr.placement, env)
        if isinstance(expr, ConditionalExpr):
            return self._conditional_expr_may_raise_stop_iteration(expr, env)
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                return self._short_circuit_boolop_may_raise_stop_iteration(expr, env)
            return (
                self._expr_may_raise_stop_iteration(expr.left, env)
                or self._expr_may_raise_stop_iteration(expr.right, env)
                or self._binop_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, UnaryOp):
            return self._expr_may_raise_stop_iteration(expr.operand, env) or self._unaryop_may_raise_stop_iteration(expr, env)
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral)):
            return any(self._expr_may_raise_stop_iteration(element, env) for element in expr.elements)
        if isinstance(expr, ArrayLiteral):
            return any(self._expr_may_raise_stop_iteration(element, env) for element in expr.elements)
        if isinstance(expr, DictLiteral):
            return any(
                self._expr_may_raise_stop_iteration(key, env) or self._expr_may_raise_stop_iteration(value, env)
                for key, value in expr.entries
            )
        if isinstance(expr, FieldAccess):
            return self._expr_may_raise_stop_iteration(expr.receiver, env)
        if isinstance(expr, IndexAccess):
            return (
                self._expr_may_raise_stop_iteration(expr.receiver, env)
                or self._expr_may_raise_stop_iteration(expr.index, env)
                or self._index_access_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, SliceExpr):
            return any(
                part is not None and self._expr_may_raise_stop_iteration(part, env)
                for part in (expr.start, expr.stop, expr.step)
            )
        if isinstance(expr, RefOf):
            return self._expr_may_raise_stop_iteration(expr.target, env)
        if isinstance(expr, Deref):
            return self._expr_may_raise_stop_iteration(expr.ref, env)
        if isinstance(expr, (TypeOf, HasAttr, IsInstance, TypeIs)):
            return self._expr_may_raise_stop_iteration(expr.expr, env)
        if isinstance(expr, TuplePatternMatch):
            if self._expr_may_raise_stop_iteration(expr.subject, env):
                return True
            if env is None:
                return self._match_pattern_literals_may_raise_stop_iteration(expr.elements, None)
            try:
                _, current = self._infer_expr_for_statement(expr.subject, env)
            except TypeFlowError:
                return True
            return self._match_pattern_literals_may_raise_stop_iteration(expr.elements, current)
        if isinstance(expr, ClassPatternMatch):
            if self._expr_may_raise_stop_iteration(expr.subject, env):
                return True
            if env is None:
                return self._match_pattern_literals_may_raise_stop_iteration((expr.pattern,), None)
            try:
                _, current = self._infer_expr_for_statement(expr.subject, env)
            except TypeFlowError:
                return True
            return self._match_pattern_literals_may_raise_stop_iteration((expr.pattern,), current)
        if isinstance(expr, LiteralPatternMatch):
            return self._expr_may_raise_stop_iteration(expr.subject, env) or self._expr_may_raise_stop_iteration(expr.literal, env)
        if isinstance(expr, StarArg):
            return self._expr_may_raise_stop_iteration(expr.value, env)
        if isinstance(expr, KwStarArg):
            return self._expr_may_raise_stop_iteration(expr.value, env)
        if isinstance(expr, Move):
            return self._expr_may_raise_stop_iteration(expr.target, env)
        if isinstance(expr, VariantCons):
            return self._expr_may_raise_stop_iteration(expr.value, env)
        if isinstance(expr, UnsafeCast):
            return self._expr_may_raise_stop_iteration(expr.value, env)
        return False

    def _index_access_may_raise_stop_iteration(self, expr: IndexAccess, env: TypeEnv | None) -> bool:
        current = env or TypeEnv()
        try:
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
            index, current = self._infer_expr_for_statement(expr.index, current)
        except TypeFlowError:
            return env is None
        return self._sequence_getitem_may_raise_stop_iteration(receiver, index, current)

    def _index_assign_may_raise_stop_iteration(self, stmt: IndexAssign, env: TypeEnv | None) -> bool:
        current = env or TypeEnv()
        if self._expr_may_raise_stop_iteration(stmt.receiver, current):
            return True
        try:
            receiver, current = self._infer_expr_for_statement(stmt.receiver, current)
        except TypeFlowError:
            return env is None
        if self._expr_may_raise_stop_iteration(stmt.index, current):
            return True
        try:
            index, current = self._infer_expr_for_statement(stmt.index, current)
        except TypeFlowError:
            return env is None
        if self._expr_may_raise_stop_iteration(stmt.value, current):
            return True
        try:
            value, current = self._infer_expr_for_statement(stmt.value, current)
        except TypeFlowError:
            return env is None
        return self._sequence_setitem_may_raise_stop_iteration(receiver, index, value, current)

    def _field_assign_may_raise_stop_iteration(self, stmt: FieldAssign, env: TypeEnv | None) -> bool:
        current = env or TypeEnv()
        if self._expr_may_raise_stop_iteration(stmt.receiver, current):
            return True
        try:
            _, current = self._infer_expr_for_statement(stmt.receiver, current)
        except TypeFlowError:
            return env is None
        return self._expr_may_raise_stop_iteration(stmt.value, current)

    def _ref_assign_may_raise_stop_iteration(self, stmt: RefAssign, env: TypeEnv | None) -> bool:
        current = env or TypeEnv()
        if self._expr_may_raise_stop_iteration(stmt.ref, current):
            return True
        try:
            _, current = self._infer_expr_for_statement(stmt.ref, current)
        except TypeFlowError:
            return env is None
        return self._expr_may_raise_stop_iteration(stmt.value, current)

    def _len_call_may_raise_stop_iteration(self, expr: Call, env: TypeEnv | None) -> bool:
        if expr.name != "len":
            return False
        current = env or TypeEnv()
        try:
            args, _, kwargs, _, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = self._normalize_builtin_call_kwargs("len", args, kwargs) if kwargs else args
        except TypeFlowError:
            return env is None
        if ordered is None or len(ordered) != 1:
            return False
        return self._sequence_len_may_raise_stop_iteration(self._read_ref_like_value(ordered[0], current), current)

    def _sequence_len_may_raise_stop_iteration(self, value: AbstractValue, env: TypeEnv | None) -> bool:
        if value.type_set.is_top:
            return True
        current = env or TypeEnv()
        saw_applicable = False
        for typ in value.type_set.members:
            if self._supports_len(typ):
                saw_applicable = True
                continue
            receiver_value = value.with_type_set(TypeSet.of(typ), origin="sequence __len__ receiver")
            for class_def in self._dispatch_classes_for_type(typ):
                for method in self._lookup_methods(class_def, "__len__"):
                    prepared = self._prepare_method_call(method, receiver_value, [], (), current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, _, _ = prepared
                    saw_applicable = True
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
        return env is None and not saw_applicable

    def _apply_sequence_len_effects(
        self,
        receiver_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if value.type_set.is_top:
            return env.invalidate_value_fields(value, preserve_possible=True)
        current = env
        for typ in value.type_set.members:
            if self._supports_len(typ):
                continue
            receiver_value = value.with_type_set(TypeSet.of(typ), origin="sequence __len__ receiver")
            for class_def in self._dispatch_classes_for_type(typ):
                for method in self._lookup_methods(class_def, "__len__"):
                    prepared = self._prepare_method_call(method, receiver_value, [], (), current, class_def=class_def)
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, _ = prepared
                    if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                        continue
                    call_args = [narrowed_receiver]
                    key = FunctionKey(
                        name=f"{class_def.name}.{specialized.name}",
                        arg_storage_types=self._arg_storage_signature(call_args),
                        module=specialized.module,
                        param_signature=tuple(param.annotation for param in specialized.params),
                    )
                    summary = self._summaries.get(key)
                    if summary is None:
                        self._solve_method_summary(class_def, specialized, narrowed_receiver, [])
                        summary = self._summaries.get(key)
                    if summary is not None:
                        current = self._apply_summary_effects(
                            summary,
                            (receiver_expr,),
                            call_args,
                            current,
                            materialization_site=f"len:{id(receiver_expr)}",
                        )
        return current

    def _next_call_may_raise_stop_iteration(self, expr: Call, env: TypeEnv | None) -> bool:
        if expr.name != "next":
            return False
        current = env or TypeEnv()
        try:
            args, _, kwargs, _, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = self._normalize_builtin_call_kwargs("next", args, kwargs) if kwargs else args
        except TypeFlowError:
            return True
        if ordered is None or len(ordered) != 1:
            return False
        return self._iterator_next_may_raise_stop_iteration(ordered[0], current)

    def _dunder_backed_builtin_call_may_raise_stop_iteration(self, expr: Call, env: TypeEnv | None) -> bool:
        method_name = self._dunder_backed_builtin_method_name(expr.name)
        if method_name is None:
            return False
        if env is None:
            return True
        current = env
        try:
            args, _, kwargs, _, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = self._normalize_builtin_call_kwargs(expr.name, args, kwargs) if kwargs else args
        except TypeFlowError:
            return False
        if ordered is None or len(ordered) != 1:
            return False
        value = self._read_cref_value(ordered[0], current)
        if value.type_set.is_top:
            return False
        for member in value.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if not self._dunder_backed_builtin_needs_method(expr.name, operand_type):
                    continue
                if self._operator_methods_may_raise_stop_iteration(
                    (method_name,),
                    value.with_type_set(TypeSet.of(operand_type), origin=f"{expr.name} receiver"),
                    None,
                ):
                    return True
        return False

    def _print_call_may_raise_stop_iteration(self, expr: Call, env: TypeEnv | None) -> bool:
        if expr.name != "print":
            return False
        if env is None:
            return True
        current = env
        try:
            args, _, kwargs, _, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = self._normalize_builtin_call_kwargs("print", args, kwargs) if kwargs else args
        except TypeFlowError:
            return False
        if ordered is None:
            return False
        ordinary_args, _, _ = self._print_call_parts(ordered)
        for arg in ordinary_args:
            if self._dunder_backed_builtin_value_may_raise_stop_iteration("str", arg, current):
                return True
            current = self._apply_dunder_backed_builtin_call_effects("str", (Literal(0),), [arg], current)
        return False

    def _builtin_iterable_consumption_call_may_raise_stop_iteration(self, expr: Call, env: TypeEnv | None) -> bool:
        current = env or TypeEnv()
        try:
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = self._normalize_builtin_call_kwargs(expr.name, args, kwargs) if kwargs else args
            ordered_exprs = self._normalize_builtin_call_expr_kwargs(expr.name, tuple(arg_exprs), kwarg_exprs) if kwargs else list(arg_exprs)
        except TypeFlowError:
            return env is None
        if ordered is None or ordered_exprs is None:
            return False
        if expr.name == "zip":
            _, strict = self._zip_call_parts(ordered)
            return (
                strict is not None
                and self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", strict, current)
            )
        if expr.name in {"all", "any"} and len(ordered) == 1:
            return self._iterable_bool_reduction_may_raise_stop_iteration(
                expr.name,
                self._read_ref_like_value(ordered[0], current),
                current,
            )
        if expr.name == "sorted":
            try:
                iterable, key, reverse = self._sorted_key_reverse_args(ordered)
            except TypeFlowError:
                return env is None
            if (
                reverse is not None
                and self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", reverse, current)
            ):
                return True
            if reverse is not None:
                current = self._apply_bool_like_value_effects(Literal(0), reverse, current)
            iterable = self._read_ref_like_value(iterable, current)
            if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
                return True
            return self._sort_key_callback_may_raise_stop_iteration("sorted", key, iterable, current)
        if expr.name in {"min", "max"}:
            try:
                candidates, key, _, is_single_iterable = self._min_max_call_parts(expr.name, ordered)
            except TypeFlowError:
                return env is None
            if is_single_iterable and candidates:
                iterable = self._read_ref_like_value(candidates[0], current)
                if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
                    return True
                return self._min_max_key_callback_may_raise_stop_iteration(expr.name, key, [iterable], True, current)
            return self._min_max_key_callback_may_raise_stop_iteration(expr.name, key, candidates, False, current)
        for index in self._builtin_consumed_iterable_indices(expr.name, ordered):
            if index >= len(ordered):
                continue
            iterable = self._read_ref_like_value(ordered[index], current)
            if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
                return True
            iterable_expr = ordered_exprs[index] if index < len(ordered_exprs) else Literal(index)
            current = self._apply_iterable_consumption_effects(iterable_expr, iterable, current)
        return False

    def _iterable_bool_reduction_may_raise_stop_iteration(
        self,
        name: str,
        iterable: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        current = env or TypeEnv()
        if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
            return True
        entries = self._static_iterable_entries(iterable)
        if entries is None:
            entries = self._static_iter_entries(iterable)
        if entries is not None:
            plans = self._lazy_iterator_static_bool_reduction_plans(name, entries, len(entries))
            max_checked = max((count for count, _ in plans), default=0)
            prefix = current
            for entry in entries[:max_checked]:
                if self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", entry, prefix):
                    return True
                prefix = self._apply_bool_like_value_effects(Literal(0), entry, prefix)
            return False
        try:
            item = self._iter_element_value_from_storage(iterable, f"{name} item")
        except TypeFlowError:
            return env is None
        return self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", item, current)

    def _iterable_consumption_may_raise_stop_iteration(self, iterable: AbstractValue, env: TypeEnv | None) -> bool:
        if iterable.type_set.is_top:
            return True
        if iterable.lazy_iterator_effects:
            return any(
                self._lazy_iterator_effect_may_raise_stop_iteration(effect, env)
                for effect in iterable.lazy_iterator_effects
            )
        current = env or TypeEnv()
        for iterable_type in iterable.type_set.members:
            member_iterable = iterable.with_type_set(TypeSet.of(iterable_type), origin="iterable consumption")
            if self._is_builtin_iterable_type(iterable_type):
                continue
            if self._is_ref_like_type(iterable_type):
                inner = self._read_ref_like_value(member_iterable)
                if self._iterable_consumption_may_raise_stop_iteration(inner, current):
                    return True
                continue
            if self._sequence_protocol_element_type_set(member_iterable, iterable_type) is not None:
                index = AbstractValue.of_type("int64", origin="iterable consumption sequence index")
                if self._sequence_len_may_raise_stop_iteration(member_iterable, current):
                    return True
                len_current = self._apply_sequence_len_effects(Literal(0), member_iterable, current)
                if self._sequence_getitem_may_raise_stop_iteration(member_iterable, index, len_current):
                    return True
                continue
            iterator = self._iterator_protocol_iter_value(member_iterable, iterable_type)
            if iterator is None:
                continue
            if self._iterator_iter_may_raise_stop_iteration(member_iterable, iterable_type, current):
                return True
            iter_current = self._apply_iterator_iter_effects(Literal(0), member_iterable, current)
            if self._iterator_next_may_raise_stop_iteration(iterator, iter_current):
                return True
        return False

    def _iterator_next_may_raise_stop_iteration(self, iterator: AbstractValue, env: TypeEnv | None) -> bool:
        if iterator.type_set.is_top:
            return True
        if iterator.lazy_iterator_effects:
            return self._lazy_iterator_next_may_raise_stop_iteration(iterator, env)
        current = env or TypeEnv()
        saw_applicable = False
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                entries = self._static_iter_entries(iterator)
                if entries is not None:
                    if not entries:
                        return True
                    saw_applicable = True
                    continue
                prefix_entries = self._static_iter_prefix_entries(iterator)
                if prefix_entries is not None:
                    if not prefix_entries:
                        return True
                    saw_applicable = True
                    continue
                length = self._static_iter_len_value(iterator)
                if length is not None:
                    if length <= 0:
                        return True
                    saw_applicable = True
                    continue
                return True
            narrowed_iterator = iterator.with_type_set(TypeSet.of(typ), origin="iterator __next__ receiver")
            dispatch_receiver = self._read_ref_like_value(narrowed_iterator)
            for dispatch_type in dispatch_receiver.type_set.members:
                receiver_value = dispatch_receiver.with_type_set(TypeSet.of(dispatch_type), origin="iterator __next__ receiver")
                for class_def in self._dispatch_classes_for_type(dispatch_type):
                    for method in self._lookup_methods(class_def, "__next__"):
                        prepared = self._prepare_method_call(method, receiver_value, [], (), current, class_def=class_def)
                        if prepared is None:
                            continue
                        specialized, narrowed_receiver, _ = prepared
                        saw_applicable = True
                        if self._function_may_raise_stop_iteration(specialized):
                            return True
        return env is None and not saw_applicable

    def _apply_iterator_next_effects(
        self,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if iterator.type_set.is_top:
            return env.invalidate_value_fields(iterator, preserve_possible=True)
        if iterator.lazy_iterator_effects:
            return self._apply_lazy_iterator_next_effects(
                iterator_expr,
                iterator,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        current = env
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                continue
            narrowed_iterator = iterator.with_type_set(TypeSet.of(typ), origin="iterator __next__ receiver")
            dispatch_receiver = self._read_ref_like_value(narrowed_iterator)
            for dispatch_type in dispatch_receiver.type_set.members:
                receiver_value = dispatch_receiver.with_type_set(TypeSet.of(dispatch_type), origin="iterator __next__ receiver")
                for class_def in self._dispatch_classes_for_type(dispatch_type):
                    for method in self._lookup_methods(class_def, "__next__"):
                        prepared = self._prepare_method_call(method, receiver_value, [], (), current, class_def=class_def)
                        if prepared is None:
                            continue
                        specialized, narrowed_receiver, _ = prepared
                        if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                            continue
                        call_args = [narrowed_receiver]
                        key = FunctionKey(
                            name=f"{class_def.name}.{specialized.name}",
                            arg_storage_types=self._arg_storage_signature(call_args),
                            module=specialized.module,
                            param_signature=tuple(param.annotation for param in specialized.params),
                        )
                        summary = self._summaries.get(key)
                        if summary is None:
                            self._solve_method_summary(class_def, specialized, narrowed_receiver, [])
                            summary = self._summaries.get(key)
                        if summary is not None:
                            current = self._apply_summary_effects(
                                summary,
                                (iterator_expr,),
                                call_args,
                                current,
                                materialization_site=f"next:{id(iterator_expr)}",
                            )
        return current

    def _lazy_iterator_next_may_raise_stop_iteration(self, iterator: AbstractValue, env: TypeEnv | None) -> bool:
        entries = self._static_iter_entries(iterator)
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
        if entries is None or not entries:
            return True
        if iterator.lazy_iterator_effects:
            current = env or TypeEnv()
            for effect in iterator.lazy_iterator_effects:
                batch = self._lazy_iterator_current_arg_group_batch(effect)
                if effect.arg_group_batches:
                    if self._apply_lazy_iterator_effect_batch(
                        Literal(0),
                        effect,
                        current,
                        batch,
                        next_source=True,
                        stop_iteration_only=True,
                    ).reachable:
                        return True
                    continue
                callback_args = effect.arg_groups[0] if effect.arg_groups else None
                if self._apply_lazy_iterator_effect(
                    Literal(0),
                    effect,
                    current,
                    callback_args=callback_args,
                    next_source=True,
                    stop_iteration_only=True,
                ).reachable:
                    return True
            return False
        return self._iterable_consumption_may_raise_stop_iteration(iterator, env)

    def _apply_lazy_iterator_next_effects(
        self,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_next_effect(
                iterator_expr,
                effect,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env

    def _apply_lazy_iterator_next_effect(
        self,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not stop_iteration_only:
            batch = self._lazy_iterator_current_arg_group_batch(effect)
            if effect.arg_group_batches:
                if not batch:
                    return env
                return self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    env,
                    batch,
                    next_source=True,
                )
            if effect.pending_arg_groups:
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    env,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                return self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    next_source=True,
                )
            entries = self._lazy_iterator_current_arg_groups(effect)
            if effect.arg_groups and not entries:
                return env
            return self._apply_lazy_iterator_effect(
                iterator_expr,
                effect,
                env,
                callback_args=entries[0] if entries else None,
                next_source=True,
            )
        batch = self._lazy_iterator_current_arg_group_batch(effect)
        if effect.arg_group_batches:
            if not batch:
                return env
            branch = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                env,
                batch,
                next_source=True,
                stop_iteration_only=True,
            )
            return branch if branch.reachable else env
        if effect.pending_arg_groups:
            branch = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                env,
                effect.pending_arg_groups,
                next_source=True,
                stop_iteration_only=True,
            )
            prefix = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                env,
                effect.pending_arg_groups,
                next_source=True,
            )
            tail_branch = self._apply_lazy_iterator_effect(
                iterator_expr,
                self._lazy_iterator_effect_after_pending_groups(effect),
                prefix,
                next_source=True,
                stop_iteration_only=True,
            )
            branch = branch.join(tail_branch, max_members=self.max_variant_members)
            return branch if branch.reachable else env
        if effect.stop_arg_groups:
            branch = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                env,
                effect.stop_arg_groups,
                next_source=True,
                stop_iteration_only=True,
            )
            exhausted_prefix = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                env,
                effect.stop_arg_groups,
                next_source=True,
            )
            branch = branch.join(exhausted_prefix, max_members=self.max_variant_members)
            return branch if branch.reachable else env
        entries = self._lazy_iterator_current_arg_groups(effect)
        branch = TypeEnv.unreachable()
        if effect.arg_groups and not entries:
            branch = branch.join(env, max_members=self.max_variant_members)
        else:
            effect_branch = self._apply_lazy_iterator_effect(
                iterator_expr,
                effect,
                env,
                callback_args=entries[0] if entries else None,
                next_source=True,
                stop_iteration_only=True,
            )
            if effect_branch.reachable:
                branch = branch.join(effect_branch, max_members=self.max_variant_members)
        return branch if branch.reachable else env

    def _lazy_iterator_effect_after_pending_groups(self, effect: LazyIteratorEffect) -> LazyIteratorEffect:
        if not effect.pending_arg_groups:
            return effect
        drop = len(effect.pending_arg_groups)
        return replace(
            effect,
            arg_groups=effect.arg_groups[drop:] if effect.arg_groups else (),
            pending_arg_groups=(),
        )

    def _lazy_iterator_current_arg_groups(self, effect: LazyIteratorEffect) -> tuple[tuple[AbstractValue, ...], ...]:
        return effect.arg_groups

    def _lazy_iterator_current_arg_group_batch(
        self,
        effect: LazyIteratorEffect,
    ) -> tuple[tuple[AbstractValue, ...], ...]:
        return effect.arg_group_batches[0] if effect.arg_group_batches else ()

    def _lazy_iterator_remaining_arg_group_batches(
        self,
        effect: LazyIteratorEffect,
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]:
        if effect.arg_group_batches:
            return effect.arg_group_batches[1:]
        if effect.arg_groups:
            return tuple((group,) for group in effect.arg_groups[1:])
        return ()

    def _apply_lazy_iterator_remaining_success_effects(
        self,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            if effect.arg_group_batches or effect.arg_groups or effect.pending_arg_groups:
                saw_static_cursor = True
            prefix = env
            for batch in self._lazy_iterator_remaining_arg_group_batches(effect):
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
                branch = branch.join(prefix, max_members=self.max_variant_members)
            if effect.pending_arg_groups:
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    next_source=True,
                )
                branch = branch.join(tail, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return self._apply_lazy_iterator_next_effects(iterator_expr, iterator, env)
        return branch

    def _apply_lazy_iterator_current_success_effects(
        self,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            batches = self._lazy_iterator_all_arg_group_batches(effect)
            if batches or effect.pending_arg_groups:
                saw_static_cursor = True
            prefix = env
            for batch in batches:
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
                branch = branch.join(prefix, max_members=self.max_variant_members)
            if effect.pending_arg_groups:
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    next_source=True,
                )
                branch = branch.join(tail, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return self._apply_lazy_iterator_next_effects(iterator_expr, iterator, env)
        return branch

    def _apply_lazy_iterator_after_first_stop_effects(
        self,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            if effect.arg_group_batches or effect.arg_groups or effect.pending_arg_groups or effect.stop_arg_groups:
                saw_static_cursor = True
            prefix = env
            for batch in self._lazy_iterator_remaining_arg_group_batches(effect):
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
            if effect.pending_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail_stopped = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if tail_stopped.reachable:
                    branch = branch.join(tail_stopped, max_members=self.max_variant_members)
            if effect.stop_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                )
            branch = branch.join(prefix, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return self._apply_lazy_iterator_next_effects(
                iterator_expr,
                iterator,
                env,
                stop_iteration_only=True,
            )
        return branch if branch.reachable else env

    def _apply_lazy_iterator_current_stop_effects(
        self,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            batches = self._lazy_iterator_all_arg_group_batches(effect)
            if batches or effect.pending_arg_groups or effect.stop_arg_groups:
                saw_static_cursor = True
            prefix = env
            for batch in batches:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
            if effect.pending_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail_stopped = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if tail_stopped.reachable:
                    branch = branch.join(tail_stopped, max_members=self.max_variant_members)
            if effect.stop_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                )
            branch = branch.join(prefix, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return self._apply_lazy_iterator_next_effects(
                iterator_expr,
                iterator,
                env,
                stop_iteration_only=True,
            )
        return branch if branch.reachable else env

    def _apply_lazy_iterator_effect_batch(
        self,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        batch: tuple[tuple[AbstractValue, ...], ...],
        *,
        next_source: bool,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not batch:
            return env
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            prefix = env
            for callback_args in batch:
                for source_expr, source_value in zip(self._lazy_iterator_source_exprs(effect), effect.source_values, strict=True):
                    if self._lazy_iterator_source_may_stop(source_value, prefix, next_source=next_source):
                        branch = branch.join(
                            self._apply_lazy_iterator_source_effects(
                                source_expr,
                                source_value,
                                prefix,
                                next_source=next_source,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    prefix = self._apply_lazy_iterator_source_effects(
                        source_expr,
                        source_value,
                        prefix,
                        next_source=next_source,
                    )
                if self._lazy_iterator_callback_may_raise_stop_iteration(effect, prefix, callback_args=callback_args):
                    branch = branch.join(
                        self._apply_lazy_iterator_callback_effect(
                            iterator_expr,
                            effect,
                            prefix,
                            callback_args=callback_args,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                prefix = self._apply_lazy_iterator_callback_effect(
                    iterator_expr,
                    effect,
                    prefix,
                    callback_args=callback_args,
                )
            return branch
        current = env
        for callback_args in batch:
            for source_expr, source_value in zip(self._lazy_iterator_source_exprs(effect), effect.source_values, strict=True):
                current = self._apply_lazy_iterator_source_effects(
                    source_expr,
                    source_value,
                    current,
                    next_source=next_source,
                )
            current = self._apply_lazy_iterator_callback_effect(
                iterator_expr,
                effect,
                current,
                callback_args=callback_args,
            )
        return current

    def _builtin_consumed_iterable_indices(self, name: str, args: list[AbstractValue]) -> tuple[int, ...]:
        if name in {"list", "set", "tuple", "reversed"} and len(args) == 1:
            return (0,)
        if name == "sorted" and len(args) in {1, 2, 3}:
            return (0,)
        if name == "sum" and len(args) in {1, 2}:
            return (0,)
        if name in {"min", "max"} and len(args) == 1:
            return (0,)
        if name == "dict" and args:
            return tuple(range(len(args)))
        return ()

    def _builtin_method_consumed_iterable_indices(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> tuple[int, ...]:
        if receiver.type_set.is_top:
            return ()
        consumed: set[int] = set()
        for typ in receiver.type_set.members:
            if typ == parse_type("str"):
                if name == "join" and len(args) == 1:
                    consumed.add(0)
                continue
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST}:
                if name == "extend" and len(args) == 1:
                    consumed.add(0)
                continue
            if typ.kind == TypeKind.DICT:
                if name == "update":
                    consumed.update(range(len(args)))
                continue
            if typ.kind == TypeKind.SET:
                if name in {"update", "union", "intersection", "difference"}:
                    consumed.update(range(len(args)))
                elif name in {
                    "intersection_update",
                    "difference_update",
                }:
                    consumed.update(range(len(args)))
                elif name in {
                    "symmetric_difference_update",
                    "symmetric_difference",
                    "issubset",
                    "issuperset",
                    "isdisjoint",
                } and len(args) == 1:
                    consumed.add(0)
                continue
            if typ.kind == TypeKind.TYPE_OBJECT and typ.args and self._dict_type_object_has_builtin_method(typ.args[0], name):
                if name == "fromkeys" and args:
                    consumed.add(0)
        return tuple(sorted(consumed))

    def _apply_builtin_readonly_method_effects(
        self,
        method_name: str,
        receiver_expr: Expr,
        arg_exprs: tuple[Expr, ...],
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = env
        if method_name == "contains" and len(args) == 1:
            item_expr = arg_exprs[0] if arg_exprs else Literal(0)
            current = self._apply_membership_effects(
                item_expr,
                args[0],
                receiver_expr,
                receiver,
                current,
                stop_iteration_only=stop_iteration_only,
            )
        return self._apply_builtin_method_iterable_consumption_effects(
            method_name,
            arg_exprs,
            receiver,
            args,
            current,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_builtin_method_iterable_consumption_effects(
        self,
        method_name: str,
        arg_exprs: tuple[Expr, ...],
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = env
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            for index in self._builtin_method_consumed_iterable_indices(method_name, receiver, args):
                if index >= len(args):
                    continue
                iterable_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(index)
                stopped, current = self._apply_iterable_consumption_stop_prefix_and_normal_effects(
                    iterable_expr,
                    self._read_ref_like_value(args[index], current),
                    current,
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
            return branch if branch.reachable else env
        for index in self._builtin_method_consumed_iterable_indices(method_name, receiver, args):
            if index >= len(args):
                continue
            iterable_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(index)
            current = self._apply_iterable_consumption_effects(
                iterable_expr,
                self._read_ref_like_value(args[index], current),
                current,
                stop_iteration_only=stop_iteration_only,
            )
        return current

    def _builtin_method_iterable_consumption_may_raise_stop_iteration(
        self,
        method_name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv | None,
        arg_exprs: tuple[Expr, ...] = (),
    ) -> bool:
        current = env or TypeEnv()
        if method_name == "sort":
            key, reverse = self._list_sort_key_reverse_args(args)
            if (
                reverse is not None
                and self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", reverse, current)
            ):
                return True
            if reverse is not None:
                current = self._apply_bool_like_value_effects(Literal(0), reverse, current)
            if self._sort_key_callback_may_raise_stop_iteration("list.sort", key, receiver, current):
                return True
        for index in self._builtin_method_consumed_iterable_indices(method_name, receiver, args):
            if index >= len(args):
                continue
            iterable = self._read_ref_like_value(args[index], current)
            if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
                return True
            iterable_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(index)
            current = self._apply_iterable_consumption_effects(iterable_expr, iterable, current)
        return False

    def _sort_key_callback_may_raise_stop_iteration(
        self,
        name: str,
        key: AbstractValue | None,
        iterable: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        if key is None:
            return False
        current = env or TypeEnv()
        entries = self._static_iterable_entries(iterable)
        if entries is not None:
            return any(
                self._callable_value_may_raise_stop_iteration(
                    key,
                    [entry],
                    (Literal(index),),
                    current,
                    original_env=env,
                )
                for index, entry in enumerate(entries)
            )
        element_type = self._iter_element_storage_type(iterable, self._iter_element_type_set(iterable))
        item = self._iter_element_value_from_storage(iterable, f"{name} key item", element_type)
        return self._callable_value_may_raise_stop_iteration(
            key,
            [item],
            (Literal(0),),
            current,
            original_env=env,
        )

    def _min_max_key_callback_may_raise_stop_iteration(
        self,
        name: str,
        key: AbstractValue | None,
        candidates: list[AbstractValue],
        is_single_iterable: bool,
        env: TypeEnv | None,
    ) -> bool:
        if key is None:
            return False
        current = env or TypeEnv()
        if is_single_iterable:
            iterable = candidates[0]
            entries = self._static_iterable_entries(iterable)
            if entries is not None:
                callback_values = list(entries)
            else:
                element_type = self._iter_element_storage_type(iterable, self._iter_element_type_set(iterable))
                callback_values = [self._iter_element_value_from_storage(iterable, f"{name} key item", element_type)]
        else:
            callback_values = candidates
        return any(
            self._callable_value_may_raise_stop_iteration(
                key,
                [candidate],
                (Literal(index),),
                current,
                original_env=env,
            )
            for index, candidate in enumerate(callback_values)
        )

    def _builtin_readonly_method_may_raise_stop_iteration(
        self,
        method_name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv | None,
    ) -> bool:
        if method_name == "contains" and len(args) == 1:
            return self._membership_may_raise_stop_iteration(args[0], receiver, env)
        return False

    def _apply_iterable_consumption_effects(
        self,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if iterable.type_set.is_top:
            return env.invalidate_value_fields(iterable, preserve_possible=True)
        if iterable.lazy_iterator_effects:
            current = self._apply_lazy_iterator_effects(
                iterable_expr,
                iterable,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            if stop_iteration_only:
                return current
            return self._exhaust_static_iterator_expr(iterable_expr, iterable, current)
        current = env
        for iterable_type in iterable.type_set.members:
            member_iterable = iterable.with_type_set(TypeSet.of(iterable_type), origin="iterable consumption")
            if self._is_builtin_iterable_type(iterable_type):
                if iterable_type.kind == TypeKind.ITER and not stop_iteration_only:
                    current = self._exhaust_static_iterator_expr(iterable_expr, iterable, current)
                continue
            if self._is_ref_like_type(iterable_type):
                inner = self._read_ref_like_value(member_iterable)
                current = self._apply_iterable_consumption_effects(
                    iterable_expr,
                    inner,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            if self._sequence_protocol_element_type_set(member_iterable, iterable_type) is not None:
                index = AbstractValue.of_type("int64", origin="iterable consumption sequence index")
                index_expr = Literal(0)
                if stop_iteration_only:
                    branch = TypeEnv.unreachable()
                    if self._sequence_len_may_raise_stop_iteration(member_iterable, current):
                        branch = branch.join(
                            self._apply_sequence_len_effects(
                                iterable_expr,
                                member_iterable,
                                current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    len_current = self._apply_sequence_len_effects(iterable_expr, member_iterable, current)
                    if self._sequence_getitem_may_raise_stop_iteration(member_iterable, index, len_current):
                        branch = branch.join(
                            self._apply_sequence_getitem_effects(
                                iterable_expr,
                                member_iterable,
                                index_expr,
                                index,
                                len_current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    if branch.reachable:
                        current = branch
                    continue
                current = self._apply_sequence_len_effects(iterable_expr, member_iterable, current)
                current = self._apply_sequence_getitem_effects(
                    iterable_expr,
                    member_iterable,
                    index_expr,
                    index,
                    current,
                )
                continue
            iterator = self._iterator_protocol_iter_value(member_iterable, iterable_type)
            if iterator is None:
                continue
            if stop_iteration_only:
                branch = TypeEnv.unreachable()
                if self._iterator_iter_may_raise_stop_iteration(member_iterable, iterable_type, current):
                    branch = branch.join(
                        self._apply_iterator_iter_effects(
                            iterable_expr,
                            member_iterable,
                            current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                iter_current = self._apply_iterator_iter_effects(iterable_expr, member_iterable, current)
                if self._iterator_next_may_raise_stop_iteration(iterator, iter_current):
                    branch = branch.join(
                        self._apply_iterator_next_effects(
                            iterable_expr,
                            iterator,
                            iter_current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                if branch.reachable:
                    current = branch
                continue
            current = self._apply_iterator_iter_effects(iterable_expr, member_iterable, current)
            current = self._apply_iterator_next_effects(iterable_expr, iterator, current)
        return current

    def _apply_iterable_bool_reduction_effects(
        self,
        name: str,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if iterable.type_set.is_top:
            return env.invalidate_value_fields(iterable, preserve_possible=True)
        if iterable.lazy_iterator_effects:
            return self._apply_lazy_iterator_bool_reduction_effects(
                name,
                iterable_expr,
                iterable,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        static_cursor = self._apply_static_iterator_bool_reduction_cursor_effects(
            name,
            iterable_expr,
            iterable,
            env,
            stop_iteration_only=stop_iteration_only,
        )
        if static_cursor is not None:
            return static_cursor
        static_entries = self._static_iterable_entries(iterable)
        if static_entries is not None:
            return self._apply_static_bool_reduction_entry_effects(
                name,
                static_entries,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        return self._apply_dynamic_iterable_bool_reduction_effects(
            name,
            iterable_expr,
            iterable,
            env,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_dynamic_iterable_bool_reduction_effects(
        self,
        name: str,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        items = self._dynamic_iterable_bool_reduction_items(name, iterable, env)
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            if self._iterable_consumption_may_raise_stop_iteration(iterable, env):
                branch = branch.join(
                    self._apply_iterable_consumption_effects(
                        iterable_expr,
                        iterable,
                        env,
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            consumed = self._apply_iterable_consumption_effects(iterable_expr, iterable, env)
            for index, item in enumerate(items):
                if self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", item, consumed):
                    branch = branch.join(
                        self._apply_bool_like_value_effects(
                            Literal(index),
                            item,
                            consumed,
                            call_site=f"{name}:dynamic-bool-reduction{index}",
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
            return branch if branch.reachable else env
        current = self._apply_iterable_consumption_effects(iterable_expr, iterable, env)
        for index, item in enumerate(items):
            current = self._apply_bool_like_value_effects(
                Literal(index),
                item,
                current,
                call_site=f"{name}:dynamic-bool-reduction{index}",
            )
        return current

    def _dynamic_iterable_bool_reduction_items(
        self,
        name: str,
        iterable: AbstractValue,
        env: TypeEnv,
    ) -> tuple[AbstractValue, ...]:
        if iterable.type_set.is_top:
            return ()
        items: list[AbstractValue] = []
        for iterable_type in iterable.type_set.members:
            member_iterable = iterable.with_type_set(TypeSet.of(iterable_type), origin=f"{name} iterable")
            if self._is_ref_like_type(iterable_type):
                items.extend(self._dynamic_iterable_bool_reduction_items(name, self._read_ref_like_value(member_iterable), env))
                continue
            if self._is_builtin_iterable_type(iterable_type):
                items.append(self._iter_element_value_from_storage(member_iterable, f"{name} item"))
                continue
            index = AbstractValue.of_type("int64", origin=f"{name} sequence index")
            item = self._infer_sequence_getitem(member_iterable, iterable_type, index, env)
            if item is not None:
                items.append(item.with_type_set(item.type_set, origin=f"{name} item"))
                continue
            iterator = self._iterator_protocol_iter_value(member_iterable, iterable_type)
            if iterator is None:
                continue
            for iterator_type in iterator.type_set.members:
                item = self._infer_iterator_next_value(iterator, iterator_type, env)
                if item is not None:
                    items.append(item.with_type_set(item.type_set, origin=f"{name} item"))
        if items:
            return tuple(items)
        try:
            return (self._iter_element_value_from_storage(iterable, f"{name} item"),)
        except TypeFlowError:
            return ()

    def _apply_static_iterator_bool_reduction_cursor_effects(
        self,
        name: str,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None:
        if not self._can_rewrite_static_iterator_cursor(iterator):
            return None
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            if entries is None:
                return None
            prefix_mode = True
        plans = self._lazy_iterator_static_bool_reduction_plans(name, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            if stop_iteration_only:
                stopped = self._apply_bool_like_value_prefix_stop_effects(entries[:count], env)
                branch = branch.join(stopped, max_members=self.max_variant_members)
                continue
            current = self._apply_bool_like_value_sequence_effects(entries[:count], env)
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            updated = (
                self._replace_iter_prefix_value(iterator, remaining)
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=self._values_local_ref_targets(remaining),
                    contained_object_ids=self._values_contained_object_ids(remaining),
                )
            )
            branch = branch.join(
                self._assign_static_iterator_expr(iterator_expr, updated, current),
                max_members=self.max_variant_members,
            )
        return branch if branch.reachable else env

    def _apply_static_bool_reduction_entry_effects(
        self,
        name: str,
        entries: tuple[AbstractValue, ...],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        plans = self._lazy_iterator_static_bool_reduction_plans(name, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, _ in plans:
            current = (
                self._apply_bool_like_value_prefix_stop_effects(entries[:count], env)
                if stop_iteration_only
                else self._apply_bool_like_value_sequence_effects(entries[:count], env)
            )
            branch = branch.join(current, max_members=self.max_variant_members)
        return branch if branch.reachable else env

    def _apply_bool_like_value_sequence_effects(
        self,
        values: tuple[AbstractValue, ...],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for index, value in enumerate(values):
            current = self._apply_bool_like_value_effects(
                Literal(index),
                value,
                current,
                call_site=f"bool-like:item{index}",
            )
        return current

    def _apply_bool_like_value_prefix_stop_effects(
        self,
        values: tuple[AbstractValue, ...],
        env: TypeEnv,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        prefix = env
        for index, value in enumerate(values):
            if self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", value, prefix):
                branch = branch.join(
                    self._apply_bool_like_value_effects(
                        Literal(index),
                        value,
                        prefix,
                        call_site=f"bool-like:item{index}",
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            prefix = self._apply_bool_like_value_effects(
                Literal(index),
                value,
                prefix,
                call_site=f"bool-like:item{index}",
            )
        return branch

    def _apply_lazy_iterator_effects(
        self,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not iterator.lazy_iterator_effects:
            return env
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_static_consumption_effect(
                iterator_expr,
                effect,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            if not branch.reachable:
                branch = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    effect,
                    env,
                    stop_iteration_only=stop_iteration_only,
                )
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env

    def _apply_lazy_iterator_bool_reduction_effects(
        self,
        name: str,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not iterator.lazy_iterator_effects:
            return env
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            prefix_mode = entries is not None
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_static_bool_reduction_effect(
                name,
                iterator_expr,
                iterator,
                effect,
                env,
                entries,
                prefix_mode=prefix_mode,
                stop_iteration_only=stop_iteration_only,
            )
            if not branch.reachable:
                branch = self._apply_lazy_iterator_effects(
                    iterator_expr,
                    iterator,
                    env,
                    stop_iteration_only=stop_iteration_only,
                )
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env

    def _apply_lazy_iterator_static_bool_reduction_effect(
        self,
        name: str,
        iterator_expr: Expr,
        iterator: AbstractValue,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        entries: tuple[AbstractValue, ...] | None,
        *,
        prefix_mode: bool = False,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        batches = self._lazy_iterator_all_arg_group_batches(effect)
        if entries is None or not batches:
            return TypeEnv.unreachable()
        plans = self._lazy_iterator_static_bool_reduction_plans(name, entries, len(batches))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            if stop_iteration_only:
                stopped = self._apply_lazy_iterator_static_prefix_stop_effect(
                    iterator_expr,
                    effect,
                    env,
                    entries,
                    batches[:count],
                    include_exhaustion=include_exhaustion,
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
                continue
            current = env
            for index, batch in enumerate(batches[:count]):
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    batch,
                    next_source=True,
                )
                current = self._apply_bool_like_value_effects(
                    Literal(index),
                    entries[index],
                    current,
                    call_site=f"lazy:{effect.kind}:bool-reduction{index}",
                )
            if include_exhaustion and effect.stop_arg_groups:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    effect.stop_arg_groups,
                    next_source=True,
                )
            if include_exhaustion and prefix_mode and effect.pending_arg_groups:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                current = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    current,
                    next_source=True,
                )
                dynamic_item = AbstractValue.from_type_set(
                    self._iter_element_type_set(iterator),
                    origin=f"{name} dynamic tail item",
                )
                current = self._apply_bool_like_value_effects(
                    Literal(len(entries)),
                    dynamic_item,
                    current,
                    call_site=f"lazy:{effect.kind}:bool-reduction-dynamic",
                )
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            lazy_iterator_effects = self._advance_lazy_iterator_effects_by_count(
                iterator.lazy_iterator_effects,
                consumed,
            )
            if include_exhaustion and prefix_mode:
                lazy_iterator_effects = tuple(
                    self._lazy_iterator_effect_after_pending_groups(lazy_effect)
                    for lazy_effect in lazy_iterator_effects
                )
            updated_iterator = (
                self._replace_iter_prefix_value(
                    iterator,
                    remaining,
                    lazy_iterator_effects=lazy_iterator_effects if prefix_mode or remaining else (),
                )
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=self._values_local_ref_targets(remaining),
                    contained_object_ids=self._values_contained_object_ids(remaining),
                    lazy_iterator_effects=lazy_iterator_effects if remaining else (),
                )
            )
            current = self._assign_static_iterator_expr(iterator_expr, updated_iterator, current)
            branch = branch.join(current, max_members=self.max_variant_members)
        return branch

    def _advance_lazy_iterator_effects_by_count(
        self,
        effects: tuple[LazyIteratorEffect, ...],
        count: int,
    ) -> tuple[LazyIteratorEffect, ...]:
        advanced = effects
        for _ in range(count):
            advanced = self._advance_lazy_iterator_effects(advanced)
        return advanced

    def _apply_lazy_iterator_static_prefix_stop_effect(
        self,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        entries: tuple[AbstractValue, ...],
        batches: tuple[tuple[tuple[AbstractValue, ...], ...], ...],
        *,
        include_exhaustion: bool,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        prefix = env
        for index, batch in enumerate(batches):
            stopped = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                prefix,
                batch,
                next_source=True,
                stop_iteration_only=True,
            )
            if stopped.reachable:
                branch = branch.join(stopped, max_members=self.max_variant_members)
            prefix = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                prefix,
                batch,
                next_source=True,
            )
            if self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", entries[index], prefix):
                stopped = self._apply_bool_like_value_effects(
                    Literal(index),
                    entries[index],
                    prefix,
                    call_site=f"lazy:{effect.kind}:bool-reduction{index}",
                    stop_iteration_only=True,
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
            prefix = self._apply_bool_like_value_effects(
                Literal(index),
                entries[index],
                prefix,
                call_site=f"lazy:{effect.kind}:bool-reduction{index}",
            )
        if include_exhaustion and effect.stop_arg_groups:
            stopped = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                prefix,
                effect.stop_arg_groups,
                next_source=True,
                stop_iteration_only=True,
            )
            if stopped.reachable:
                branch = branch.join(stopped, max_members=self.max_variant_members)
        return branch

    def _lazy_iterator_static_bool_reduction_plans(
        self,
        name: str,
        entries: tuple[AbstractValue, ...],
        batch_count: int,
    ) -> tuple[tuple[int, bool], ...]:
        if batch_count <= 0:
            return ((0, True),)
        plans: list[tuple[int, bool]] = []
        checked = min(len(entries), batch_count)
        for index, entry in enumerate(entries[:checked]):
            truth = self._static_bool_reduction_entry_truth(entry)
            if name == "all":
                if truth is False:
                    return ((index + 1, False),)
                if truth is None:
                    plans.append((index + 1, False))
                continue
            if truth is True:
                return ((index + 1, False),)
            if truth is None:
                plans.append((index + 1, False))
        plans.append((batch_count, True))
        return tuple(dict.fromkeys(plans))

    def _static_bool_reduction_entry_truth(self, entry: AbstractValue) -> bool | None:
        return self._static_bool_like_value_truth(entry)

    def _apply_lazy_iterator_membership_effects(
        self,
        item: AbstractValue,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not iterator.lazy_iterator_effects:
            return env
        if stop_iteration_only:
            current = TypeEnv.unreachable()
            for effect in iterator.lazy_iterator_effects:
                branch = self._apply_lazy_iterator_static_consumption_effect(
                    iterator_expr,
                    effect,
                    env,
                    stop_iteration_only=True,
                )
                if not branch.reachable:
                    branch = self._apply_lazy_iterator_next_effects(
                        iterator_expr,
                        iterator,
                        env,
                        stop_iteration_only=True,
                    )
                current = current.join(branch, max_members=self.max_variant_members)
            return current if current.reachable else env
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            prefix_mode = entries is not None
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_static_membership_effect(
                item,
                iterator_expr,
                iterator,
                effect,
                env,
                entries,
                prefix_mode=prefix_mode,
            )
            if not branch.reachable:
                branch = self._apply_lazy_iterator_next_effects(iterator_expr, iterator, env)
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env

    def _apply_lazy_iterator_static_membership_effect(
        self,
        item: AbstractValue,
        iterator_expr: Expr,
        iterator: AbstractValue,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        entries: tuple[AbstractValue, ...] | None,
        *,
        prefix_mode: bool = False,
    ) -> TypeEnv:
        batches = self._lazy_iterator_all_arg_group_batches(effect)
        if entries is None or not batches:
            return TypeEnv.unreachable()
        plans = self._lazy_iterator_static_membership_consumption_plans(item, entries, len(batches))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            current = env
            for batch in batches[:count]:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    batch,
                    next_source=True,
                )
            if include_exhaustion and effect.stop_arg_groups:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    effect.stop_arg_groups,
                    next_source=True,
                )
            if include_exhaustion and prefix_mode and effect.pending_arg_groups:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                current = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    current,
                    next_source=True,
                )
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            lazy_iterator_effects = self._advance_lazy_iterator_effects_by_count(
                iterator.lazy_iterator_effects,
                consumed,
            )
            if include_exhaustion and prefix_mode:
                lazy_iterator_effects = tuple(
                    self._lazy_iterator_effect_after_pending_groups(lazy_effect)
                    for lazy_effect in lazy_iterator_effects
                )
            updated_iterator = (
                self._replace_iter_prefix_value(
                    iterator,
                    remaining,
                    lazy_iterator_effects=lazy_iterator_effects if prefix_mode or remaining else (),
                )
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=self._values_local_ref_targets(remaining),
                    contained_object_ids=self._values_contained_object_ids(remaining),
                    lazy_iterator_effects=lazy_iterator_effects if remaining else (),
                )
            )
            current = self._assign_static_iterator_expr(iterator_expr, updated_iterator, current)
            branch = branch.join(current, max_members=self.max_variant_members)
        return branch

    def _lazy_iterator_static_membership_consumption_plans(
        self,
        item: AbstractValue,
        entries: tuple[AbstractValue, ...],
        batch_count: int,
    ) -> tuple[tuple[int, bool], ...]:
        if batch_count <= 0:
            return ((0, True),)
        plans: list[tuple[int, bool]] = []
        checked = min(len(entries), batch_count)
        for index, entry in enumerate(entries[:checked]):
            match = self._static_membership_entry_match(item, entry)
            if match is True:
                return ((index + 1, False),)
            if match is None:
                plans.append((index + 1, False))
        plans.append((batch_count, True))
        return tuple(dict.fromkeys(plans))

    def _static_membership_entry_match(self, item: AbstractValue, entry: AbstractValue) -> bool | None:
        if item.const_value is not UNKNOWN_CONST and entry.const_value is not UNKNOWN_CONST:
            return item.const_value == entry.const_value
        if not self._type_sets_may_overlap(item.type_set, entry.type_set):
            return False
        return None

    def _apply_lazy_iterator_static_consumption_effect(
        self,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        batches = self._lazy_iterator_all_arg_group_batches(effect)
        if not batches and not effect.pending_arg_groups and not effect.stop_arg_groups:
            return TypeEnv.unreachable()
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            prefix = env
            for batch in batches:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
            if effect.pending_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail_stopped = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    stop_iteration_only=True,
                )
                if tail_stopped.reachable:
                    branch = branch.join(tail_stopped, max_members=self.max_variant_members)
            if effect.stop_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
            return branch
        current = env
        for batch in batches:
            current = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                current,
                batch,
                next_source=True,
            )
        if effect.pending_arg_groups:
            current = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                current,
                effect.pending_arg_groups,
                next_source=True,
            )
            current = self._apply_lazy_iterator_effect(
                iterator_expr,
                self._lazy_iterator_effect_after_pending_groups(effect),
                current,
            )
        if effect.stop_arg_groups:
            current = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                current,
                effect.stop_arg_groups,
                next_source=True,
            )
        return current

    def _lazy_iterator_all_arg_group_batches(
        self,
        effect: LazyIteratorEffect,
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]:
        if effect.arg_group_batches:
            return effect.arg_group_batches
        if effect.arg_groups:
            return tuple((group,) for group in effect.arg_groups)
        return ()

    def _apply_lazy_iterator_effect(
        self,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        callback_args: tuple[AbstractValue, ...] | None = None,
        next_source: bool = False,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        source_exprs = self._lazy_iterator_source_exprs(effect)
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            prefix = env
            for source_expr, source_value in zip(source_exprs, effect.source_values, strict=True):
                if self._lazy_iterator_source_may_stop(source_value, prefix, next_source=next_source):
                    branch = branch.join(
                        self._apply_lazy_iterator_source_effects(
                            source_expr,
                            source_value,
                            prefix,
                            next_source=next_source,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                prefix = self._apply_lazy_iterator_source_effects(
                    source_expr,
                    source_value,
                    prefix,
                    next_source=next_source,
                )
            if self._lazy_iterator_callback_may_raise_stop_iteration(effect, prefix, callback_args=callback_args):
                branch = branch.join(
                    self._apply_lazy_iterator_callback_effect(
                        iterator_expr,
                        effect,
                        prefix,
                        callback_args=callback_args,
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            return branch
        current = env
        for source_expr, source_value in zip(source_exprs, effect.source_values, strict=True):
            current = self._apply_lazy_iterator_source_effects(
                source_expr,
                source_value,
                current,
                next_source=next_source,
            )
        return self._apply_lazy_iterator_callback_effect(
            iterator_expr,
            effect,
            current,
            callback_args=callback_args,
        )

    def _lazy_iterator_source_may_stop(
        self,
        source_value: AbstractValue,
        env: TypeEnv,
        *,
        next_source: bool,
    ) -> bool:
        if next_source and source_value.lazy_iterator_effects:
            return self._lazy_iterator_next_may_raise_stop_iteration(source_value, env)
        return self._iterable_consumption_may_raise_stop_iteration(source_value, env)

    def _apply_lazy_iterator_source_effects(
        self,
        source_expr: Expr,
        source_value: AbstractValue,
        env: TypeEnv,
        *,
        next_source: bool,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if next_source and source_value.lazy_iterator_effects:
            return self._apply_lazy_iterator_next_effects(
                source_expr,
                source_value,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        return self._apply_iterable_consumption_effects(
            source_expr,
            source_value,
            env,
            stop_iteration_only=stop_iteration_only,
        )

    def _lazy_iterator_source_exprs(self, effect: LazyIteratorEffect) -> tuple[Expr, ...]:
        exprs = list(effect.source_exprs)
        while len(exprs) < len(effect.source_values):
            exprs.append(Literal(0))
        return tuple(expr if isinstance(expr, Expr) else Literal(0) for expr in exprs[: len(effect.source_values)])

    def _apply_lazy_iterator_callback_effect(
        self,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        callback_args: tuple[AbstractValue, ...] | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if effect.kind == "filter_none":
            args = callback_args or effect.args
            if stop_iteration_only:
                return self._apply_bool_like_value_prefix_stop_effects(tuple(args), env)
            return self._apply_bool_like_value_sequence_effects(tuple(args), env)
        return self._apply_invoke_effects(
            effect.callback,
            self._lazy_iterator_callback_arg_exprs(effect),
            list(callback_args or effect.args),
            env,
            call_site=f"lazy:{effect.kind}:{id(iterator_expr)}",
            stop_iteration_only=stop_iteration_only,
        )

    def _lazy_iterator_callback_arg_exprs(self, effect: LazyIteratorEffect) -> tuple[Expr, ...]:
        exprs = list(effect.arg_exprs)
        while len(exprs) < len(effect.args):
            exprs.append(Literal(len(exprs)))
        return tuple(expr if isinstance(expr, Expr) else Literal(index) for index, expr in enumerate(exprs[: len(effect.args)]))

    def _lazy_iterator_effect_may_raise_stop_iteration(
        self,
        effect: LazyIteratorEffect,
        env: TypeEnv | None,
    ) -> bool:
        current = env or TypeEnv()
        for source_expr, source_value in zip(self._lazy_iterator_source_exprs(effect), effect.source_values, strict=True):
            if self._iterable_consumption_may_raise_stop_iteration(source_value, current):
                return True
            current = self._apply_iterable_consumption_effects(source_expr, source_value, current)
        return self._lazy_iterator_callback_may_raise_stop_iteration(effect, current)

    def _lazy_iterator_callback_may_raise_stop_iteration(
        self,
        effect: LazyIteratorEffect,
        env: TypeEnv | None,
        *,
        callback_args: tuple[AbstractValue, ...] | None = None,
    ) -> bool:
        if effect.kind == "filter_none":
            current = env or TypeEnv()
            for value in callback_args or effect.args:
                if self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", value, current):
                    return True
                current = self._apply_bool_like_value_effects(Literal(0), value, current)
            return False
        return self._callable_value_may_raise_stop_iteration(
            effect.callback,
            list(callback_args or effect.args),
            self._lazy_iterator_callback_arg_exprs(effect),
            env,
        )

    def _new_object_constructor_may_raise_stop_iteration(self, expr: NewObject, env: TypeEnv | None) -> bool:
        class_name = self._resolve_import_alias_name(expr.class_name)
        class_def = self._lookup_class_by_name(class_name)
        if class_def is None:
            return False
        methods = self._lookup_methods(class_def, "__init__")
        if not methods:
            return False
        class_name = self._canonical_class_value_name(class_name, class_def)
        class_type_bindings = self._class_type_arg_bindings(class_name, class_def)
        current = env or TypeEnv()
        try:
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            return env is None
        receiver = AbstractValue.of_type(class_name, origin=f"new {class_name}")
        saw_applicable = False
        for init in methods:
            candidate = self._substitute_function_annotations(init, class_type_bindings) if class_type_bindings else init
            ordered = self._complete_call_args(candidate.params[1:], args, kwargs, current)
            ordered_exprs = self._complete_call_exprs(candidate.params[1:], tuple(arg_exprs), kwarg_exprs)
            if ordered is None or ordered_exprs is None:
                continue
            prepared_candidates = self._prepare_method_call_candidates(
                candidate,
                receiver,
                ordered,
                ordered_exprs,
                current,
                class_def=class_def,
            )
            for specialized, _, _ in prepared_candidates:
                saw_applicable = True
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        return env is None and not saw_applicable

    def _function_call_may_raise_stop_iteration(self, lookup_name: str, expr: Call, env: TypeEnv | None) -> bool:
        current = env or TypeEnv()
        try:
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            return env is None
        saw_applicable = False
        for function in self.functions.get(lookup_name, ()):
            ordered = self._complete_call_args(function.params, args, kwargs, current)
            ordered_exprs = self._complete_call_exprs(function.params, tuple(arg_exprs), kwarg_exprs)
            if ordered is None or ordered_exprs is None:
                continue
            for narrowed_args in self._function_call_narrowed_candidates(function, ordered, ordered_exprs, current):
                saw_applicable = True
                specialized = self._specialize_function(function, narrowed_args)
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        return env is None and not saw_applicable

    def _type_object_call_may_raise_stop_iteration(self, expr: Call, env: TypeEnv | None) -> bool:
        current = env or TypeEnv()
        try:
            type_object = self._type_object_call_target(expr.name, current)
            if type_object is None:
                return env is None
            class_names = self._type_object_constructible_class_names(expr.name, type_object)
        except TypeFlowError:
            return env is None
        for class_name in class_names:
            if self._new_object_constructor_may_raise_stop_iteration(
                NewObject(class_name, expr.args, expr.kwargs, expr.kwarg_unpacks),
                env,
            ):
                return True
        return False

    def _conditional_expr_may_raise_stop_iteration(self, expr: ConditionalExpr, env: TypeEnv | None) -> bool:
        if self._condition_may_raise_stop_iteration(expr.condition, env):
            return True
        if env is None:
            return self._expr_may_raise_stop_iteration(expr.true_expr, env) or self._expr_may_raise_stop_iteration(expr.false_expr, env)
        try:
            condition_value, condition_env = self._infer_expr_for_statement(expr.condition, env)
            true_env, false_env = self._refine_condition_after_statement(expr.condition, condition_value, condition_env)
        except TypeFlowError:
            return self._expr_may_raise_stop_iteration(expr.true_expr, env) or self._expr_may_raise_stop_iteration(expr.false_expr, env)
        return (
            (true_env.reachable and self._expr_may_raise_stop_iteration(expr.true_expr, true_env))
            or (false_env.reachable and self._expr_may_raise_stop_iteration(expr.false_expr, false_env))
        )

    def _short_circuit_boolop_may_raise_stop_iteration(self, expr: BinOp, env: TypeEnv | None) -> bool:
        if self._condition_may_raise_stop_iteration(expr.left, env):
            return True
        if env is None:
            return self._expr_may_raise_stop_iteration(expr.right, env)
        try:
            left_value, left_out = self._infer_expr_for_statement(expr.left, env)
            if expr.op == "and":
                right_env, _ = self._refine_condition_after_statement(expr.left, left_value, left_out)
            else:
                _, right_env = self._refine_condition_after_statement(expr.left, left_value, left_out)
        except TypeFlowError:
            return self._expr_may_raise_stop_iteration(expr.right, env)
        return right_env.reachable and self._expr_may_raise_stop_iteration(expr.right, right_env)

    def _binop_may_raise_stop_iteration(self, expr: BinOp, env: TypeEnv | None) -> bool:
        if expr.op in {"is", "is not"}:
            return False
        if env is None:
            return True
        try:
            left, current = self._infer_expr_for_statement(expr.left, env)
            right, current = self._infer_expr_for_statement(expr.right, current)
            left = self._read_cref_value(left, current)
            right = self._read_cref_value(right, current)
        except TypeFlowError:
            return False
        if expr.op in {"in", "not in"}:
            return self._membership_may_raise_stop_iteration(left, right, current)
        if left.type_set.is_top or right.type_set.is_top:
            return False
        return self._operator_overload_may_raise_stop_iteration(expr.op, left, right)

    def _membership_may_raise_stop_iteration(
        self,
        item: AbstractValue,
        container: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        if item.type_set.is_top or container.type_set.is_top:
            return False
        current = env or TypeEnv()
        for container_type in container.type_set.members:
            member_container = container.with_type_set(TypeSet.of(container_type), origin="membership container")
            if member_container.lazy_iterator_effects:
                return any(
                    self._lazy_iterator_effect_may_raise_stop_iteration(effect, current)
                    for effect in member_container.lazy_iterator_effects
                )
            if self._is_builtin_iterable_type(container_type):
                continue
            if self._is_ref_like_type(container_type):
                inner = self._read_ref_like_value(member_container)
                if self._membership_may_raise_stop_iteration(item, inner, current):
                    return True
                continue
            if self._sequence_protocol_element_type_set(member_container, container_type) is not None:
                index = AbstractValue.of_type("int64", origin="membership sequence index")
                return self._sequence_len_may_raise_stop_iteration(member_container, current) or self._sequence_getitem_may_raise_stop_iteration(
                    member_container,
                    index,
                    current,
                )
            iterator = self._iterator_protocol_iter_value(member_container, container_type)
            if iterator is None:
                continue
            if self._iterator_iter_may_raise_stop_iteration(member_container, container_type, current):
                return True
            if self._iterator_next_may_raise_stop_iteration(iterator, current):
                return True
        return False

    def _iterator_iter_may_raise_stop_iteration(
        self,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        env: TypeEnv | None,
    ) -> bool:
        current = env or TypeEnv()
        narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="iterator __iter__ receiver")
        for class_def in self._dispatch_classes_for_type(receiver_type):
            for method in self._lookup_methods(class_def, "__iter__"):
                prepared = self._prepare_method_call(method, narrowed_receiver, [], (), current, class_def=class_def)
                if prepared is None:
                    continue
                specialized, _, _ = prepared
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        return False

    def _unaryop_may_raise_stop_iteration(self, expr: UnaryOp, env: TypeEnv | None) -> bool:
        if expr.op == "not":
            return False
        if env is None:
            return True
        try:
            operand, current = self._infer_expr_for_statement(expr.operand, env)
            operand = self._read_cref_value(operand, current)
        except TypeFlowError:
            return False
        if operand.type_set.is_top:
            return False
        for member in operand.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if expr.op in {"+", "-"} and self._primitive_supports_unary_operator(operand_type, expr.op):
                    continue
                if expr.op == "~" and operand_type in _INTEGER_LIKE_PRIMITIVES:
                    continue
                method_name = _unary_operator_method_name(expr.op)
                if method_name is not None and self._operator_methods_may_raise_stop_iteration(
                    (method_name,),
                    operand.with_type_set(TypeSet.of(operand_type), origin=f"unary {expr.op} receiver"),
                    None,
                ):
                    return True
        return False

    def _operator_overload_may_raise_stop_iteration(
        self,
        op: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> bool:
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        if self._binop_result_type(op, expanded_left_type, expanded_right_type) is not None:
                            continue
                        if self._operator_methods_may_raise_stop_iteration(
                            _operator_method_names(op),
                            left.with_type_set(TypeSet.of(expanded_left_type), origin=f"operator {op} receiver"),
                            right.with_type_set(TypeSet.of(expanded_right_type), origin=f"operator {op} argument"),
                        ):
                            return True
                        if self._operator_methods_may_raise_stop_iteration(
                            _reflected_operator_method_names(op),
                            right.with_type_set(TypeSet.of(expanded_right_type), origin=f"operator {op} reflected receiver"),
                            left.with_type_set(TypeSet.of(expanded_left_type), origin=f"operator {op} reflected argument"),
                        ):
                            return True
        return False

    def _operator_methods_may_raise_stop_iteration(
        self,
        method_names: tuple[str, ...],
        receiver: AbstractValue,
        argument: AbstractValue | None,
    ) -> bool:
        if not method_names:
            return False
        receiver_type = next(iter(receiver.type_set.members), None) if receiver.type_set.is_singleton else None
        if receiver_type is None:
            return False
        args = [receiver] if argument is None else [receiver, argument]
        for class_def in self._dispatch_classes_for_type(receiver_type):
            for method_name in method_names:
                for method in self._lookup_methods(class_def, method_name):
                    narrowed = self._narrow_args_for_params(method, args, allow_owned_to_ref=True)
                    if narrowed is None:
                        continue
                    specialized = self._specialize_function(method, narrowed)
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
        return False

    def _infer_match_pattern_literals_for_statement(self, patterns: Iterable[MatchPattern], env: TypeEnv) -> TypeEnv:
        current = env
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                _, current = self._infer_expr_for_statement(pattern.literal, current)
            if pattern.elements:
                current = self._infer_match_pattern_literals_for_statement(pattern.elements, current)
            if pattern.fields:
                current = self._infer_match_pattern_literals_for_statement(
                    (field_pattern for _, field_pattern in pattern.fields),
                    current,
                )
        return current

    def _match_pattern_literals_may_raise_stop_iteration(self, patterns: Iterable[MatchPattern], env: TypeEnv | None) -> bool:
        if env is None:
            return any(
                self._expr_may_raise_stop_iteration(literal, None)
                for literal in self._match_pattern_literal_exprs(patterns)
            )
        current = env
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                if self._expr_may_raise_stop_iteration(pattern.literal, current):
                    return True
                try:
                    _, current = self._infer_expr_for_statement(pattern.literal, current)
                except TypeFlowError:
                    return True
            if pattern.elements and self._match_pattern_literals_may_raise_stop_iteration(pattern.elements, current):
                return True
            if pattern.fields and self._match_pattern_literals_may_raise_stop_iteration(
                (field_pattern for _, field_pattern in pattern.fields),
                current,
            ):
                return True
        return False

    def _apply_stop_iteration_prefix_effects(self, expr: Expr | Stmt, env: TypeEnv) -> TypeEnv:
        if not env.reachable:
            return env
        try:
            if isinstance(expr, FieldAssign):
                return self._apply_field_assign_stop_iteration_prefix_effects(expr, env)
            if isinstance(expr, IndexAssign):
                return self._apply_index_assign_stop_iteration_prefix_effects(expr, env)
            if isinstance(expr, RefAssign):
                return self._apply_ref_assign_stop_iteration_prefix_effects(expr, env)
            return self._apply_stop_iteration_prefix_effects_inner(expr, env)
        except TypeFlowError:
            return env

    def _apply_condition_stop_iteration_prefix_effects(self, expr: Expr, env: TypeEnv) -> TypeEnv:
        if not env.reachable:
            return env
        try:
            if self._expr_may_raise_stop_iteration(expr, env):
                return self._apply_stop_iteration_prefix_effects_inner(expr, env)
            value, current = self._infer_expr_for_statement(expr, env)
            return self._apply_dunder_backed_builtin_call_effects(
                "bool",
                (expr,),
                [value],
                current,
                call_site=f"condition:{id(expr)}",
                stop_iteration_only=True,
            )
        except TypeFlowError:
            return env

    def _apply_field_assign_stop_iteration_prefix_effects(self, stmt: FieldAssign, env: TypeEnv) -> TypeEnv:
        current = env
        if self._expr_may_raise_stop_iteration(stmt.receiver, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.receiver, current)
        _, current = self._infer_expr_for_statement(stmt.receiver, current)
        if self._expr_may_raise_stop_iteration(stmt.value, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.value, current)
        _, current = self._infer_expr_for_statement(stmt.value, current)
        return current

    def _apply_index_assign_stop_iteration_prefix_effects(self, stmt: IndexAssign, env: TypeEnv) -> TypeEnv:
        current = env
        if self._expr_may_raise_stop_iteration(stmt.receiver, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.receiver, current)
        receiver, current = self._infer_expr_for_statement(stmt.receiver, current)
        if self._expr_may_raise_stop_iteration(stmt.index, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.index, current)
        index, current = self._infer_expr_for_statement(stmt.index, current)
        if self._expr_may_raise_stop_iteration(stmt.value, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.value, current)
        value, current = self._infer_expr_for_statement(stmt.value, current)
        return self._apply_sequence_setitem_stop_iteration_prefix_effects(
            stmt.receiver,
            receiver,
            stmt.index,
            index,
            stmt.value,
            value,
            current,
        )

    def _apply_ref_assign_stop_iteration_prefix_effects(self, stmt: RefAssign, env: TypeEnv) -> TypeEnv:
        current = env
        if self._expr_may_raise_stop_iteration(stmt.ref, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.ref, current)
        _, current = self._infer_expr_for_statement(stmt.ref, current)
        if self._expr_may_raise_stop_iteration(stmt.value, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.value, current)
        _, current = self._infer_expr_for_statement(stmt.value, current)
        return current

    def _apply_stop_iteration_prefix_effects_inner(self, expr: Expr, env: TypeEnv) -> TypeEnv:
        if isinstance(expr, Call):
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(arg_expr, current)
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(kwarg_expr, current)
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = _kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(unpack_value, current)
                expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            return self._apply_call_effects_named(
                expr.name,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                call_site=f"call:{id(expr)}",
                stop_iteration_only=True,
            )
        if isinstance(expr, MethodCall):
            current = env
            if self._expr_may_raise_stop_iteration(expr.receiver, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.receiver, current)
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(arg_expr, current)
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(kwarg_expr, current)
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = _kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(unpack_value, current)
                expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            call_receiver = self._method_call_surface_receiver(receiver, current, expr.method_name)
            return self._apply_method_call_effects_named(
                expr,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                [call_receiver, *args],
                tuple(kwargs),
                current,
                call_site=f"method:{id(expr)}",
                stop_iteration_only=True,
            )
        if isinstance(expr, Invoke):
            current = env
            if self._expr_may_raise_stop_iteration(expr.callable_expr, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.callable_expr, current)
            callable_value, current = self._infer_expr_for_statement(expr.callable_expr, current)
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(arg_expr, current)
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(kwarg_expr, current)
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = _kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(unpack_value, current)
                expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            return self._apply_invoke_effects(
                callable_value,
                tuple(arg_exprs),
                args,
                current,
                tuple(kwargs),
                tuple(kwarg_exprs),
                call_site=f"invoke:{id(expr)}",
                stop_iteration_only=True,
            )
        if isinstance(expr, NewObject):
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(arg_expr, current)
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(kwarg_expr, current)
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = _kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(unpack_value, current)
                expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            value = self._infer_new_object_with_values(expr, args, tuple(kwargs), current, tuple(arg_exprs), tuple(kwarg_exprs))
            return self._apply_constructor_effects(
                expr,
                value,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                stop_iteration_only=True,
            )
        if isinstance(expr, PlacementNew):
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(arg_expr, current)
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(kwarg_expr, current)
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = _kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(unpack_value, current)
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
            current = self._apply_constructor_effects(
                new_expr,
                value,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                stop_iteration_only=True,
            )
            if self._expr_may_raise_stop_iteration(expr.placement, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.placement, current)
            _, current, _, _ = self._infer_placement_target_for_statement(expr.placement, current)
            return current
        if isinstance(expr, ConditionalExpr):
            if self._condition_may_raise_stop_iteration(expr.condition, env):
                return self._apply_condition_stop_iteration_prefix_effects(expr.condition, env)
            condition_value, condition_env = self._infer_expr_for_statement(expr.condition, env)
            true_env, false_env = self._refine_condition_after_statement(expr.condition, condition_value, condition_env)
            result = TypeEnv.unreachable()
            if true_env.reachable and self._expr_may_raise_stop_iteration(expr.true_expr, true_env):
                result = result.join(self._apply_stop_iteration_prefix_effects_inner(expr.true_expr, true_env), max_members=self.max_variant_members)
            if false_env.reachable and self._expr_may_raise_stop_iteration(expr.false_expr, false_env):
                result = result.join(self._apply_stop_iteration_prefix_effects_inner(expr.false_expr, false_env), max_members=self.max_variant_members)
            return result if result.reachable else env
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            if self._condition_may_raise_stop_iteration(expr.left, env):
                return self._apply_condition_stop_iteration_prefix_effects(expr.left, env)
            left_value, left_out = self._infer_expr_for_statement(expr.left, env)
            if expr.op == "and":
                right_env, _ = self._refine_condition_after_statement(expr.left, left_value, left_out)
            else:
                _, right_env = self._refine_condition_after_statement(expr.left, left_value, left_out)
            if right_env.reachable and self._expr_may_raise_stop_iteration(expr.right, right_env):
                return self._apply_stop_iteration_prefix_effects_inner(expr.right, right_env)
            return env
        if isinstance(expr, BinOp):
            current = env
            if self._expr_may_raise_stop_iteration(expr.left, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.left, current)
            left, current = self._infer_expr_for_statement(expr.left, current)
            if self._expr_may_raise_stop_iteration(expr.right, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.right, current)
            right, current = self._infer_expr_for_statement(expr.right, current)
            left = self._read_cref_value(left, current)
            right = self._read_cref_value(right, current)
            if expr.op in {"in", "not in"}:
                right = self._read_ref_like_value(right, current)
            return self._apply_binop_effects(
                expr.op,
                expr.left,
                left,
                expr.right,
                right,
                current,
                call_site=f"binop:{id(expr)}",
                stop_iteration_only=True,
            )
        if isinstance(expr, UnaryOp):
            current = env
            if self._expr_may_raise_stop_iteration(expr.operand, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.operand, current)
            operand, current = self._infer_expr_for_statement(expr.operand, current)
            operand = self._read_cref_value(operand, current)
            return self._apply_unaryop_effects(
                expr.op,
                expr.operand,
                operand,
                current,
                call_site=f"unaryop:{id(expr)}",
                stop_iteration_only=True,
            )
        if isinstance(expr, IndexAccess):
            current = env
            if self._expr_may_raise_stop_iteration(expr.receiver, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.receiver, current)
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
            if self._expr_may_raise_stop_iteration(expr.index, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.index, current)
            index, current = self._infer_expr_for_statement(expr.index, current)
            return self._apply_sequence_getitem_effects(
                expr.receiver,
                receiver,
                expr.index,
                index,
                current,
                stop_iteration_only=True,
            )
        subexprs: tuple[Expr, ...] = ()
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral, ArrayLiteral)):
            subexprs = expr.elements
        elif isinstance(expr, DictLiteral):
            subexprs = tuple(part for entry in expr.entries for part in entry)
        elif isinstance(expr, FieldAccess):
            subexprs = (expr.receiver,)
        elif isinstance(expr, SliceExpr):
            subexprs = tuple(part for part in (expr.start, expr.stop, expr.step) if part is not None)
        elif isinstance(expr, RefOf):
            subexprs = (expr.target,)
        elif isinstance(expr, Deref):
            subexprs = (expr.ref,)
        elif isinstance(expr, (TypeOf, HasAttr, IsInstance, TypeIs)):
            subexprs = (expr.expr,)
        elif isinstance(expr, TuplePatternMatch):
            subexprs = (expr.subject, *self._match_pattern_literal_exprs(expr.elements))
        elif isinstance(expr, ClassPatternMatch):
            subexprs = (expr.subject, *self._match_pattern_literal_exprs((expr.pattern,)))
        elif isinstance(expr, LiteralPatternMatch):
            subexprs = (expr.subject, expr.literal)
        elif isinstance(expr, (StarArg, KwStarArg)):
            subexprs = (expr.value,)
        elif isinstance(expr, Move):
            subexprs = (expr.target,)
        elif isinstance(expr, VariantCons):
            subexprs = (expr.value,)
        elif isinstance(expr, UnsafeCast):
            subexprs = (expr.value,)
        elif isinstance(expr, PlacementArray):
            subexprs = (expr.array, expr.placement)
        current = env
        for subexpr in subexprs:
            if self._expr_may_raise_stop_iteration(subexpr, current):
                return self._apply_stop_iteration_prefix_effects_inner(subexpr, current)
            _, current = self._infer_expr_for_statement(subexpr, current)
        return current

    def _method_call_may_raise_stop_iteration(self, expr: MethodCall, env: TypeEnv | None = None) -> bool:
        current = env or TypeEnv()
        try:
            receiver_value, current = self._infer_expr_for_statement(expr.receiver, current)
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            if env is None:
                return True
            return False
        if receiver_value.type_set.is_top:
            return env is None
        if self._is_type_object_value(receiver_value):
            return self._type_object_method_call_may_raise_stop_iteration(
                receiver_value,
                expr.method_name,
                args,
                kwargs,
                tuple(arg_exprs),
                kwarg_exprs,
                current,
                env,
            )
        try:
            builtin_args = self._normalize_builtin_method_kwargs(expr.method_name, receiver_value, args, kwargs)
            if builtin_args is not None:
                builtin = self._infer_builtin_method(expr.method_name, receiver_value, builtin_args, expr)
                if builtin is not None:
                    builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                        expr.method_name,
                        receiver_value,
                        tuple(arg_exprs),
                        kwarg_exprs,
                    )
                    if self._builtin_readonly_method_may_raise_stop_iteration(
                        expr.method_name,
                        receiver_value,
                        builtin_args,
                        current,
                    ):
                        return True
                    return self._builtin_method_iterable_consumption_may_raise_stop_iteration(
                        expr.method_name,
                        receiver_value,
                        builtin_args,
                        current,
                        tuple(builtin_arg_exprs) if builtin_arg_exprs is not None else tuple(arg_exprs),
                    )
        except TypeFlowError:
            return env is None
        saw_applicable = False
        for typ in receiver_value.type_set.members:
            member_receiver = receiver_value.with_type_set(TypeSet.of(typ), origin=f"builtin method dispatch {typ}")
            try:
                member_builtin_args = self._normalize_builtin_method_kwargs(expr.method_name, member_receiver, args, kwargs)
                if member_builtin_args is not None:
                    member_builtin = self._infer_builtin_method(expr.method_name, member_receiver, member_builtin_args, expr)
                    if member_builtin is not None:
                        saw_applicable = True
                        member_builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                            expr.method_name,
                            member_receiver,
                            tuple(arg_exprs),
                            kwarg_exprs,
                        )
                        if self._builtin_readonly_method_may_raise_stop_iteration(
                            expr.method_name,
                            member_receiver,
                            member_builtin_args,
                            current,
                        ):
                            return True
                        if self._builtin_method_iterable_consumption_may_raise_stop_iteration(
                            expr.method_name,
                            member_receiver,
                            member_builtin_args,
                            current,
                            tuple(member_builtin_arg_exprs) if member_builtin_arg_exprs is not None else tuple(arg_exprs),
                        ):
                            return True
                        continue
            except TypeFlowError:
                pass
            for class_def in self._dispatch_classes_for_type(typ):
                for method_owner, methods in self._lookup_method_layers(class_def, expr.method_name):
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, typ, method_owner)
                        if not self._method_expects_receiver(method):
                            ordered = self._complete_call_args(method.params, args, kwargs, current)
                            ordered_exprs = self._complete_call_exprs(method.params, tuple(arg_exprs), kwarg_exprs)
                            if ordered is None or ordered_exprs is None:
                                continue
                            for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, current):
                                saw_applicable = True
                                specialized = self._specialize_function(method, narrowed_args)
                                if self._function_may_raise_stop_iteration(specialized):
                                    return True
                            continue
                        ordered = self._complete_call_args(method.params[1:], args, kwargs, current)
                        ordered_exprs = self._complete_call_exprs(method.params[1:], tuple(arg_exprs), kwarg_exprs)
                        if ordered is None or ordered_exprs is None:
                            continue
                        dispatch_receiver = receiver_value.with_type_set(TypeSet.of(typ), origin=f"method dispatch {typ}")
                        if self._is_interface_type(typ):
                            dispatch_receiver = receiver_value.with_type_set(TypeSet.of(class_def.name), origin=f"interface dispatch {typ}")
                        prepared_candidates = self._prepare_method_call_candidates(
                            method,
                            dispatch_receiver,
                            ordered,
                            ordered_exprs,
                            current,
                            class_def=method_owner,
                        )
                        for specialized, _, _ in prepared_candidates:
                            saw_applicable = True
                            if self._function_may_raise_stop_iteration(specialized):
                                return True
        return env is None and not saw_applicable

    def _type_object_method_call_may_raise_stop_iteration(
        self,
        receiver_value: AbstractValue,
        method_name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        current: TypeEnv,
        original_env: TypeEnv | None,
    ) -> bool:
        try:
            builtin_args = self._normalize_builtin_method_kwargs(method_name, receiver_value, args, kwargs)
            if builtin_args is not None:
                builtin = self._infer_builtin_method(method_name, receiver_value, builtin_args)
                if builtin is not None:
                    builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                        method_name,
                        receiver_value,
                        positional_exprs,
                        kwarg_exprs,
                    )
                    return self._builtin_method_iterable_consumption_may_raise_stop_iteration(
                        method_name,
                        receiver_value,
                        builtin_args,
                        current,
                        tuple(builtin_arg_exprs) if builtin_arg_exprs is not None else positional_exprs,
                    )
        except TypeFlowError:
            return original_env is None
        saw_applicable = False
        for typ in self._type_object_value_members(receiver_value):
            if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
                continue
            target = typ.args[0]
            for class_def in self._type_object_dispatch_classes_for_target(target):
                for method_owner, methods in self._lookup_method_layers(class_def, method_name):
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, target, method_owner)
                        if self._method_expects_receiver(method):
                            continue
                        ordered = self._complete_call_args(method.params, args, kwargs, current)
                        ordered_exprs = self._complete_call_exprs(method.params, positional_exprs, kwarg_exprs)
                        if ordered is None or ordered_exprs is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, current):
                            saw_applicable = True
                            specialized = self._specialize_function(method, narrowed_args)
                            if self._function_may_raise_stop_iteration(specialized):
                                return True
        return original_env is None and not saw_applicable

    def _invoke_may_raise_stop_iteration(self, expr: Invoke, env: TypeEnv | None = None) -> bool:
        current = env or TypeEnv()
        try:
            callable_value, current = self._infer_expr_for_statement(expr.callable_expr, current)
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            if env is None:
                return True
            return False
        if callable_value.type_set.is_top:
            return True
        return self._callable_value_may_raise_stop_iteration(
            callable_value,
            args,
            tuple(arg_exprs),
            current,
            kwargs=kwargs,
            kwarg_exprs=kwarg_exprs,
            original_env=env,
        )

    def _callable_value_may_raise_stop_iteration(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        env: TypeEnv | None,
        *,
        kwargs: tuple[tuple[str, AbstractValue], ...] = (),
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        original_env: TypeEnv | None = None,
    ) -> bool:
        current = env or TypeEnv()
        if callable_value.type_set.is_top:
            return True
        if self._is_type_object_value(callable_value):
            return self._type_object_value_call_may_raise_stop_iteration(
                callable_value,
                args,
                arg_exprs,
                kwargs,
                kwarg_exprs,
                current,
                original_env,
            )
        saw_applicable = False
        if callable_value.callable_ids:
            for callable_id in sorted(callable_value.callable_ids):
                lambda_def = self._lambda_defs.get(callable_id)
                if lambda_def is None:
                    return True
                function, _ = lambda_def
                ordered = self._complete_call_args(function.params, args, kwargs, current)
                ordered_exprs = self._complete_call_exprs(function.params, tuple(arg_exprs), kwarg_exprs)
                if ordered is None or ordered_exprs is None:
                    continue
                narrowed_args = self._narrow_or_bind_args_for_params(function, ordered, ordered_exprs, current)
                if narrowed_args is None:
                    continue
                saw_applicable = True
                specialized = self._specialize_function(function, narrowed_args)
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        for typ in self._callable_signature_members(callable_value):
            if kwargs:
                continue
            prepared = self._prepare_callable_storage_args(typ, args, tuple(arg_exprs), current)
            if prepared is None:
                continue
            saw_applicable = True
            if self._callable_effects(typ).raises_stop_iteration:
                return True
        return original_env is None and not saw_applicable

    def _type_object_value_call_may_raise_stop_iteration(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
        original_env: TypeEnv | None,
    ) -> bool:
        try:
            class_names = self._type_object_constructible_class_names(
                self._type_object_value_name(callable_value),
                callable_value,
            )
        except TypeFlowError:
            return original_env is None
        saw_applicable = False
        for class_name in class_names:
            class_def = self._lookup_class_by_name(class_name)
            if class_def is None:
                continue
            methods = self._lookup_methods(class_def, "__init__")
            if not methods:
                saw_applicable = True
                continue
            canonical_name = self._canonical_class_value_name(class_name, class_def)
            receiver = AbstractValue.of_type(canonical_name, origin=f"new {canonical_name}")
            class_type_bindings = self._class_type_arg_bindings(canonical_name, class_def)
            for init in methods:
                candidate = self._substitute_function_annotations(init, class_type_bindings) if class_type_bindings else init
                ordered = self._complete_call_args(candidate.params[1:], args, kwargs, env)
                ordered_exprs = self._complete_call_exprs(candidate.params[1:], arg_exprs, kwarg_exprs)
                if ordered is None or ordered_exprs is None:
                    continue
                prepared_candidates = self._prepare_method_call_candidates(
                    candidate,
                    receiver,
                    ordered,
                    ordered_exprs,
                    env,
                    class_def=class_def,
                )
                for specialized, _, _ in prepared_candidates:
                    saw_applicable = True
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
        return original_env is None and not saw_applicable

    def _function_may_raise_stop_iteration(self, function: FunctionDef) -> bool:
        if function.declared_effects is not None and function.declared_effects.raises_stop_iteration:
            return True
        function_id = id(function)
        if function_id in self._stop_iteration_effect_stack:
            return False
        self._stop_iteration_effect_stack.add(function_id)
        try:
            return self._stmts_contain_stop_iteration_raise(function.body)
        finally:
            self._stop_iteration_effect_stack.remove(function_id)

    def _stmts_contain_stop_iteration_raise(self, statements: Iterable[Stmt]) -> bool:
        for stmt in statements:
            if isinstance(stmt, Raise) and stmt.value is not None and self._is_stop_iteration_expr(stmt.value):
                return True
            if isinstance(stmt, IndexAssign) and self._index_assign_may_raise_stop_iteration(stmt, None):
                return True
            for expr in self._stmt_stop_iteration_effect_exprs(stmt):
                if self._expr_may_raise_stop_iteration(expr, TypeEnv()):
                    return True
            if isinstance(stmt, If):
                if self._stmts_contain_stop_iteration_raise(stmt.then_body) or self._stmts_contain_stop_iteration_raise(stmt.else_body):
                    return True
            elif isinstance(stmt, While):
                if self._stmts_contain_stop_iteration_raise(stmt.body):
                    return True
            elif isinstance(stmt, For):
                if self._stmts_contain_stop_iteration_raise(stmt.body):
                    return True
            elif isinstance(stmt, Try):
                if (
                    self._stmts_contain_stop_iteration_raise(stmt.try_body)
                    or any(self._stmts_contain_stop_iteration_raise(handler.body) for handler in stmt.handlers)
                    or self._stmts_contain_stop_iteration_raise(stmt.finally_body)
                ):
                    return True
            elif isinstance(stmt, Match):
                if any(self._stmts_contain_stop_iteration_raise(case.body) for case in stmt.cases):
                    return True
        return False

    def _stmt_stop_iteration_effect_exprs(self, stmt: Stmt) -> tuple[Expr, ...]:
        if isinstance(stmt, VarDecl):
            return (stmt.initializer,) if stmt.initializer is not None else ()
        if isinstance(stmt, Assign):
            return (stmt.value,)
        if isinstance(stmt, TupleAssign):
            return (stmt.value,)
        if isinstance(stmt, FieldAssign):
            return (stmt.receiver, stmt.value)
        if isinstance(stmt, IndexAssign):
            return (stmt.receiver, stmt.index, stmt.value)
        if isinstance(stmt, RefAssign):
            return (stmt.ref, stmt.value)
        if isinstance(stmt, Del):
            return (stmt.target,)
        if isinstance(stmt, Escape):
            return (stmt.value,)
        if isinstance(stmt, ExprStmt):
            return (stmt.expr,)
        if isinstance(stmt, Return):
            return (stmt.value,) if stmt.value is not None else ()
        if isinstance(stmt, Raise):
            return (stmt.value,) if stmt.value is not None else ()
        if isinstance(stmt, If):
            return (stmt.condition,)
        if isinstance(stmt, While):
            return (stmt.condition,)
        if isinstance(stmt, For):
            return (stmt.iterable,)
        if isinstance(stmt, Match):
            exprs: list[Expr] = [stmt.subject]
            for case in stmt.cases:
                if case.literal is not None:
                    exprs.append(case.literal)
                if case.tuple_pattern is not None:
                    exprs.extend(self._match_pattern_literal_exprs(case.tuple_pattern))
                if case.class_pattern is not None:
                    exprs.extend(self._match_pattern_literal_exprs((case.class_pattern,)))
                if case.guard is not None:
                    exprs.append(case.guard)
            return tuple(exprs)
        return ()

    def _match_pattern_literal_exprs(self, patterns: Iterable[MatchPattern]) -> tuple[Expr, ...]:
        exprs: list[Expr] = []
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                exprs.append(pattern.literal)
            if pattern.elements:
                exprs.extend(self._match_pattern_literal_exprs(pattern.elements))
            if pattern.fields:
                exprs.extend(self._match_pattern_literal_exprs(field_pattern for _, field_pattern in pattern.fields))
        return tuple(exprs)

    def _is_stop_iteration_expr(self, expr: Expr) -> bool:
        if isinstance(expr, Name):
            return expr.name == "StopIteration"
        if isinstance(expr, Call):
            return expr.name == "StopIteration" and not expr.args and not expr.kwargs and not expr.kwarg_unpacks
        return False
