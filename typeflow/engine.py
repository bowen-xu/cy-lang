"""Abstract execution engine for the experimental typeflow domain."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from typing import Iterable

from typeflow.cfg import CFGBuilder, ControlFlowGraph, ExceptionRoute
from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
    TypeSet,
    UNKNOWN_CONST,
    literal_type,
)
from typeflow.functions import EffectSet, FunctionDef, FunctionKey, FunctionParam, FunctionSummary, ModuleDef, SummaryStatus
from typeflow.policy import TypeFlowPolicy, VariantPolicy
from typeflow.types import TypeAliasResolver, TypeKey, parse_type
from typeflow.types import TypeKind, type_members_from_storage_type
from typeflow.validation import ValidationIssue, validate_lowering_ready
from typeflow.model import (
    Assign,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Del,
    DictLiteral,
    Escape,
    ExceptionBind,
    ExceptHandler,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    ForIterBinding,
    GlobalDecl,
    HasAttr,
    If,
    IsInstance,
    IndexAccess,
    IndexAssign,
    Invoke,
    KwStarArg,
    LambdaExpr,
    Literal,
    LiteralPatternMatch,
    ListLiteral,
    MatchBind,
    MatchUnbind,
    MethodCall,
    MatchPattern,
    Move,
    Match,
    Name,
    NewObject,
    MatchNonExhaustive,
    Deref,
    NonlocalDecl,
    Raise,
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
    Try,
    TypeIs,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    For,
    While,
)


class TypeFlowError(Exception):
    pass


_INTEGER_PRIMITIVES = frozenset(parse_type(name) for name in (
    "int8",
    "int16",
    "int32",
    "int64",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
))
_FLOAT_PRIMITIVES = frozenset(parse_type(name) for name in ("float32", "float64"))
_DYNAMIC_KWARGS_NAME = "**dynamic"


@dataclass
class TypeFlowResult:
    env: TypeEnv
    return_value: AbstractValue = field(default_factory=AbstractValue.bottom)
    diagnostics: list[str] = field(default_factory=list)

    @property
    def return_type(self) -> str | None:
        if self.return_value.type_set.is_bottom:
            return None
        return self.return_value.type_set.to_storage_type()

    def lowering_issues(self) -> tuple[ValidationIssue, ...]:
        return validate_lowering_ready(self.env, self.return_value)

    def validate_for_lowering(self) -> None:
        issues = self.lowering_issues()
        if issues:
            details = "; ".join(f"{issue.subject}: {issue.message}" for issue in issues)
            raise TypeFlowError(f"typeflow result is not ready for lowering: {details}")


@dataclass
class _BlockResult:
    env: TypeEnv
    returns: AbstractValue = field(default_factory=AbstractValue.bottom)
    effect_env: TypeEnv = field(default_factory=TypeEnv.unreachable)

    def join(self, other: "_BlockResult", *, max_members: int) -> "_BlockResult":
        return _BlockResult(
            env=self.env.join(other.env, max_members=max_members),
            returns=self.returns.join(other.returns, max_members=max_members),
            effect_env=self.effect_env.join(other.effect_env, max_members=max_members),
        )


@dataclass
class _EffectContext:
    param_indices: dict[str, int]
    effects: EffectSet = field(default_factory=EffectSet.empty)

    def record_mutation(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params | {index},
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_escape(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params | {index},
                consumes_params=self.effects.consumes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_consume(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params | {index},
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_stop_iteration(self) -> None:
        self.effects = EffectSet(
            mutates_params=self.effects.mutates_params,
            escapes_params=self.effects.escapes_params,
            consumes_params=self.effects.consumes_params,
            raises_stop_iteration=True,
        )


class TypeFlowEngine:
    """Run flow-sensitive abstract type execution over the prototype model."""

    def __init__(
        self,
        *,
        functions: Iterable[FunctionDef] = (),
        modules: Iterable[ModuleDef] = (),
        classes: Iterable[ClassDef] = (),
        interfaces: Iterable[InterfaceDef] = (),
        type_aliases: dict[str, str] | None = None,
        policy: TypeFlowPolicy | None = None,
        max_variant_members: int = 8,
        max_loop_iterations: int = 32,
        max_summary_iterations: int = 32,
    ):
        self.policy = policy or TypeFlowPolicy.research()
        self.max_variant_members = self.policy.max_variant_members if policy else max_variant_members
        self.max_loop_iterations = self.policy.max_loop_iterations if policy else max_loop_iterations
        self.max_summary_iterations = max_summary_iterations
        self.classes = {class_def.name: class_def for class_def in classes}
        self.interfaces = {interface.name: interface for interface in interfaces}
        self.type_resolver = TypeAliasResolver(type_aliases)
        self._validate_type_aliases()
        self.modules = {module.name: module for module in modules}
        self.current_module: str | None = None
        self._module_envs: dict[str, TypeEnv] = {}
        self._initializing_module_globals = False
        self.functions: dict[str, list[FunctionDef]] = {}
        self._summaries: dict[FunctionKey, FunctionSummary] = {}
        self._active_summaries: set[FunctionKey] = set()
        self._allocation_sites: dict[int, str] = {}
        self._next_allocation_site = 0
        self._container_sites: dict[int, str] = {}
        self._next_container_site = 0
        self._lambda_sites: dict[int, str] = {}
        self._lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]] = {}
        self._lambda_captures: dict[str, frozenset[str]] = {}
        self._next_lambda_site = 0
        self._effect_stack: list[_EffectContext] = []
        self.diagnostics: list[str] = []
        for class_def in self.classes.values():
            for method in class_def.methods:
                self._register_function(f"{class_def.name}.{method.name}", method)
        for function in functions:
            self._register_function(self._function_lookup_name(function), function)
        for module in modules:
            for function in module.functions:
                module_function = function if function.module == module.name else replace(function, module=module.name)
                self._register_function(self._function_lookup_name(module_function), module_function)
        self._validate_class_inheritance()
        self._validate_interface_inheritance()
        self._validate_interface_implementations()

    def analyze(
        self,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        self.diagnostics = []
        result = self._analyze_block(statements, initial_env or TypeEnv())
        final = TypeFlowResult(
            env=result.env,
            return_value=result.returns,
            diagnostics=list(self.diagnostics),
        )
        self._apply_policy(final)
        self._apply_lowering_validation(final)
        final.diagnostics = list(self.diagnostics)
        return final

    def analyze_module(
        self,
        module_name: str,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        if module_name not in self.modules:
            raise TypeFlowError(f"unknown module '{module_name}'")
        previous_module = self.current_module
        self.current_module = module_name
        try:
            module_env = self._initialize_module(module_name)
            env = module_env.overlay(initial_env) if initial_env else module_env
            return self.analyze_cfg(statements, initial_env=env)
        finally:
            self.current_module = previous_module

    def analyze_cfg(
        self,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """Analyze statements through explicit CFG and incremental worklist propagation."""

        self.diagnostics = []
        cfg = self._build_cfg(statements)
        result = self._analyze_cfg(cfg, initial_env or TypeEnv())
        final = TypeFlowResult(
            env=result.env,
            return_value=result.returns,
            diagnostics=list(self.diagnostics),
        )
        self._apply_policy(final)
        self._apply_lowering_validation(final)
        final.diagnostics = list(self.diagnostics)
        return final

    def _build_cfg(self, statements: list[Stmt]) -> ControlFlowGraph:
        return CFGBuilder(
            self._expr_may_raise_stop_iteration,
            self._select_exception_route,
        ).build(statements)

    def _select_exception_route(self, value: Expr | None, handlers: tuple[ExceptHandler, ...]) -> ExceptionRoute:
        raised_types = self._static_exception_types(value)
        if raised_types is None:
            return self._conservative_exception_route(handlers)

        indices: list[int] = []
        may_unhandled = False
        for raised_type in raised_types:
            match = self._first_matching_exception_handler(raised_type, handlers)
            if match is None:
                may_unhandled = True
                continue
            if match not in indices:
                indices.append(match)
        return ExceptionRoute(tuple(indices), may_unhandled=may_unhandled)

    def _conservative_exception_route(self, handlers: tuple[ExceptHandler, ...]) -> ExceptionRoute:
        candidates: list[int] = []
        for index, handler in enumerate(handlers):
            candidates.append(index)
            if handler.type_name is None:
                return ExceptionRoute(tuple(candidates), may_unhandled=False)
        return ExceptionRoute(tuple(candidates), may_unhandled=True)

    def _first_matching_exception_handler(self, raised_type: TypeKey, handlers: tuple[ExceptHandler, ...]) -> int | None:
        for index, handler in enumerate(handlers):
            if handler.type_name is None:
                return index
            for expected in self._annotation_members(handler.type_name):
                if self._type_assignable_to(raised_type, expected):
                    return index
        return None

    def _static_exception_types(self, value: Expr | None) -> tuple[TypeKey, ...] | None:
        if value is None:
            return None
        if self._is_stop_iteration_expr(value):
            return (parse_type("StopIteration"),)
        if isinstance(value, NewObject):
            return tuple(self._annotation_members(value.class_name))
        if isinstance(value, Call) and value.name in self.classes and not value.args and not value.kwargs and not value.kwarg_unpacks:
            return tuple(self._annotation_members(value.name))
        if isinstance(value, UnsafeCast):
            return tuple(self._annotation_members(value.target_type))
        return None

    def _initialize_module(self, module_name: str, stack: tuple[str, ...] = ()) -> TypeEnv:
        cached = self._module_envs.get(module_name)
        if cached is not None:
            return cached
        if module_name in stack:
            cycle = " -> ".join((*stack, module_name))
            raise TypeFlowError(f"cyclic module initialization: {cycle}")
        module = self.modules.get(module_name)
        if module is None:
            raise TypeFlowError(f"unknown module '{module_name}'")
        env = TypeEnv()
        for imported in module.imports:
            imported_env = self._initialize_module(imported, (*stack, module_name))
            env = env.overlay(imported_env)
        previous_module = self.current_module
        previous_initializing = self._initializing_module_globals
        self.current_module = module_name
        self._initializing_module_globals = True
        try:
            result = self._analyze_cfg(self._build_cfg(list(module.globals)), env)
        finally:
            self.current_module = previous_module
            self._initializing_module_globals = previous_initializing
        self._module_envs[module_name] = result.env
        return result.env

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
        if isinstance(expr, Literal):
            return AbstractValue.of_type(literal_type(expr.value), const_value=expr.value, origin=str(expr))
        if isinstance(expr, NewObject):
            args = self._infer_call_args(expr.args, env)
            kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
            kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
            return self._infer_new_object_with_values(expr, args, kwargs, env)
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
                raise TypeFlowError(f"name '{expr.name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {expr.name} has already been deleted")
            if binding.moved:
                raise TypeFlowError(f"binding '{expr.name}' has been moved")
            return binding.value
        if isinstance(expr, Move):
            raise TypeFlowError("move expression requires statement context")
        if isinstance(expr, TypeOf):
            return self._infer_type_of(expr, env)
        if isinstance(expr, TypeLiteral):
            resolved = self._resolve_annotation(expr.type_name)
            return AbstractValue.of_type(f"type[{resolved}]", const_value=resolved, origin=f"type literal {resolved}")
        if isinstance(expr, VariantCons):
            return self._infer_variant_cons(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, UnsafeCast):
            return self._infer_unsafe_cast(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, TypeIs):
            _ = self.infer_expr(expr.expr, env)
            return AbstractValue.of_type("bool", origin=f"type is {expr.type_name}")
        if isinstance(expr, HasAttr):
            return self._infer_has_attr(expr, env)
        if isinstance(expr, IsInstance):
            _ = self.infer_expr(expr.expr, env)
            return AbstractValue.of_type("bool", origin=f"isinstance({expr.type_name})")
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                return self._infer_short_circuit_boolop(expr, env)
            left = self.infer_expr(expr.left, env)
            right = self.infer_expr(expr.right, env)
            left = self._read_cref_value(left, env)
            right = self._read_cref_value(right, env)
            if expr.op in {"in", "not in"}:
                right = self._read_ref_like_value(right, env)
            return self._infer_binop(expr.op, left, right)
        if isinstance(expr, UnaryOp):
            operand = self.infer_expr(expr.operand, env)
            operand = self._read_cref_value(operand, env)
            return self._infer_unaryop(expr.op, operand)
        if isinstance(expr, ConditionalExpr):
            return self._infer_conditional_expr(expr, env)
        if isinstance(expr, Call):
            args = self._infer_call_args(expr.args, env)
            kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
            kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
            return self._infer_call_named(expr.name, args, kwargs, env)
        raise TypeFlowError(f"unsupported expression: {expr!r}")

    def _infer_expr_for_statement(self, expr: Expr, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        if isinstance(expr, ConditionalExpr):
            return self._infer_conditional_expr_for_statement(expr, env)
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            return self._infer_short_circuit_boolop_for_statement(expr, env)
        if isinstance(expr, Call):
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
                arg, current = self._infer_expr_for_statement(kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, kwarg_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            value = self._infer_call_named(expr.name, args, tuple(kwargs), current)
            return value, self._apply_call_effects_named(expr.name, tuple(arg_exprs), tuple(kwarg_exprs), args, tuple(kwargs), current)
        if isinstance(expr, MethodCall):
            current = env
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                arg, current = self._infer_expr_for_statement(kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, kwarg_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            if receiver.type_set.is_top:
                value = AbstractValue.unknown(origin=f"method {expr.method_name}")
            elif kwargs:
                call_receiver = self._method_call_surface_receiver(receiver, current, expr.method_name)
                value = self._infer_method_call_named(
                    expr,
                    call_receiver,
                    args,
                    tuple(kwargs),
                    current,
                    readonly_receiver=self._has_cref_receiver(receiver),
                )
            else:
                call_receiver = self._method_call_surface_receiver(receiver, current, expr.method_name)
                value = self._infer_method_call_with_values(
                    expr,
                    call_receiver,
                    args,
                    current,
                    readonly_receiver=self._has_cref_receiver(receiver),
                )
            return value, self._apply_method_call_effects_named(expr, tuple(arg_exprs), tuple(kwarg_exprs), [call_receiver, *args], tuple(kwargs), current)
        if isinstance(expr, Invoke):
            current = env
            callable_value, current = self._infer_expr_for_statement(expr.callable_expr, current)
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                arg, current = self._infer_expr_for_statement(arg_expr, current)
                args.append(arg)
                arg_exprs.append(arg_expr)
            value = self._infer_invoke_with_values(callable_value, args)
            return value, self._apply_invoke_effects(callable_value, tuple(arg_exprs), args, current)
        if isinstance(expr, Move):
            return self._infer_move_for_statement(expr, env)
        if isinstance(expr, NewObject):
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
                arg, current = self._infer_expr_for_statement(kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, kwarg_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                expanded, expanded_exprs, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            value = self._infer_new_object_with_values(expr, args, tuple(kwargs), current)
            current = self._apply_constructor_effects(expr, value, tuple(arg_exprs), tuple(kwarg_exprs), args, tuple(kwargs), current)
            return value, current
        if isinstance(expr, ListLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._list_literal_from_values(expr, element_values), current
        if isinstance(expr, ArrayLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._array_literal_from_values(expr, tuple(element_values)), current
        if isinstance(expr, SetLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._set_literal_from_values(expr, element_values), current
        if isinstance(expr, TupleLiteral):
            current = env
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            return self._tuple_literal_from_values(element_values), current
        if isinstance(expr, DictLiteral):
            current = env
            entries: list[tuple[AbstractValue, AbstractValue]] = []
            for key_expr, value_expr in expr.entries:
                key_value, current = self._infer_expr_for_statement(key_expr, current)
                item_value, current = self._infer_expr_for_statement(value_expr, current)
                entries.append((key_value, item_value))
            return self._dict_literal_from_values(expr, entries), current
        if isinstance(expr, BinOp):
            left, current = self._infer_expr_for_statement(expr.left, env)
            right, current = self._infer_expr_for_statement(expr.right, current)
            left = self._read_cref_value(left, current)
            right = self._read_cref_value(right, current)
            if expr.op in {"in", "not in"}:
                right = self._read_ref_like_value(right, current)
            return self._infer_binop(expr.op, left, right), current
        if isinstance(expr, UnaryOp):
            operand, current = self._infer_expr_for_statement(expr.operand, env)
            operand = self._read_cref_value(operand, current)
            return self._infer_unaryop(expr.op, operand), current
        if isinstance(expr, FieldAccess):
            receiver, current = self._infer_expr_for_statement(expr.receiver, env)
            return self._field_access_with_value(expr, receiver, current), current
        if isinstance(expr, IndexAccess):
            receiver, current = self._infer_expr_for_statement(expr.receiver, env)
            index, current = self._infer_expr_for_statement(expr.index, current)
            return self._index_access_with_values(expr, receiver, index), current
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
        if isinstance(expr, TypeOf):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._type_of_value(value, current), current
        if isinstance(expr, TypeIs):
            _, current = self._infer_expr_for_statement(expr.expr, env)
            return AbstractValue.of_type("bool", origin=f"type is {expr.type_name}"), current
        if isinstance(expr, VariantCons):
            value, current = self._infer_expr_for_statement(expr.value, env)
            return self._infer_variant_cons(expr, value), current
        if isinstance(expr, UnsafeCast):
            value, current = self._infer_expr_for_statement(expr.value, env)
            return self._infer_unsafe_cast(expr, value), current
        if isinstance(expr, IsInstance):
            _, current = self._infer_expr_for_statement(expr.expr, env)
            return AbstractValue.of_type("bool", origin=f"isinstance({expr.type_name})"), current
        if isinstance(expr, HasAttr):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._has_attr_value(value, expr.attr_name), current
        if isinstance(expr, LiteralPatternMatch):
            subject, current = self._infer_expr_for_statement(expr.subject, env)
            literal, current = self._infer_expr_for_statement(expr.literal, current)
            return self._literal_pattern_match_value(subject, literal), current
        if isinstance(expr, TuplePatternMatch):
            value, current = self._infer_expr_for_statement(expr.subject, env)
            return self._tuple_pattern_match_value(value, expr.elements), current
        if isinstance(expr, ClassPatternMatch):
            value, current = self._infer_expr_for_statement(expr.subject, env)
            return self._class_pattern_match_value(expr.subject, value, expr.pattern, current), current
        value = self.infer_expr(expr, env)
        return value, env

    def _infer_call_args(self, arg_exprs: tuple[Expr, ...], env: TypeEnv) -> list[AbstractValue]:
        args: list[AbstractValue] = []
        for arg_expr in arg_exprs:
            if isinstance(arg_expr, StarArg):
                args.extend(self._expand_star_arg(self.infer_expr(arg_expr.value, env)))
            else:
                args.append(self.infer_expr(arg_expr, env))
        return args

    def _infer_call_arg_for_statement(self, arg_expr: Expr, env: TypeEnv) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        if isinstance(arg_expr, StarArg):
            value, env = self._infer_expr_for_statement(arg_expr.value, env)
            expanded = self._expand_star_arg(value)
            return expanded, [arg_expr.value] * len(expanded), env
        value, env = self._infer_expr_for_statement(arg_expr, env)
        return [value], [arg_expr], env

    def _expand_star_arg(self, value: AbstractValue) -> list[AbstractValue]:
        if value.type_set.is_top:
            raise TypeFlowError("dynamic *args requires a statically known tuple type")
        tuple_members = tuple(member for member in value.type_set.members if member.kind == TypeKind.TUPLE)
        if len(tuple_members) != len(value.type_set.members):
            raise TypeFlowError(f"*args expects tuple value, got {value.type_set.to_storage_type()}")
        arities = {len(member.args) for member in tuple_members}
        if len(arities) != 1:
            raise TypeFlowError("*args tuple arity must be statically known")
        arity = next(iter(arities), 0)
        args = [TypeSet.bottom() for _ in range(arity)]
        for member in tuple_members:
            for index, element_type in enumerate(member.args):
                args[index] = args[index].join(TypeSet.of(element_type), max_members=self.max_variant_members)
        return [AbstractValue.from_type_set(arg_set, origin="*args") for arg_set in args]

    def _infer_kwarg_unpacks(self, kwarg_unpacks: tuple[Expr, ...], env: TypeEnv) -> tuple[tuple[str, AbstractValue], ...]:
        kwargs: list[tuple[str, AbstractValue]] = []
        for kwarg_unpack in kwarg_unpacks:
            kwargs.extend(self._expand_kwstar_arg(self.infer_expr(_kwstar_value(kwarg_unpack), env)))
        return tuple(kwargs)

    def _infer_kwarg_unpack_for_statement(
        self,
        kwarg_unpack: Expr,
        env: TypeEnv,
    ) -> tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]:
        source_expr = _kwstar_value(kwarg_unpack)
        value, env = self._infer_expr_for_statement(source_expr, env)
        expanded = self._expand_kwstar_arg(value)
        return expanded, [(name, source_expr) for name, _ in expanded], env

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
                or not isinstance(item[0], str)
                or not isinstance(item[1], AbstractValue)
            ):
                raise TypeFlowError("dynamic **kwargs requires a statically known string-key dict literal")
            name, arg = item
            if name in seen:
                raise TypeFlowError(f"duplicate **kwargs key '{name}'")
            seen.add(name)
            kwargs.append((name, arg))
        return kwargs

    def _dynamic_kwstar_value(self, value: AbstractValue) -> AbstractValue:
        result = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind != TypeKind.DICT or len(member.args) != 2 or member.args[0] != parse_type("str"):
                raise TypeFlowError("dynamic **kwargs requires dict[str, T] or a statically known string-key dict literal")
            result = result.join(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[1])),
                max_members=self.max_variant_members,
            )
        return AbstractValue.from_type_set(result, origin="dynamic **kwargs")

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

    def _analyze_block(self, statements: list[Stmt], env: TypeEnv) -> _BlockResult:
        current = env
        returns = AbstractValue.bottom()
        effect_env = TypeEnv.unreachable()
        for stmt in statements:
            if not current.reachable:
                break
            if isinstance(stmt, Return):
                if stmt.value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, current = self._infer_expr_for_statement(stmt.value, current)
                returns = returns.join(value, max_members=self.max_variant_members)
                effect_env = effect_env.join(current, max_members=self.max_variant_members)
                current = TypeEnv.unreachable()
                break
            stmt_result = self._transfer_stmt(stmt, current)
            current = stmt_result.env
            returns = returns.join(stmt_result.returns, max_members=self.max_variant_members)
            effect_env = effect_env.join(stmt_result.effect_env, max_members=self.max_variant_members)
        if current.reachable:
            effect_env = effect_env.join(current, max_members=self.max_variant_members)
        return _BlockResult(env=current, returns=returns, effect_env=effect_env)

    def _transfer_stmt(self, stmt: Stmt, env: TypeEnv) -> _BlockResult:
        if isinstance(stmt, VarDecl):
            return _BlockResult(self._declare(stmt, env))
        if isinstance(stmt, Assign):
            return _BlockResult(self._assign(stmt.name, stmt.value, env))
        if isinstance(stmt, TupleAssign):
            return _BlockResult(self._assign_tuple(stmt, env))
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
                env = self._transfer_linear_stmt(stmt, env)
                if not env.reachable:
                    break

            if block.returns:
                if block.return_value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, env = self._infer_expr_for_statement(block.return_value, env)
                return_values[block_id] = return_values[block_id].join(
                    value,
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
                out_new = self._widen_env(out_new)
                self.diagnostics.append(f"CFG block {block_id} reached widening limit")

            if out_new == out_envs[block_id]:
                continue
            out_envs[block_id] = out_new

            for edge in cfg.successors(block_id):
                edge_env = self._transfer_edge(edge.condition, edge.truthy, out_new)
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
        return _BlockResult(env=in_envs[cfg.exit], returns=returns, effect_env=effect_env)

    def _transfer_edge(self, condition: Expr | None, truthy: bool | None, env: TypeEnv) -> TypeEnv:
        if condition is None:
            return env
        true_env, false_env = self._refine_condition_for_statement(condition, env)
        return true_env if truthy is True else false_env

    def _declare(self, stmt: VarDecl, env: TypeEnv) -> TypeEnv:
        if stmt.initializer is None:
            value = AbstractValue.bottom()
            annotation = self._resolve_annotation(stmt.annotation)
            binding = BindingFact(
                name=stmt.name,
                declared_type=annotation,
                storage_type=annotation,
                value=value,
                initialized=False,
                scope="global" if self._initializing_module_globals else "local",
            )
            return env.with_binding(binding)
        value, env = self._infer_expr_for_statement(stmt.initializer, env)
        annotation = self._resolve_annotation(stmt.annotation)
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

    def _bind_exception(self, stmt: ExceptionBind, env: TypeEnv) -> TypeEnv:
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
        value, env = self._infer_expr_for_statement(expr, env)
        return self._assign_value_to_name(name, value, env, storage_hint=self._explicit_expr_storage_type(expr, value))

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
        value, current = self._infer_expr_for_statement(stmt.value, env)
        element_values = self._tuple_assignment_values(value, len(stmt.targets))
        for target, element_value in zip(stmt.targets, element_values, strict=True):
            current = self._assign_value_to_target(target, element_value, current)
        return current

    def _tuple_assignment_values(self, value: AbstractValue, arity: int) -> tuple[AbstractValue, ...]:
        if value.type_set.is_top:
            return tuple(AbstractValue.unknown(origin="tuple destructure") for _ in range(arity))
        element_sets = self._tuple_target_element_sets(value.type_set, arity, context="assignment")
        values: list[AbstractValue] = []
        const_items = value.const_value if isinstance(value.const_value, tuple) and len(value.const_value) == arity else None
        for index, element_set in enumerate(element_sets):
            element_value = AbstractValue.from_type_set(element_set, origin=f"tuple destructure {index}")
            if const_items is not None:
                element_value = replace(element_value, const_value=const_items[index])
            values.append(element_value)
        return tuple(values)

    def _assign_value_to_target(self, target: Expr, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if isinstance(target, Name):
            return self._assign_value_to_name(target.name, value, env)
        if isinstance(target, FieldAccess):
            return self._assign_field_value(target.receiver, target.field_name, value, env)
        if isinstance(target, IndexAccess):
            return self._assign_index_value(target.receiver, target.index, value, env)
        if isinstance(target, Deref):
            return self._assign_ref_value(target.ref, value, env)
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
        value, env = self._infer_expr_for_statement(stmt.value, env)
        return self._assign_field_value(stmt.receiver, stmt.field_name, value, env)

    def _assign_field_value(self, receiver: Expr, field_name: str, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if not isinstance(receiver, Name):
            raise TypeFlowError("field assignment currently requires a named receiver")
        receiver_value = self.infer_expr(receiver, env)
        storage_type = self._field_storage_type(receiver_value, field_name)
        self._check_assignable(storage_type, value)
        if isinstance(receiver, Name):
            self._record_param_mutation(receiver.name)
        stored = AbstractValue.from_type_set(
            value.type_set,
            storage_type=storage_type,
            object_ids=value.object_ids,
            ref_targets=value.ref_targets,
            local_ref_targets=value.local_ref_targets,
            callable_ids=value.callable_ids,
            origin=f"field {field_name}",
        )
        if value.const_value is not UNKNOWN_CONST:
            stored = replace(stored, const_value=value.const_value)
        return env.with_field(receiver.name, field_name, stored)

    def _assign_index(self, stmt: IndexAssign, env: TypeEnv) -> TypeEnv:
        value, env = self._infer_expr_for_statement(stmt.value, env)
        return self._assign_index_value(stmt.receiver, stmt.index, value, env)

    def _assign_index_value(self, receiver_expr: Expr, index_expr: Expr, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        receiver_value = self.infer_expr(receiver_expr, env)
        index_value = self.infer_expr(index_expr, env)
        self._check_index_assignable(receiver_value, index_value, value)
        if isinstance(receiver_expr, Name):
            self._record_param_mutation(receiver_expr.name)
        current = env.invalidate_value_fields(receiver_value)
        return self._update_static_index_fact(receiver_expr, receiver_value, index_value, value, current)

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
            return self._clear_static_container_facts(receiver_expr, receiver, env)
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
                return self._replace_static_container_facts(receiver_expr, receiver, self._list_prefix_const(updated), env)
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None and _is_static_dict_key(index.const_value):
            updated_dict = [(key, item) for key, item in dict_entries if key != index.const_value]
            updated_dict.append((index.const_value, value))
            return self._replace_static_container_facts(receiver_expr, receiver, tuple(updated_dict), env)
        return self._clear_static_container_facts(receiver_expr, receiver, env)

    def _static_list_slice_assignment(
        self,
        receiver: AbstractValue,
        slice_expr: SliceExpr,
        value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        entries = self._static_list_entries(receiver)
        replacement = self._static_list_entries(value)
        if entries is None or replacement is None or not self._slice_has_constant_bounds(slice_expr):
            return None
        start = _slice_const(slice_expr.start)
        stop = _slice_const(slice_expr.stop)
        step = _slice_const(slice_expr.step)
        if step == 0:
            return None
        updated = list(entries)
        selection = slice(start, stop, step)
        if step is not None and step != 1 and len(updated[selection]) != len(replacement):
            return None
        updated[selection] = list(replacement)
        return tuple(updated)

    def _clear_static_container_facts(self, receiver_expr: Expr, receiver: AbstractValue, env: TypeEnv) -> TypeEnv:
        return self._replace_static_container_facts(receiver_expr, receiver, UNKNOWN_CONST, env)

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
    ) -> tuple[AbstractValue, ...] | None:
        if target.const_value is UNKNOWN_CONST:
            return None
        for index, entry in enumerate(entries):
            if entry.const_value is not UNKNOWN_CONST and entry.const_value == target.const_value:
                updated = list(entries)
                updated.pop(index)
                return tuple(updated)
        return None

    def _static_list_search_result(self, name: str, receiver: AbstractValue, target: AbstractValue) -> int | None:
        entries = self._static_list_entries(receiver)
        if entries is None or target.const_value is UNKNOWN_CONST:
            return None
        matches = [
            index
            for index, entry in enumerate(entries)
            if entry.const_value is not UNKNOWN_CONST and entry.const_value == target.const_value
        ]
        if name == "index":
            return matches[0] if matches else None
        if name == "count":
            return len(matches)
        return None

    def _infer_str_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue:
        if name in {"startswith", "endswith", "find"}:
            if len(args) != 1:
                raise TypeFlowError(f"str.{name} expects 1 argument")
            self._check_str_argument(args[0], f"str.{name}")
            if isinstance(receiver.const_value, str) and isinstance(args[0].const_value, str):
                if name == "startswith":
                    return AbstractValue.of_type("bool", const_value=receiver.const_value.startswith(args[0].const_value), origin="str.startswith")
                if name == "endswith":
                    return AbstractValue.of_type("bool", const_value=receiver.const_value.endswith(args[0].const_value), origin="str.endswith")
                return AbstractValue.of_type("int64", const_value=receiver.const_value.find(args[0].const_value), origin="str.find")
            return AbstractValue.of_type("bool" if name in {"startswith", "endswith"} else "int64", origin=f"str.{name}")
        if name == "replace":
            if len(args) != 2:
                raise TypeFlowError("str.replace expects 2 arguments")
            self._check_str_argument(args[0], "str.replace")
            self._check_str_argument(args[1], "str.replace")
            if isinstance(receiver.const_value, str) and isinstance(args[0].const_value, str) and isinstance(args[1].const_value, str):
                return AbstractValue.of_type("str", const_value=receiver.const_value.replace(args[0].const_value, args[1].const_value), origin="str.replace")
            return AbstractValue.of_type("str", origin="str.replace")
        if name in {"lower", "upper"}:
            if args:
                raise TypeFlowError(f"str.{name} expects 0 arguments")
            if isinstance(receiver.const_value, str):
                value = receiver.const_value.lower() if name == "lower" else receiver.const_value.upper()
                return AbstractValue.of_type("str", const_value=value, origin=f"str.{name}")
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name == "strip":
            if len(args) > 1:
                raise TypeFlowError("str.strip expects 0 or 1 argument")
            if args:
                self._check_str_argument(args[0], "str.strip")
            if isinstance(receiver.const_value, str) and (not args or isinstance(args[0].const_value, str)):
                value = receiver.const_value.strip(args[0].const_value) if args else receiver.const_value.strip()
                return AbstractValue.of_type("str", const_value=value, origin="str.strip")
            return AbstractValue.of_type("str", origin="str.strip")
        if name == "split":
            if len(args) > 1:
                raise TypeFlowError("str.split expects 0 or 1 argument")
            if args:
                self._check_str_argument(args[0], "str.split")
            const_value: object = UNKNOWN_CONST
            if isinstance(receiver.const_value, str) and (not args or isinstance(args[0].const_value, str)):
                parts = receiver.const_value.split(args[0].const_value) if args else receiver.const_value.split()
                const_value = tuple(AbstractValue.of_type("str", const_value=part, origin="str.split item") for part in parts)
            object_ids = (self._container_site_id(call_expr, "list"),) if call_expr is not None else ()
            return AbstractValue.of_type("list[str]", object_ids=object_ids, const_value=const_value, origin="str.split")
        raise TypeFlowError(f"unsupported str method {name}")

    def _check_str_argument(self, value: AbstractValue, context: str) -> None:
        if not self._type_set_assignable_to(value.type_set, "str"):
            raise TypeFlowError(f"{context} cannot accept {value.type_set.to_storage_type()} for str argument")

    def _static_str_search_result(self, name: str, receiver: AbstractValue, target: AbstractValue) -> int | None:
        if not isinstance(receiver.const_value, str) or not isinstance(target.const_value, str):
            return None
        if name == "index":
            position = receiver.const_value.find(target.const_value)
            return position if position >= 0 else None
        if name == "count":
            return receiver.const_value.count(target.const_value)
        return None

    def _static_set_update_entries(
        self,
        base_entries: tuple[AbstractValue, ...],
        update_value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        updates = self._static_list_entries(update_value)
        if updates is None:
            return None
        combined = list(base_entries)
        for item in updates:
            if item.const_value is UNKNOWN_CONST:
                return None
            if not any(existing.const_value == item.const_value for existing in combined):
                combined.append(item)
        return tuple(combined)

    def _static_set_binary_entries(
        self,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        left_entries = self._static_list_entries(left)
        right_entries = self._static_list_entries(right)
        if left_entries is None or right_entries is None:
            return None
        left_values = [entry.const_value for entry in left_entries]
        right_values = [entry.const_value for entry in right_entries]
        if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
            return None
        if name == "union":
            return self._static_set_update_entries(left_entries, right) or None
        if name == "intersection":
            return tuple(entry for entry in left_entries if entry.const_value in set(right_values))
        if name == "difference":
            return tuple(entry for entry in left_entries if entry.const_value not in set(right_values))
        return None

    def _static_set_relation_result(
        self,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> bool | None:
        left_entries = self._static_list_entries(left)
        right_entries = self._static_list_entries(right)
        if left_entries is None or right_entries is None:
            return None
        left_values = [entry.const_value for entry in left_entries]
        right_values = [entry.const_value for entry in right_entries]
        if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
            return None
        left_set = set(left_values)
        right_set = set(right_values)
        if name == "issubset":
            return left_set <= right_set
        if name == "isdisjoint":
            return left_set.isdisjoint(right_set)
        return None

    def _replace_static_container_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        const_value: object,
        env: TypeEnv,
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
            current = current.with_binding(
                replace(
                    binding,
                    value=replace(binding.value, const_value=const_value),
                    version=binding.version + 1,
                )
            )
        return current

    def _check_index_assignable(self, receiver: AbstractValue, index: AbstractValue, value: AbstractValue) -> None:
        if receiver.type_set.is_top:
            return
        invalid: list[TypeKey] = []
        for typ in receiver.type_set.members:
            if self._is_slice_value(index):
                if typ.kind == TypeKind.LIST and typ.args:
                    element_set = self._iter_element_type_set(value)
                    if not self._type_set_assignable_to(element_set, str(typ.args[0])):
                        raise TypeFlowError(f"list slice assignment cannot accept element type {element_set.to_storage_type()} for list element type {typ.args[0]}")
                else:
                    raise TypeFlowError(f"slice assignment is not valid for {typ}")
            elif typ.kind in {TypeKind.LIST, TypeKind.ARRAY, TypeKind.REF, TypeKind.VREF, TypeKind.UREF} and typ.args:
                self._check_int_index(index, f"{typ} index assignment")
                if not self._type_set_assignable_to(value.type_set, str(typ.args[0])):
                    raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} to indexed element type {typ.args[0]}")
            elif typ.kind == TypeKind.CREF:
                raise TypeFlowError("cannot assign through cref index")
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                if not self._type_set_assignable_to(index.type_set, str(typ.args[0])):
                    raise TypeFlowError(f"dict index assignment expects key type {typ.args[0]}, got {index.type_set.to_storage_type()}")
                if not self._type_set_assignable_to(value.type_set, str(typ.args[1])):
                    raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} to dict value type {typ.args[1]}")
            elif typ.kind == TypeKind.SET and typ.args:
                if not self._type_set_assignable_to(value.type_set, str(typ.args[0])):
                    raise TypeFlowError(f"cannot assign {value.type_set.to_storage_type()} to set element type {typ.args[0]}")
            elif typ.kind == TypeKind.TUPLE:
                raise TypeFlowError("tuple index assignment is not supported for immutable tuple values")
            else:
                if not self._check_sequence_index_assignable(receiver, typ, index, value):
                    invalid.append(typ)
        if invalid:
            raise TypeFlowError(f"index assignment is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _check_sequence_index_assignable(
        self,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        index: AbstractValue,
        value: AbstractValue,
    ) -> bool:
        narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __setitem__ receiver")
        for class_def in self._dispatch_classes_for_type(receiver_type):
            setitem = self._lookup_method(class_def, "__setitem__")
            if setitem is not None:
                narrowed = self._narrow_args_for_params(setitem, [narrowed_receiver, index, value])
                if narrowed is not None:
                    _ = self._solve_method_summary(class_def, setitem, narrowed[0], narrowed[1:])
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
            if not self._type_set_assignable_to(value.type_set, item_set.to_storage_type()):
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
        value, env = self._infer_expr_for_statement(stmt.value, env)
        return self._assign_ref_value(stmt.ref, value, env)

    def _assign_ref_value(self, ref: Expr, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        ref_value = self.infer_expr(ref, env)
        if any(member.kind == TypeKind.CREF for member in ref_value.type_set.members):
            raise TypeFlowError("cannot assign through cref")
        if not self._is_writable_typed_ref_value(ref_value):
            raise TypeFlowError(f"cannot assign through {ref_value.type_set.to_storage_type()}")
        if not ref_value.ref_targets:
            raise TypeFlowError("reference target is not statically known")
        current = env
        for target in sorted(ref_value.ref_targets):
            self._record_param_mutation(target)
            existing = current.lookup(target)
            if existing is not None and existing.declared_type is not None:
                self._check_assignable(existing.declared_type, value)
            current = current.assign(
                target,
                value,
                declared_type=existing.declared_type if existing else None,
                storage_type=existing.storage_type if existing else value.type_set.to_storage_type(),
                initialized=True,
            )
        return current

    def _delete(self, stmt: Del, env: TypeEnv) -> TypeEnv:
        if isinstance(stmt.target, Name):
            binding = env.lookup(stmt.target.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{stmt.target.name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {stmt.target.name} has already been deleted")
            self._check_deletable_ref(binding.value)
            return env.mark_deleted(stmt.target.name)
        value = self.infer_expr(stmt.target, env)
        self._check_deletable_ref(value)
        return env

    def _check_deletable_ref(self, value: AbstractValue) -> None:
        if value.type_set.is_top:
            return
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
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
        value = self.infer_expr(stmt.value, env)
        current = env
        if isinstance(stmt.value, Name):
            self._record_param_escape(stmt.value.name)
            current = current.mark_value_escaped(stmt.value.name)
        return self._escape_value(value, current)

    def _expr_stmt(self, stmt: ExprStmt, env: TypeEnv) -> TypeEnv:
        if isinstance(stmt.expr, Call) and stmt.expr.name not in self.functions and stmt.expr.name != "len":
            args = [self.infer_expr(arg, env) for arg in stmt.expr.args]
            _ = self._infer_call(stmt.expr.name, args)
            current = env
            for expr, arg in zip(stmt.expr.args, args, strict=True):
                if isinstance(expr, Name):
                    self._record_param_escape(expr.name)
                current = self._escape_value(arg, current)
            return current
        _, next_env = self._infer_expr_for_statement(stmt.expr, env)
        return next_env

    def _bind_for_iter(self, stmt: ForIterBinding, env: TypeEnv) -> TypeEnv:
        iterable = self.infer_expr(stmt.iterable, env)
        element_set = self._iter_element_type_set(iterable)
        targets = (stmt.target,) if isinstance(stmt.target, str) else stmt.target
        if len(targets) == 1:
            return env.assign(
                targets[0],
                AbstractValue.from_type_set(element_set, origin=f"for {targets[0]}"),
                initialized=True,
            )
        element_sets = self._tuple_target_element_sets(element_set, len(targets))
        current = env
        for target, target_set in zip(targets, element_sets, strict=True):
            current = current.assign(
                target,
                AbstractValue.from_type_set(target_set, origin=f"for {target}"),
                initialized=True,
            )
        return current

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
        const_known = subject_value.const_value is not UNKNOWN_CONST
        for typ in subject_value.type_set.members:
            if typ.kind != TypeKind.TUPLE:
                continue
            indices = self._tuple_pattern_rest_indices(len(typ.args), elements)
            if indices is None:
                continue
            rest_type = TypeKey(TypeKind.TUPLE, args=tuple(typ.args[index] for index in indices))
            result = result.join(TypeSet.of(rest_type), max_members=self.max_variant_members)
            if const_known and isinstance(subject_value.const_value, tuple):
                const_items.extend(subject_value.const_value[index] for index in indices)
        value = AbstractValue.from_type_set(result, origin=f"match rest bind {rest_pattern.bind_name}")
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
        return self._list_literal_from_values(expr, [self.infer_expr(element, env) for element in expr.elements])

    def _list_literal_from_values(self, expr: ListLiteral, element_values: list[AbstractValue]) -> AbstractValue:
        element_set = TypeSet.bottom()
        for element_value in element_values:
            element_set = element_set.join(element_value.type_set, max_members=self.max_variant_members)
        element_storage = "unknown" if element_set.is_bottom or element_set.is_top else element_set.to_storage_type()
        return AbstractValue.of_type(
            f"list[{element_storage}]",
            object_ids=(self._container_site_id(expr, "list"),),
            const_value=tuple(element_values),
            origin="list literal",
        )

    def _infer_array_literal(self, expr: ArrayLiteral, env: TypeEnv) -> AbstractValue:
        element_values = tuple(self.infer_expr(element, env) for element in expr.elements)
        return self._array_literal_from_values(expr, element_values)

    def _array_literal_from_values(self, expr: ArrayLiteral, element_values: tuple[AbstractValue, ...]) -> AbstractValue:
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
        const_value = element_values if element_values else UNKNOWN_CONST
        return AbstractValue.of_type(
            f"array[{element_type}, {size}]",
            const_value=const_value,
            origin="array literal",
        )

    def _infer_set_literal(self, expr: SetLiteral, env: TypeEnv) -> AbstractValue:
        return self._set_literal_from_values(expr, [self.infer_expr(element, env) for element in expr.elements])

    def _set_literal_from_values(self, expr: SetLiteral, element_values: list[AbstractValue]) -> AbstractValue:
        element_set = TypeSet.bottom()
        for element_value in element_values:
            element_set = element_set.join(element_value.type_set, max_members=self.max_variant_members)
        element_storage = "unknown" if element_set.is_bottom or element_set.is_top else element_set.to_storage_type()
        return AbstractValue.of_type(
            f"set[{element_storage}]",
            object_ids=(self._container_site_id(expr, "set"),),
            const_value=tuple(element_values),
            origin="set literal",
        )

    def _infer_tuple_literal(self, expr: TupleLiteral, env: TypeEnv) -> AbstractValue:
        return self._tuple_literal_from_values([self.infer_expr(element, env) for element in expr.elements])

    def _tuple_literal_from_values(self, element_values: list[AbstractValue]) -> AbstractValue:
        element_types = tuple(value.type_set.to_storage_type() for value in element_values)
        const_value = tuple(value.const_value for value in element_values)
        if any(value is UNKNOWN_CONST for value in const_value):
            const_value = UNKNOWN_CONST
        return AbstractValue.of_type(f"tuple[{', '.join(element_types)}]", const_value=const_value, origin="tuple literal")

    def _infer_dict_literal(self, expr: DictLiteral, env: TypeEnv) -> AbstractValue:
        return self._dict_literal_from_values(
            expr,
            [(self.infer_expr(key, env), self.infer_expr(value, env)) for key, value in expr.entries],
        )

    def _dict_literal_from_values(self, expr: DictLiteral, entries: list[tuple[AbstractValue, AbstractValue]]) -> AbstractValue:
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        const_entries: list[tuple[object, AbstractValue]] = []
        const_is_static_map = True
        for key_value, item_value in entries:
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
            const_value=const_value,
            origin="dict literal",
        )

    def _container_site_id(self, expr: Expr, prefix: str) -> str:
        site_key = id(expr)
        object_id = self._container_sites.get(site_key)
        if object_id is None:
            object_id = f"{prefix}{self._next_container_site}"
            self._next_container_site += 1
            self._container_sites[site_key] = object_id
        return object_id

    def _infer_lambda(self, expr: LambdaExpr, env: TypeEnv) -> AbstractValue:
        site_key = id(expr)
        callable_id = self._lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"lambda{self._next_lambda_site}"
            self._next_lambda_site += 1
            self._lambda_sites[site_key] = callable_id
        params = tuple(expr.params)
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=expr.return_annotation,
        )
        self._lambda_defs[callable_id] = (function, env)
        captures = self._lambda_capture_names(expr)
        self._lambda_captures[callable_id] = captures
        param_types = [self._resolve_annotation(param.annotation) or "unknown" for param in params]
        return_type = self._resolve_annotation(expr.return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        return AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=self._lambda_local_capture_targets(captures, env),
            origin="lambda",
        )

    def _lambda_capture_names(self, expr: LambdaExpr) -> frozenset[str]:
        bound = {param.name for param in expr.params}
        return frozenset(self._free_names_in_stmts(expr.body, bound=bound, globals_=set()))

    def _lambda_local_capture_targets(self, captures: frozenset[str], env: TypeEnv) -> frozenset[str]:
        targets: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                continue
            if binding.scope != "global":
                targets.add(name)
            targets.update(binding.value.local_ref_targets)
        return frozenset(targets)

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
            return {target.name for target in stmt.targets if isinstance(target, Name)}
        if isinstance(stmt, For):
            return set(_target_names(stmt.target))
        return set()

    def _free_names_in_assignment_target(self, target: Expr, *, bound: set[str], globals_: set[str]) -> set[str]:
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
        return self._free_names_in_expr(target, bound=bound, globals_=globals_)

    def _free_names_in_expr(self, expr: Expr, *, bound: set[str], globals_: set[str]) -> set[str]:
        if isinstance(expr, Name):
            return {expr.name} if expr.name not in bound and expr.name not in globals_ else set()
        if isinstance(expr, Move):
            return self._free_names_in_expr(expr.target, bound=bound, globals_=globals_)
        if isinstance(expr, LambdaExpr):
            nested_bound = set(bound) | {param.name for param in expr.params}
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
            return self._free_names_in_expr(expr.callable_expr, bound=bound, globals_=globals_) | set().union(
                *(self._free_names_in_expr(arg, bound=bound, globals_=globals_) for arg in expr.args)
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
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_)
        if isinstance(expr, ClassPatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_)
        if isinstance(expr, LiteralPatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_) | self._free_names_in_expr(expr.literal, bound=bound, globals_=globals_)
        return set()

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
        args = [self.infer_expr(arg, env) for arg in expr.args]
        return self._infer_invoke_with_values(callable_value, args)

    def _infer_invoke_with_values(self, callable_value: AbstractValue, args: list[AbstractValue]) -> AbstractValue:
        if callable_value.callable_ids:
            result = AbstractValue.bottom()
            for callable_id in sorted(callable_value.callable_ids):
                function, captured_env = self._lambda_defs[callable_id]
                result = result.join(
                    self._infer_callable_candidate(function, captured_env, args),
                    max_members=self.max_variant_members,
                )
            return result
        return self._infer_callable_storage(callable_value, args)

    def _apply_invoke_effects(
        self,
        callable_value: AbstractValue,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for callable_id in sorted(callable_value.callable_ids):
            function, captured_env = self._lambda_defs[callable_id]
            narrowed_args = self._narrow_args_for_params(function, args)
            if narrowed_args is None:
                continue
            key = FunctionKey(
                name=function.name,
                arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in narrowed_args),
                param_signature=tuple(param.annotation for param in function.params),
            )
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_callable_candidate(function, captured_env, args)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(summary, arg_exprs, args, current)
        if not callable_value.callable_ids:
            current = self._apply_callable_storage_effects(callable_value, arg_exprs, args, current)
        return current

    def _infer_callable_candidate(
        self,
        function: FunctionDef,
        captured_env: TypeEnv,
        args: list[AbstractValue],
    ) -> AbstractValue:
        narrowed_args = self._narrow_args_for_params(function, args)
        if narrowed_args is None:
            raise TypeFlowError(f"callable '{function.name}' does not accept argument type(s): {', '.join(arg.type_set.to_storage_type() for arg in args)}")
        key = FunctionKey(
            name=function.name,
            arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in narrowed_args),
            param_signature=tuple(param.annotation for param in function.params),
        )
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return(summary.return_value, key, narrowed_args)
        value = self._solve_function_summary(function, key, narrowed_args, base_env=captured_env)
        return self._materialize_summary_return(value, key, narrowed_args)

    def _infer_callable_storage(self, callable_value: AbstractValue, args: list[AbstractValue]) -> AbstractValue:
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
            generic_bindings: dict[str, TypeSet] = {}
            for param_type, arg in zip(params, args, strict=True):
                if self._callable_type_contains_generic(param_type):
                    if not self._bind_callable_generic_annotation(param_type, arg.type_set, generic_bindings):
                        invalid.append(typ)
                        break
                    continue
                if self._narrow_type_set_to_annotation(arg.type_set, str(param_type)).is_bottom:
                    invalid.append(typ)
                    break
            else:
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
    ) -> TypeEnv:
        if callable_value.type_set.is_top:
            return env
        current = env
        for typ in self._callable_signature_members(callable_value):
            if typ.kind != TypeKind.CALLABLE or not self._callable_signature_accepts(typ, args):
                continue
            current = self._apply_effect_set(self._callable_effects(typ), arg_exprs, args, current)
        return current

    def _callable_signature_accepts(self, typ: TypeKey, args: list[AbstractValue]) -> bool:
        if typ.kind != TypeKind.CALLABLE or not typ.args:
            return False
        params = typ.args[:-1]
        if len(params) != len(args):
            return False
        generic_bindings: dict[str, TypeSet] = {}
        for param_type, arg in zip(params, args, strict=True):
            if self._callable_type_contains_generic(param_type):
                if not self._bind_callable_generic_annotation(param_type, arg.type_set, generic_bindings):
                    return False
                continue
            if self._narrow_type_set_to_annotation(arg.type_set, str(param_type)).is_bottom:
                return False
        return True

    def _callable_effects(self, typ: TypeKey) -> EffectSet:
        if typ.kind != TypeKind.CALLABLE or not typ.name:
            return EffectSet.empty()
        mutates: set[int] = set()
        escapes: set[int] = set()
        consumes: set[int] = set()
        raises_stop_iteration = False
        for item in typ.name.split(";"):
            if not item or "=" not in item:
                continue
            key, raw_values = item.split("=", 1)
            if key == "raises":
                raises_stop_iteration = raises_stop_iteration or raw_values == "StopIteration"
                continue
            target = mutates if key == "mutates" else escapes if key == "escapes" else consumes if key == "consumes" else None
            if target is None:
                continue
            for raw_value in raw_values.split("|"):
                if raw_value:
                    target.add(int(raw_value))
        return EffectSet(
            mutates_params=frozenset(mutates),
            escapes_params=frozenset(escapes),
            consumes_params=frozenset(consumes),
            raises_stop_iteration=raises_stop_iteration,
        )

    def _callable_signature_members(self, callable_value: AbstractValue) -> tuple[TypeKey, ...]:
        members: list[TypeKey] = []
        for typ in callable_value.type_set.members:
            if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                members.extend(typ.args)
            else:
                members.append(typ)
        return tuple(members)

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
    ) -> bool:
        if actual.is_bottom or actual.is_top:
            return True
        for actual_member in actual.members:
            if not self._bind_callable_generic_member(pattern, actual_member, bindings):
                return False
        return True

    def _bind_callable_generic_member(
        self,
        pattern: TypeKey,
        actual: TypeKey,
        bindings: dict[str, TypeSet],
    ) -> bool:
        generic_name = self._callable_generic_name(pattern)
        if generic_name is not None:
            value = TypeSet.of(actual)
            bindings[generic_name] = (
                bindings[generic_name].join(value, max_members=self.max_variant_members)
                if generic_name in bindings
                else value
            )
            return True
        if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for option in pattern.args:
                trial = dict(bindings)
                if self._bind_callable_generic_member(option, actual, trial):
                    bindings.update(trial)
                    return True
            return False
        if pattern.args:
            if pattern.kind != actual.kind or len(pattern.args) != len(actual.args):
                return False
            for pattern_arg, actual_arg in zip(pattern.args, actual.args, strict=True):
                if not self._bind_callable_generic_member(pattern_arg, actual_arg, bindings):
                    return False
            return True
        return self._type_assignable_to(actual, pattern)

    def _substitute_callable_type_key(self, typ: TypeKey, bindings: dict[str, str]) -> TypeKey:
        generic_name = self._callable_generic_name(typ)
        if generic_name is not None and generic_name in bindings:
            return parse_type(bindings[generic_name])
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
        return self._index_access_with_values(expr, receiver, index)

    def _index_access_with_values(self, expr: IndexAccess, receiver: AbstractValue, index: AbstractValue) -> AbstractValue:
        if receiver.type_set.is_top:
            return AbstractValue.unknown(origin="index")
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for typ in receiver.type_set.members:
            if isinstance(expr.index, SliceExpr):
                sliced = self._slice_result_type(typ, expr.index)
                if sliced is None:
                    invalid.append(typ)
                else:
                    result = result.join(
                        AbstractValue.from_type_set(TypeSet.from_iterable(type_members_from_storage_type(sliced)), origin="index"),
                        max_members=self.max_variant_members,
                    )
            elif typ.kind in {TypeKind.LIST, TypeKind.SET, TypeKind.ARRAY, TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and typ.args:
                precise = self._static_list_index_value(receiver, index) if typ.kind in {TypeKind.LIST, TypeKind.ARRAY} else None
                if precise is not None:
                    result = result.join(precise.with_type_set(precise.type_set, origin="index"), max_members=self.max_variant_members)
                else:
                    result = result.join(
                        AbstractValue.from_type_set(TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])), origin="index"),
                        max_members=self.max_variant_members,
                    )
            elif typ.kind == TypeKind.TUPLE:
                if isinstance(index.const_value, int):
                    position = index.const_value
                    if position < 0:
                        position += len(typ.args)
                    if position < 0 or position >= len(typ.args):
                        raise TypeFlowError(f"tuple index {index.const_value} is out of range for {typ}")
                    result = result.join(
                        AbstractValue.from_type_set(TypeSet.from_iterable(type_members_from_storage_type(typ.args[position])), origin="index"),
                        max_members=self.max_variant_members,
                    )
                else:
                    result = result.join(AbstractValue.from_type_set(TypeSet.from_iterable(typ.args), origin="index"), max_members=self.max_variant_members)
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                precise = self._static_dict_key_value(receiver, index)
                if precise is not None:
                    result = result.join(precise.with_type_set(precise.type_set, origin="index"), max_members=self.max_variant_members)
                else:
                    result = result.join(
                        AbstractValue.from_type_set(TypeSet.from_iterable(type_members_from_storage_type(typ.args[1])), origin="index"),
                        max_members=self.max_variant_members,
                    )
            elif typ == parse_type("str"):
                result = result.join(AbstractValue.of_type("str", origin="index"), max_members=self.max_variant_members)
            else:
                sequence_value = self._infer_sequence_getitem(receiver, typ, index)
                if sequence_value is None:
                    invalid.append(typ)
                else:
                    result = result.join(sequence_value, max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"index access is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return result

    def _static_dict_key_value(self, receiver: AbstractValue, index: AbstractValue) -> AbstractValue | None:
        entries = self._static_dict_entries(receiver)
        if entries is None or index.const_value is UNKNOWN_CONST:
            return None
        if not _is_static_dict_key(index.const_value):
            return None
        for key, value in reversed(entries):
            if key == index.const_value:
                return value
        return None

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

    def _static_list_entries(self, receiver: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if receiver.const_value is UNKNOWN_CONST or not isinstance(receiver.const_value, tuple):
            return None
        entries: list[AbstractValue] = []
        for item in receiver.const_value:
            if not isinstance(item, AbstractValue):
                return None
            entries.append(item)
        return tuple(entries)

    def _list_prefix_const(self, entries: Iterable[AbstractValue]) -> tuple[str, tuple[AbstractValue, ...]]:
        return ("list_prefix", tuple(entries))

    def _static_list_prefix_entries(self, receiver: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if not isinstance(receiver.const_value, tuple) or len(receiver.const_value) != 2:
            return None
        marker, entries = receiver.const_value
        if marker != "list_prefix" or not isinstance(entries, tuple):
            return None
        for item in entries:
            if not isinstance(item, AbstractValue):
                return None
        return entries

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
            if not _is_static_dict_key(key) or not isinstance(value, AbstractValue):
                return None
            entries.append((key, value))
        return tuple(entries)

    def _infer_sequence_getitem(self, receiver: AbstractValue, receiver_type: TypeKey, index: AbstractValue) -> AbstractValue | None:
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
            item = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
            result = result.join(self._read_sequence_item_value(item), max_members=self.max_variant_members)
        return result if matched else None

    def _read_sequence_item_value(self, value: AbstractValue) -> AbstractValue:
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="sequence __getitem__")
        read_set = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and member.args:
                read_set = read_set.join(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])), max_members=self.max_variant_members)
            else:
                read_set = read_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return AbstractValue.from_type_set(read_set, origin="sequence __getitem__")

    def _slice_result_type(self, typ: TypeKey, expr: SliceExpr) -> str | None:
        if typ.kind == TypeKind.LIST and typ.args:
            return f"list[{typ.args[0]}]"
        if typ.kind == TypeKind.ARRAY and typ.args:
            return f"list[{typ.args[0]}]"
        if typ == parse_type("str"):
            return "str"
        if typ.kind == TypeKind.TUPLE:
            if self._slice_has_constant_bounds(expr):
                return str(TypeKey(TypeKind.TUPLE, args=typ.args[slice(_slice_const(expr.start), _slice_const(expr.stop), _slice_const(expr.step))]))
            return str(TypeKey(TypeKind.TUPLE, args=typ.args))
        return None

    def _slice_has_constant_bounds(self, expr: SliceExpr) -> bool:
        return all(part is None or isinstance(part, Literal) and isinstance(part.value, int) for part in (expr.start, expr.stop, expr.step))

    def _infer_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue:
        if not isinstance(expr.target, Name):
            raise TypeFlowError("reference target must be a name")
        binding = env.lookup(expr.target.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.target.name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {expr.target.name} has already been deleted")
        kind = expr.kind
        if kind not in {"ref", "cref", "vref", "uref"}:
            raise TypeFlowError(f"unknown reference kind '{kind}'")
        storage = "uref" if kind == "uref" else f"{kind}[{binding.value.type_set.to_storage_type()}]"
        if kind == "vref":
            self._validate_vref_annotation(storage)
        return AbstractValue.of_type(
            storage,
            ref_targets=(expr.target.name,),
            local_ref_targets=() if binding.scope == "global" else (expr.target.name,),
            origin=f"{kind} {expr.target.name}",
        )

    def _infer_deref(self, expr: Deref, env: TypeEnv) -> AbstractValue:
        ref_value = self.infer_expr(expr.ref, env)
        return self._deref_value(ref_value, env)

    def _deref_value(self, ref_value: AbstractValue, env: TypeEnv) -> AbstractValue:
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
                value = value.join(binding.value, max_members=self.max_variant_members)
            return value
        if ref_value.type_set.is_top:
            return AbstractValue.unknown(origin="deref")
        return self._deref_storage_value(ref_value)

    def _deref_storage_value(self, ref_value: AbstractValue) -> AbstractValue:
        result = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for member in ref_value.type_set.members:
            if member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} and member.args:
                result = result.join(
                    TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                    max_members=self.max_variant_members,
                )
            else:
                invalid.append(member)
        if invalid:
            raise TypeFlowError(f"deref is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return AbstractValue.from_type_set(result, origin="deref")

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
                    result = result.join(binding.value, max_members=self.max_variant_members)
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
        return AbstractValue.from_type_set(result_set, origin="ref-like read")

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
                    result = result.join(binding.value, max_members=self.max_variant_members)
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
        return AbstractValue.from_type_set(result_set, origin="cref read")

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
            ref_targets=value.ref_targets,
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

    def _iterator_next_type_set(self, iterator: AbstractValue, iterator_type: TypeKey) -> TypeSet | None:
        narrowed_iterator = iterator.with_type_set(TypeSet.of(iterator_type), origin="iterator __next__ receiver")
        result = TypeSet.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(iterator_type):
            method = self._lookup_method(class_def, "__next__")
            if method is None:
                continue
            narrowed = self._narrow_args_for_params(method, [narrowed_iterator])
            if narrowed is None:
                continue
            matched = True
            item = self._solve_method_summary(class_def, method, narrowed[0], [])
            item = self._read_sequence_item_value(item)
            result = result.join(item.type_set, max_members=self.max_variant_members)
        return result if matched else None

    def _infer_new_object_with_values(
        self,
        expr: NewObject,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> AbstractValue:
        if expr.class_name not in self.classes:
            raise TypeFlowError(f"unknown class '{expr.class_name}'")
        class_def = self.classes[expr.class_name]
        site_key = id(expr)
        object_id = self._allocation_sites.get(site_key)
        if object_id is None:
            object_id = f"obj{self._next_allocation_site}"
            self._next_allocation_site += 1
            self._allocation_sites[site_key] = object_id
        value = AbstractValue.of_type(expr.class_name, object_ids=(object_id,), origin=f"new {expr.class_name}")
        init = self._lookup_method(class_def, "__init__")
        if init is None:
            if args or kwargs:
                raise TypeFlowError(f"constructor '{expr.class_name}' does not accept arguments")
            return value
        ordered_tail = self._complete_call_args(init.params[1:], args, kwargs, env)
        if ordered_tail is None:
            raise TypeFlowError(f"constructor '{expr.class_name}' does not accept argument type(s)")
        prepared = self._prepare_method_call(init, value, ordered_tail)
        if prepared is None:
            arg_types = ", ".join(
                [arg.type_set.to_storage_type() for arg in args]
                + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
            )
            raise TypeFlowError(f"constructor '{expr.class_name}' does not accept argument type(s): {arg_types}")
        specialized, narrowed_receiver, narrowed_tail = prepared
        _ = self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_tail)
        return value

    def _apply_constructor_effects(
        self,
        expr: NewObject,
        receiver: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> TypeEnv:
        class_def = self.classes.get(expr.class_name)
        if class_def is None:
            return env
        init = self._lookup_method(class_def, "__init__")
        if init is None:
            return env
        ordered_tail = self._complete_call_args(init.params[1:], args, kwargs, env)
        ordered_tail_exprs = self._complete_call_exprs(init.params[1:], positional_exprs, kwarg_exprs)
        if ordered_tail is None or ordered_tail_exprs is None:
            return env
        prepared = self._prepare_method_call(init, receiver, ordered_tail)
        if prepared is None:
            return env
        specialized, narrowed_receiver, narrowed_tail = prepared
        call_args = [narrowed_receiver, *narrowed_tail]
        key = self._method_key(class_def, specialized, call_args)
        summary = self._summaries.get(key)
        if summary is None:
            self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_tail)
            summary = self._summaries.get(key)
        if summary is None:
            return env
        return self._apply_summary_effects(summary, (expr, *ordered_tail_exprs), call_args, env)

    def _infer_variant_cons(self, expr: VariantCons, value: AbstractValue) -> AbstractValue:
        variant_type = self._resolve_annotation(expr.variant_type)
        if variant_type is None:
            raise TypeFlowError("variant constructor requires an explicit variant type")
        storage = parse_type(variant_type)
        if storage.kind != TypeKind.VARIANT:
            raise TypeFlowError(f"variant constructor target must be variant storage, got {variant_type}")
        selected_type = None
        if expr.selected_index is not None:
            if expr.selected_index < 0 or expr.selected_index >= len(storage.args):
                raise TypeFlowError(f"variant constructor selected index {expr.selected_index} is out of range for {variant_type}")
            selected_type = storage.args[expr.selected_index]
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
            ref_targets=value.ref_targets,
            local_ref_targets=value.local_ref_targets,
            callable_ids=value.callable_ids,
            origin=f"variant constructor {variant_type}",
        )
        return replace(constructed, const_value=value.const_value)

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
                ref_targets=value.ref_targets,
                local_ref_targets=value.local_ref_targets,
                origin=f"unsafe_cast {target}",
            )
        if target_type.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} and target_type.args:
            if not self._unsafe_cast_source_can_be_reference(value):
                raise TypeFlowError(f"cannot unsafe_cast {value.type_set.to_storage_type()} to {target}")
            if target_type.kind == TypeKind.VREF:
                self._validate_vref_annotation(target)
            return AbstractValue.of_type(
                target,
                ref_targets=value.ref_targets,
                local_ref_targets=value.local_ref_targets,
                origin=f"unsafe_cast {target}",
            )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(target)),
            storage_type=target,
            object_ids=value.object_ids,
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

    def _type_of_value(self, value: AbstractValue, env: TypeEnv | None = None) -> AbstractValue:
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="type(...)")
        reflected = TypeSet.bottom()
        for member in value.type_set.members:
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
        return AbstractValue.from_type_set(TypeSet.from_iterable(type_objects), origin="type(...)")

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

    def _has_attr_value(self, value: AbstractValue, attr_name: str) -> AbstractValue:
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin=f"hasattr({attr_name})")
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        states = tuple(self._type_has_attr_state(member, attr_name) for member in value.type_set.members)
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

    def _infer_tuple_pattern_match(self, expr: TuplePatternMatch, env: TypeEnv) -> AbstractValue:
        value = self.infer_expr(expr.subject, env)
        return self._tuple_pattern_match_value(value, expr.elements)

    def _tuple_pattern_match_value(self, value: AbstractValue, elements: tuple[MatchPattern, ...]) -> AbstractValue:
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="tuple match")
        matching = self._tuple_pattern_matching_type_set(value.type_set, elements)
        if matching.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="tuple match")
        if matching == value.type_set:
            if value.const_value is not UNKNOWN_CONST:
                const_result = self._tuple_pattern_matches_const(value.const_value, elements)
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
        matching = self._class_pattern_matching_type_set(value.type_set, pattern)
        if matching.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="class match")
        if matching == value.type_set:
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
        target = self.type_resolver.resolve(pattern.type_name)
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
        class_def = self.classes.get(class_name) or self.classes.get(str(surface))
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
        if isinstance(subject, Name):
            existing = env.lookup_field(subject.name, field_name)
            if existing is not None:
                return existing
        return self._static_class_field_value(value.type_set, field_name)

    def _static_class_field_value(self, type_set: TypeSet, field_name: str) -> AbstractValue | None:
        if type_set.is_bottom:
            return AbstractValue.bottom()
        if type_set.is_top:
            return AbstractValue.unknown(origin=f"field {field_name}")
        result = TypeSet.bottom()
        for typ in type_set.members:
            surface = self._class_pattern_surface_type(typ)
            class_def = self.classes.get(str(surface)) if surface is not None else None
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
            if value.const_value is not UNKNOWN_CONST:
                return self._tuple_pattern_matches_const(value.const_value, pattern.elements)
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
                raise TypeFlowError(f"name '{expr.receiver.name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(f"ref variable {expr.receiver.name} has already been deleted")
            if binding.moved:
                raise TypeFlowError(f"binding '{expr.receiver.name}' has been moved")
            existing = env.lookup_field(expr.receiver.name, expr.field_name)
            if existing is not None:
                return existing
        receiver_value = self.infer_expr(expr.receiver, env)
        return self._field_access_with_value(expr, receiver_value, env)

    def _field_access_with_value(self, expr: FieldAccess, receiver_value: AbstractValue, env: TypeEnv) -> AbstractValue:
        if isinstance(expr.receiver, Name):
            existing = env.lookup_field(expr.receiver.name, expr.field_name)
            if existing is not None:
                return existing
        storage_type = self._field_storage_type(receiver_value, expr.field_name)
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(storage_type)),
            storage_type=storage_type,
            origin=f"field {expr.field_name}",
        )

    def _infer_method_call(self, expr: MethodCall, env: TypeEnv) -> AbstractValue:
        receiver_value = self.infer_expr(expr.receiver, env)
        args = self._infer_call_args(expr.args, env)
        kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
        kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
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
                readonly_receiver=self._has_cref_receiver(receiver_value),
            )
        return self._infer_method_call_with_values(
            expr,
            call_receiver,
            args,
            env,
            readonly_receiver=self._has_cref_receiver(receiver_value),
        )

    def _infer_method_call_with_values(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        readonly_receiver: bool = False,
    ) -> AbstractValue:
        builtin = self._infer_builtin_method(expr.method_name, receiver_value, args, expr)
        if builtin is not None:
            if readonly_receiver and self._builtin_method_mutates_receiver(expr.method_name, receiver_value):
                raise TypeFlowError(f"cannot call mutating method '{expr.method_name}' through cref receiver")
            return builtin
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        readonly_blocked = False
        for typ in receiver_value.type_set.members:
            if self._is_interface_type(typ) and not self._interface_type_has_method(typ, expr.method_name):
                invalid.append(typ)
                continue
            dispatch_classes = self._dispatch_classes_for_type(typ)
            if not dispatch_classes:
                invalid.append(typ)
                continue
            dispatched = False
            for class_def in dispatch_classes:
                methods = self._lookup_methods(class_def, expr.method_name)
                if not methods:
                    continue
                for method in methods:
                    ordered = self._complete_call_args(method.params[1:], args, (), env)
                    if ordered is None:
                        continue
                    dispatch_receiver = (
                        receiver_value.with_type_set(TypeSet.of(class_def.name), origin=f"interface dispatch {typ}")
                        if self._is_interface_type(typ)
                        else receiver_value
                    )
                    prepared = self._prepare_method_call(method, dispatch_receiver, ordered)
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, narrowed_args = prepared
                    summary_value = self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_args)
                    if self._readonly_receiver_method_mutates(
                        readonly_receiver,
                        class_def,
                        specialized,
                        [narrowed_receiver, *narrowed_args],
                    ):
                        readonly_blocked = True
                        continue
                    dispatched = True
                    result = result.join(summary_value, max_members=self.max_variant_members)
            if not dispatched:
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
        *,
        readonly_receiver: bool = False,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        matched = False
        readonly_blocked = False
        for typ in receiver_value.type_set.members:
            if self._is_interface_type(typ) and not self._interface_type_has_method(typ, expr.method_name):
                invalid.append(typ)
                continue
            dispatch_classes = self._dispatch_classes_for_type(typ)
            if not dispatch_classes:
                invalid.append(typ)
                continue
            dispatched = False
            for class_def in dispatch_classes:
                methods = self._lookup_methods(class_def, expr.method_name)
                if not methods:
                    continue
                for method in methods:
                    ordered = self._complete_call_args(method.params[1:], args, kwargs, env)
                    if ordered is None:
                        continue
                    dispatch_receiver = (
                        receiver_value.with_type_set(TypeSet.of(class_def.name), origin=f"interface dispatch {typ}")
                        if self._is_interface_type(typ)
                        else receiver_value
                    )
                    prepared = self._prepare_method_call(method, dispatch_receiver, ordered)
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, narrowed_args = prepared
                    summary_value = self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_args)
                    if self._readonly_receiver_method_mutates(
                        readonly_receiver,
                        class_def,
                        specialized,
                        [narrowed_receiver, *narrowed_args],
                    ):
                        readonly_blocked = True
                        continue
                    dispatched = True
                    matched = True
                    result = result.join(summary_value, max_members=self.max_variant_members)
            if not dispatched:
                invalid.append(typ)
        if invalid and not matched:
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

    def _field_storage_type(self, receiver_value: AbstractValue, field_name: str) -> str:
        if receiver_value.type_set.is_top:
            return "unknown"
        field_types: TypeSet = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            class_def = self.classes.get(str(typ))
            field = self._lookup_field(class_def, field_name) if class_def else None
            if field is None:
                invalid.append(typ)
                continue
            field_types = field_types.join(
                TypeSet.from_iterable(self._annotation_members(field.annotation)),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(
                f"field '{field_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return field_types.to_storage_type()

    def _lookup_field(self, class_def: ClassDef | None, field_name: str) -> FieldDef | None:
        if class_def is None:
            return None
        for current in self._class_mro(class_def):
            for field in current.fields:
                if field.name == field_name:
                    return field
        return None

    def _lookup_method(self, class_def: ClassDef, method_name: str) -> FunctionDef | None:
        methods = self._lookup_methods(class_def, method_name)
        return methods[0] if methods else None

    def _lookup_methods(self, class_def: ClassDef, method_name: str) -> tuple[FunctionDef, ...]:
        for current in self._class_mro(class_def):
            methods = tuple(method for method in current.methods if method.name == method_name)
            if methods:
                return methods
        return ()

    def _is_readonly_builtin_method(self, method_name: str) -> bool:
        return method_name in {"contains", "get", "keys", "values", "items"}

    def _method_call_surface_receiver(self, receiver: AbstractValue, env: TypeEnv, method_name: str) -> AbstractValue:
        receiver = self._read_vref_surface_value(receiver)
        if self._has_cref_receiver(receiver):
            return self._read_cref_value(receiver, env)
        if self._is_readonly_builtin_method(method_name):
            return self._read_ref_like_value(receiver, env)
        return receiver

    def _has_cref_receiver(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return any(member.kind == TypeKind.CREF for member in receiver.type_set.members)

    def _reject_readonly_receiver_method_effects(
        self,
        method_name: str,
        readonly_receiver: bool,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> None:
        if self._readonly_receiver_method_mutates(readonly_receiver, class_def, method, call_args):
            raise TypeFlowError(f"cannot call mutating method '{method_name}' through cref receiver")

    def _readonly_receiver_method_mutates(
        self,
        readonly_receiver: bool,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> bool:
        if not readonly_receiver:
            return False
        summary = self._summaries.get(self._method_key(class_def, method, call_args))
        effects = summary.effects if summary is not None else (method.declared_effects or EffectSet.empty())
        return 0 in effects.mutates_params or 0 in effects.consumes_params

    def _is_interface_type(self, typ: TypeKey) -> bool:
        interface_name, _ = self._interface_constraint(str(typ))
        return interface_name in self.interfaces

    def _interface_type_has_method(self, typ: TypeKey, method_name: str) -> bool:
        interface_name, _ = self._interface_constraint(str(typ))
        return any(method.name == method_name for method in self._interface_methods(interface_name))

    def _type_has_attr(self, typ: TypeKey, attr_name: str) -> bool:
        class_def = self.classes.get(str(typ))
        if class_def is not None:
            return self._lookup_field(class_def, attr_name) is not None or self._lookup_method(class_def, attr_name) is not None
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self.interfaces.get(interface_name)
        if interface is not None:
            return any(method.name == attr_name for method in self._interface_methods(interface_name))
        if typ.kind == TypeKind.LIST:
            return attr_name in {"append", "extend", "pop", "clear", "contains"}
        if typ.kind == TypeKind.DICT:
            return attr_name in {"get", "update", "remove", "clear", "keys", "values", "items", "contains"}
        if typ.kind == TypeKind.SET:
            return attr_name in {"add", "remove", "discard", "pop", "clear", "contains"}
        if typ.kind in {TypeKind.TUPLE, TypeKind.ARRAY, TypeKind.ITER, TypeKind.DICT_KEYS, TypeKind.DICT_VALUES, TypeKind.DICT_ITEMS}:
            return attr_name == "contains"
        return False

    def _type_has_attr_state(self, typ: TypeKey, attr_name: str) -> bool | None:
        surface = self._has_attr_surface_type_set(typ)
        if surface.is_top:
            return None
        if surface.is_bottom:
            return False
        results = tuple(self._type_has_attr(member, attr_name) for member in surface.members)
        if all(results):
            return True
        if not any(results):
            return False
        return None

    def _has_attr_surface_type_set(self, typ: TypeKey) -> TypeSet:
        if typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} and typ.args:
            return TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
        return TypeSet.of(typ)

    def _dispatch_classes_for_type(self, typ: TypeKey) -> tuple[ClassDef, ...]:
        class_def = self.classes.get(str(typ))
        if class_def is not None:
            return (class_def,)
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self.interfaces.get(interface_name)
        if interface is None:
            return ()
        return tuple(
            class_def
            for class_def in self.classes.values()
            if self._class_implements(class_def, str(typ))
        )

    def _solve_method_summary(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue:
        prepared = self._prepare_method_call(method, receiver, args)
        if prepared is None:
            raise TypeFlowError(f"method '{method.name}' does not accept argument type(s)")
        method, receiver, args = prepared
        call_args = [receiver, *args]
        key = self._method_key(class_def, method, call_args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return(summary.return_value, key, call_args)
        value = self._solve_function_summary(method, key, call_args)
        return self._materialize_summary_return(value, key, call_args)

    def _method_key(self, class_def: ClassDef, method: FunctionDef, args: list[AbstractValue]) -> FunctionKey:
        return FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )

    def _prepare_method_call(
        self,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None:
        call_args = [receiver, *args]
        narrowed = self._narrow_args_for_params(method, call_args)
        if narrowed is None:
            return None
        specialized = self._specialize_function(method, narrowed)
        return specialized, narrowed[0], narrowed[1:]

    def _transfer_if(self, stmt: If, env: TypeEnv) -> _BlockResult:
        cond_value = self.infer_expr(stmt.condition, env)
        true_env, false_env = self._refine_condition(stmt.condition, env)
        if cond_value.const_value is True:
            return self._analyze_block(stmt.then_body, true_env)
        if cond_value.const_value is False:
            return self._analyze_block(stmt.else_body, false_env)
        then_result = self._analyze_block(stmt.then_body, true_env)
        else_result = self._analyze_block(stmt.else_body, false_env)
        return then_result.join(else_result, max_members=self.max_variant_members)

    def _transfer_while(self, stmt: While, env: TypeEnv) -> _BlockResult:
        cond_value = self.infer_expr(stmt.condition, env)
        if cond_value.const_value is False:
            return _BlockResult(env)

        header = env
        returns = AbstractValue.bottom()
        for _ in range(self.max_loop_iterations):
            true_env, false_env = self._refine_condition(stmt.condition, header)
            if cond_value.const_value is True:
                false_env = TypeEnv.unreachable()
            body_result = self._analyze_block(stmt.body, true_env)
            returns = returns.join(body_result.returns, max_members=self.max_variant_members)
            next_header = env.join(body_result.env, max_members=self.max_variant_members)
            if next_header == header:
                return _BlockResult(
                    env=false_env if cond_value.const_value is True else false_env.join(header, max_members=self.max_variant_members),
                    returns=returns,
                )
            header = next_header
        widened = self._widen_env(header)
        _, false_env = self._refine_condition(stmt.condition, widened)
        self.diagnostics.append("loop typeflow reached widening limit")
        return _BlockResult(env=false_env, returns=returns)

    def _refine_condition(self, expr: Expr, env: TypeEnv) -> tuple[TypeEnv, TypeEnv]:
        if not env.reachable:
            return env, env
        if isinstance(expr, BoolLiteral):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, Literal) and isinstance(expr.value, bool):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, BinOp) and expr.op == "and":
            left_true, left_false = self._refine_condition(expr.left, env)
            right_true, right_false = self._refine_condition(expr.right, left_true)
            return right_true, left_false.join(right_false, max_members=self.max_variant_members)
        if isinstance(expr, BinOp) and expr.op == "or":
            left_true, left_false = self._refine_condition(expr.left, env)
            right_true, right_false = self._refine_condition(expr.right, left_false)
            return left_true.join(right_true, max_members=self.max_variant_members), right_false
        value = self.infer_expr(expr, env)
        if value.const_value is True:
            return env, TypeEnv.unreachable()
        if value.const_value is False:
            return TypeEnv.unreachable(), env
        if isinstance(expr, BinOp) and expr.op in {"==", "!="}:
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            refined = self._refine_equality_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, LiteralPatternMatch):
            value = self._infer_literal_pattern_match(expr, env)
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            if isinstance(expr.subject, Name):
                binding = env.lookup(expr.subject.name)
                if binding is None or not binding.initialized:
                    raise TypeFlowError(f"name '{expr.subject.name}' is not definitely initialized")
                literal = self.infer_expr(expr.literal, env)
                matching = self._literal_pattern_matching_type_set(binding.value.type_set, literal)
                true_env = self._refine_binding(env, binding, matching, "literal match true")
                return true_env, env
        if isinstance(expr, TuplePatternMatch):
            value = self._infer_tuple_pattern_match(expr, env)
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            if isinstance(expr.subject, Name):
                binding = env.lookup(expr.subject.name)
                if binding is None or not binding.initialized:
                    raise TypeFlowError(f"name '{expr.subject.name}' is not definitely initialized")
                matching = self._tuple_pattern_matching_type_set(binding.value.type_set, expr.elements)
                true_env = self._refine_binding(env, binding, matching, "tuple match true")
                false_env = self._refine_binding(env, binding, binding.value.type_set.subtract(matching), "tuple match false")
                return true_env, false_env
        if isinstance(expr, ClassPatternMatch):
            value = self._infer_class_pattern_match(expr, env)
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            if isinstance(expr.subject, Name):
                binding = env.lookup(expr.subject.name)
                if binding is None or not binding.initialized:
                    raise TypeFlowError(f"name '{expr.subject.name}' is not definitely initialized")
                matching = self._class_pattern_matching_type_set(binding.value.type_set, expr.pattern)
                true_env = self._refine_binding(env, binding, matching, "class match true")
                false_env = self._refine_binding(env, binding, binding.value.type_set.subtract(matching), "class match false")
                return true_env, false_env
        if isinstance(expr, IsInstance) and isinstance(expr.expr, Name):
            binding = env.lookup(expr.expr.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{expr.expr.name}' is not definitely initialized")
            target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
            target = self._expand_target_type_set(target)
            true_set, false_set = self._isinstance_refined_type_sets(binding.value, target, env)
            true_env = self._refine_binding(env, binding, true_set, f"isinstance true {expr.type_name}")
            false_env = self._refine_binding(env, binding, false_set, f"isinstance false {expr.type_name}")
            return true_env, false_env
        if isinstance(expr, TypeIs) and isinstance(expr.expr, Name):
            binding = env.lookup(expr.expr.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{expr.expr.name}' is not definitely initialized")
            target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
            current = binding.value.type_set
            true_set = current.meet(target)
            false_set = current.subtract(target)
            true_env = self._refine_binding(env, binding, true_set, f"type is true {expr.type_name}")
            false_env = self._refine_binding(env, binding, false_set, f"type is false {expr.type_name}")
            return true_env, false_env
        if isinstance(expr, HasAttr) and isinstance(expr.expr, Name):
            binding = env.lookup(expr.expr.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{expr.expr.name}' is not definitely initialized")
            if binding.value.type_set.is_top:
                return env, env
            true_set = TypeSet.from_iterable(
                member
                for member in binding.value.type_set.members
                if self._type_has_attr_state(member, expr.attr_name) in {True, None}
            )
            false_set = TypeSet.from_iterable(
                member
                for member in binding.value.type_set.members
                if self._type_has_attr_state(member, expr.attr_name) in {False, None}
            )
            true_env = self._refine_binding(env, binding, true_set, f"hasattr true {expr.attr_name}")
            false_env = self._refine_binding(env, binding, false_set, f"hasattr false {expr.attr_name}")
            return true_env, false_env
        return env, env

    def _refine_condition_for_statement(self, expr: Expr, env: TypeEnv) -> tuple[TypeEnv, TypeEnv]:
        if not env.reachable:
            return env, env
        if isinstance(expr, BoolLiteral):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, Literal) and isinstance(expr.value, bool):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, BinOp) and expr.op == "and":
            left_true, left_false = self._refine_condition_for_statement(expr.left, env)
            right_true, right_false = self._refine_condition_for_statement(expr.right, left_true)
            return right_true, left_false.join(right_false, max_members=self.max_variant_members)
        if isinstance(expr, BinOp) and expr.op == "or":
            left_true, left_false = self._refine_condition_for_statement(expr.left, env)
            right_true, right_false = self._refine_condition_for_statement(expr.right, left_false)
            return left_true.join(right_true, max_members=self.max_variant_members), right_false
        value, effect_env = self._infer_expr_for_statement(expr, env)
        return self._refine_condition_after_statement(expr, value, effect_env)

    def _refine_condition_after_statement(
        self,
        expr: Expr,
        value: AbstractValue,
        effect_env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv]:
        if value.const_value is True:
            return effect_env, TypeEnv.unreachable()
        if value.const_value is False:
            return TypeEnv.unreachable(), effect_env
        return self._refine_condition(expr, effect_env)

    def _isinstance_refined_type_sets(
        self,
        value: AbstractValue,
        target: TypeSet,
        env: TypeEnv | None,
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        for member in value.type_set.members:
            reflected = self._isinstance_reflection_type_set(value, member, env)
            if reflected.meet(target).is_bottom:
                false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
            else:
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return true_set, false_set

    def _isinstance_reflection_type_set(
        self,
        value: AbstractValue,
        member: TypeKey,
        env: TypeEnv | None,
    ) -> TypeSet:
        if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
            return self._expand_target_type_set(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])))
        if member.kind == TypeKind.VREF and member.args:
            target_set = self._vref_runtime_target_type_set(value, env)
            if target_set is not None:
                return self._expand_target_type_set(target_set)
            return self._expand_target_type_set(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])))
        return self._expand_target_type_set(TypeSet.of(member))

    def _refine_equality_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.op not in {"==", "!="}:
            return None
        name_expr: Name | None = None
        literal_expr: Expr | None = None
        if isinstance(expr.left, Name):
            name_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.right, Name):
            name_expr = expr.right
            literal_expr = expr.left
        if name_expr is None or literal_expr is None:
            return None

        binding = env.lookup(name_expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{name_expr.name}' is not definitely initialized")
        literal_value = self.infer_expr(literal_expr, env)
        if literal_value.const_value is UNKNOWN_CONST or literal_value.type_set.is_top or literal_value.type_set.is_bottom:
            return None

        literal_type_set = literal_value.type_set
        equal_env = self._refine_binding(env, binding, binding.value.type_set.meet(literal_type_set), f"equality true {name_expr.name}")
        if self._is_singleton_literal_type_set(literal_type_set):
            not_equal_set = binding.value.type_set.subtract(literal_type_set)
            not_equal_env = self._refine_binding(env, binding, not_equal_set, f"equality false {name_expr.name}")
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if expr.op == "==" else (not_equal_env, equal_env)

    def _is_singleton_literal_type_set(self, type_set: TypeSet) -> bool:
        return type_set.is_singleton and type_set.singleton == parse_type("NoneType")

    def _refine_binding(
        self,
        env: TypeEnv,
        binding: BindingFact,
        type_set: TypeSet,
        origin: str,
    ) -> TypeEnv:
        if type_set.is_bottom:
            return TypeEnv.unreachable()
        value = binding.value.with_type_set(type_set, origin=origin)
        refined = BindingFact(
            name=binding.name,
            declared_type=binding.declared_type,
            storage_type=binding.storage_type,
            value=value,
            initialized=binding.initialized,
            escaped=binding.escaped,
            value_escaped=binding.value_escaped,
            escaped_local_ref_targets=binding.escaped_local_ref_targets,
            deleted=binding.deleted,
            moved=binding.moved,
            version=binding.version,
            scope=binding.scope,
        )
        return env.with_binding(refined)

    def _record_param_mutation(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_mutation(name)

    def _record_param_escape(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_escape(name)

    def _record_param_consume(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_consume(name)

    def _record_stop_iteration_raise(self) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_stop_iteration()

    def _escape_value(
        self,
        value: AbstractValue,
        env: TypeEnv,
        *,
        visited_callables: frozenset[str] = frozenset(),
    ) -> TypeEnv:
        current = env.escape_value(value)
        for target in sorted(value.ref_targets):
            binding = current.lookup(target)
            if binding is None or not binding.initialized or binding.deleted:
                continue
            current = self._escape_value(binding.value, current, visited_callables=visited_callables)
        for callable_id in sorted(value.callable_ids - visited_callables):
            lambda_def = self._lambda_defs.get(callable_id)
            if lambda_def is None:
                continue
            _, captured_env = lambda_def
            next_visited = frozenset((*visited_callables, callable_id))
            for capture_name in sorted(self._lambda_captures.get(callable_id, frozenset())):
                binding = captured_env.lookup(capture_name)
                if binding is None:
                    continue
                if not binding.initialized or binding.deleted:
                    continue
                current = self._escape_value(binding.value, current, visited_callables=next_visited)
        return current

    def _infer_binop(self, op: str, left: AbstractValue, right: AbstractValue) -> AbstractValue:
        if op in {"in", "not in"}:
            return self._infer_membership_op(op, left, right)
        if left.type_set.is_top or right.type_set.is_top:
            return AbstractValue.unknown(origin=f"binop {op}")
        result = AbstractValue.bottom()
        invalid: list[tuple[str, str]] = []
        for left_type in left.type_set.members:
            for right_type in right.type_set.members:
                resolved = self._binop_result_type(op, left_type, right_type)
                if resolved is not None:
                    result = result.join(AbstractValue.of_type(resolved, origin=f"binop {op}"), max_members=self.max_variant_members)
                    continue
                overloaded = self._infer_class_binop_overload(op, left, left_type, right, right_type)
                if overloaded is None:
                    invalid.append((left_type, right_type))
                else:
                    result = result.join(overloaded, max_members=self.max_variant_members)
        if invalid:
            pairs = ", ".join(f"{l} {op} {r}" for l, r in invalid)
            raise TypeFlowError(f"operator '{op}' is not valid for possible type pair(s): {pairs}")
        if op in {"==", "!="} and left.const_value is not UNKNOWN_CONST and right.const_value is not UNKNOWN_CONST:
            compared = left.const_value == right.const_value
            return AbstractValue.of_type("bool", const_value=compared if op == "==" else not compared, origin=f"binop {op}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_class_binop_overload(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        method_name = _operator_method_name(op)
        if method_name is None:
            return None
        receiver = left.with_type_set(TypeSet.of(left_type), origin=f"operator {op} receiver")
        argument = right.with_type_set(TypeSet.of(right_type), origin=f"operator {op} argument")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(left_type):
            method = self._lookup_method(class_def, method_name)
            if method is None:
                continue
            narrowed = self._narrow_args_for_params(method, [receiver, argument])
            if narrowed is None:
                continue
            matched = True
            value = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
            if op in {"==", "!=", "<", "<=", ">", ">="} and not self._type_set_assignable_to(value.type_set, "bool"):
                raise TypeFlowError(f"operator '{op}' method '{method_name}' must return bool, got {value.type_set.to_storage_type()}")
            result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _infer_membership_op(self, op: str, item: AbstractValue, container: AbstractValue) -> AbstractValue:
        if item.type_set.is_top or container.type_set.is_top:
            return AbstractValue.unknown(origin=f"membership {op}")
        invalid: list[str] = []
        const_results: list[bool] = []
        for container_type in sorted(container.type_set.members):
            expected = self._membership_item_type_set(container, container_type)
            if expected is None:
                invalid.append(f"{container_type} is not a membership container")
                continue
            if expected.is_bottom:
                invalid.append(f"{container_type} has no comparable membership element")
                continue
            if not item.type_set.meet(expected).is_bottom:
                const_result = self._static_membership_result(item, container, container_type)
                if const_result is not None:
                    const_results.append(const_result if op == "in" else not const_result)
                continue
            invalid.append(f"{item.type_set.to_storage_type()} {op} {container_type}")
        if invalid:
            raise TypeFlowError(f"operator '{op}' is not valid for membership: {', '.join(invalid)}")
        if const_results and len(const_results) == len(container.type_set.members) and len(set(const_results)) == 1:
            return AbstractValue.of_type("bool", const_value=const_results[0], origin=f"membership {op}")
        return AbstractValue.of_type("bool", origin=f"membership {op}")

    def _static_membership_result(
        self,
        item: AbstractValue,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> bool | None:
        if item.const_value is UNKNOWN_CONST:
            return None
        if container_type == parse_type("str"):
            if isinstance(item.const_value, str) and isinstance(container.const_value, str):
                return item.const_value in container.const_value
            return None
        if container_type.kind == TypeKind.TUPLE and isinstance(container.const_value, tuple):
            if any(value is UNKNOWN_CONST for value in container.const_value):
                return None
            return item.const_value in container.const_value
        if container_type.kind in {TypeKind.LIST, TypeKind.SET, TypeKind.ARRAY}:
            entries = self._static_list_entries(container)
            if entries is None:
                return None
            values = [entry.const_value for entry in entries]
            if any(value is UNKNOWN_CONST for value in values):
                return None
            return item.const_value in values
        if container_type.kind == TypeKind.DICT:
            entries = self._static_dict_entries(container)
            if entries is None:
                return None
            return item.const_value in {key for key, _ in entries}
        if container_type.kind == TypeKind.DICT_KEYS:
            entries = self._static_dict_view_entries(container)
            if entries is None:
                return None
            return item.const_value in {key for key, _ in entries}
        if container_type.kind == TypeKind.DICT_VALUES:
            entries = self._static_dict_view_entries(container)
            if entries is None:
                return None
            values = [value.const_value for _, value in entries]
            if any(value is UNKNOWN_CONST for value in values):
                return None
            return item.const_value in values
        if container_type.kind == TypeKind.DICT_ITEMS:
            entries = self._static_dict_view_entries(container)
            if entries is None:
                return None
            pairs = []
            for key, value in entries:
                if value.const_value is UNKNOWN_CONST:
                    return None
                pairs.append((key, value.const_value))
            return item.const_value in pairs
        return None

    def _membership_item_type_set(self, container: AbstractValue, container_type: TypeKey) -> TypeSet | None:
        if container_type.kind in {
            TypeKind.LIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
        } and container_type.args:
            return TypeSet.from_iterable(type_members_from_storage_type(container_type.args[0]))
        if self._is_ref_like_type(container_type):
            inner = AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(container_type.args[0])),
                origin="ref-like membership",
            )
            result = TypeSet.bottom()
            matched = False
            for inner_type in inner.type_set.members:
                item_set = self._membership_item_type_set(inner, inner_type)
                if item_set is None:
                    continue
                matched = True
                result = result.join(item_set, max_members=self.max_variant_members)
            return result if matched else None
        if container_type.kind == TypeKind.DICT_ITEMS and len(container_type.args) == 2:
            return TypeSet.of(TypeKey(TypeKind.TUPLE, args=(container_type.args[0], container_type.args[1])))
        if container_type.kind == TypeKind.DICT and len(container_type.args) == 2:
            return TypeSet.from_iterable(type_members_from_storage_type(container_type.args[0]))
        if container_type.kind == TypeKind.TUPLE:
            return TypeSet.from_iterable(container_type.args) if container_type.args else TypeSet.bottom()
        if container_type == parse_type("str"):
            return TypeSet.of("str")
        sequence_set = self._sequence_protocol_element_type_set(container, container_type)
        if sequence_set is not None:
            return sequence_set
        return self._iterator_protocol_element_type_set(container, container_type)

    def _infer_unaryop(self, op: str, operand: AbstractValue) -> AbstractValue:
        if op == "not":
            self._check_bool_like(operand, f"unary {op}")
            return AbstractValue.of_type("bool", origin=f"unary {op}")
        if op in {"+", "-"}:
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid = [member for member in operand.type_set.members if not self._primitive_is_numeric(member)]
            if invalid:
                raise TypeFlowError(f"unary '{op}' is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
            return AbstractValue.from_type_set(operand.type_set, origin=f"unary {op}")
        if op == "~":
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid = [member for member in operand.type_set.members if member not in _INTEGER_PRIMITIVES]
            if invalid:
                raise TypeFlowError(f"unary '~' is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
            return AbstractValue.from_type_set(operand.type_set, origin=f"unary {op}")
        raise TypeFlowError(f"unsupported unary operator '{op}'")

    def _binop_result_type(self, op: str, left_type: TypeKey, right_type: TypeKey) -> str | None:
        int64 = parse_type("int64")
        string = parse_type("str")
        if op in {"+", "-", "*", "/", "//", "%", "**"}:
            numeric = self._numeric_binop_result_type(op, left_type, right_type)
            if numeric is not None:
                return numeric
        if op in {"&", "|", "^"} and left_type in _INTEGER_PRIMITIVES and right_type in _INTEGER_PRIMITIVES:
            return self._promote_integer_primitive(left_type, right_type)
        if op in {"<<", ">>"} and left_type in _INTEGER_PRIMITIVES and right_type in _INTEGER_PRIMITIVES:
            return str(left_type)
        if op in {"+", "-"} and left_type.kind == TypeKind.REF and left_type.args and right_type == int64:
            return str(left_type)
        if op == "+" and left_type == string and right_type == string:
            return "str"
        if op in {"and", "or"} and left_type == parse_type("bool") and right_type == parse_type("bool"):
            return "bool"
        if op in {"==", "!=", "<", "<=", ">", ">="} and self._types_support_comparison(op, left_type, right_type):
            return "bool"
        return None

    def _types_support_comparison(self, op: str, left_type: TypeKey, right_type: TypeKey) -> bool:
        if op in {"==", "!="}:
            if left_type == right_type:
                return True
            return left_type == parse_type("NoneType") or right_type == parse_type("NoneType")
        if left_type.kind == TypeKind.TUPLE or right_type.kind == TypeKind.TUPLE:
            if left_type.kind != TypeKind.TUPLE or right_type.kind != TypeKind.TUPLE:
                return False
            if len(left_type.args) != len(right_type.args):
                return False
            return all(self._types_support_comparison(op, left, right) for left, right in zip(left_type.args, right_type.args, strict=True))
        ordered_primitives = {*_INTEGER_PRIMITIVES, *_FLOAT_PRIMITIVES, parse_type("str")}
        if left_type == right_type and left_type in ordered_primitives:
            return True
        return self._primitive_is_numeric(left_type) and self._primitive_is_numeric(right_type)

    def _primitive_is_numeric(self, typ: TypeKey) -> bool:
        return typ in _INTEGER_PRIMITIVES or typ in _FLOAT_PRIMITIVES

    def _numeric_binop_result_type(self, op: str, left_type: TypeKey, right_type: TypeKey) -> str | None:
        if left_type in _FLOAT_PRIMITIVES or right_type in _FLOAT_PRIMITIVES:
            if op not in {"+", "-", "*", "/", "**"}:
                return None
            if not self._primitive_is_numeric(left_type) or not self._primitive_is_numeric(right_type):
                return None
            return self._promote_float_primitive(left_type, right_type)
        if left_type in _INTEGER_PRIMITIVES and right_type in _INTEGER_PRIMITIVES:
            return self._promote_integer_primitive(left_type, right_type)
        return None

    def _promote_float_primitive(self, left_type: TypeKey, right_type: TypeKey) -> str:
        if left_type == parse_type("float64") or right_type == parse_type("float64"):
            return "float64"
        return "float32"

    def _promote_integer_primitive(self, left_type: TypeKey, right_type: TypeKey) -> str:
        left_signed, left_bits = self._integer_primitive_shape(left_type)
        right_signed, right_bits = self._integer_primitive_shape(right_type)
        if left_signed == right_signed:
            prefix = "int" if left_signed else "uint"
            return f"{prefix}{max(left_bits, right_bits)}"
        signed_bits = left_bits if left_signed else right_bits
        unsigned_bits = right_bits if left_signed else left_bits
        if signed_bits > unsigned_bits:
            return f"int{signed_bits}"
        return f"int{self._next_integer_width(unsigned_bits + 1)}"

    def _integer_primitive_shape(self, typ: TypeKey) -> tuple[bool, int]:
        if typ.name is None:
            raise TypeFlowError(f"invalid integer primitive {typ}")
        signed = typ.name.startswith("int")
        bits = int(typ.name[3:] if signed else typ.name[4:])
        return signed, bits

    def _next_integer_width(self, bits: int) -> int:
        for width in (8, 16, 32, 64):
            if bits <= width:
                return width
        return 64

    def _integer_literal_fits_primitive(self, value: int, typ: TypeKey) -> bool:
        if typ not in _INTEGER_PRIMITIVES:
            return False
        if typ.name is None:
            return False
        signed, bits = self._integer_primitive_shape(typ)
        if signed:
            return -(2 ** (bits - 1)) <= value <= 2 ** (bits - 1) - 1
        return 0 <= value <= 2 ** bits - 1

    def _check_bool_like(self, value: AbstractValue, context: str) -> None:
        if value.type_set.is_top:
            return
        invalid = [member for member in value.type_set.members if member != parse_type("bool")]
        if invalid:
            raise TypeFlowError(f"{context} expects bool, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _infer_builtin_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        if not receiver.type_set.members:
            return None
        if name == "copy":
            if args:
                raise TypeFlowError("copy expects 0 arguments")
            result = AbstractValue.bottom()
            handled = False
            for typ in receiver.type_set.members:
                if typ.kind not in {TypeKind.LIST, TypeKind.DICT, TypeKind.SET}:
                    return None
                handled = True
                object_ids = (self._container_site_id(call_expr, typ.kind.value),) if call_expr is not None else ()
                const_value = UNKNOWN_CONST
                if typ.kind in {TypeKind.LIST, TypeKind.SET}:
                    entries = self._static_list_entries(receiver)
                    prefix = self._static_list_prefix_entries(receiver) if typ.kind == TypeKind.LIST else None
                    if entries is not None:
                        const_value = entries
                    elif prefix is not None:
                        const_value = self._list_prefix_const(prefix)
                elif typ.kind == TypeKind.DICT:
                    entries = self._static_dict_entries(receiver)
                    if entries is not None:
                        const_value = entries
                result = result.join(
                    AbstractValue.of_type(str(typ), object_ids=object_ids, const_value=const_value, origin=f"{typ.kind.value}.copy"),
                    max_members=self.max_variant_members,
                )
            if handled:
                return result
        if name in {"startswith", "endswith", "find", "replace", "lower", "upper", "strip", "split"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ != parse_type("str"):
                    return None
                result = result.join(
                    self._infer_str_method(name, receiver, args, call_expr),
                    max_members=self.max_variant_members,
                )
            return result
        if name in {"append", "extend", "insert"}:
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.LIST or not typ.args:
                    return None
                element_type = str(typ.args[0])
                if name == "append":
                    if len(args) != 1:
                        raise TypeFlowError("list.append expects 1 argument")
                    if not self._type_set_assignable_to(args[0].type_set, element_type):
                        raise TypeFlowError(f"list.append cannot accept {args[0].type_set.to_storage_type()} for list element type {typ.args[0]}")
                elif name == "extend":
                    if len(args) != 1:
                        raise TypeFlowError("list.extend expects 1 argument")
                    element_set = self._iter_element_type_set(args[0])
                    if not self._type_set_assignable_to(element_set, element_type):
                        raise TypeFlowError(f"list.extend cannot accept element type {element_set.to_storage_type()} for list element type {typ.args[0]}")
                elif name == "insert":
                    if len(args) != 2:
                        raise TypeFlowError("list.insert expects 2 arguments")
                    self._check_int_index(args[0], "list.insert")
                    if not self._type_set_assignable_to(args[1].type_set, element_type):
                        raise TypeFlowError(f"list.insert cannot accept {args[1].type_set.to_storage_type()} for list element type {typ.args[0]}")
            return AbstractValue.of_type("NoneType", origin=f"list.{name}")
        if name in {"index", "count"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ == parse_type("str"):
                    if len(args) != 1:
                        raise TypeFlowError(f"str.{name} expects 1 argument")
                    if not self._type_set_assignable_to(args[0].type_set, "str"):
                        raise TypeFlowError(f"str.{name} cannot accept {args[0].type_set.to_storage_type()} for substring")
                    const_result = self._static_str_search_result(name, receiver, args[0])
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"str.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("int64", origin=f"str.{name}"), max_members=self.max_variant_members)
                    continue
                if typ.kind != TypeKind.LIST or not typ.args:
                    return None
                if len(args) != 1:
                    raise TypeFlowError(f"list.{name} expects 1 argument")
                if not self._type_set_assignable_to(args[0].type_set, str(typ.args[0])):
                    raise TypeFlowError(f"list.{name} cannot accept {args[0].type_set.to_storage_type()} for list element type {typ.args[0]}")
                const_result = self._static_list_search_result(name, receiver, args[0])
                if const_result is not None:
                    result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"list.{name}"), max_members=self.max_variant_members)
                else:
                    result = result.join(AbstractValue.of_type("int64", origin=f"list.{name}"), max_members=self.max_variant_members)
            return result
        if name == "pop":
            result = TypeSet.bottom()
            handled = False
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args:
                    handled = True
                    if len(args) > 1:
                        raise TypeFlowError("list.pop expects 0 or 1 argument")
                    result = result.join(TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])), max_members=self.max_variant_members)
                elif typ.kind == TypeKind.SET and typ.args:
                    handled = True
                    if args:
                        raise TypeFlowError("set.pop expects 0 arguments")
                    result = result.join(TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])), max_members=self.max_variant_members)
                elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                    continue
                else:
                    return None
            if handled:
                return AbstractValue.from_type_set(result, origin="pop")
        if name in {"get", "update", "pop", "setdefault"} and any(typ.kind == TypeKind.DICT for typ in receiver.type_set.members):
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                key_type = str(typ.args[0])
                if name == "get":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.get expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.get cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {typ.args[0]}")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.get"), max_members=self.max_variant_members)
                    elif self._static_dict_entries(receiver) is not None and _is_static_dict_key(args[0].const_value):
                        fallback = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", origin="dict.get")
                        result = result.join(fallback.with_type_set(fallback.type_set, origin="dict.get"), max_members=self.max_variant_members)
                    else:
                        result = result.join(
                            AbstractValue.from_type_set(TypeSet.from_iterable(type_members_from_storage_type(typ.args[1])), origin="dict.get"),
                            max_members=self.max_variant_members,
                        )
                        if len(args) == 2:
                            result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.get"), max_members=self.max_variant_members)
                        else:
                            result = result.join(AbstractValue.of_type("NoneType", origin="dict.get"), max_members=self.max_variant_members)
                elif name == "pop":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.pop expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.pop cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {typ.args[0]}")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.pop"), max_members=self.max_variant_members)
                    elif self._static_dict_entries(receiver) is not None and _is_static_dict_key(args[0].const_value) and len(args) == 2:
                        result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.pop"), max_members=self.max_variant_members)
                    else:
                        result = result.join(
                            AbstractValue.from_type_set(TypeSet.from_iterable(type_members_from_storage_type(typ.args[1])), origin="dict.pop"),
                            max_members=self.max_variant_members,
                        )
                        if len(args) == 2:
                            result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.pop"), max_members=self.max_variant_members)
                elif name == "setdefault":
                    if len(args) != 2:
                        raise TypeFlowError("dict.setdefault expects 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.setdefault cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {typ.args[0]}")
                    if not self._type_set_assignable_to(args[1].type_set, str(typ.args[1])):
                        raise TypeFlowError(f"dict.setdefault cannot accept default type {args[1].type_set.to_storage_type()} for dict value type {typ.args[1]}")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                    elif self._static_dict_entries(receiver) is not None and _is_static_dict_key(args[0].const_value):
                        result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                    else:
                        result = result.join(
                            AbstractValue.from_type_set(TypeSet.from_iterable(type_members_from_storage_type(typ.args[1])), origin="dict.setdefault"),
                            max_members=self.max_variant_members,
                        )
                elif name == "update":
                    if len(args) != 1:
                        raise TypeFlowError("dict.update expects 1 argument")
                    for member in args[0].type_set.members:
                        if member.kind != TypeKind.DICT or len(member.args) != 2:
                            raise TypeFlowError(f"dict.update expects dict argument, got {member}")
                        if not self._type_assignable_to(member.args[0], typ.args[0]):
                            raise TypeFlowError(f"dict.update cannot accept key type {member.args[0]} for dict key type {typ.args[0]}")
                        if not self._type_assignable_to(member.args[1], typ.args[1]):
                            raise TypeFlowError(f"dict.update cannot accept value type {member.args[1]} for dict value type {typ.args[1]}")
            if name in {"get", "pop", "setdefault"}:
                return result
            return AbstractValue.of_type("NoneType", origin="dict.update")
        if name in {"keys", "values", "items"}:
            result = TypeSet.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                if args:
                    raise TypeFlowError(f"dict.{name} expects 0 arguments")
                if name == "keys":
                    view_type = TypeKey(TypeKind.DICT_KEYS, args=(typ.args[0],))
                elif name == "values":
                    view_type = TypeKey(TypeKind.DICT_VALUES, args=(typ.args[1],))
                else:
                    view_type = TypeKey(TypeKind.DICT_ITEMS, args=(typ.args[0], typ.args[1]))
                result = result.join(TypeSet.of(view_type), max_members=self.max_variant_members)
            view = AbstractValue.from_type_set(result, origin=f"dict.{name}")
            entries = self._static_dict_entries(receiver)
            if entries is not None:
                view = replace(view, const_value=("dict_view", name, entries))
            return view
        if name == "contains":
            if len(args) != 1:
                raise TypeFlowError("contains expects 1 argument")
            return self._infer_membership_op("in", args[0], receiver)
        if name in {"update", "union", "intersection", "difference", "issubset", "isdisjoint"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                if len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                element_type = str(typ.args[0])
                arg_element_set = self._iter_element_type_set(args[0])
                if not self._type_set_assignable_to(arg_element_set, element_type):
                    raise TypeFlowError(f"set.{name} cannot accept element type {arg_element_set.to_storage_type()} for set element type {typ.args[0]}")
                if name == "update":
                    result = result.join(AbstractValue.of_type("NoneType", origin="set.update"), max_members=self.max_variant_members)
                    continue
                if name in {"issubset", "isdisjoint"}:
                    const_result = self._static_set_relation_result(name, receiver, args[0])
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("bool", const_value=const_result, origin=f"set.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("bool", origin=f"set.{name}"), max_members=self.max_variant_members)
                    continue
                const_entries = self._static_set_binary_entries(name, receiver, args[0])
                value = AbstractValue.of_type(f"set[{typ.args[0]}]", origin=f"set.{name}")
                if const_entries is not None:
                    value = replace(value, const_value=const_entries)
                result = result.join(value, max_members=self.max_variant_members)
            return result
        if name in {"add", "remove", "discard"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args and name == "remove":
                    if len(args) != 1:
                        raise TypeFlowError("list.remove expects 1 argument")
                    if not self._type_set_assignable_to(args[0].type_set, str(typ.args[0])):
                        raise TypeFlowError(f"list.remove cannot accept {args[0].type_set.to_storage_type()} for list element type {typ.args[0]}")
                    result = result.join(AbstractValue.of_type("NoneType", origin="list.remove"), max_members=self.max_variant_members)
                    continue
                if typ.kind == TypeKind.DICT and len(typ.args) == 2 and name == "remove":
                    if len(args) != 1:
                        raise TypeFlowError("dict.remove expects 1 argument")
                    key_type = str(typ.args[0])
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.remove cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {typ.args[0]}")
                    result = result.join(AbstractValue.of_type("bool", origin="dict.remove"), max_members=self.max_variant_members)
                    continue
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                element_type = str(typ.args[0])
                if len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                if not self._type_set_assignable_to(args[0].type_set, element_type):
                    raise TypeFlowError(f"set.{name} cannot accept {args[0].type_set.to_storage_type()} for set element type {typ.args[0]}")
                if name in {"remove", "discard"}:
                    result = result.join(AbstractValue.of_type("bool", origin=f"set.{name}"), max_members=self.max_variant_members)
                else:
                    result = result.join(AbstractValue.of_type("NoneType", origin=f"set.{name}"), max_members=self.max_variant_members)
            return result
        if name == "reverse":
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.LIST or not typ.args:
                    return None
                if args:
                    raise TypeFlowError("list.reverse expects 0 arguments")
            return AbstractValue.of_type("NoneType", origin="list.reverse")
        if name == "clear":
            for typ in receiver.type_set.members:
                if typ.kind not in {TypeKind.LIST, TypeKind.DICT, TypeKind.SET}:
                    return None
                if args:
                    raise TypeFlowError(f"{typ.kind.value}.clear expects 0 arguments")
            return AbstractValue.of_type("NoneType", origin="clear")
        return None

    def _infer_call(self, name: str, args: list[AbstractValue]) -> AbstractValue:
        if name == "iter":
            if len(args) != 1:
                raise TypeFlowError("iter(...) expects 1 argument")
            protocol_iter = self._explicit_iterator_protocol_value(args[0])
            if protocol_iter is not None:
                return protocol_iter
            element_set = self._iter_element_type_set(args[0])
            item_type = element_set.to_storage_type()
            return AbstractValue.of_type(f"iter[{item_type}]", origin="iter")
        if name == "enumerate":
            if len(args) != 1:
                raise TypeFlowError("enumerate(...) expects 1 argument")
            element_set = self._iter_element_type_set(args[0])
            item_type = element_set.to_storage_type()
            return AbstractValue.of_type(f"iter[tuple[int64, {item_type}]]", origin="enumerate")
        if name == "range":
            if len(args) not in {1, 2, 3}:
                raise TypeFlowError("range(...) expects 1 to 3 arguments")
            invalid = [
                arg.type_set.to_storage_type()
                for arg in args
                if not self._type_set_assignable_to(arg.type_set, "int64")
            ]
            if invalid:
                raise TypeFlowError(f"range(...) expects int64 argument(s), got {', '.join(invalid)}")
            return AbstractValue.of_type("range", origin="range")
        if name == "len" and len(args) == 1:
            arg = args[0]
            if arg.type_set.is_top:
                return AbstractValue.of_type("int64", origin="len")
            invalid: list[TypeKey] = []
            protocol_result = AbstractValue.bottom()
            const_lengths: list[int] = []
            for member in arg.type_set.members:
                if self._supports_len(member):
                    const_length = self._static_len_value(arg, member)
                    if const_length is not None:
                        const_lengths.append(const_length)
                    continue
                sequence_len = self._infer_sequence_len(arg, member)
                if sequence_len is None:
                    invalid.append(member)
                else:
                    protocol_result = protocol_result.join(sequence_len, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(
                    f"len(...) is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
                )
            if not protocol_result.type_set.is_bottom:
                if len(const_lengths) == 1 and len(arg.type_set.members) == 1:
                    return AbstractValue.of_type("int64", const_value=const_lengths[0], origin="len")
                return AbstractValue.of_type("int64", origin="len")
            if const_lengths and len(set(const_lengths)) == 1 and len(const_lengths) == len(arg.type_set.members):
                return AbstractValue.of_type("int64", const_value=const_lengths[0], origin="len")
            return AbstractValue.of_type("int64", origin="len")
        if self.policy.unknown_external_calls == "allow":
            return AbstractValue.unknown(origin=f"external call {name}")
        raise TypeFlowError(f"unknown call target '{name}'")

    def _explicit_iterator_protocol_value(self, value: AbstractValue) -> AbstractValue | None:
        if value.type_set.is_top:
            return None
        result = AbstractValue.bottom()
        matched = False
        for typ in value.type_set.members:
            if self._is_builtin_iterable_type(typ):
                return None
            iterator = self._iterator_protocol_iter_value(value, typ)
            if iterator is None:
                return None
            matched = True
            result = result.join(iterator, max_members=self.max_variant_members)
        return result if matched else None

    def _is_builtin_iterable_type(self, typ: TypeKey) -> bool:
        if self._is_ref_like_type(typ):
            inner_types = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            return all(self._is_builtin_iterable_type(inner) for inner in inner_types.members)
        return typ == parse_type("str") or typ == parse_type("range") or typ.kind in {
            TypeKind.LIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
            TypeKind.DICT,
            TypeKind.TUPLE,
        }

    def _infer_call_named(
        self,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> AbstractValue:
        if name in self.functions:
            self._check_function_visible(name)
            return self._infer_user_call_named(name, args, kwargs, env)
        if not kwargs:
            if name == "len" and len(args) == 1:
                return self._infer_call(name, [self._read_ref_like_value(args[0], env)])
            return self._infer_call(name, args)
        raise TypeFlowError(f"call target '{name}' does not accept keyword arguments")

    def _supports_len(self, typ: TypeKey) -> bool:
        if self._is_ref_like_type(typ):
            inner_types = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            return all(self._supports_len(inner) for inner in inner_types.members)
        return typ == parse_type("str") or typ.kind in {
            TypeKind.LIST,
            TypeKind.SET,
            TypeKind.TUPLE,
            TypeKind.DICT,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }

    def _static_len_value(self, value: AbstractValue, typ: TypeKey) -> int | None:
        if typ.kind == TypeKind.TUPLE:
            return len(typ.args)
        if typ.kind == TypeKind.LIST:
            entries = self._static_list_entries(value)
            return None if entries is None else len(entries)
        if typ.kind == TypeKind.SET:
            entries = self._static_list_entries(value)
            return None if entries is None else len(entries)
        if typ.kind == TypeKind.ARRAY:
            entries = self._static_list_entries(value)
            if entries is not None:
                return len(entries)
            if typ.name is not None and typ.name.isdigit():
                return int(typ.name)
            return None
        if typ.kind == TypeKind.DICT:
            entries = self._static_dict_entries(value)
            return None if entries is None else len({key for key, _ in entries})
        if typ.kind in {TypeKind.DICT_KEYS, TypeKind.DICT_VALUES, TypeKind.DICT_ITEMS}:
            entries = self._static_dict_view_entries(value)
            return None if entries is None else len({key for key, _ in entries})
        if typ == parse_type("str") and isinstance(value.const_value, str):
            return len(value.const_value)
        return None

    def _static_dict_view_entries(self, value: AbstractValue) -> tuple[tuple[object, AbstractValue], ...] | None:
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 3:
            return None
        marker, _, entries = value.const_value
        if marker != "dict_view" or not isinstance(entries, tuple):
            return None
        pseudo_dict = replace(value, const_value=entries)
        return self._static_dict_entries(pseudo_dict)

    def _infer_sequence_len(self, receiver: AbstractValue, receiver_type: TypeKey) -> AbstractValue | None:
        result = AbstractValue.bottom()
        matched = False
        narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __len__ receiver")
        for class_def in self._dispatch_classes_for_type(receiver_type):
            method = self._lookup_method(class_def, "__len__")
            if method is None:
                continue
            narrowed = self._narrow_args_for_params(method, [narrowed_receiver])
            if narrowed is None:
                continue
            matched = True
            length = self._solve_method_summary(class_def, method, narrowed[0], [])
            if not self._type_set_assignable_to(length.type_set, "int64"):
                raise TypeFlowError(f"sequence __len__ must return int64, got {length.type_set.to_storage_type()}")
            result = result.join(length, max_members=self.max_variant_members)
        return result if matched else None

    def _apply_call_effects(
        self,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        if name == "len":
            return env
        if name not in self.functions:
            if self.policy.unknown_external_calls == "allow":
                current = env
                for arg_expr, arg in zip(arg_exprs, args, strict=True):
                    if isinstance(arg_expr, Name):
                        self._record_param_escape(arg_expr.name)
                    current = self._escape_value(arg, current)
                return current
            return env
        current = env
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, (), env)
            if ordered is None:
                continue
            narrowed_args = self._narrow_args_for_params(function, ordered)
            if narrowed_args is None:
                continue
            specialized = self._specialize_function(function, narrowed_args)
            key = self._function_key(specialized, narrowed_args)
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_function_candidate(function, narrowed_args)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(summary, arg_exprs, args, current)
        return current

    def _apply_call_effects_named(
        self,
        name: str,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> TypeEnv:
        if not kwargs:
            return self._apply_call_effects(name, positional_exprs, args, env)
        if name not in self.functions:
            return env
        current = env
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = self._complete_call_exprs(function.params, positional_exprs, kwarg_exprs)
            if ordered is None or ordered_exprs is None:
                continue
            narrowed_args = self._narrow_args_for_params(function, ordered)
            if narrowed_args is None:
                continue
            specialized = self._specialize_function(function, narrowed_args)
            key = self._function_key(specialized, narrowed_args)
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_function_candidate(function, narrowed_args)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(summary, ordered_exprs, ordered, current)
        return current

    def _apply_method_call_effects(
        self,
        expr: MethodCall,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        receiver = args[0]
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver)
            if isinstance(expr.receiver, Name):
                self._record_param_mutation(expr.receiver.name)
            return current
        if self._infer_builtin_method(expr.method_name, receiver, args[1:]) is not None:
            if self._builtin_method_mutates_receiver(expr.method_name, receiver):
                if isinstance(expr.receiver, Name):
                    self._record_param_mutation(expr.receiver.name)
                current = env.invalidate_value_fields(receiver)
                return self._update_static_builtin_method_fact(expr, receiver, args[1:], current)
            return env
        current = env
        for typ in receiver.type_set.members:
            for class_def in self._dispatch_classes_for_type(typ):
                method = self._lookup_method(class_def, expr.method_name)
                if method is None:
                    continue
                ordered_tail = self._complete_call_args(method.params[1:], args[1:], (), env)
                ordered_tail_exprs = self._complete_call_exprs(method.params[1:], arg_exprs[1:], ())
                if ordered_tail is None or ordered_tail_exprs is None:
                    continue
                prepared = self._prepare_method_call(method, receiver, ordered_tail)
                if prepared is None:
                    continue
                specialized, narrowed_receiver, narrowed_tail = prepared
                call_args = [narrowed_receiver, *narrowed_tail]
                call_exprs = (arg_exprs[0], *ordered_tail_exprs)
                key = FunctionKey(
                    name=f"{class_def.name}.{specialized.name}",
                    arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in call_args),
                    module=specialized.module,
                    param_signature=tuple(param.annotation for param in specialized.params),
                )
                summary = self._summaries.get(key)
                if summary is None:
                    self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_tail)
                    summary = self._summaries.get(key)
                if summary is not None:
                    current = self._apply_summary_effects(summary, call_exprs, call_args, current)
        return current

    def _apply_method_call_effects_named(
        self,
        expr: MethodCall,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> TypeEnv:
        if not kwargs:
            call_exprs = (expr.receiver, *positional_exprs)
            return self._apply_method_call_effects(expr, call_exprs, args, env)
        receiver = args[0]
        if receiver.type_set.is_top:
            return env.invalidate_value_fields(receiver)
        current = env
        for typ in receiver.type_set.members:
            for class_def in self._dispatch_classes_for_type(typ):
                method = self._lookup_method(class_def, expr.method_name)
                if method is None:
                    continue
                ordered_tail = self._complete_call_args(method.params[1:], args[1:], kwargs, env)
                ordered_tail_exprs = self._complete_call_exprs(method.params[1:], positional_exprs, kwarg_exprs)
                if ordered_tail is None or ordered_tail_exprs is None:
                    continue
                prepared = self._prepare_method_call(method, receiver, ordered_tail)
                if prepared is None:
                    continue
                specialized, narrowed_receiver, narrowed_tail = prepared
                call_args = [narrowed_receiver, *narrowed_tail]
                call_exprs = (expr.receiver, *ordered_tail_exprs)
                key = FunctionKey(
                    name=f"{class_def.name}.{specialized.name}",
                    arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in call_args),
                    module=specialized.module,
                    param_signature=tuple(param.annotation for param in specialized.params),
                )
                summary = self._summaries.get(key)
                if summary is None:
                    self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_tail)
                    summary = self._summaries.get(key)
                if summary is not None:
                    current = self._apply_summary_effects(summary, call_exprs, call_args, current)
        return current

    def _builtin_method_mutates_receiver(self, name: str, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top:
            return False
        for typ in receiver.type_set.members:
            if typ.kind == TypeKind.LIST and name in {"append", "extend", "insert", "remove", "pop", "reverse", "clear"}:
                return True
            if typ.kind == TypeKind.DICT and name in {"update", "remove", "pop", "setdefault", "clear"}:
                return True
            if typ.kind == TypeKind.SET and name in {"add", "update", "remove", "discard", "pop", "clear"}:
                return True
        return False

    def _update_static_builtin_method_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        list_entries = self._static_list_entries(receiver)
        if list_entries is not None:
            if expr.method_name == "append" and len(args) == 1:
                return self._replace_static_container_facts(expr.receiver, receiver, (*list_entries, args[0]), env)
            if expr.method_name == "extend" and len(args) == 1:
                extension = self._static_list_entries(args[0])
                if extension is not None:
                    return self._replace_static_container_facts(expr.receiver, receiver, (*list_entries, *extension), env)
                return self._replace_static_container_facts(expr.receiver, receiver, self._list_prefix_const(list_entries), env)
            if expr.method_name == "insert" and len(args) == 2:
                if not isinstance(args[0].const_value, int):
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                position = self._normalize_list_insert_index(args[0].const_value, len(list_entries))
                updated = list(list_entries)
                updated.insert(position, args[1])
                return self._replace_static_container_facts(expr.receiver, receiver, tuple(updated), env)
            if expr.method_name == "pop":
                if not list_entries:
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                if not args:
                    return self._replace_static_container_facts(expr.receiver, receiver, tuple(list_entries[:-1]), env)
                if len(args) == 1 and isinstance(args[0].const_value, int):
                    position = args[0].const_value
                    if position < 0:
                        position += len(list_entries)
                    if position < 0 or position >= len(list_entries):
                        raise TypeFlowError(f"list index {args[0].const_value} is out of range")
                    updated = list(list_entries)
                    updated.pop(position)
                    return self._replace_static_container_facts(expr.receiver, receiver, tuple(updated), env)
                if len(args) == 1 and self._type_set_assignable_to(args[0].type_set, "int64"):
                    updated = self._dynamic_static_list_pop_entries(list_entries)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "remove" and len(args) == 1:
                updated = self._static_list_remove_entries(list_entries, args[0])
                if updated is None:
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "reverse" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, tuple(reversed(list_entries)), env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        list_prefix = self._static_list_prefix_entries(receiver)
        if list_prefix is not None:
            if expr.method_name in {"append", "extend"} and len(args) == 1:
                return self._replace_static_container_facts(expr.receiver, receiver, self._list_prefix_const(list_prefix), env)
            if expr.method_name == "pop":
                if not args:
                    return self._replace_static_container_facts(expr.receiver, receiver, self._list_prefix_const(list_prefix[:-1]), env)
                if len(args) == 1 and isinstance(args[0].const_value, int) and args[0].const_value >= 0:
                    position = args[0].const_value
                    if position < len(list_prefix):
                        updated = list(list_prefix)
                        updated.pop(position)
                        return self._replace_static_container_facts(expr.receiver, receiver, self._list_prefix_const(updated), env)
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name in {"insert", "remove", "reverse"}:
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        if self._receiver_has_kind(receiver, TypeKind.SET):
            set_entries = self._static_list_entries(receiver)
            if set_entries is not None:
                if expr.method_name == "add" and len(args) == 1:
                    if args[0].const_value is UNKNOWN_CONST:
                        return self._clear_static_container_facts(expr.receiver, receiver, env)
                    if any(entry.const_value == args[0].const_value for entry in set_entries):
                        return self._replace_static_container_facts(expr.receiver, receiver, set_entries, env)
                    return self._replace_static_container_facts(expr.receiver, receiver, (*set_entries, args[0]), env)
                if expr.method_name == "update" and len(args) == 1:
                    updated = self._static_set_update_entries(set_entries, args[0])
                    if updated is None:
                        return self._clear_static_container_facts(expr.receiver, receiver, env)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name in {"remove", "discard"} and len(args) == 1:
                    if args[0].const_value is UNKNOWN_CONST:
                        return self._clear_static_container_facts(expr.receiver, receiver, env)
                    updated = tuple(entry for entry in set_entries if entry.const_value != args[0].const_value)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name == "clear" and not args:
                    return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            if expr.method_name == "update" and len(args) == 1:
                updates = self._static_dict_entries(args[0])
                if updates is not None:
                    updated = [(key, item) for key, item in dict_entries if key not in {update_key for update_key, _ in updates}]
                    updated.extend(updates)
                    return self._replace_static_container_facts(expr.receiver, receiver, tuple(updated), env)
            if expr.method_name == "remove" and len(args) == 1 and _is_static_dict_key(args[0].const_value):
                updated = tuple((key, item) for key, item in dict_entries if key != args[0].const_value)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "pop" and len(args) in {1, 2}:
                if not _is_static_dict_key(args[0].const_value):
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                updated = tuple((key, item) for key, item in dict_entries if key != args[0].const_value)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "setdefault" and len(args) == 2:
                if not _is_static_dict_key(args[0].const_value):
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                if any(key == args[0].const_value for key, _ in dict_entries):
                    return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
                return self._replace_static_container_facts(expr.receiver, receiver, (*dict_entries, (args[0].const_value, args[1])), env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        return self._clear_static_container_facts(expr.receiver, receiver, env)

    def _apply_summary_effects(
        self,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        current = self._apply_effect_set(summary.effects, arg_exprs, args, env)
        for name, binding in summary.global_writes.items():
            existing = current.lookup(name)
            if existing is not None and existing.scope != "global":
                continue
            current = current.with_binding(self._materialize_summary_binding(binding, summary.key, args))
        for name, binding in summary.captured_writes.items():
            existing = current.lookup(name)
            if existing is None:
                continue
            materialized = self._materialize_summary_binding(binding, summary.key, args)
            current = current.with_binding(replace(materialized, scope=existing.scope))
        for (index, field_name), value in summary.param_field_writes.items():
            if index >= len(args):
                continue
            materialized = self._materialize_summary_return(value, summary.key, args)
            current = current.with_value_field(args[index], field_name, materialized)
        return current

    def _apply_effect_set(
        self,
        effects: EffectSet,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for index in sorted(effects.mutates_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_mutation(arg_exprs[index].name)
            current = current.invalidate_value_fields(args[index])
        for index in sorted(effects.consumes_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_consume(arg_exprs[index].name)
                current = self._consume_argument(arg_exprs[index].name, current)
        for index in sorted(effects.escapes_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_escape(arg_exprs[index].name)
                current = current.mark_value_escaped(arg_exprs[index].name)
            current = self._escape_value(args[index], current)
        return current

    def _consume_argument(self, name: str, env: TypeEnv) -> TypeEnv:
        binding = env.lookup(name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {name} has already been deleted")
        if binding.moved:
            raise TypeFlowError(f"binding '{name}' has been moved")
        if not binding.value.object_ids:
            raise TypeFlowError(f"consume requires heap-owned binding '{name}'")
        borrowers = env.live_ref_borrowers_for(name)
        if borrowers:
            raise TypeFlowError(f"cannot consume binding '{name}' while borrowed by {', '.join(sorted(borrowers))}")
        callable_borrowers = self._live_callable_capture_borrowers_for(name, env)
        if callable_borrowers:
            raise TypeFlowError(f"cannot consume binding '{name}' while captured by {', '.join(sorted(callable_borrowers))}")
        unique_ids = env.unique_owned_object_ids(name)
        if binding.value.object_ids - unique_ids:
            raise TypeFlowError(f"cannot consume non-unique or escaped binding '{name}'")
        return env.mark_moved(name)

    def _live_callable_capture_borrowers_for(self, name: str, env: TypeEnv) -> frozenset[str]:
        source = env.lookup(name)
        if source is None or not source.initialized or source.deleted or source.moved:
            return frozenset()
        source_object_ids = source.value.object_ids
        borrowers: set[str] = set()
        for borrower, binding in env.bindings.items():
            if borrower == name or not binding.initialized or binding.deleted or binding.moved:
                continue
            for callable_id in binding.value.callable_ids:
                if self._callable_captures_binding(callable_id, name, source_object_ids, visited=frozenset()):
                    borrowers.add(borrower)
                    break
        return frozenset(borrowers)

    def _callable_captures_binding(
        self,
        callable_id: str,
        name: str,
        source_object_ids: frozenset[str],
        *,
        visited: frozenset[str],
    ) -> bool:
        if callable_id in visited:
            return False
        lambda_def = self._lambda_defs.get(callable_id)
        if lambda_def is None:
            return False
        _, captured_env = lambda_def
        captures = self._lambda_captures.get(callable_id, frozenset())
        if name in captures:
            return True
        next_visited = frozenset((*visited, callable_id))
        for capture_name in captures:
            captured = captured_env.lookup(capture_name)
            if captured is None or not captured.initialized or captured.deleted or captured.moved:
                continue
            if name in captured.value.ref_targets:
                return True
            if source_object_ids and captured.value.object_ids & source_object_ids:
                return True
            for nested_callable_id in captured.value.callable_ids:
                if self._callable_captures_binding(nested_callable_id, name, source_object_ids, visited=next_visited):
                    return True
        return False

    def _infer_user_call(self, name: str, args: list[AbstractValue], env: TypeEnv) -> AbstractValue:
        candidates = []
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, (), env)
            if ordered is None:
                continue
            narrowed_args = self._narrow_args_for_params(function, ordered)
            if narrowed_args is not None:
                candidates.append((function, narrowed_args))
        if not candidates:
            arg_types = ", ".join(arg.type_set.to_storage_type() for arg in args)
            arities = sorted({len(function.params) for function in self.functions[name]})
            raise TypeFlowError(
                f"no overload of function '{name}' accepts argument type(s): {arg_types}; arity candidates: {arities}"
            )
        result = AbstractValue.bottom()
        for function, narrowed_args in candidates:
            result = result.join(
                self._infer_function_candidate(function, narrowed_args),
                max_members=self.max_variant_members,
            )
        return result

    def _infer_user_call_named(
        self,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> AbstractValue:
        candidates = []
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            if ordered is None:
                continue
            narrowed_args = self._narrow_args_for_params(function, ordered)
            if narrowed_args is not None:
                candidates.append((function, narrowed_args))
        if not candidates:
            arg_types = ", ".join(
                [arg.type_set.to_storage_type() for arg in args]
                + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
            )
            arities = sorted({len(function.params) for function in self.functions[name]})
            raise TypeFlowError(
                f"no overload of function '{name}' accepts argument type(s): {arg_types}; arity candidates: {arities}"
            )
        result = AbstractValue.bottom()
        for function, narrowed_args in candidates:
            result = result.join(
                self._infer_function_candidate(function, narrowed_args),
                max_members=self.max_variant_members,
            )
        return result

    def _complete_call_args(
        self,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None:
        if len(positional) > len(params):
            return None
        dynamic_kwargs = tuple(arg for name, arg in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, arg) for name, arg in kwargs if name != _DYNAMIC_KWARGS_NAME)
        if dynamic_kwargs and not params:
            return None
        if dynamic_kwargs:
            explicit_names = [params[index].name for index in range(len(positional))]
            explicit_names.extend(name for name, _ in named_kwargs)
            self._record_dynamic_kwargs_overlap(explicit_names)
            self._record_multiple_dynamic_kwargs(len(dynamic_kwargs))
        ordered: list[AbstractValue | None] = [None] * len(params)
        for index, arg in enumerate(positional):
            ordered[index] = arg
        name_to_index = {param.name: index for index, param in enumerate(params)}
        for name, arg in named_kwargs:
            index = name_to_index.get(name)
            if index is None or ordered[index] is not None:
                return None
            ordered[index] = arg
        if dynamic_kwargs:
            dynamic_value = self._join_dynamic_kwargs(dynamic_kwargs)
            for index, param in enumerate(params):
                if ordered[index] is not None:
                    continue
                if param.default is None:
                    ordered[index] = dynamic_value
                    continue
                default_value = self._default_param_value(param, env)
                ordered[index] = default_value.join(dynamic_value, max_members=self.max_variant_members)
            return [arg for arg in ordered if arg is not None]
        for index, param in enumerate(params):
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = self._default_param_value(param, env)
        return [arg for arg in ordered if arg is not None]

    def _join_dynamic_kwargs(self, dynamic_kwargs: tuple[AbstractValue, ...]) -> AbstractValue:
        result = AbstractValue.bottom()
        for value in dynamic_kwargs:
            result = result.join(value, max_members=self.max_variant_members)
        return result

    def _record_dynamic_kwargs_overlap(self, explicit_names: list[str]) -> None:
        if not explicit_names:
            return
        names = ", ".join(sorted(set(explicit_names)))
        message = f"dynamic **kwargs may overlap explicit argument(s): {names}"
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _record_multiple_dynamic_kwargs(self, count: int) -> None:
        if count <= 1:
            return
        message = "multiple dynamic **kwargs may overlap; value types were joined conservatively"
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _default_param_value(self, param: FunctionParam, env: TypeEnv) -> AbstractValue:
        if param.default is None:
            raise TypeFlowError(f"parameter '{param.name}' has no default value")
        default_value = self.infer_expr(param.default, env)
        if param.annotation is not None:
            narrowed = self._narrow_type_set_to_annotation(default_value.type_set, param.annotation)
            if narrowed.is_bottom:
                raise TypeFlowError(
                    f"default argument for parameter '{param.name}' cannot assign {default_value.type_set.to_storage_type()} to {param.annotation}"
                )
            default_value = default_value.with_type_set(narrowed, origin=f"default {param.name}")
        return default_value

    def _complete_call_exprs(
        self,
        params: tuple[FunctionParam, ...],
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> tuple[Expr, ...] | None:
        if len(positional) > len(params):
            return None
        dynamic_kwargs = tuple(expr for name, expr in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, expr) for name, expr in kwargs if name != _DYNAMIC_KWARGS_NAME)
        if dynamic_kwargs and not params:
            return None
        ordered: list[Expr | None] = [None] * len(params)
        for index, expr in enumerate(positional):
            ordered[index] = expr
        name_to_index = {param.name: index for index, param in enumerate(params)}
        for name, expr in named_kwargs:
            index = name_to_index.get(name)
            if index is None or ordered[index] is not None:
                return None
            ordered[index] = expr
        if dynamic_kwargs:
            dynamic_expr = dynamic_kwargs[0]
            for index, expr in enumerate(ordered):
                if expr is None:
                    ordered[index] = dynamic_expr
            return tuple(expr for expr in ordered if expr is not None)
        for index, param in enumerate(params):
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = param.default
        return tuple(expr for expr in ordered if expr is not None)

    def _infer_function_candidate(self, function: FunctionDef, args: list[AbstractValue]) -> AbstractValue:
        function = self._specialize_function(function, args)
        key = self._function_key(function, args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return(summary.return_value, key, args)
        value = self._solve_function_summary(function, key, args)
        return self._materialize_summary_return(value, key, args)

    def _solve_function_summary(
        self,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue:
        summary = self._summaries[key]
        previous = summary.return_value
        previous_effects = summary.effects
        previous_global_writes = dict(summary.global_writes)
        previous_captured_writes = dict(summary.captured_writes)
        previous_param_field_writes = dict(summary.param_field_writes)
        for iteration in range(self.max_summary_iterations):
            summary.status = SummaryStatus.IN_PROGRESS
            summary.iterations = iteration + 1
            self._active_summaries.add(key)
            effect_context = _EffectContext(
                {param.name: index for index, param in enumerate(function.params)}
            )
            self._effect_stack.append(effect_context)
            try:
                function_base_env = base_env or self._function_base_env(function)
                env = function_base_env
                for index, (param, arg) in enumerate(zip(function.params, args, strict=True)):
                    param_annotation = self._resolve_annotation(param.annotation)
                    if param_annotation is not None:
                        self._check_assignable(param_annotation, arg)
                    placeholder_ids = frozenset({_summary_param_object_id(key, index)}) if arg.object_ids else frozenset()
                    arg = replace(arg, const_value=UNKNOWN_CONST, object_ids=placeholder_ids)
                    env = env.assign(
                        param.name,
                        arg,
                        declared_type=param_annotation,
                        storage_type=param_annotation or arg.type_set.to_storage_type(),
                        scope="local",
                    )
                result = self._analyze_cfg(self._build_cfg(list(function.body)), env)
            finally:
                self._effect_stack.pop()
                self._active_summaries.remove(key)
            return_value = result.returns
            return_annotation = self._resolve_annotation(function.return_annotation)
            if return_annotation is not None:
                self._check_assignable(return_annotation, return_value)
                return_value = AbstractValue.from_type_set(
                    return_value.type_set,
                    storage_type=return_annotation,
                    object_ids=return_value.object_ids,
                    ref_targets=return_value.ref_targets,
                    local_ref_targets=return_value.local_ref_targets,
                    callable_ids=return_value.callable_ids,
                    origin=f"return {function.name}",
                )
            inferred_effects = effect_context.effects
            summary_effects = inferred_effects
            if function.declared_effects is not None:
                if not self._effect_subset(inferred_effects, function.declared_effects):
                    raise TypeFlowError(f"function '{function.name}' effects exceed declared effect contract")
                summary_effects = function.declared_effects
            next_value = previous.join(return_value, max_members=self.max_variant_members)
            next_effects = previous_effects.join(summary_effects)
            current_global_writes = self._global_writes_from_result(function_base_env, result.effect_env)
            next_global_writes = self._join_global_writes(previous_global_writes, current_global_writes)
            current_captured_writes = self._captured_writes_from_result(function_base_env, result.effect_env)
            next_captured_writes = self._join_global_writes(previous_captured_writes, current_captured_writes)
            current_param_field_writes = self._param_field_writes_from_result(key, result.effect_env)
            next_param_field_writes = self._join_field_writes(previous_param_field_writes, current_param_field_writes)
            if (
                next_value == previous
                and next_effects == previous_effects
                and next_global_writes == previous_global_writes
                and next_captured_writes == previous_captured_writes
                and next_param_field_writes == previous_param_field_writes
            ):
                summary.return_value = next_value
                summary.effects = next_effects
                summary.global_writes = next_global_writes
                summary.captured_writes = next_captured_writes
                summary.param_field_writes = next_param_field_writes
                summary.status = SummaryStatus.SOLVED
                return summary.return_value
            summary.return_value = next_value
            summary.effects = next_effects
            summary.global_writes = next_global_writes
            summary.captured_writes = next_captured_writes
            summary.param_field_writes = next_param_field_writes
            previous = next_value
            previous_effects = next_effects
            previous_global_writes = next_global_writes
            previous_captured_writes = next_captured_writes
            previous_param_field_writes = next_param_field_writes
        summary.status = SummaryStatus.SOLVED
        self.diagnostics.append(f"function summary '{function.name}' reached fixed-point limit")
        return summary.return_value

    def _materialize_summary_return(
        self,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
    ) -> AbstractValue:
        if not value.object_ids:
            return value
        mapped_ids: set[str] = set()
        changed = False
        for object_id in value.object_ids:
            mapped = False
            for index, arg in enumerate(args):
                if object_id == _summary_param_object_id(key, index):
                    mapped_ids.update(arg.object_ids)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_ids.add(object_id)
        return replace(value, object_ids=frozenset(mapped_ids)) if changed else value

    def _materialize_summary_binding(
        self,
        binding: BindingFact,
        key: FunctionKey,
        args: list[AbstractValue],
    ) -> BindingFact:
        value = self._materialize_summary_return(binding.value, key, args)
        return binding if value is binding.value else replace(binding, value=value)

    def _global_writes_from_result(self, base_env: TypeEnv, result_env: TypeEnv) -> dict[str, BindingFact]:
        writes: dict[str, BindingFact] = {}
        for name, binding in result_env.bindings.items():
            if binding.scope != "global":
                continue
            if base_env.bindings.get(name) != binding:
                writes[name] = binding
        return writes

    def _captured_writes_from_result(self, base_env: TypeEnv, result_env: TypeEnv) -> dict[str, BindingFact]:
        writes: dict[str, BindingFact] = {}
        for name, binding in result_env.bindings.items():
            if binding.scope != "captured" and name not in result_env.nonlocal_declarations:
                continue
            if base_env.bindings.get(name) != binding:
                writes[name] = binding
        return writes

    def _param_field_writes_from_result(self, key: FunctionKey, result_env: TypeEnv) -> dict[tuple[int, str], AbstractValue]:
        writes: dict[tuple[int, str], AbstractValue] = {}
        for (object_id, field_name), value in result_env.field_facts.items():
            index = self._summary_param_index_for_object_id(key, object_id)
            if index is None:
                continue
            writes[(index, field_name)] = value
        return writes

    def _summary_param_index_for_object_id(self, key: FunctionKey, object_id: str) -> int | None:
        for index in range(len(key.arg_storage_types)):
            if object_id == _summary_param_object_id(key, index):
                return index
        return None

    def _join_global_writes(
        self,
        left: dict[str, BindingFact],
        right: dict[str, BindingFact],
    ) -> dict[str, BindingFact]:
        result = dict(left)
        for name, binding in right.items():
            existing = result.get(name)
            result[name] = binding if existing is None else existing.join(binding, max_members=self.max_variant_members)
        return result

    def _join_field_writes(
        self,
        left: dict[tuple[int, str], AbstractValue],
        right: dict[tuple[int, str], AbstractValue],
    ) -> dict[tuple[int, str], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result

    def _function_base_env(self, function: FunctionDef) -> TypeEnv:
        if function.module is None:
            return TypeEnv()
        return self._initialize_module(function.module)

    def _function_lookup_name(self, function: FunctionDef) -> str:
        return f"{function.module}.{function.name}" if function.module else function.name

    def _validate_type_aliases(self) -> None:
        try:
            for alias in self.type_resolver.aliases:
                self.type_resolver.resolve(alias)
        except ValueError as exc:
            raise TypeFlowError(str(exc)) from exc

    def _resolve_annotation(self, annotation: str | None) -> str | None:
        if annotation is None:
            return None
        resolved = self.type_resolver.storage_type(annotation)
        self._check_type_annotation_visible(resolved)
        self._validate_vref_annotation(resolved)
        return resolved

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]:
        resolved = self.type_resolver.storage_type(annotation)
        self._check_type_annotation_visible(resolved)
        self._validate_vref_annotation(resolved)
        return self.type_resolver.members(resolved)

    def _validate_vref_annotation(self, annotation: str) -> None:
        for member in self.type_resolver.members(annotation):
            self._validate_vref_member(member)

    def _validate_vref_member(self, member: TypeKey) -> None:
        if member.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for arg in member.args:
                self._validate_vref_member(arg)
            return
        if member.kind != TypeKind.VREF:
            return
        if not member.args:
            raise TypeFlowError("vref target type must be explicit")
        for inner in type_members_from_storage_type(member.args[0]):
            name = str(inner)
            interface_name, bindings = self._interface_constraint(name)
            if name not in self.classes and interface_name not in self.interfaces:
                raise TypeFlowError(f"vref target '{inner}' must be a class or interface surface")
            if interface_name in self.interfaces:
                self._validate_interface_constraint_keys(name)
                missing = [
                    assoc_name
                    for assoc_name, default in self._interface_associated_types(interface_name).items()
                    if default is None and assoc_name not in bindings
                ]
                if missing:
                    raise TypeFlowError(
                        f"vref target '{inner}' is not closed; missing associated type binding(s): {', '.join(missing)}"
                    )

    def _check_type_annotation_visible(self, annotation: str) -> None:
        if self.current_module is None:
            return
        for member in self.type_resolver.members(annotation):
            self._check_type_visible(member)

    def _check_type_visible(self, typ: TypeKey) -> None:
        if typ.args:
            for arg in typ.args:
                self._check_type_visible(arg)
        if typ.module is not None:
            module_name = typ.module
        elif typ.name and "." in typ.name:
            module_name, _ = typ.name.split(".", 1)
        else:
            return
        if module_name == self.current_module:
            return
        current = self.modules.get(self.current_module)
        if current is not None and module_name in current.imports:
            return
        raise TypeFlowError(f"module '{self.current_module}' cannot use type '{typ}' without import")

    def _check_function_visible(self, lookup_name: str) -> None:
        if self.current_module is None or "." not in lookup_name:
            return
        module_name, _ = lookup_name.split(".", 1)
        if module_name == self.current_module:
            return
        current = self.modules.get(self.current_module)
        if current is not None and module_name in current.imports:
            return
        raise TypeFlowError(f"module '{self.current_module}' cannot access '{lookup_name}' without import")

    def _validate_class_inheritance(self) -> None:
        for class_def in self.classes.values():
            self._class_mro(class_def)

    def _class_mro(self, class_def: ClassDef, stack: tuple[str, ...] = ()) -> tuple[ClassDef, ...]:
        if class_def.name in stack:
            cycle = " -> ".join((*stack, class_def.name))
            raise TypeFlowError(f"cyclic class inheritance: {cycle}")
        result = [class_def]
        for base_name in class_def.bases:
            base = self.classes.get(base_name)
            if base is None:
                raise TypeFlowError(f"class '{class_def.name}' extends unknown base '{base_name}'")
            result.extend(self._class_mro(base, (*stack, class_def.name)))
        deduped: list[ClassDef] = []
        for item in result:
            if item.name not in {existing.name for existing in deduped}:
                deduped.append(item)
        return tuple(deduped)

    def _class_is_subclass(self, actual_name: str, expected_name: str) -> bool:
        class_def = self.classes.get(actual_name)
        if class_def is None:
            return False
        return any(base.name == expected_name for base in self._class_mro(class_def))

    def _validate_interface_inheritance(self) -> None:
        for interface in self.interfaces.values():
            self._interface_mro(interface.name)

    def _interface_mro(self, interface_name: str, stack: tuple[str, ...] = ()) -> tuple[InterfaceDef, ...]:
        base_name, _ = self._interface_constraint(interface_name)
        interface = self.interfaces.get(base_name)
        if interface is None:
            raise TypeFlowError(f"unknown interface '{interface_name}'")
        if base_name in stack:
            cycle = " -> ".join((*stack, base_name))
            raise TypeFlowError(f"cyclic interface inheritance: {cycle}")
        result = [interface]
        for inherited in interface.bases:
            inherited_name, _ = self._interface_constraint(inherited)
            if inherited_name not in self.interfaces:
                raise TypeFlowError(f"interface '{base_name}' extends unknown interface '{inherited}'")
            result.extend(self._interface_mro(inherited_name, (*stack, base_name)))
        deduped: list[InterfaceDef] = []
        for item in result:
            if item.name not in {existing.name for existing in deduped}:
                deduped.append(item)
        return tuple(deduped)

    def _interface_satisfies(self, actual_name: str, expected_name: str) -> bool:
        actual_base, _ = self._interface_constraint(actual_name)
        expected_base, _ = self._interface_constraint(expected_name)
        if actual_base == expected_base:
            return True
        if actual_base not in self.interfaces or expected_base not in self.interfaces:
            return False
        return any(interface.name == expected_base for interface in self._interface_mro(actual_base))

    def _interface_associated_types(self, interface_name: str) -> dict[str, str | None]:
        merged: dict[str, str | None] = {}
        for interface in reversed(self._interface_mro(interface_name)):
            if interface.associated_types:
                merged.update(interface.associated_types)
        return merged

    def _interface_methods(self, interface_name: str) -> tuple[FunctionDef, ...]:
        by_name: dict[str, FunctionDef] = {}
        order: list[str] = []
        for interface in reversed(self._interface_mro(interface_name)):
            for method in interface.methods:
                if method.name not in by_name:
                    order.append(method.name)
                by_name[method.name] = method
        return tuple(by_name[name] for name in order)

    def _class_implements(self, class_def: ClassDef, interface_name: str) -> bool:
        target_name, required_bindings = self._interface_constraint(interface_name)
        if not any(
            self._interface_satisfies(self._interface_constraint(implemented)[0], target_name)
            for current in self._class_mro(class_def)
            for implemented in current.implements
        ):
            return False
        if not required_bindings:
            return True
        actual_bindings = self._class_associated_bindings_for_interface(class_def, target_name)
        return all(actual_bindings.get(name) == expected for name, expected in required_bindings.items())

    def _interface_constraint(self, interface_name: str) -> tuple[str, dict[str, str]]:
        if "[" not in interface_name or not interface_name.endswith("]"):
            return interface_name, {}
        base, raw_bindings = interface_name.split("[", 1)
        bindings: dict[str, str] = {}
        for item in self._split_constraint_items(raw_bindings[:-1]):
            if not item:
                continue
            if "=" not in item:
                return interface_name, {}
            name, value = item.split("=", 1)
            bindings[name.strip()] = self._resolve_annotation(value.strip()) or value.strip()
        return base.strip(), bindings

    def _split_constraint_items(self, text: str) -> tuple[str, ...]:
        parts: list[str] = []
        depth = 0
        start = 0
        for index, ch in enumerate(text):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append(text[start:index].strip())
                start = index + 1
        tail = text[start:].strip()
        if tail:
            parts.append(tail)
        return tuple(parts)

    def _class_associated_bindings_for_interface(self, class_def: ClassDef, interface_name: str) -> dict[str, str]:
        bindings: dict[str, str] = {}
        for name, annotation in self._interface_associated_types(interface_name).items():
            if annotation is not None:
                bindings[name] = self._resolve_annotation(annotation) or annotation
        for current in reversed(self._class_mro(class_def)):
            for implemented in current.implements:
                implemented_name, implemented_bindings = self._interface_constraint(implemented)
                if self._interface_satisfies(implemented_name, interface_name):
                    bindings.update(implemented_bindings)
            if current.associated_types:
                bindings.update(
                    {
                        name: self._resolve_annotation(annotation) or annotation
                        for name, annotation in current.associated_types.items()
                    }
                )
        return bindings

    def _substitute_associated_annotation(self, annotation: str | None, interface_name: str, class_def: ClassDef) -> str | None:
        if annotation is None:
            return None
        base_name, _ = self._interface_constraint(interface_name)
        bindings = self._class_associated_bindings_for_interface(class_def, base_name)
        result = annotation
        interface_names = sorted(
            (interface.name for interface in self._interface_mro(base_name)),
            key=len,
            reverse=True,
        ) or [base_name]
        for name, value in sorted(bindings.items(), key=lambda item: len(item[0]), reverse=True):
            for interface_ref in interface_names:
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
        return result

    def _validate_interface_implementations(self) -> None:
        for class_def in self.classes.values():
            for interface_name in class_def.implements:
                base_name, _ = self._interface_constraint(interface_name)
                interface = self.interfaces.get(base_name)
                if interface is None:
                    raise TypeFlowError(f"class '{class_def.name}' implements unknown interface '{interface_name}'")
                self._validate_interface_constraint_keys(interface_name)
                associated_types = self._interface_associated_types(base_name)
                if associated_types:
                    bindings = self._class_associated_bindings_for_interface(class_def, base_name)
                    missing = [
                        name
                        for name, default in associated_types.items()
                        if default is None and name not in bindings
                    ]
                    if missing:
                        raise TypeFlowError(
                            f"class '{class_def.name}' is missing associated type binding(s) for interface '{base_name}': {', '.join(missing)}"
                        )
                for requirement in self._interface_methods(base_name):
                    implementation = self._lookup_method(class_def, requirement.name)
                    if implementation is None:
                        raise TypeFlowError(
                            f"class '{class_def.name}' does not implement method '{requirement.name}' from interface '{interface_name}'"
                        )
                    if not self._signature_accepts_all_required_arities(implementation.params, requirement.params):
                        raise TypeFlowError(
                            f"class '{class_def.name}' method '{requirement.name}' has incompatible arity for interface '{interface_name}'"
                        )
                    self._validate_interface_method_signature(class_def, interface_name, requirement, implementation)

    def _validate_interface_method_signature(
        self,
        class_def: ClassDef,
        interface_name: str,
        requirement: FunctionDef,
        implementation: FunctionDef,
    ) -> None:
        base_interface_name, _ = self._interface_constraint(interface_name)
        for index, (required_param, implemented_param) in enumerate(zip(requirement.params, implementation.params)):
            required_annotation = self._resolve_annotation(
                self._substitute_associated_annotation(required_param.annotation, interface_name, class_def)
            )
            implemented_annotation = self._resolve_annotation(implemented_param.annotation)
            if required_annotation is None or implemented_annotation is None:
                continue
            interface_self_types = {interface.name for interface in self._interface_mro(base_interface_name)}
            if index == 0 and required_annotation in interface_self_types and implemented_annotation == class_def.name:
                continue
            if not self._annotation_assignable_to(required_annotation, implemented_annotation):
                raise TypeFlowError(
                    f"class '{class_def.name}' method '{requirement.name}' parameter '{implemented_param.name}' is incompatible with interface '{interface_name}'"
                )
        required_return = self._resolve_annotation(
            self._substitute_associated_annotation(requirement.return_annotation, interface_name, class_def)
        )
        implemented_return = self._resolve_annotation(implementation.return_annotation)
        if required_return is None:
            self._validate_interface_method_effects(class_def, interface_name, requirement, implementation)
            return
        if implemented_return is None or not self._annotation_assignable_to(implemented_return, required_return):
            raise TypeFlowError(
                f"class '{class_def.name}' method '{requirement.name}' return type is incompatible with interface '{interface_name}'"
            )
        self._validate_interface_method_effects(class_def, interface_name, requirement, implementation)

    def _validate_interface_method_effects(
        self,
        class_def: ClassDef,
        interface_name: str,
        requirement: FunctionDef,
        implementation: FunctionDef,
    ) -> None:
        required_effects = requirement.declared_effects or EffectSet.empty()
        implemented_effects = implementation.declared_effects
        if implemented_effects is None:
            implemented_effects = self._infer_method_effects(class_def, interface_name, implementation)
        if not self._effect_subset(implemented_effects, required_effects):
            raise TypeFlowError(
                f"class '{class_def.name}' method '{requirement.name}' effects are incompatible with interface '{interface_name}'"
            )

    def _infer_method_effects(self, class_def: ClassDef, interface_name: str, method: FunctionDef) -> EffectSet:
        receiver = AbstractValue.of_type(
            class_def.name,
            object_ids=(f"effect:{class_def.name}:{method.name}:self",),
            origin=f"effect receiver {class_def.name}",
        )
        args: list[AbstractValue] = []
        for param in method.params[1:]:
            annotation = self._substitute_associated_annotation(param.annotation, interface_name, class_def)
            resolved = self._resolve_annotation(annotation) or annotation
            if resolved is None or resolved == "unknown":
                args.append(AbstractValue.unknown(origin=f"effect param {param.name}"))
            else:
                object_ids = (
                    (f"effect:{class_def.name}:{method.name}:{param.name}",)
                    if self._is_heap_annotation(resolved)
                    else ()
                )
                args.append(
                    AbstractValue.of_type(
                        resolved,
                        object_ids=object_ids,
                        origin=f"effect param {param.name}",
                    )
                )
        prepared = self._prepare_method_call(method, receiver, args)
        if prepared is None:
            return EffectSet.empty()
        specialized, narrowed_receiver, narrowed_args = prepared
        _ = self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_args)
        call_args = [narrowed_receiver, *narrowed_args]
        summary = self._summaries.get(self._method_key(class_def, specialized, call_args))
        return summary.effects if summary is not None else EffectSet.empty()

    def _is_heap_annotation(self, annotation: str) -> bool:
        try:
            typ = self.type_resolver.resolve(annotation)
        except ValueError:
            return False
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            return any(self._is_heap_annotation(str(member)) for member in typ.args)
        return typ.kind in {TypeKind.CLASS, TypeKind.LIST, TypeKind.DICT, TypeKind.SET, TypeKind.ARRAY}

    def _effect_subset(self, actual: EffectSet, allowed: EffectSet) -> bool:
        if not actual.mutates_params <= allowed.mutates_params:
            return False
        if not actual.escapes_params <= allowed.escapes_params:
            return False
        if not actual.consumes_params <= allowed.consumes_params:
            return False
        return not actual.raises_stop_iteration or allowed.raises_stop_iteration

    def _signature_accepts_all_required_arities(
        self,
        implementation: tuple[FunctionParam, ...],
        requirement: tuple[FunctionParam, ...],
    ) -> bool:
        impl_min, impl_max = self._accepted_positional_arity_range(implementation)
        req_min, req_max = self._accepted_positional_arity_range(requirement)
        return impl_min <= req_min and impl_max >= req_max

    def _accepted_positional_arity_range(self, params: tuple[FunctionParam, ...]) -> tuple[int, int]:
        required = sum(1 for param in params if param.default is None)
        return required, len(params)

    def _register_function(self, name: str, function: FunctionDef) -> None:
        self.functions.setdefault(name, []).append(function)

    def _function_key(self, function: FunctionDef, args: list[AbstractValue]) -> FunctionKey:
        return FunctionKey(
            name=function.name,
            arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in args),
            module=function.module,
            param_signature=tuple(param.annotation for param in function.params),
        )

    def _narrow_args_for_params(self, function: FunctionDef, args: list[AbstractValue]) -> list[AbstractValue] | None:
        if len(args) != len(function.params):
            return None
        type_params = set(function.type_params)
        generic_bindings: dict[str, TypeSet] = {}
        narrowed: list[AbstractValue] = []
        for param, arg in zip(function.params, args, strict=True):
            if param.annotation is None or arg.type_set.is_top:
                narrowed.append(arg)
                continue
            if type_params and self._annotation_contains_generic(param.annotation, type_params):
                pattern = self.type_resolver.resolve(param.annotation)
                if not self._bind_generic_annotation(pattern, arg.type_set, type_params, generic_bindings):
                    return None
                narrowed.append(arg)
                continue
            narrowed_set = self._narrow_type_set_to_annotation(arg.type_set, param.annotation)
            if narrowed_set.is_bottom:
                return None
            narrowed.append(arg.with_type_set(narrowed_set, origin=f"overload {function.name}"))
        for generic_name, bound in function.type_param_bounds.items():
            binding = generic_bindings.get(generic_name)
            if binding is not None and not self._type_set_assignable_to(binding, bound):
                return None
        return narrowed

    def _specialize_function(self, function: FunctionDef, args: list[AbstractValue]) -> FunctionDef:
        if not function.type_params:
            return function
        type_params = set(function.type_params)
        bindings: dict[str, TypeSet] = {}
        for param, arg in zip(function.params, args, strict=True):
            if param.annotation is None:
                continue
            pattern = self.type_resolver.resolve(param.annotation)
            self._bind_generic_annotation(pattern, arg.type_set, type_params, bindings)
        if not bindings:
            return function
        storage_bindings = {
            name: binding.to_storage_type()
            for name, binding in bindings.items()
        }
        params = tuple(
            replace(param, annotation=self._substitute_annotation(param.annotation, storage_bindings))
            for param in function.params
        )
        return_annotation = self._substitute_annotation(function.return_annotation, storage_bindings)
        return replace(
            function,
            params=params,
            return_annotation=return_annotation,
            type_params=(),
        )

    def _annotation_contains_generic(self, annotation: str, type_params: set[str]) -> bool:
        return self._type_contains_generic(self.type_resolver.resolve(annotation), type_params)

    def _type_contains_generic(self, typ: TypeKey, type_params: set[str]) -> bool:
        if self._generic_name_for_type(typ, type_params) is not None:
            return True
        return any(self._type_contains_generic(arg, type_params) for arg in typ.args)

    def _bind_generic_annotation(
        self,
        pattern: TypeKey,
        actual: TypeSet,
        type_params: set[str],
        bindings: dict[str, TypeSet],
    ) -> bool:
        if actual.is_bottom:
            return True
        if actual.is_top:
            return True
        for actual_member in actual.members:
            if not self._bind_generic_member(pattern, actual_member, type_params, bindings):
                return False
        return True

    def _bind_generic_member(
        self,
        pattern: TypeKey,
        actual: TypeKey,
        type_params: set[str],
        bindings: dict[str, TypeSet],
    ) -> bool:
        generic_name = self._generic_name_for_type(pattern, type_params)
        if generic_name is not None:
            value = TypeSet.of(actual)
            bindings[generic_name] = (
                bindings[generic_name].join(value, max_members=self.max_variant_members)
                if generic_name in bindings
                else value
            )
            return True
        if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for option in pattern.args:
                trial = dict(bindings)
                if self._bind_generic_member(option, actual, type_params, trial):
                    bindings.update(trial)
                    return True
            return False
        if pattern.args:
            if pattern.kind != actual.kind or len(pattern.args) != len(actual.args):
                return False
            for pattern_arg, actual_arg in zip(pattern.args, actual.args, strict=True):
                if not self._bind_generic_member(pattern_arg, actual_arg, type_params, bindings):
                    return False
            return True
        return self._type_assignable_to(actual, pattern)

    def _generic_name_for_type(self, typ: TypeKey, type_params: set[str] | None = None) -> str | None:
        if typ.kind != TypeKind.CLASS or not typ.name:
            return None
        if type_params is not None:
            return typ.name if typ.name in type_params else None
        return self._callable_generic_name(typ)

    def _substitute_annotation(self, annotation: str | None, bindings: dict[str, str]) -> str | None:
        if annotation is None:
            return None
        return str(self._substitute_type_key(self.type_resolver.resolve(annotation), bindings))

    def _substitute_type_key(self, typ: TypeKey, bindings: dict[str, str]) -> TypeKey:
        generic_name = self._generic_name_for_type(typ, set(bindings))
        if generic_name is not None:
            return parse_type(bindings[generic_name])
        if not typ.args:
            return typ
        return TypeKey(
            typ.kind,
            name=typ.name,
            args=tuple(self._substitute_type_key(arg, bindings) for arg in typ.args),
            module=typ.module,
        )

    def _check_assignable(self, expected: str, actual: AbstractValue) -> None:
        if actual.type_set.is_top:
            return
        if self._empty_container_assignable_to(actual, expected):
            return
        if self._coerce_numeric_literal_to_declared_primitive(self._annotation_members(expected), actual) is not None:
            return
        if not self._type_set_assignable_to(actual.type_set, expected):
            raise TypeFlowError(
                f"cannot assign {actual.type_set.to_storage_type()} to {expected}"
            )

    def _coerce_value_for_declared_storage(self, expected: str, actual: AbstractValue) -> AbstractValue:
        if self._empty_container_assignable_to(actual, expected):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(expected)),
                storage_type=expected,
                object_ids=actual.object_ids,
                ref_targets=actual.ref_targets,
                local_ref_targets=actual.local_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        expected_members = self._annotation_members(expected)
        primitive = self._coerce_numeric_literal_to_declared_primitive(expected_members, actual)
        if primitive is not None:
            return primitive
        if not expected_members or not all(member.kind == TypeKind.VREF for member in expected_members):
            if len(expected_members) == 1 and expected_members[0].kind == TypeKind.UREF and not expected_members[0].args:
                return AbstractValue.from_type_set(
                    TypeSet.of("uref"),
                    storage_type="uref",
                    ref_targets=actual.ref_targets,
                    local_ref_targets=actual.local_ref_targets,
                    origin="declared storage uref",
                )
            return actual
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(expected_members),
            storage_type=expected,
            object_ids=actual.object_ids,
            ref_targets=actual.ref_targets,
            local_ref_targets=actual.local_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"declared storage {expected}",
        )

    def _coerce_numeric_literal_to_declared_primitive(
        self,
        expected_members: tuple[TypeKey, ...],
        actual: AbstractValue,
    ) -> AbstractValue | None:
        if len(expected_members) != 1 or actual.const_value is UNKNOWN_CONST:
            return None
        expected = expected_members[0]
        if expected.kind != TypeKind.PRIMITIVE or not self._primitive_is_numeric(expected):
            return None
        if expected in _INTEGER_PRIMITIVES and actual.type_set.is_singleton and actual.type_set.singleton == parse_type("int64"):
            if not isinstance(actual.const_value, int) or isinstance(actual.const_value, bool):
                return None
            if not self._integer_literal_fits_primitive(actual.const_value, expected):
                raise TypeFlowError(f"integer literal {actual.const_value} does not fit {expected}")
            return replace(
                AbstractValue.of_type(expected, const_value=actual.const_value, origin=f"declared storage {expected}"),
                object_ids=actual.object_ids,
                ref_targets=actual.ref_targets,
                local_ref_targets=actual.local_ref_targets,
                callable_ids=actual.callable_ids,
            )
        if expected in _FLOAT_PRIMITIVES and actual.type_set.is_singleton and actual.type_set.singleton == parse_type("float64"):
            if not isinstance(actual.const_value, float):
                return None
            return replace(
                AbstractValue.of_type(expected, const_value=actual.const_value, origin=f"declared storage {expected}"),
                object_ids=actual.object_ids,
                ref_targets=actual.ref_targets,
                local_ref_targets=actual.local_ref_targets,
                callable_ids=actual.callable_ids,
            )
        return None

    def _empty_container_assignable_to(self, actual: AbstractValue, expected: str) -> bool:
        if actual.const_value != ():
            return False
        if actual.type_set.is_top or actual.type_set.is_bottom or len(actual.type_set.members) != 1:
            return False
        actual_type = next(iter(actual.type_set.members))
        if actual_type.kind not in {TypeKind.LIST, TypeKind.SET, TypeKind.DICT}:
            return False
        if not all(arg.kind == TypeKind.UNKNOWN for arg in actual_type.args):
            return False
        expected_members = self._annotation_members(expected)
        return bool(expected_members) and all(member.kind == actual_type.kind for member in expected_members)

    def _type_set_assignable_to(self, actual: TypeSet, expected: str) -> bool:
        if actual.is_bottom:
            return True
        if actual.is_top:
            return True
        for actual_type in actual.members:
            if not self._type_assignable_to_any(actual_type, self._annotation_members(expected)):
                return False
        return True

    def _annotation_assignable_to(self, actual: str, expected: str) -> bool:
        return self._type_set_assignable_to(TypeSet.from_iterable(self._annotation_members(actual)), expected)

    def _type_assignable_to_any(self, actual_type: TypeKey, expected_members: tuple[TypeKey, ...]) -> bool:
        return any(self._type_assignable_to(actual_type, expected) for expected in expected_members)

    def _type_assignable_to(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        if actual_type == expected_type:
            return True
        if actual_type == parse_type("NoneType") and expected_type.kind in {TypeKind.REF, TypeKind.VREF, TypeKind.UREF}:
            return True
        if expected_type.kind == TypeKind.UREF and not expected_type.args:
            return actual_type.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
        if expected_type.kind == TypeKind.UNION_CONSTRAINT:
            return self._type_assignable_to_any(actual_type, expected_type.args)
        if expected_type.kind == TypeKind.VARIANT:
            return self._type_assignable_to_any(actual_type, expected_type.args)
        if actual_type.kind == TypeKind.ARRAY and expected_type.kind == TypeKind.ARRAY and expected_type.name not in {None, "..."} and actual_type.name != expected_type.name:
            return False
        if actual_type.kind == TypeKind.CALLABLE and expected_type.kind == TypeKind.CALLABLE:
            return self._callable_assignable_to(actual_type, expected_type)
        if actual_type.kind == expected_type.kind and actual_type.args and len(actual_type.args) == len(expected_type.args):
            return self._generic_type_args_assignable(actual_type, expected_type)
        expected_name = str(expected_type)
        if expected_name in self.classes and self._class_is_subclass(str(actual_type), expected_name):
            return True
        interface_name, _ = self._interface_constraint(expected_name)
        if interface_name in self.interfaces:
            self._validate_interface_constraint_keys(expected_name)
            class_def = self.classes.get(str(actual_type))
            if class_def is not None and self._class_implements(class_def, expected_name):
                return True
            return str(actual_type) == expected_name
        return False

    def _validate_interface_constraint_keys(self, interface_ref: str) -> None:
        interface_name, bindings = self._interface_constraint(interface_ref)
        if interface_name not in self.interfaces or not bindings:
            return
        allowed = set(self._interface_associated_types(interface_name))
        unknown = sorted(name for name in bindings if name not in allowed)
        if unknown:
            raise TypeFlowError(
                f"interface '{interface_name}' has no associated type binding(s): {', '.join(unknown)}"
            )

    def _generic_type_args_assignable(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        invariant_kinds = {
            TypeKind.LIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.REF,
            TypeKind.UREF,
        }
        if actual_type.kind in invariant_kinds:
            return actual_type.args == expected_type.args
        return all(
            self._type_assignable_to(actual_arg, expected_arg)
            for actual_arg, expected_arg in zip(actual_type.args, expected_type.args, strict=True)
        )

    def _callable_assignable_to(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        if len(actual_type.args) != len(expected_type.args):
            return False
        actual_params = actual_type.args[:-1]
        expected_params = expected_type.args[:-1]
        if not all(
            self._type_assignable_to(expected_param, actual_param)
            for actual_param, expected_param in zip(actual_params, expected_params, strict=True)
        ):
            return False
        if not self._type_assignable_to(actual_type.args[-1], expected_type.args[-1]):
            return False
        return self._effect_subset(self._callable_effects(actual_type), self._callable_effects(expected_type))

    def _narrow_type_set_to_annotation(self, actual: TypeSet, expected: str) -> TypeSet:
        if actual.is_bottom:
            return TypeSet.bottom()
        if actual.is_top:
            return self._expand_target_type_set(TypeSet.from_iterable(self._annotation_members(expected)))
        kept = [
            member
            for member in actual.members
            if self._type_assignable_to_any(member, self._annotation_members(expected))
        ]
        return TypeSet.from_iterable(kept)

    def _expand_target_type_set(self, target: TypeSet) -> TypeSet:
        if target.is_top or target.is_bottom:
            return target
        expanded = target
        for member in target.members:
            interface_name, _ = self._interface_constraint(str(member))
            interface = self.interfaces.get(interface_name)
            if interface is not None:
                implementors = [
                    class_def.name
                    for class_def in self.classes.values()
                    if self._class_implements(class_def, str(member))
                ]
                expanded = expanded.join(TypeSet.from_iterable(implementors), max_members=self.max_variant_members)
                continue
            if str(member) in self.classes:
                subclasses = [
                    class_def.name
                    for class_def in self.classes.values()
                    if self._class_is_subclass(class_def.name, str(member))
                ]
                expanded = expanded.join(TypeSet.from_iterable(subclasses), max_members=self.max_variant_members)
        return expanded

    def _widen_env(self, env: TypeEnv) -> TypeEnv:
        widened = env
        for name, binding in env.bindings.items():
            if binding.value.type_set.is_top:
                continue
            if len(binding.value.type_set.members) > self.max_variant_members:
                bound = self._widen_bound_for_binding(binding)
                value = replace(
                    AbstractValue.unknown(origin=f"widen {name}", bound=bound),
                    storage_type=binding.storage_type or "unknown",
                )
                widened = widened.assign(
                    name,
                    value,
                    declared_type=binding.declared_type,
                    storage_type=binding.storage_type or "unknown",
                    initialized=binding.initialized,
                )
        return widened

    def _widen_bound_for_binding(self, binding: BindingFact) -> TypeKey | None:
        storage_type = binding.declared_type or binding.storage_type
        if storage_type in {None, "unknown", "never"}:
            return None
        try:
            return parse_type(storage_type)
        except ValueError:
            return None

    def _apply_policy(self, result: TypeFlowResult) -> None:
        for name, binding in sorted(result.env.bindings.items()):
            if binding.declared_type is not None:
                continue
            if not _is_variant_candidate(binding.value):
                continue
            self._handle_variant_policy(
                self.policy.implicit_local_variant,
                f"implicit local variant inferred for '{name}': {binding.value.type_set.to_storage_type()}",
            )
        if _is_variant_candidate(result.return_value):
            self._handle_variant_policy(
                self.policy.implicit_return_variant,
                f"implicit return variant inferred: {result.return_value.type_set.to_storage_type()}",
            )

    def _handle_variant_policy(self, policy: VariantPolicy, message: str) -> None:
        if policy == VariantPolicy.ALLOW:
            return
        if policy == VariantPolicy.SUGGEST:
            self._append_diagnostic_once(f"{message}; add an explicit variant annotation to materialize it")
            return
        if policy == VariantPolicy.REJECT:
            raise TypeFlowError(f"{message}; explicit variant annotation required")

    def _append_diagnostic_once(self, message: str) -> None:
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _apply_lowering_validation(self, result: TypeFlowResult) -> None:
        issues = result.lowering_issues()
        if not issues:
            return
        messages = [f"{issue.subject}: {issue.message}" for issue in issues]
        if self.policy.validate_lowering_ready:
            raise TypeFlowError("typeflow result is not ready for lowering: " + "; ".join(messages))
        self.diagnostics.extend(f"lowering validation: {message}" for message in messages)

    def _expr_may_raise_stop_iteration(self, expr: Expr) -> bool:
        if isinstance(expr, Call):
            if any(self._expr_may_raise_stop_iteration(arg) for arg in expr.args):
                return True
            if any(self._expr_may_raise_stop_iteration(value) for _, value in expr.kwargs):
                return True
            if any(self._expr_may_raise_stop_iteration(_kwstar_value(value)) for value in expr.kwarg_unpacks):
                return True
            for function in self.functions.get(expr.name, ()):
                if self._function_may_raise_stop_iteration(function):
                    return True
            return False
        if isinstance(expr, MethodCall):
            return (
                self._expr_may_raise_stop_iteration(expr.receiver)
                or any(self._expr_may_raise_stop_iteration(arg) for arg in expr.args)
                or any(self._expr_may_raise_stop_iteration(value) for _, value in expr.kwargs)
                or any(self._expr_may_raise_stop_iteration(_kwstar_value(value)) for value in expr.kwarg_unpacks)
            )
        if isinstance(expr, Invoke):
            return self._expr_may_raise_stop_iteration(expr.callable_expr) or any(
                self._expr_may_raise_stop_iteration(arg) for arg in expr.args
            )
        if isinstance(expr, NewObject):
            if any(self._expr_may_raise_stop_iteration(arg) for arg in expr.args):
                return True
            if any(self._expr_may_raise_stop_iteration(value) for _, value in expr.kwargs):
                return True
            if any(self._expr_may_raise_stop_iteration(_kwstar_value(value)) for value in expr.kwarg_unpacks):
                return True
            class_def = self.classes.get(expr.class_name)
            if class_def is not None:
                init = self._lookup_method(class_def, "__init__")
                return init is not None and self._function_may_raise_stop_iteration(init)
            return False
        if isinstance(expr, ConditionalExpr):
            return (
                self._expr_may_raise_stop_iteration(expr.condition)
                or self._expr_may_raise_stop_iteration(expr.true_expr)
                or self._expr_may_raise_stop_iteration(expr.false_expr)
            )
        if isinstance(expr, BinOp):
            return self._expr_may_raise_stop_iteration(expr.left) or self._expr_may_raise_stop_iteration(expr.right)
        if isinstance(expr, UnaryOp):
            return self._expr_may_raise_stop_iteration(expr.operand)
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral)):
            return any(self._expr_may_raise_stop_iteration(element) for element in expr.elements)
        if isinstance(expr, ArrayLiteral):
            return any(self._expr_may_raise_stop_iteration(element) for element in expr.elements)
        if isinstance(expr, DictLiteral):
            return any(
                self._expr_may_raise_stop_iteration(key) or self._expr_may_raise_stop_iteration(value)
                for key, value in expr.entries
            )
        if isinstance(expr, FieldAccess):
            return self._expr_may_raise_stop_iteration(expr.receiver)
        if isinstance(expr, IndexAccess):
            return self._expr_may_raise_stop_iteration(expr.receiver) or self._expr_may_raise_stop_iteration(expr.index)
        if isinstance(expr, SliceExpr):
            return any(
                part is not None and self._expr_may_raise_stop_iteration(part)
                for part in (expr.start, expr.stop, expr.step)
            )
        if isinstance(expr, RefOf):
            return self._expr_may_raise_stop_iteration(expr.target)
        if isinstance(expr, Deref):
            return self._expr_may_raise_stop_iteration(expr.ref)
        if isinstance(expr, (TypeOf, HasAttr, IsInstance, TypeIs)):
            return self._expr_may_raise_stop_iteration(expr.expr)
        if isinstance(expr, TuplePatternMatch):
            return self._expr_may_raise_stop_iteration(expr.subject)
        if isinstance(expr, ClassPatternMatch):
            return self._expr_may_raise_stop_iteration(expr.subject)
        if isinstance(expr, LiteralPatternMatch):
            return self._expr_may_raise_stop_iteration(expr.subject) or self._expr_may_raise_stop_iteration(expr.literal)
        if isinstance(expr, StarArg):
            return self._expr_may_raise_stop_iteration(expr.value)
        if isinstance(expr, KwStarArg):
            return self._expr_may_raise_stop_iteration(expr.value)
        if isinstance(expr, Move):
            return self._expr_may_raise_stop_iteration(expr.target)
        return False

    def _function_may_raise_stop_iteration(self, function: FunctionDef) -> bool:
        if function.declared_effects is not None and function.declared_effects.raises_stop_iteration:
            return True
        return self._stmts_contain_stop_iteration_raise(function.body)

    def _stmts_contain_stop_iteration_raise(self, statements: Iterable[Stmt]) -> bool:
        for stmt in statements:
            if isinstance(stmt, Raise) and stmt.value is not None and self._is_stop_iteration_expr(stmt.value):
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

    def _is_stop_iteration_expr(self, expr: Expr) -> bool:
        if isinstance(expr, Name):
            return expr.name == "StopIteration"
        if isinstance(expr, Call):
            return expr.name == "StopIteration" and not expr.args and not expr.kwargs and not expr.kwarg_unpacks
        return False


def _is_variant_candidate(value: AbstractValue) -> bool:
    return not value.type_set.is_top and not value.type_set.is_bottom and len(value.type_set.members) > 1


def _is_static_dict_key(value: object) -> bool:
    if value is UNKNOWN_CONST:
        return False
    if isinstance(value, float) and value != value:
        return False
    return isinstance(value, (str, int, bool, float))


def _summary_param_object_id(key: FunctionKey, index: int) -> str:
    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    return f"summary-param:{module}:{key.name}:{signature}:{args}:{index}"


def _kwstar_value(expr: Expr) -> Expr:
    if isinstance(expr, KwStarArg):
        return expr.value
    return expr


def _target_names(target: str | tuple[str, ...]) -> tuple[str, ...]:
    return (target,) if isinstance(target, str) else target


def _operator_method_name(op: str) -> str | None:
    return {
        "+": "__add__",
        "-": "__sub__",
        "*": "__mul__",
        "/": "__truediv__",
        "//": "__floordiv__",
        "%": "__mod__",
        "&": "__and__",
        "|": "__or__",
        "^": "__xor__",
        "<<": "__lshift__",
        ">>": "__rshift__",
        "==": "__eq__",
        "!=": "__ne__",
        "<": "__lt__",
        "<=": "__le__",
        ">": "__gt__",
        ">=": "__ge__",
    }.get(op)


def _slice_const(expr: Expr | None) -> int | None:
    if expr is None:
        return None
    if isinstance(expr, Literal) and isinstance(expr.value, int):
        return expr.value
    return None
