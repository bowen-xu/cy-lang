"""TypeFlow StopIteration carrier and edge responsibilities."""

from __future__ import annotations

__all__ = ["StopIterationCarriers"]

from collections.abc import Callable
from typing import Protocol, cast

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    kwstar_value,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import (
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Deref,
    DictLiteral,
    Expr,
    FieldAccess,
    FieldAssign,
    HasAttr,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    KwStarArg,
    ListLiteral,
    Literal,
    LiteralPatternMatch,
    MethodCall,
    Move,
    NewObject,
    PlacementArray,
    PlacementNew,
    RefAssign,
    RefOf,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
    TupleLiteral,
    TuplePatternMatch,
    TypeIs,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)
from typeflow.types import TypeKey


class _StopIterationCarriersHost(Protocol):
    """StopIteration carrier 分析所需的最小宿主协作契约。"""

    _summaries: dict[FunctionKey, FunctionSummary]
    _apply_condition_stop_iteration_prefix_effects: Callable[..., TypeEnv]
    _apply_stop_iteration_prefix_effects: Callable[..., TypeEnv]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _dunder_backed_builtin_value_may_raise_stop_iteration: Callable[..., bool]
    _dunder_backed_builtin_call_may_raise_stop_iteration: Callable[..., bool]
    _print_call_may_raise_stop_iteration: Callable[..., bool]
    _builtin_iterable_consumption_call_may_raise_stop_iteration: Callable[..., bool]
    _resolve_function_lookup: Callable[[str], str | None]
    _function_call_may_raise_stop_iteration: Callable[..., bool]
    _type_object_call_may_raise_stop_iteration: Callable[..., bool]
    _method_call_may_raise_stop_iteration: Callable[..., bool]
    _invoke_may_raise_stop_iteration: Callable[..., bool]
    _new_object_constructor_may_raise_stop_iteration: Callable[..., bool]
    _conditional_expr_may_raise_stop_iteration: Callable[..., bool]
    _short_circuit_boolop_may_raise_stop_iteration: Callable[..., bool]
    _binop_may_raise_stop_iteration: Callable[..., bool]
    _unaryop_may_raise_stop_iteration: Callable[..., bool]
    _match_pattern_literals_may_raise_stop_iteration: Callable[..., bool]
    _sequence_getitem_may_raise_stop_iteration: Callable[..., bool]
    _sequence_setitem_may_raise_stop_iteration: Callable[..., bool]
    _infer_call_parts_for_statement: Callable[
        ...,
        tuple[
            list[AbstractValue],
            tuple[Expr, ...],
            tuple[tuple[str, AbstractValue], ...],
            tuple[tuple[str, Expr], ...],
            TypeEnv,
        ],
    ]
    _normalize_builtin_call_kwargs: Callable[..., list[AbstractValue] | None]
    _read_ref_like_value: Callable[..., AbstractValue]
    _supports_len: Callable[[TypeKey], bool]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _prepare_method_call: Callable[
        ...,
        tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None,
    ]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _arg_storage_signature: Callable[[list[AbstractValue]], tuple[str, ...]]
    _solve_method_summary: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _iterator_next_may_raise_stop_iteration: Callable[..., bool]

    _stop_iteration_carrier_may_raise_stop_iteration: Callable[..., bool]
    _stop_iteration_edge_may_raise_stop_iteration: Callable[..., bool]
    _apply_stop_iteration_edge_prefix_effects: Callable[..., TypeEnv]
    _condition_may_raise_stop_iteration: Callable[..., bool]
    _expr_may_raise_stop_iteration: Callable[..., bool]
    _index_access_may_raise_stop_iteration: Callable[..., bool]
    _index_assign_may_raise_stop_iteration: Callable[..., bool]
    _field_assign_may_raise_stop_iteration: Callable[..., bool]
    _ref_assign_may_raise_stop_iteration: Callable[..., bool]
    _len_call_may_raise_stop_iteration: Callable[..., bool]
    _sequence_len_may_raise_stop_iteration: Callable[..., bool]
    _apply_sequence_len_effects: Callable[..., TypeEnv]
    _next_call_may_raise_stop_iteration: Callable[..., bool]


class StopIterationCarriers:
    """判断 carrier、condition、assignment 和 edge 的 StopIteration 风险。"""

    def _stop_iteration_carrier_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        carrier: Expr | Stmt,
        env: TypeEnv | None = None,
    ) -> bool:
        field_assign_may_raise_stop_iteration = self._field_assign_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        index_assign_may_raise_stop_iteration = self._index_assign_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        ref_assign_may_raise_stop_iteration = self._ref_assign_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        expr_may_raise_stop_iteration = self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if isinstance(carrier, FieldAssign):
            return field_assign_may_raise_stop_iteration(carrier, env)
        if isinstance(carrier, IndexAssign):
            return index_assign_may_raise_stop_iteration(carrier, env)
        if isinstance(carrier, RefAssign):
            return ref_assign_may_raise_stop_iteration(carrier, env)
        return expr_may_raise_stop_iteration(cast(Expr, carrier), env)

    def _stop_iteration_edge_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        carrier: Expr | Stmt,
        env: TypeEnv,
        *,
        condition: bool,
    ) -> bool:
        condition_may_raise_stop_iteration = self._condition_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        stop_iteration_carrier_may_raise_stop_iteration = self._stop_iteration_carrier_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if condition and isinstance(carrier, Expr):
            return condition_may_raise_stop_iteration(carrier, env)
        return stop_iteration_carrier_may_raise_stop_iteration(carrier, env)

    def _apply_stop_iteration_edge_prefix_effects(
        self: _StopIterationCarriersHost,
        carrier: Expr | Stmt,
        env: TypeEnv,
        *,
        condition: bool,
    ) -> TypeEnv:
        apply_condition_stop_iteration_prefix_effects = self._apply_condition_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_stop_iteration_prefix_effects = self._apply_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if condition and isinstance(carrier, Expr):
            return apply_condition_stop_iteration_prefix_effects(carrier, env)
        return apply_stop_iteration_prefix_effects(carrier, env)

    def _condition_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        expr: Expr,
        env: TypeEnv | None = None,
    ) -> bool:
        expr_may_raise_stop_iteration = self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        dunder_backed_builtin_value_may_raise_stop_iteration = self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if expr_may_raise_stop_iteration(expr, env):
            return True
        if env is None:
            return not isinstance(expr, (BoolLiteral, Literal))
        try:
            value, current = infer_expr_for_statement(expr, env)
        except TypeFlowError:
            return False
        return dunder_backed_builtin_value_may_raise_stop_iteration("bool", value, current)

    def _expr_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        expr: Expr,
        env: TypeEnv | None = None,
    ) -> bool:
        expr_may_raise_stop_iteration = self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        len_call_may_raise_stop_iteration = self._len_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        next_call_may_raise_stop_iteration = self._next_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        dunder_backed_builtin_call_may_raise_stop_iteration = self._dunder_backed_builtin_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        print_call_may_raise_stop_iteration = self._print_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        builtin_iterable_consumption_call_may_raise_stop_iteration = self._builtin_iterable_consumption_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        resolve_function_lookup = self._resolve_function_lookup  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        function_call_may_raise_stop_iteration = self._function_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        type_object_call_may_raise_stop_iteration = self._type_object_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        method_call_may_raise_stop_iteration = self._method_call_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        invoke_may_raise_stop_iteration = self._invoke_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        new_object_constructor_may_raise_stop_iteration = self._new_object_constructor_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        conditional_expr_may_raise_stop_iteration = self._conditional_expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        short_circuit_boolop_may_raise_stop_iteration = self._short_circuit_boolop_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        binop_may_raise_stop_iteration = self._binop_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        unaryop_may_raise_stop_iteration = self._unaryop_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        match_pattern_literals_may_raise_stop_iteration = self._match_pattern_literals_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        index_access_may_raise_stop_iteration = self._index_access_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if isinstance(expr, Call):
            if any(expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(
                expr_may_raise_stop_iteration(kwstar_value(value), env)
                for value in expr.kwarg_unpacks
            ):
                return True
            if len_call_may_raise_stop_iteration(expr, env):
                return True
            if next_call_may_raise_stop_iteration(expr, env):
                return True
            if dunder_backed_builtin_call_may_raise_stop_iteration(expr, env):
                return True
            if print_call_may_raise_stop_iteration(expr, env):
                return True
            if builtin_iterable_consumption_call_may_raise_stop_iteration(expr, env):
                return True
            lookup_name = resolve_function_lookup(expr.name)
            if lookup_name is not None:
                return function_call_may_raise_stop_iteration(lookup_name, expr, env)
            return type_object_call_may_raise_stop_iteration(expr, env)
        if isinstance(expr, MethodCall):
            return (
                expr_may_raise_stop_iteration(expr.receiver, env)
                or any(expr_may_raise_stop_iteration(arg, env) for arg in expr.args)
                or any(expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs)
                or any(
                    expr_may_raise_stop_iteration(kwstar_value(value), env)
                    for value in expr.kwarg_unpacks
                )
                or method_call_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, Invoke):
            return (
                expr_may_raise_stop_iteration(expr.callable_expr, env)
                or any(expr_may_raise_stop_iteration(arg, env) for arg in expr.args)
                or any(expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs)
                or any(
                    expr_may_raise_stop_iteration(kwstar_value(value), env)
                    for value in expr.kwarg_unpacks
                )
                or invoke_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, NewObject):
            if any(expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(
                expr_may_raise_stop_iteration(kwstar_value(value), env)
                for value in expr.kwarg_unpacks
            ):
                return True
            return new_object_constructor_may_raise_stop_iteration(expr, env)
        if isinstance(expr, PlacementNew):
            if any(expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(
                expr_may_raise_stop_iteration(kwstar_value(value), env)
                for value in expr.kwarg_unpacks
            ):
                return True
            if new_object_constructor_may_raise_stop_iteration(
                NewObject(expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks),
                env,
            ):
                return True
            return expr_may_raise_stop_iteration(expr.placement, env)
        if isinstance(expr, PlacementArray):
            return expr_may_raise_stop_iteration(
                expr.array, env
            ) or expr_may_raise_stop_iteration(expr.placement, env)
        if isinstance(expr, ConditionalExpr):
            return conditional_expr_may_raise_stop_iteration(expr, env)
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                return short_circuit_boolop_may_raise_stop_iteration(expr, env)
            return (
                expr_may_raise_stop_iteration(expr.left, env)
                or expr_may_raise_stop_iteration(expr.right, env)
                or binop_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, UnaryOp):
            return expr_may_raise_stop_iteration(
                expr.operand, env
            ) or unaryop_may_raise_stop_iteration(expr, env)
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral)):
            return any(
                expr_may_raise_stop_iteration(element, env) for element in expr.elements
            )
        if isinstance(expr, ArrayLiteral):
            return any(
                expr_may_raise_stop_iteration(element, env) for element in expr.elements
            )
        if isinstance(expr, DictLiteral):
            return any(
                expr_may_raise_stop_iteration(key, env)
                or expr_may_raise_stop_iteration(value, env)
                for key, value in expr.entries
            )
        if isinstance(expr, FieldAccess):
            return expr_may_raise_stop_iteration(expr.receiver, env)
        if isinstance(expr, IndexAccess):
            return (
                expr_may_raise_stop_iteration(expr.receiver, env)
                or expr_may_raise_stop_iteration(expr.index, env)
                or index_access_may_raise_stop_iteration(expr, env)
            )
        if isinstance(expr, SliceExpr):
            return any(
                part is not None and expr_may_raise_stop_iteration(part, env)
                for part in (expr.start, expr.stop, expr.step)
            )
        if isinstance(expr, RefOf):
            return expr_may_raise_stop_iteration(expr.target, env)
        if isinstance(expr, Deref):
            return expr_may_raise_stop_iteration(expr.ref, env)
        if isinstance(expr, (TypeOf, HasAttr, IsInstance, TypeIs)):
            return expr_may_raise_stop_iteration(expr.expr, env)
        if isinstance(expr, TuplePatternMatch):
            if expr_may_raise_stop_iteration(expr.subject, env):
                return True
            if env is None:
                return match_pattern_literals_may_raise_stop_iteration(expr.elements, None)
            try:
                _, current = infer_expr_for_statement(expr.subject, env)
            except TypeFlowError:
                return True
            return match_pattern_literals_may_raise_stop_iteration(expr.elements, current)
        if isinstance(expr, ClassPatternMatch):
            if expr_may_raise_stop_iteration(expr.subject, env):
                return True
            if env is None:
                return match_pattern_literals_may_raise_stop_iteration((expr.pattern,), None)
            try:
                _, current = infer_expr_for_statement(expr.subject, env)
            except TypeFlowError:
                return True
            return match_pattern_literals_may_raise_stop_iteration((expr.pattern,), current)
        if isinstance(expr, LiteralPatternMatch):
            return expr_may_raise_stop_iteration(
                expr.subject, env
            ) or expr_may_raise_stop_iteration(expr.literal, env)
        if isinstance(expr, StarArg):
            return expr_may_raise_stop_iteration(expr.value, env)
        if isinstance(expr, KwStarArg):
            return expr_may_raise_stop_iteration(expr.value, env)
        if isinstance(expr, Move):
            return expr_may_raise_stop_iteration(expr.target, env)
        if isinstance(expr, VariantCons):
            return expr_may_raise_stop_iteration(expr.value, env)
        if isinstance(expr, UnsafeCast):
            return expr_may_raise_stop_iteration(expr.value, env)
        return False

    def _index_access_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        expr: IndexAccess,
        env: TypeEnv | None,
    ) -> bool:
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        sequence_getitem_may_raise_stop_iteration = self._sequence_getitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        current = env or TypeEnv()
        try:
            receiver, current = infer_expr_for_statement(expr.receiver, current)
            index, current = infer_expr_for_statement(expr.index, current)
        except TypeFlowError:
            return env is None
        return sequence_getitem_may_raise_stop_iteration(receiver, index, current)

    def _index_assign_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        stmt: IndexAssign,
        env: TypeEnv | None,
    ) -> bool:
        expr_may_raise_stop_iteration = self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        sequence_setitem_may_raise_stop_iteration = self._sequence_setitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        current = env or TypeEnv()
        if expr_may_raise_stop_iteration(stmt.receiver, current):
            return True
        try:
            receiver, current = infer_expr_for_statement(stmt.receiver, current)
        except TypeFlowError:
            return env is None
        if expr_may_raise_stop_iteration(stmt.index, current):
            return True
        try:
            index, current = infer_expr_for_statement(stmt.index, current)
        except TypeFlowError:
            return env is None
        if expr_may_raise_stop_iteration(stmt.value, current):
            return True
        try:
            value, current = infer_expr_for_statement(stmt.value, current)
        except TypeFlowError:
            return env is None
        return sequence_setitem_may_raise_stop_iteration(receiver, index, value, current)

    def _field_assign_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        stmt: FieldAssign,
        env: TypeEnv | None,
    ) -> bool:
        expr_may_raise_stop_iteration = self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        current = env or TypeEnv()
        if expr_may_raise_stop_iteration(stmt.receiver, current):
            return True
        try:
            _, current = infer_expr_for_statement(stmt.receiver, current)
        except TypeFlowError:
            return env is None
        return expr_may_raise_stop_iteration(stmt.value, current)

    def _ref_assign_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        stmt: RefAssign,
        env: TypeEnv | None,
    ) -> bool:
        expr_may_raise_stop_iteration = self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        current = env or TypeEnv()
        if expr_may_raise_stop_iteration(stmt.ref, current):
            return True
        try:
            _, current = infer_expr_for_statement(stmt.ref, current)
        except TypeFlowError:
            return env is None
        return expr_may_raise_stop_iteration(stmt.value, current)

    def _len_call_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        expr: Call,
        env: TypeEnv | None,
    ) -> bool:
        infer_call_parts_for_statement = self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        normalize_builtin_call_kwargs = self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        sequence_len_may_raise_stop_iteration = self._sequence_len_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        read_ref_like_value = self._read_ref_like_value  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if expr.name != "len":
            return False
        current = env or TypeEnv()
        try:
            args, _, kwargs, _, current = infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = normalize_builtin_call_kwargs("len", args, kwargs) if kwargs else args
        except TypeFlowError:
            return env is None
        if ordered is None or len(ordered) != 1:
            return False
        return sequence_len_may_raise_stop_iteration(
            read_ref_like_value(ordered[0], current), current
        )

    def _sequence_len_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        value: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        supports_len = self._supports_len  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        dispatch_classes_for_type = self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        lookup_methods = self._lookup_methods  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        prepare_method_call = self._prepare_method_call  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        function_may_raise_stop_iteration = self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if value.type_set.is_top:
            return True
        current = env or TypeEnv()
        saw_applicable = False
        for typ in value.type_set.members:
            if supports_len(typ):
                saw_applicable = True
                continue
            receiver_value = value.with_type_set(
                TypeSet.of(typ), origin="sequence __len__ receiver"
            )
            for class_def in dispatch_classes_for_type(typ):
                for method in lookup_methods(class_def, "__len__"):
                    prepared = prepare_method_call(
                        method, receiver_value, [], (), current, class_def=class_def
                    )
                    if prepared is None:
                        continue
                    specialized, _, _ = prepared
                    saw_applicable = True
                    if function_may_raise_stop_iteration(specialized):
                        return True
        return env is None and not saw_applicable

    def _apply_sequence_len_effects(
        self: _StopIterationCarriersHost,
        receiver_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        supports_len = self._supports_len  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        dispatch_classes_for_type = self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        lookup_methods = self._lookup_methods  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        prepare_method_call = self._prepare_method_call  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        function_may_raise_stop_iteration = self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        arg_storage_signature = self._arg_storage_signature  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        solve_method_summary = self._solve_method_summary  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_summary_effects = self._apply_summary_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        summaries = self._summaries  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if value.type_set.is_top:
            return env.invalidate_value_fields(value, preserve_possible=True)
        current = env
        for typ in value.type_set.members:
            if supports_len(typ):
                continue
            receiver_value = value.with_type_set(
                TypeSet.of(typ), origin="sequence __len__ receiver"
            )
            for class_def in dispatch_classes_for_type(typ):
                for method in lookup_methods(class_def, "__len__"):
                    prepared = prepare_method_call(
                        method, receiver_value, [], (), current, class_def=class_def
                    )
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, _ = prepared
                    if stop_iteration_only and not function_may_raise_stop_iteration(
                        specialized
                    ):
                        continue
                    call_args = [narrowed_receiver]
                    key = FunctionKey(
                        name=f"{class_def.name}.{specialized.name}",
                        arg_storage_types=arg_storage_signature(call_args),
                        module=specialized.module,
                        param_signature=tuple(param.annotation for param in specialized.params),
                    )
                    summary = summaries.get(key)
                    if summary is None:
                        _ = solve_method_summary(class_def, specialized, narrowed_receiver, [])
                        summary = summaries.get(key)
                    if summary is not None:
                        current = apply_summary_effects(
                            summary,
                            (receiver_expr,),
                            call_args,
                            current,
                            materialization_site=f"len:{id(receiver_expr)}",
                        )
        return current

    def _next_call_may_raise_stop_iteration(
        self: _StopIterationCarriersHost,
        expr: Call,
        env: TypeEnv | None,
    ) -> bool:
        infer_call_parts_for_statement = self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        normalize_builtin_call_kwargs = self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iterator_next_may_raise_stop_iteration = self._iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if expr.name != "next":
            return False
        current = env or TypeEnv()
        try:
            args, _, kwargs, _, current = infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = normalize_builtin_call_kwargs("next", args, kwargs) if kwargs else args
        except TypeFlowError:
            return True
        if ordered is None or len(ordered) != 1:
            return False
        return iterator_next_may_raise_stop_iteration(ordered[0], current)
