"""Abstract execution engine for the experimental typeflow domain."""

from __future__ import annotations

import math
from copy import deepcopy
from collections import deque
from dataclasses import dataclass, field, fields as dataclass_fields, is_dataclass, replace
from typing import Iterable, Sequence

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
from typeflow.functions import EffectSet, FunctionDef, FunctionKey, FunctionParam, FunctionSummary, ModuleDef, ModuleSummary, SummaryStatus
from typeflow.policy import TypeFlowPolicy, VariantPolicy
from typeflow.types import TypeAliasResolver, TypeKey, parse_type, storage_type_from_members
from typeflow.types import TypeKind, type_members_from_storage_type, variant_members_in_source_order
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
    ForIterableNonEmpty,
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
    LocalFunctionExpr,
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


_NOT_CREF_PARAM = object()
_DYNAMIC_SLICE_BOUND = object()
_STATIC_SEARCH_MISSING = object()
_WIDENED_ALLOC_GENERATION = 1_000_000_000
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
_BOOL_PRIMITIVE = parse_type("bool")
_INTEGER_LIKE_PRIMITIVES = frozenset((*_INTEGER_PRIMITIVES, _BOOL_PRIMITIVE))
_FLOAT_PRIMITIVES = frozenset(parse_type(name) for name in ("float32", "float64"))
_DYNAMIC_KWARGS_NAME = "**dynamic"


@dataclass
class TypeFlowResult:
    env: TypeEnv
    return_value: AbstractValue = field(default_factory=AbstractValue.bottom)
    diagnostics: list[str] = field(default_factory=list)
    return_env: TypeEnv | None = None
    return_site_values: dict[int, AbstractValue] = field(default_factory=dict)

    @property
    def return_type(self) -> str | None:
        if self.return_value.type_set.is_bottom:
            return None
        return self.return_value.type_set.to_storage_type()

    def lowering_issues(self) -> tuple[ValidationIssue, ...]:
        return validate_lowering_ready(self.env, self.return_value, return_env=self.return_env)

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
    return_sites: dict[int, AbstractValue] = field(default_factory=dict)

    def join(self, other: "_BlockResult", *, max_members: int) -> "_BlockResult":
        return _BlockResult(
            env=self.env.join(other.env, max_members=max_members),
            returns=self.returns.join(other.returns, max_members=max_members),
            effect_env=self.effect_env.join(other.effect_env, max_members=max_members),
            return_sites=_join_return_site_values(self.return_sites, other.return_sites, max_members=max_members),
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
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_escape(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params | {index},
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_consume(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params | {index},
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_delete(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params | {index},
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_stop_iteration(self) -> None:
        self.effects = EffectSet(
            mutates_params=self.effects.mutates_params,
            escapes_params=self.effects.escapes_params,
            consumes_params=self.effects.consumes_params,
            deletes_params=self.effects.deletes_params,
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
        max_generic_specializations: int = 64,
    ):
        self.policy = policy or TypeFlowPolicy.research()
        self.max_variant_members = self.policy.max_variant_members if policy else max_variant_members
        self.max_loop_iterations = self.policy.max_loop_iterations if policy else max_loop_iterations
        self.max_static_iter_entries = self.policy.max_union_combinations
        self.max_summary_iterations = max_summary_iterations
        self.max_generic_specializations = (
            self.policy.max_generic_specializations if policy else max_generic_specializations
        )
        prepared_classes = tuple(self._class_with_declaring_module_methods(class_def) for class_def in classes)
        self.classes = {
            self._qualified_class_name(class_def): class_def
            for class_def in prepared_classes
        }
        self._classes_by_short_name: dict[str, list[ClassDef]] = {}
        for class_def in self.classes.values():
            self._classes_by_short_name.setdefault(class_def.name, []).append(class_def)
        self._classes_by_qualified_name: dict[str, ClassDef] = {}
        for class_def in self.classes.values():
            qualified = self._qualified_class_name(class_def)
            if qualified != class_def.name:
                self._classes_by_qualified_name[qualified] = class_def
            elif "." in class_def.name:
                self._classes_by_qualified_name[class_def.name] = class_def
        for short_name, matches in self._classes_by_short_name.items():
            if len(matches) == 1 and short_name not in self.classes:
                self.classes[short_name] = matches[0]
        prepared_interfaces = tuple(self._interface_with_declaring_module_methods(interface) for interface in interfaces)
        self.interfaces = {
            self._qualified_interface_name(interface): interface
            for interface in prepared_interfaces
        }
        self._interfaces_by_short_name: dict[str, list[InterfaceDef]] = {}
        for interface in self.interfaces.values():
            self._interfaces_by_short_name.setdefault(interface.name, []).append(interface)
        self._interfaces_by_qualified_name: dict[str, InterfaceDef] = {}
        for interface in self.interfaces.values():
            qualified = self._qualified_interface_name(interface)
            if qualified != interface.name:
                self._interfaces_by_qualified_name[qualified] = interface
            elif "." in interface.name:
                self._interfaces_by_qualified_name[interface.name] = interface
        for short_name, matches in self._interfaces_by_short_name.items():
            if len(matches) == 1 and short_name not in self.interfaces:
                self.interfaces[short_name] = matches[0]
        self.modules = {module.name: module for module in modules}
        self.type_resolver = TypeAliasResolver(self._combined_type_aliases(type_aliases, self.modules.values()))
        self.current_module: str | None = None
        self._validate_type_aliases()
        self._module_envs: dict[str, TypeEnv] = {}
        self._initializing_module_globals = False
        self.functions: dict[str, list[FunctionDef]] = {}
        self._summaries: dict[FunctionKey, FunctionSummary] = {}
        self._seeded_summary_keys: set[FunctionKey] = set()
        self._active_summaries: set[FunctionKey] = set()
        self._generic_specializations: dict[tuple[object, ...], set[tuple[object, ...]]] = {}
        self._allocation_sites: dict[object, str] = {}
        self._next_allocation_site = 0
        self._container_sites: dict[int, str] = {}
        self._next_container_site = 0
        self._lambda_sites: dict[int, str] = {}
        self._lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]] = {}
        self._lambda_captures: dict[str, frozenset[str]] = {}
        self._next_lambda_site = 0
        self._effect_stack: list[_EffectContext] = []
        self._stop_iteration_effect_stack: set[int] = set()
        self._static_callable_const_depth = 0
        self.diagnostics: list[str] = []
        for class_def in self._class_defs():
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
        self._validate_definition_storage_annotations()

    def _class_defs(self) -> tuple[ClassDef, ...]:
        result: list[ClassDef] = []
        seen: set[int] = set()
        for class_def in self.classes.values():
            key = id(class_def)
            if key not in seen:
                result.append(class_def)
                seen.add(key)
        return tuple(result)

    def _interface_defs(self) -> tuple[InterfaceDef, ...]:
        result: list[InterfaceDef] = []
        seen: set[int] = set()
        for interface in self.interfaces.values():
            key = id(interface)
            if key not in seen:
                result.append(interface)
                seen.add(key)
        return tuple(result)

    def _class_with_declaring_module_methods(self, class_def: ClassDef) -> ClassDef:
        if class_def.module is None:
            return class_def
        methods = tuple(
            method if method.module is not None else replace(method, module=class_def.module)
            for method in class_def.methods
        )
        return class_def if methods == class_def.methods else replace(class_def, methods=methods)

    def _interface_with_declaring_module_methods(self, interface: InterfaceDef) -> InterfaceDef:
        if interface.module is None:
            return interface
        methods = tuple(
            method if method.module is not None else replace(method, module=interface.module)
            for method in interface.methods
        )
        return interface if methods == interface.methods else replace(interface, methods=methods)

    def _qualified_class_name(self, class_def: ClassDef) -> str:
        if class_def.module is None or "." in class_def.name:
            return class_def.name
        return f"{class_def.module}.{class_def.name}"

    def _canonical_class_value_name(self, class_name: str, class_def: ClassDef) -> str:
        qualified = self._qualified_class_name(class_def)
        if "[" in class_name and class_name.endswith("]"):
            base, raw_args = class_name.split("[", 1)
            if self._class_type_base_matches(base, class_def):
                return f"{qualified}[{raw_args}"
        if "__" in class_name:
            base, raw_args = class_name.split("__", 1)
            if self._class_type_base_matches(base, class_def):
                return f"{qualified}__{raw_args}"
        if self._lookup_class_by_name(class_name) is class_def:
            return qualified
        return class_name

    def _class_type_base_matches(self, base: str, class_def: ClassDef) -> bool:
        return (
            self._canonical_class_identity_name(base) == self._canonical_class_identity_name(class_def.name)
            or self._lookup_class_by_name(base) is class_def
        )

    def _lookup_class_by_name(self, name: str, module: str | None = None) -> ClassDef | None:
        name = self._resolve_import_alias_name(name)
        direct = self._lookup_direct_class_name(name, module=module)
        if direct is not None:
            return direct
        if "[" in name and name.endswith("]"):
            concrete = self._lookup_direct_class_name(self._canonical_class_identity_name(name), module=module)
            if concrete is not None:
                return concrete
        parsed_name: TypeKey | None = None
        try:
            parsed_name = parse_type(name)
        except ValueError:
            parsed_name = None
        if parsed_name is not None and parsed_name.kind == TypeKind.CLASS and parsed_name.name:
            generic_base = parsed_name.name.split("[", 1)[0] if "[" in parsed_name.name else None
            if parsed_name.args:
                generic_base = parsed_name.name
            generic = self._lookup_class_by_name(generic_base, module=module) if generic_base else None
            if generic is not None:
                return generic
        if "__" in name:
            generic_base = name.split("__", 1)[0]
            generic = self._lookup_class_by_name(generic_base, module=module)
            if generic is not None:
                return generic
        return None

    def _lookup_direct_class_name(self, name: str, module: str | None = None) -> ClassDef | None:
        direct = self.classes.get(name)
        if direct is not None:
            return direct
        qualified = self._classes_by_qualified_name.get(name)
        if qualified is not None:
            return qualified
        if module is not None and "." not in name:
            qualified = self._classes_by_qualified_name.get(f"{module}.{name}")
            if qualified is not None:
                return qualified
        if self.current_module is not None and "." not in name:
            qualified = self._classes_by_qualified_name.get(f"{self.current_module}.{name}")
            if qualified is not None:
                return qualified
        matches = self._classes_by_short_name.get(name, ())
        if len(matches) == 1:
            return matches[0]
        return None

    def _qualified_interface_name(self, interface: InterfaceDef) -> str:
        if interface.module is None or "." in interface.name:
            return interface.name
        return f"{interface.module}.{interface.name}"

    def _lookup_interface_by_name(self, name: str, module: str | None = None) -> InterfaceDef | None:
        name = self._resolve_import_alias_name(name)
        direct = self.interfaces.get(name)
        if direct is not None:
            return direct
        qualified = self._interfaces_by_qualified_name.get(name)
        if qualified is not None:
            return qualified
        if module is not None and "." not in name:
            qualified = self._interfaces_by_qualified_name.get(f"{module}.{name}")
            if qualified is not None:
                return qualified
        if self.current_module is not None and "." not in name:
            qualified = self._interfaces_by_qualified_name.get(f"{self.current_module}.{name}")
            if qualified is not None:
                return qualified
        matches = self._interfaces_by_short_name.get(name, ())
        if len(matches) == 1:
            return matches[0]
        return None

    def _interface_name_matches(self, interface: InterfaceDef, name: str) -> bool:
        if interface.name == name or self._qualified_interface_name(interface) == name:
            return True
        target = self._lookup_interface_by_name(name)
        return target is interface

    def _validate_definition_storage_annotations(self) -> None:
        owner_method_ids: set[int] = set()
        for class_def in self._class_defs():
            self._validate_class_storage_annotations(class_def)
            owner_method_ids.update(id(method) for method in class_def.methods)
        for interface in self._interface_defs():
            self._validate_interface_storage_annotations(interface)
            owner_method_ids.update(id(method) for method in interface.methods)
        seen: set[int] = set()
        for overloads in self.functions.values():
            for function in overloads:
                key = id(function)
                if key in seen or key in owner_method_ids:
                    continue
                seen.add(key)
                self._validate_function_storage_annotations(function)

    def _validate_class_storage_annotations(self, class_def: ClassDef) -> None:
        previous_module = self.current_module
        self.current_module = class_def.module
        try:
            for field in class_def.fields:
                self._check_storage_hashability(field.annotation)
            for associated_type in (class_def.associated_types or {}).values():
                self._check_storage_hashability(associated_type)
            associated_types = self._soft_interface_associated_types(class_def) if self._is_soft_interface_class(class_def) else (class_def.associated_types or {})
            owner_refs = {class_def.name, self._qualified_class_name(class_def), "Self"}
            for method in class_def.methods:
                self._validate_owner_method_storage_annotations(method, associated_types, owner_refs)
        finally:
            self.current_module = previous_module

    def _validate_interface_storage_annotations(self, interface: InterfaceDef) -> None:
        previous_module = self.current_module
        self.current_module = interface.module
        try:
            for associated_type in (interface.associated_types or {}).values():
                self._check_storage_hashability(associated_type)
            associated_types = self._interface_associated_types(self._qualified_interface_name(interface))
            owner_refs = {interface.name, self._qualified_interface_name(interface), "Self"}
            for method in interface.methods:
                self._validate_owner_method_storage_annotations(method, associated_types, owner_refs)
        finally:
            self.current_module = previous_module

    def _validate_function_storage_annotations(self, function: FunctionDef) -> None:
        previous_module = self.current_module
        self.current_module = function.module
        try:
            for bound in function.type_param_bounds.values():
                self._check_storage_hashability(bound)
            for param in function.params:
                self._check_storage_hashability(param.annotation)
            self._check_storage_hashability(function.return_annotation)
        finally:
            self.current_module = previous_module

    def _validate_owner_method_storage_annotations(
        self,
        function: FunctionDef,
        associated_types: dict[str, str | None],
        owner_refs: set[str],
    ) -> None:
        bindings = {
            name: self._resolve_annotation(annotation) or annotation
            for name, annotation in associated_types.items()
            if annotation is not None
        }
        for bound in function.type_param_bounds.values():
            self._check_owner_method_storage_hashability(bound, bindings, set(associated_types), owner_refs)
        for param in function.params:
            self._check_owner_method_storage_hashability(param.annotation, bindings, set(associated_types), owner_refs)
        self._check_owner_method_storage_hashability(function.return_annotation, bindings, set(associated_types), owner_refs)

    def _check_owner_method_storage_hashability(
        self,
        annotation: str | None,
        bindings: dict[str, str],
        associated_names: set[str],
        owner_refs: set[str],
    ) -> None:
        if annotation is None:
            return
        resolved = self._substitute_owner_associated_annotation(annotation, bindings, owner_refs)
        if self._annotation_mentions_associated_placeholder(resolved, associated_names, owner_refs):
            return
        self._check_storage_hashability(resolved)

    def _substitute_owner_associated_annotation(
        self,
        annotation: str,
        bindings: dict[str, str],
        owner_refs: set[str],
    ) -> str:
        result = annotation
        for name, value in sorted(bindings.items(), key=lambda item: len(item[0]), reverse=True):
            for owner_ref in sorted(owner_refs, key=len, reverse=True):
                result = result.replace(f"{owner_ref}.{name}", value)
            if result == name:
                result = value
        if bindings:
            result = self._substitute_annotation(result, bindings) or result
        return result

    def _annotation_mentions_associated_placeholder(
        self,
        annotation: str,
        associated_names: set[str],
        owner_refs: set[str],
    ) -> bool:
        if not associated_names:
            return False
        try:
            typ = parse_type(annotation)
        except ValueError:
            return annotation in associated_names or any(
                annotation == f"{owner_ref}.{name}"
                for owner_ref in owner_refs
                for name in associated_names
            )
        return self._type_mentions_associated_placeholder(typ, associated_names, owner_refs)

    def _type_mentions_associated_placeholder(
        self,
        typ: TypeKey,
        associated_names: set[str],
        owner_refs: set[str],
    ) -> bool:
        if typ.kind == TypeKind.CLASS and typ.name is not None:
            if typ.name in associated_names:
                return True
            if any(typ.name == f"{owner_ref}.{name}" for owner_ref in owner_refs for name in associated_names):
                return True
        return any(self._type_mentions_associated_placeholder(arg, associated_names, owner_refs) for arg in typ.args)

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
            return_env=result.effect_env,
            return_site_values=dict(result.return_sites),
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

    def module_summary(self, module_name: str) -> ModuleSummary:
        module = self.modules.get(module_name)
        if module is None:
            raise TypeFlowError(f"unknown module '{module_name}'")
        env = self._initialize_module(module_name)
        globals_ = {
            stmt.name: binding
            for stmt in module.globals
            if isinstance(stmt, VarDecl)
            for binding in (env.lookup(stmt.name),)
            if binding is not None
        }
        summaries = tuple(
            summary
            for summary in self._summaries.values()
            if summary.key.module == module_name
        )
        return ModuleSummary(
            module_name,
            env,
            imports=module.imports,
            globals=globals_,
            function_summaries=summaries,
        )

    def seed_module_summary(self, summary: ModuleSummary) -> None:
        """Seed cached module env and solved function summaries into this engine."""

        if summary.name not in self.modules:
            raise TypeFlowError(f"unknown module '{summary.name}'")
        self._module_envs[summary.name] = summary.env
        for function_summary in summary.function_summaries:
            if function_summary.status == SummaryStatus.SOLVED:
                self._summaries[function_summary.key] = deepcopy(function_summary)
                self._seeded_summary_keys.add(function_summary.key)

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
            return_env=result.effect_env,
            return_site_values=dict(result.return_sites),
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
            return self._static_exception_class_types(value.class_name)
        if isinstance(value, Call):
            return self._static_exception_class_types(value.name)
        if isinstance(value, UnsafeCast):
            return tuple(self._annotation_members(value.target_type))
        return None

    def _static_exception_class_types(self, name: str) -> tuple[TypeKey, ...] | None:
        resolved_name = self._resolve_import_alias_name(name)
        if self._lookup_class_by_name(resolved_name) is None:
            return None
        return tuple(self._annotation_members(resolved_name))

    def _initialize_module(self, module_name: str, stack: tuple[str, ...] = ()) -> TypeEnv:
        cached = self._module_envs.get(module_name)
        if cached is not None:
            return cached
        if module_name in stack:
            cycle = " -> ".join((*stack, module_name))
            cycle_members = stack[stack.index(module_name):]
            if not any(self.modules[name].globals for name in cycle_members):
                return TypeEnv()
            raise TypeFlowError(f"cyclic module initialization: {cycle}")
        module = self.modules.get(module_name)
        if module is None:
            raise TypeFlowError(f"unknown module '{module_name}'")
        env = TypeEnv()
        for imported in module.imports:
            imported_env = self._initialize_module(imported, (*stack, module_name))
            env = env.overlay(imported_env)
        env = env.assign(
            "__name__",
            AbstractValue.of_type("str", origin=f"module metadata {module_name}.__name__"),
            declared_type="str",
            storage_type="str",
            initialized=True,
            scope="global",
        )
        previous_module = self.current_module
        previous_initializing = self._initializing_module_globals
        self.current_module = module_name
        self._initializing_module_globals = True
        self._module_envs[module_name] = env
        try:
            result = self._analyze_cfg(self._build_cfg(list(module.globals)), env)
        except Exception:
            if self._module_envs.get(module_name) == env:
                del self._module_envs[module_name]
            raise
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
            value = self._infer_call_named(
                expr.name,
                args,
                tuple(kwargs),
                current,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                call_site=f"call:{id(expr)}",
            )
            if self._next_call_is_definitely_exhausted(expr, args):
                return value, TypeEnv.unreachable()
            current = self._advance_static_next_iterator(expr, current)
            current = self._advance_alloc_generations_for_call(expr.name, args, current, call_site=f"call:{id(expr)}")
            return value, self._apply_call_effects_named(
                expr.name,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                call_site=f"call:{id(expr)}",
            )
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
            call_receiver = receiver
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
                    tuple(arg_exprs),
                    tuple(kwarg_exprs),
                    readonly_receiver=self._has_cref_receiver(receiver),
                    call_site=f"method:{id(expr)}",
                )
            else:
                call_receiver = self._method_call_surface_receiver(receiver, current, expr.method_name)
                value = self._infer_method_call_with_values(
                    expr,
                    call_receiver,
                    args,
                    current,
                    tuple(arg_exprs),
                    readonly_receiver=self._has_cref_receiver(receiver),
                    call_site=f"method:{id(expr)}",
                )
            return value, self._apply_method_call_effects_named(
                expr,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                [call_receiver, *args],
                tuple(kwargs),
                current,
                call_site=f"method:{id(expr)}",
            )
        if isinstance(expr, Invoke):
            current = env
            callable_value, current = self._infer_expr_for_statement(expr.callable_expr, current)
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
            value = self._infer_invoke_with_values(
                callable_value,
                args,
                tuple(arg_exprs),
                current,
                tuple(kwargs),
                tuple(kwarg_exprs),
                call_site=f"invoke:{id(expr)}",
            )
            return value, self._apply_invoke_effects(
                callable_value,
                tuple(arg_exprs),
                args,
                current,
                tuple(kwargs),
                tuple(kwarg_exprs),
                call_site=f"invoke:{id(expr)}",
            )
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
            value = self._infer_new_object_with_values(expr, args, tuple(kwargs), current, tuple(arg_exprs), tuple(kwarg_exprs))
            current = self._apply_constructor_effects(expr, value, tuple(arg_exprs), tuple(kwarg_exprs), args, tuple(kwargs), current)
            return value, current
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
            return self._infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}"), current
        if isinstance(expr, UnaryOp):
            operand, current = self._infer_expr_for_statement(expr.operand, env)
            operand = self._read_cref_value(operand, current)
            return self._infer_unaryop(expr.op, operand), current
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
            value = self._index_access_with_values(expr, receiver, index)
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
            return self._tuple_pattern_match_value(value, expr.elements), current
        if isinstance(expr, ClassPatternMatch):
            value, current = self._infer_expr_for_statement(expr.subject, env)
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
                value = self.infer_expr(arg_expr.value, env)
                expanded = self._expand_star_arg(value)
                args.extend(expanded)
                expanded_exprs.extend([arg_expr.value] * len(expanded))
            else:
                args.append(self.infer_expr(arg_expr, env))
                expanded_exprs.append(arg_expr)
        return args, expanded_exprs

    def _infer_call_arg_for_statement(self, arg_expr: Expr, env: TypeEnv) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        if isinstance(arg_expr, StarArg):
            value, env = self._infer_expr_for_statement(arg_expr.value, env)
            expanded = self._expand_star_arg(value)
            return expanded, [arg_expr.value] * len(expanded), env
        value, env = self._infer_expr_for_statement(arg_expr, env)
        return [value], [arg_expr], env

    def _expand_star_arg(self, value: AbstractValue) -> list[AbstractValue]:
        if value.type_set.is_top:
            raise TypeFlowError("dynamic *args requires a statically known tuple/list value")
        static_entries = self._static_star_arg_entries(value)
        if static_entries is not None:
            return [entry.with_type_set(entry.type_set, origin="*args") for entry in static_entries]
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

    def _advance_static_next_iterator(self, expr: Call, env: TypeEnv) -> TypeEnv:
        if expr.name != "next" or expr.kwargs or expr.kwarg_unpacks or len(expr.args) not in {1, 2}:
            return env
        iterator_expr = expr.args[0]
        if isinstance(iterator_expr, Name):
            binding = env.lookup(iterator_expr.name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                return env
            iterator_value = binding.value
        elif isinstance(iterator_expr, (FieldAccess, IndexAccess, Deref)):
            iterator_value = self.infer_expr(iterator_expr, env)
        else:
            return env
        entries = self._static_iter_entries(iterator_value)
        if not entries:
            return env
        remaining = tuple(entries[1:])
        value = replace(
            iterator_value,
            const_value=("iter_static", remaining),
            local_ref_targets=self._values_local_ref_targets(remaining),
        )
        if isinstance(iterator_expr, Name):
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
        return self._assign_index_value(iterator_expr.receiver, iterator_expr.index, value, env)

    def _next_call_is_definitely_exhausted(self, expr: Call, args: list[AbstractValue]) -> bool:
        if expr.name != "next" or expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1 or len(args) != 1:
            return False
        return self._static_iter_entries(args[0]) == ()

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
    ) -> tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]:
        source_expr = _kwstar_value(kwarg_unpack)
        value, env = self._infer_expr_for_statement(source_expr, env)
        expanded = self._expand_kwstar_arg(value)
        literal_exprs = self._kwstar_literal_value_exprs(source_expr)
        return expanded, [(name, literal_exprs.get(name, source_expr)) for name, _ in expanded], env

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
        return_sites: dict[int, AbstractValue] = {}
        for stmt in statements:
            if not current.reachable:
                break
            if isinstance(stmt, Return):
                if stmt.value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, current = self._infer_expr_for_statement(stmt.value, current)
                returns = returns.join(value, max_members=self.max_variant_members)
                return_sites[id(stmt)] = return_sites.get(id(stmt), AbstractValue.bottom()).join(
                    value,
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
        if current.reachable:
            effect_env = effect_env.join(current, max_members=self.max_variant_members)
        return _BlockResult(env=current, returns=returns, effect_env=effect_env, return_sites=return_sites)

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
        return_site_values: dict[int, AbstractValue] = {}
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

            if env.reachable and block.raise_value is not None and not self._is_stop_iteration_expr(block.raise_value):
                env = self._infer_raise_value_for_statement(block.raise_value, env)

            if block.returns:
                if block.return_value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, env = self._infer_expr_for_statement(block.return_value, env)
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
        )

    def _transfer_edge(self, edge: object, env: TypeEnv) -> TypeEnv:
        stop_iteration_expr = getattr(edge, "stop_iteration_expr", None)
        if stop_iteration_expr is not None and not self._expr_may_raise_stop_iteration(stop_iteration_expr, env):
            return TypeEnv.unreachable()
        if stop_iteration_expr is not None:
            env = self._apply_stop_iteration_prefix_effects(stop_iteration_expr, env)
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
            if nonempty is True:
                return effect_env if truthy is True else TypeEnv.unreachable()
            if nonempty is False:
                return TypeEnv.unreachable() if truthy is True else effect_env
            return effect_env
        true_env, false_env = self._refine_condition_for_statement(condition, env)
        return true_env if truthy is True else false_env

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
            if self._is_ref_like_type(typ):
                result = result.join(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    max_members=self.max_variant_members,
                )
            else:
                result = result.join(TypeSet.of(typ), max_members=self.max_variant_members)
        return result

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
        value, env = self._infer_expr_for_statement(stmt.initializer, env)
        annotation = self._resolve_annotation(stmt.annotation)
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
            return self._distribute_tuple_local_ref_targets(value, values)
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
        receiver_value = self.infer_expr(receiver, env)
        storage_type = self._field_assignment_storage_type(receiver_value, field_name, value)
        self._check_assignable(storage_type, value)
        root_name = self._field_assignment_root_name(receiver)
        if root_name is not None:
            self._record_param_mutation(root_name)
        stored = AbstractValue.from_type_set(
            value.type_set,
            storage_type=storage_type,
            object_ids=value.object_ids,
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
        current = receiver
        while isinstance(current, FieldAccess):
            current = current.receiver
        return current.name if isinstance(current, Name) else None

    def _assign_index(self, stmt: IndexAssign, env: TypeEnv) -> TypeEnv:
        value, env = self._infer_expr_for_statement(stmt.value, env)
        return self._assign_index_value(stmt.receiver, stmt.index, value, env)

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
        current = env.invalidate_value_fields(receiver_value)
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
                return self._replace_static_container_facts(receiver_expr, receiver, self._list_prefix_const(updated), env)
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None and _is_static_dict_key(index.const_value):
            updated_dict = [(key, item) for key, item in dict_entries if key != index.const_value]
            updated_dict.append((index.const_value, value))
            return self._replace_static_container_facts(receiver_expr, receiver, tuple(updated_dict), env)
        return self._clear_static_container_facts(receiver_expr, receiver, env, extra_values=(value,))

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
        updated = list(entries)
        selection = slice(start, stop, step)
        if step is not None and step != 1 and len(updated[selection]) != len(replacement):
            return None
        updated[selection] = list(replacement)
        return tuple(updated)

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
    ) -> tuple[AbstractValue, ...] | None:
        if target.const_value is UNKNOWN_CONST:
            return None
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

    def _static_list_sort_entries(self, entries: tuple[AbstractValue, ...]) -> tuple[AbstractValue, ...] | None:
        if any(entry.const_value is UNKNOWN_CONST for entry in entries):
            return None
        try:
            return tuple(sorted(entries, key=lambda entry: entry.const_value))
        except TypeError:
            return None

    def _static_list_search_result(
        self,
        name: str,
        receiver: AbstractValue,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        return self._static_sequence_search_result(name, self._static_list_entries(receiver), target, bounds)

    def _static_sequence_search_result(
        self,
        name: str,
        entries: tuple[AbstractValue, ...] | None,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        if entries is None or target.const_value is UNKNOWN_CONST:
            return None
        indices = tuple(range(len(entries)))
        if name == "index" and bounds:
            start = bounds[0]
            stop = bounds[1] if len(bounds) > 1 else None
            indices = indices[slice(start, stop)]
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
        if name in {"isascii", "isalnum", "isalpha", "isdecimal", "isdigit", "isnumeric", "isspace", "islower", "isupper"}:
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
            element_set = self._iter_element_type_set(args[0])
            if not self._type_set_assignable_to(element_set, "str"):
                raise TypeFlowError(f"str.join cannot accept element type {element_set.to_storage_type()} for str iterable")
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
        updates = self._static_iterable_entries(update_value)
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
        right_entries = self._static_iterable_entries(right)
        if left_entries is None or right_entries is None:
            return None
        left_values = [entry.const_value for entry in left_entries]
        right_values = [entry.const_value for entry in right_entries]
        if name == "union":
            if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
                return _join_static_set_entries(left_entries, right_entries)
            return self._static_set_update_entries(left_entries, right) or None
        if name == "intersection":
            if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
                return _join_static_set_entries(
                    tuple(entry for entry in left_entries if entry.const_value is UNKNOWN_CONST or entry.const_value in set(right_values)),
                    tuple(entry for entry in right_entries if entry.const_value is UNKNOWN_CONST or entry.const_value in set(left_values)),
                )
            return tuple(entry for entry in left_entries if entry.const_value in set(right_values))
        if name == "difference":
            if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
                return tuple(left_entries)
            return tuple(entry for entry in left_entries if entry.const_value not in set(right_values))
        if name == "symmetric_difference":
            if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
                return _join_static_set_entries(left_entries, right_entries)
            symmetric_values = set(left_values) ^ set(right_values)
            return tuple(
                entry
                for entry in (*left_entries, *right_entries)
                if entry.const_value in symmetric_values
            )
        return None

    def _static_set_relation_result(
        self,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> bool | None:
        left_entries = self._static_list_entries(left)
        right_entries = self._static_iterable_entries(right)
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
        if name == "issuperset":
            return left_set >= right_set
        if name == "isdisjoint":
            return left_set.isdisjoint(right_set)
        return None

    def _static_set_value_present(self, receiver: AbstractValue, item: AbstractValue) -> bool | None:
        entries = self._static_list_entries(receiver)
        if entries is None or item.const_value is UNKNOWN_CONST:
            return None
        values = [entry.const_value for entry in entries]
        if any(value is UNKNOWN_CONST for value in values):
            return None
        return item.const_value in values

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
            )
            current = current.with_value_field(owner_value, receiver_expr.field_name, updated_value)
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
                        raise TypeFlowError(f"list slice assignment cannot accept element type {element_set.to_storage_type()} for list element type {element_type}")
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
        value, env = self._infer_expr_for_statement(stmt.value, env)
        return self._assign_ref_value(stmt.ref, value, env)

    def _assign_ref_value(self, ref: Expr, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        ref_value = self.infer_expr(ref, env)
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

    def _assign_ref_lvalue_target(self, target: tuple[object, ...], value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if not target:
            raise TypeFlowError("reference target is not statically known")
        kind = target[0]
        if kind == "field" and len(target) == 3 and isinstance(target[1], str) and isinstance(target[2], str):
            return self._assign_field_value(Name(target[1]), target[2], value, env)
        if kind == "index" and len(target) == 3 and isinstance(target[1], str):
            return self._assign_index_value(
                Name(target[1]),
                Literal(target[2]),
                value,
                env,
                allow_tuple_index_assignment=True,
            )
        if kind == "index_dynamic" and len(target) == 2 and isinstance(target[1], str):
            owner = target[1]
            self._record_param_mutation(owner)
            receiver = self.infer_expr(Name(owner), env)
            current = env.invalidate_value_fields(receiver)
            return self._clear_static_container_facts(Name(owner), receiver, current)
        raise TypeFlowError("reference target is not statically known")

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
            value = self.infer_expr(stmt.target, env)
            self._check_deletable_ref(value, allow_owned_class_or_array=True)
            return env
        value = self.infer_expr(stmt.target, env)
        self._check_deletable_ref(value)
        return env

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
        value = self.infer_expr(stmt.value, env)
        current = env
        if isinstance(stmt.value, Name):
            self._record_param_escape(stmt.value.name)
            current = current.mark_value_escaped(stmt.value.name)
        return self._escape_value(value, current)

    def _expr_stmt(self, stmt: ExprStmt, env: TypeEnv) -> TypeEnv:
        _, next_env = self._infer_expr_for_statement(stmt.expr, env)
        return next_env

    def _bind_for_iter(self, stmt: ForIterBinding, env: TypeEnv) -> TypeEnv:
        iterable = self.infer_expr(stmt.iterable, env)
        entries = self._static_iterable_entries(iterable)
        if entries == ():
            return TypeEnv.unreachable()
        targets = (stmt.target,) if isinstance(stmt.target, str) else stmt.target
        if len(targets) == 1:
            return env.assign(
                targets[0],
                self._iter_element_value(iterable, origin=f"for {targets[0]}"),
                initialized=True,
            )
        target_values = self._iter_tuple_target_values(iterable, len(targets))
        if target_values is not None:
            current = env
            for target, target_value in zip(targets, target_values, strict=True):
                current = current.assign(target, target_value, initialized=True)
            return current
        element_value = self._iter_element_value(iterable, origin="for tuple target")
        element_values = self._tuple_target_element_values(element_value, len(targets))
        current = env
        for target, target_value in zip(targets, element_values, strict=True):
            current = current.assign(
                target,
                target_value.with_type_set(target_value.type_set, origin=f"for {target}"),
                initialized=True,
            )
        return current

    def _iter_element_value(self, iterable: AbstractValue, *, origin: str) -> AbstractValue:
        entries = self._static_iterable_entries(iterable)
        if entries:
            result = AbstractValue.bottom()
            for entry in entries:
                result = result.join(entry, max_members=self.max_variant_members)
            return result
        return AbstractValue.from_type_set(
            self._iter_element_type_set(iterable),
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
        return self._distribute_tuple_local_ref_targets(element_value, values)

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
                local_ref_targets.update(self._values_local_ref_targets(static_items[index] for index in indices))
            elif any(self._type_may_carry_local_ref_target(element_type) for element_type in rest_element_types):
                local_ref_targets.update(subject_value.local_ref_targets)
            if const_known and isinstance(runtime_const, tuple):
                const_items.extend(runtime_const[index] for index in indices)
        value = AbstractValue.from_type_set(
            result,
            local_ref_targets=local_ref_targets,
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
        invalid = self._storage_hashability_errors_for_type(parse_type(resolved))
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

    def _dict_view_local_ref_targets(
        self,
        name: str,
        entries: Iterable[tuple[object, AbstractValue]],
    ) -> frozenset[str]:
        if name == "keys":
            return frozenset()
        return self._values_local_ref_targets(value for _, value in entries)

    def _value_needs_static_tuple_fact(self, value: AbstractValue) -> bool:
        return bool(value.object_ids or value.ref_targets or value.local_ref_targets or value.callable_ids)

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

    def _infer_local_function(self, expr: LocalFunctionExpr, env: TypeEnv) -> AbstractValue:
        site_key = expr.site_key if expr.site_key is not None else id(expr)
        callable_id = self._lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"{expr.name}${self._next_lambda_site}"
            self._next_lambda_site += 1
            self._lambda_sites[site_key] = callable_id
        params = tuple(expr.params)
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=expr.return_annotation,
        )
        captures = self._local_function_capture_names(expr)
        param_types = [self._resolve_annotation(param.annotation) or "unknown" for param in params]
        return_type = self._resolve_annotation(expr.return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        value = AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=self._lambda_local_capture_targets(captures, env),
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

    def _lambda_capture_names(self, expr: LambdaExpr) -> frozenset[str]:
        bound = {param.name for param in expr.params}
        return frozenset(self._free_names_in_stmts(expr.body, bound=bound, globals_=set()))

    def _local_function_capture_names(self, expr: LocalFunctionExpr) -> frozenset[str]:
        bound = {expr.name, *(param.name for param in expr.params)}
        return frozenset(self._free_names_in_stmts(expr.body, bound=bound, globals_=set()))

    def _lambda_local_capture_targets(self, captures: frozenset[str], env: TypeEnv) -> frozenset[str]:
        targets: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                continue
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
    ) -> AbstractValue:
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
                    self._infer_callable_storage(callable_value, args, arg_exprs, env),
                    max_members=self.max_variant_members,
                )
            if result.type_set.is_bottom and invalid:
                arg_types = ", ".join(
                    [arg.type_set.to_storage_type() for arg in args]
                    + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
                )
                raise TypeFlowError(f"callable invoke does not accept argument type(s): {arg_types}")
            return result
        if kwargs:
            raise TypeFlowError("callable storage invoke does not accept keyword arguments")
        return self._infer_callable_storage(callable_value, args, arg_exprs, env)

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
    ) -> TypeEnv:
        current = env
        if self._is_type_object_value(callable_value):
            return current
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
            key = self._function_key(specialized, narrowed_args)
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_callable_candidate(function, captured_env, ordered, ordered_exprs, env)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(summary, ordered_exprs, narrowed_args, current, materialization_site=call_site)
        if missing_definition and not kwargs:
            current = self._apply_callable_storage_effects(callable_value, arg_exprs, args, current)
        if not callable_value.callable_ids:
            if kwargs:
                return current
            current = self._apply_callable_storage_effects(callable_value, arg_exprs, args, current)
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
            return self._materialize_summary_return(summary.return_value, key, narrowed_args, materialization_site=materialization_site)
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return(
                summary.return_value,
                key,
                narrowed_args,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(function, key, narrowed_args, base_env=captured_env)
        return self._materialize_summary_return(value, key, narrowed_args, materialization_site=materialization_site)

    def _infer_callable_storage(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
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
            prepared = self._prepare_callable_storage_args(typ, args, arg_exprs, env)
            if prepared is None:
                continue
            prepared_args, _ = prepared
            current = self._apply_effect_set(self._callable_effects(typ), arg_exprs, prepared_args, current)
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
        prepared_args: list[AbstractValue] = []
        for index, (param_type, arg) in enumerate(zip(params, args, strict=True)):
            candidate = arg
            if self._callable_type_contains_generic(param_type):
                if not self._bind_callable_generic_annotation(param_type, candidate.type_set, generic_bindings):
                    bound = self._autobind_cref_type_arg(
                        param_type,
                        candidate,
                        arg_exprs[index] if arg_exprs is not None else None,
                        env,
                    )
                    if bound is None:
                        return None
                    trial_bindings = dict(generic_bindings)
                    if not self._bind_callable_generic_annotation(param_type, bound.type_set, trial_bindings):
                        return None
                    generic_bindings = trial_bindings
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
        value = self._index_access_with_values(expr, receiver, index)
        return self._reject_deallocated_region_value(value, env, "index access")

    def _index_access_with_values(self, expr: IndexAccess, receiver: AbstractValue, index: AbstractValue) -> AbstractValue:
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
                    sequence_value = self._infer_sequence_getitem(receiver, typ, index)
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
                    result = result.join(self._index_access_with_values(expr, inner, index), max_members=self.max_variant_members)
                else:
                    storage_members = type_members_from_storage_type(typ.args[0])
                    result = result.join(
                        AbstractValue.from_type_set(
                            TypeSet.from_iterable(storage_members),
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
                            local_ref_targets=self._tuple_index_local_ref_targets(receiver, (typ.args[position],)),
                            origin="index",
                        ),
                        max_members=self.max_variant_members,
                    )
                else:
                    result = result.join(
                        AbstractValue.from_type_set(
                            TypeSet.from_iterable(typ.args),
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
                    result = result.join(
                        AbstractValue.from_type_set(
                            TypeSet.from_iterable(type_members_from_storage_type(value_type)),
                            local_ref_targets=receiver.local_ref_targets,
                            origin="index",
                        ),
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
        if typ == parse_type("str"):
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
            if key == index.const_value:
                return value
        return None

    def _static_dict_key_present(self, receiver: AbstractValue, index: AbstractValue) -> bool | None:
        entries = self._static_dict_entries(receiver)
        if entries is None or index.const_value is UNKNOWN_CONST:
            return None
        if not _is_static_dict_key(index.const_value):
            return None
        return any(key == index.const_value for key, _ in entries)

    def _static_dict_possible_values(self, receiver: AbstractValue) -> AbstractValue | None:
        entries = self._static_dict_entries(receiver)
        if entries is None:
            return None
        latest_by_key: dict[object, AbstractValue] = {}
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
            key_value = AbstractValue.of_type(key_storage_type, const_value=key, origin="dict.popitem key")
            tuple_entries = (key_value, value.with_type_set(value.type_set, origin="dict.popitem value"))
            return AbstractValue.of_type(
                result_type,
                const_value=self._tuple_const_from_values(tuple_entries),
                local_ref_targets=self._values_local_ref_targets(tuple_entries) | receiver.local_ref_targets,
                origin="dict.popitem",
            )
        if entries == ():
            raise TypeFlowError("dict.popitem on statically empty dict")
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(result_type)),
            local_ref_targets=receiver.local_ref_targets,
            origin="dict.popitem",
        )

    def _dict_possible_read_value(self, receiver: AbstractValue, value_storage_type: str, origin: str) -> AbstractValue:
        possible = self._static_dict_possible_values(receiver)
        if possible is None:
            return AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(value_storage_type)),
                local_ref_targets=receiver.local_ref_targets,
                origin=origin,
            )
        if receiver.local_ref_targets:
            possible = replace(
                possible,
                local_ref_targets=possible.local_ref_targets | receiver.local_ref_targets,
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
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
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
        return _normalize_static_dict_entries(tuple(entries))

    def _infer_sequence_getitem(self, receiver: AbstractValue, receiver_type: TypeKey, index: AbstractValue) -> AbstractValue | None:
        raw = self._infer_sequence_getitem_raw(receiver, receiver_type, index)
        return self._read_sequence_item_value(raw) if raw is not None else None

    def _infer_sequence_getitem_raw(self, receiver: AbstractValue, receiver_type: TypeKey, index: AbstractValue) -> AbstractValue | None:
        if self._is_ref_like_type(receiver_type):
            inner = self._read_ref_like_value(receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __getitem__ ref receiver"))
            result = AbstractValue.bottom()
            matched = False
            for inner_type in inner.type_set.members:
                item = self._infer_sequence_getitem_raw(inner, inner_type, index)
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
            item = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
            result = result.join(item, max_members=self.max_variant_members)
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

    def _slice_result_type(self, receiver: AbstractValue, typ: TypeKey, expr: SliceExpr) -> str | None:
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            return self._list_like_result_storage_from_receiver(receiver, typ)
        if typ.kind == TypeKind.ARRAY and typ.args:
            return self._list_like_result_storage_from_receiver(receiver, typ)
        if typ == parse_type("str"):
            return "str"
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
        if typ == parse_type("str"):
            return "str"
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
        if typ == parse_type("str"):
            const_value = UNKNOWN_CONST
            if isinstance(receiver.const_value, str) and self._slice_has_constant_bounds(slice_expr):
                const_value = receiver.const_value[slice(_slice_const(slice_expr.start), _slice_const(slice_expr.stop), _slice_const(slice_expr.step))]
            return AbstractValue.from_type_set(type_set, storage_type=storage_type, origin="index") if const_value is UNKNOWN_CONST else AbstractValue.of_type("str", const_value=const_value, origin="index")
        if self._slice_has_constant_bounds(slice_expr):
            selection = slice(_slice_const(slice_expr.start), _slice_const(slice_expr.stop), _slice_const(slice_expr.step))
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
                entries = self._static_list_entries(receiver)
                if entries is not None:
                    sliced_entries = tuple(entries[selection])
                    return AbstractValue.of_type(
                        storage_type,
                        object_ids=(self._container_site_id(access_expr, "list"),),
                        local_ref_targets=self._values_local_ref_targets(sliced_entries),
                        const_value=sliced_entries,
                        origin="index",
                    )
            if typ.kind == TypeKind.TUPLE:
                entries = self._static_tuple_entries(receiver)
                if entries is not None:
                    sliced_entries = tuple(entries[selection])
                    return AbstractValue.of_type(
                        storage_type,
                        local_ref_targets=self._values_local_ref_targets(sliced_entries),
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
            origin="index",
        )

    def _slice_has_constant_bounds(self, expr: SliceExpr) -> bool:
        return all(part is None or isinstance(part, Literal) and isinstance(part.value, int) for part in (expr.start, expr.stop, expr.step))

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
        target_type = self._resolve_annotation(expr.target_type) if expr.target_type is not None else value.type_set.to_storage_type()
        if not (expr.kind == "vref" and self._vref_interface_target_allows_runtime_value(target_type, value)):
            self._check_assignable(target_type, value)
        storage = f"{expr.kind}[{target_type}]"
        if expr.kind == "vref":
            self._validate_vref_annotation(storage)
        ref_value = AbstractValue.of_type(
            storage,
            object_ids=value.object_ids,
            local_ref_targets=value.local_ref_targets,
            param_ref_targets=value.param_ref_targets,
            origin=f"{expr.kind} temporary",
        )
        if expr.kind == "cref" and value.const_value is not UNKNOWN_CONST:
            ref_value = replace(ref_value, const_value=value.const_value)
        return ref_value

    def _infer_field_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue:
        if not isinstance(expr.target, FieldAccess) or not isinstance(expr.target.receiver, Name):
            raise TypeFlowError("field reference target requires a named receiver")
        receiver_name = expr.target.receiver.name
        binding = env.lookup(receiver_name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{receiver_name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {receiver_name} has already been deleted")
        field_type = self._field_storage_type(self.infer_expr(expr.target.receiver, env), expr.target.field_name)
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
            lvalue_target=("field", receiver_name, expr.target.field_name),
            origin=f"{expr.kind} {receiver_name}.{expr.target.field_name}",
        )

    def _infer_index_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue:
        if not isinstance(expr.target, IndexAccess):
            raise TypeFlowError("indexed reference target requires a named receiver")
        receiver_expr = expr.target.receiver
        receiver_name: str
        owner_expr: Name
        lvalue_owner: str | tuple[object, ...]
        if isinstance(receiver_expr, Name):
            receiver_name = receiver_expr.name
            owner_expr = receiver_expr
            lvalue_owner = receiver_name
        elif isinstance(receiver_expr, FieldAccess) and isinstance(receiver_expr.receiver, Name):
            receiver_name = receiver_expr.receiver.name
            owner_expr = receiver_expr.receiver
            lvalue_owner = ("field", receiver_name, receiver_expr.field_name)
        else:
            raise TypeFlowError("indexed reference target requires a named receiver")
        binding = env.lookup(receiver_name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{receiver_name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {receiver_name} has already been deleted")
        _ = self.infer_expr(owner_expr, env)
        receiver = self.infer_expr(receiver_expr, env)
        index = self.infer_expr(expr.target.index, env)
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
            lvalue_target=self._index_lvalue_target(lvalue_owner, index),
            origin=f"{expr.kind} {receiver_name}[]",
        )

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
            return self._class_satisfies_interface(class_def, target_name)
        soft_interface = self._lookup_soft_interface_class_by_name(target_name)
        if soft_interface is not None:
            return True
        return False

    def _index_lvalue_target(self, owner: str | tuple[object, ...], index: AbstractValue) -> tuple[object, ...]:
        if index.const_value is not UNKNOWN_CONST:
            try:
                hash(index.const_value)
            except TypeError:
                pass
            else:
                return ("index", owner, index.const_value)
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

    def _iterator_next_type_set(self, iterator: AbstractValue, iterator_type: TypeKey) -> TypeSet | None:
        narrowed_iterator = iterator.with_type_set(TypeSet.of(iterator_type), origin="iterator __next__ receiver")
        dispatch_receiver = self._read_ref_like_value(narrowed_iterator)
        result = TypeSet.bottom()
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
            prepared = self._prepare_method_call(
                candidate,
                value,
                ordered_tail,
                ordered_tail_exprs,
                env,
                class_def=class_def,
            )
            if prepared is None:
                continue
            specialized, narrowed_receiver, narrowed_tail = prepared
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
            arg, current = self._infer_expr_for_statement(kwarg_expr, current)
            kwargs.append((name, arg))
            kwarg_exprs.append((name, kwarg_expr))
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
        current = self._assign_placement_new_target(expr, value, current)
        return self._placement_new_ref_value(expr, current), current

    def _assign_placement_new_target(self, expr: PlacementNew, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        placement_value = self.infer_expr(expr.placement, env)
        if self._placement_target_is_ref_value(placement_value):
            if not placement_value.ref_targets and not placement_value.lvalue_targets:
                for target in sorted(placement_value.param_ref_targets):
                    self._record_param_mutation(target)
                if isinstance(expr.placement, Name) and self._is_current_effect_param(expr.placement.name):
                    self._record_param_mutation(expr.placement.name)
                return env
            return self._assign_ref_value(expr.placement, value, env)
        return self._assign_value_to_target(expr.placement, value, env)

    def _placement_new_ref_value(self, expr: PlacementNew, env: TypeEnv) -> AbstractValue:
        class_name = self._resolve_import_alias_name(expr.class_name)
        placement_value = self.infer_expr(expr.placement, env)
        if self._placement_target_is_ref_value(placement_value):
            self._check_assignable(f"ref[{class_name}]", placement_value)
            return placement_value.with_type_set(TypeSet.of(f"ref[{class_name}]"), origin=f"placement new {class_name}")
        if not isinstance(expr.placement, (Name, FieldAccess, IndexAccess)):
            raise TypeFlowError("placement new target must be ref[T] or writable T lvalue")
        return self._infer_ref_of(RefOf(expr.placement, "ref", class_name), env)

    def _placement_target_is_ref_value(self, value: AbstractValue) -> bool:
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        if not any(self._is_ref_like_type(member) for member in value.type_set.members):
            return False
        if all(member.kind == TypeKind.REF and bool(member.args) for member in value.type_set.members):
            return True
        raise TypeFlowError("placement new target must be ref[T] or writable T lvalue")

    def _infer_placement_array(self, expr: PlacementArray, env: TypeEnv) -> AbstractValue:
        array_value = self._infer_array_literal(expr.array, env)
        return self._placement_array_ref_value(expr, array_value, env)

    def _infer_placement_array_for_statement(self, expr: PlacementArray, env: TypeEnv) -> tuple[AbstractValue, TypeEnv]:
        array_value, current = self._infer_expr_for_statement(expr.array, env)
        current = self._assign_placement_array_target(expr, array_value, current)
        return self._placement_array_ref_value(expr, array_value, current), current

    def _assign_placement_array_target(self, expr: PlacementArray, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        placement_value = self.infer_expr(expr.placement, env)
        if self._placement_target_is_ref_value(placement_value):
            if not placement_value.ref_targets and not placement_value.lvalue_targets:
                for target in sorted(placement_value.param_ref_targets):
                    self._record_param_mutation(target)
                if isinstance(expr.placement, Name) and self._is_current_effect_param(expr.placement.name):
                    self._record_param_mutation(expr.placement.name)
                return env
            return self._assign_ref_value(expr.placement, value, env)
        return self._assign_value_to_target(expr.placement, value, env)

    def _placement_array_ref_value(self, expr: PlacementArray, value: AbstractValue, env: TypeEnv) -> AbstractValue:
        array_type = value.storage_type or value.type_set.to_storage_type()
        placement_value = self.infer_expr(expr.placement, env)
        if self._placement_target_is_ref_value(placement_value):
            self._check_assignable(f"ref[{array_type}]", placement_value)
            return placement_value.with_type_set(TypeSet.of(f"ref[{array_type}]"), origin=f"placement new {array_type}")
        if not isinstance(expr.placement, (Name, FieldAccess, IndexAccess)):
            raise TypeFlowError("placement array target must be ref[array[T, N]] or writable array lvalue")
        return self._infer_ref_of(RefOf(expr.placement, "ref", array_type), env)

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
                    args = self._split_mangled_class_type_args(raw_args, len(class_def.type_params))
        if len(args) != len(class_def.type_params):
            return {}
        return {
            name: self._resolve_annotation(arg) or arg
            for name, arg in zip(class_def.type_params, args, strict=True)
        }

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
            return_annotation=self._substitute_annotation(function.return_annotation, bindings),
            generic_bindings={**function.generic_bindings, **bindings},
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
    ) -> TypeEnv:
        class_def = self._lookup_class_by_name(self._resolve_import_alias_name(expr.class_name))
        if class_def is None:
            return env
        init = self._lookup_method(class_def, "__init__")
        if init is None:
            return env
        ordered_tail = self._complete_call_args(init.params[1:], args, kwargs, env)
        ordered_tail_exprs = self._complete_call_exprs(init.params[1:], positional_exprs, kwarg_exprs)
        if ordered_tail is None or ordered_tail_exprs is None:
            return env
        prepared = self._prepare_method_call(
            init,
            receiver,
            ordered_tail,
            ordered_tail_exprs,
            env,
            class_def=class_def,
        )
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
        if len(type_objects) == 1 and value.const_value is not UNKNOWN_CONST:
            return replace(result, const_value=value.const_value)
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
        target = self._type_object_target_type_set(type_arg, "isinstance")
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
        return self._type_object_target_type_set(type_arg, "isinstance")

    def _type_object_target_type_set(self, type_arg: AbstractValue, call_name: str) -> TypeSet | None:
        if type_arg.type_set.is_top:
            return None
        if type_arg.type_set.is_bottom:
            return TypeSet.bottom()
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

    def _infer_issubclass_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("issubclass(...) expects type object and type object")
        actual = self._type_object_target_type_set(args[0], "issubclass")
        expected = self._type_object_target_type_set(args[1], "issubclass")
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
            if self._class_satisfies_interface(actual_class, str(expected_type)):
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
        matching = self._tuple_pattern_matching_type_set(value.type_set, elements)
        if matching.is_bottom:
            return AbstractValue.of_type("bool", const_value=False, origin="tuple match")
        if matching == value.type_set:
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
                return self._reject_deallocated_region_value(existing, env, f"field {expr.field_name}")
        receiver_value = self.infer_expr(expr.receiver, env)
        return self._field_access_with_value(expr, receiver_value, env)

    def _field_access_with_value(self, expr: FieldAccess, receiver_value: AbstractValue, env: TypeEnv) -> AbstractValue:
        if isinstance(expr.receiver, Name):
            existing = env.lookup_field(expr.receiver.name, expr.field_name)
            if existing is not None:
                return self._reject_deallocated_region_value(existing, env, f"field {expr.field_name}")
        storage_type = self._field_storage_type(receiver_value, expr.field_name)
        slice_value = self._slice_field_value(receiver_value, expr.field_name, storage_type)
        if slice_value is not None:
            return slice_value
        existing = self._lookup_value_field(receiver_value, expr.field_name, env, storage_type)
        if existing is not None:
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
        if receiver_name in current.imports:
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
                            narrowed_args = self._narrow_or_bind_args_for_params(method, ordered, ordered_exprs, env)
                            if narrowed_args is None:
                                continue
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
                        prepared = self._prepare_method_call(
                            method,
                            dispatch_receiver,
                            ordered,
                            ordered_exprs,
                            env,
                            class_def=method_owner,
                        )
                        if prepared is None:
                            continue
                        specialized, narrowed_receiver, narrowed_args = prepared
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
                            narrowed_args = self._narrow_or_bind_args_for_params(method, ordered, ordered_exprs, env)
                            if narrowed_args is None:
                                continue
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
                        prepared = self._prepare_method_call(
                            method,
                            dispatch_receiver,
                            ordered,
                            ordered_exprs,
                            env,
                            class_def=method_owner,
                        )
                        if prepared is None:
                            continue
                        specialized, narrowed_receiver, narrowed_args = prepared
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
                        narrowed_args = self._narrow_or_bind_args_for_params(method, ordered, ordered_exprs, env)
                        if narrowed_args is None:
                            continue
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

    def _infer_interface_slot_method_call(
        self,
        receiver_type: TypeKey,
        method_name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
    ) -> AbstractValue | None:
        if not self._is_interface_type(receiver_type):
            return None
        result = AbstractValue.bottom()
        matched = False
        for requirement in self._interface_slot_methods_for_type(receiver_type, method_name):
            params = requirement.params[1:] if self._method_expects_receiver(requirement) else requirement.params
            ordered = self._complete_call_args(params, args, kwargs, env)
            if ordered is None:
                continue
            ordered_exprs = (
                self._complete_call_exprs(params, positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            check = replace(requirement, params=params)
            narrowed = self._narrow_or_bind_args_for_params(check, ordered, ordered_exprs, env)
            if narrowed is None:
                continue
            return_annotation = requirement.return_annotation or "NoneType"
            return_type = self._resolve_annotation(return_annotation) or return_annotation
            matched = True
            result = result.join(
                AbstractValue.from_type_set(
                    TypeSet.from_iterable(self._annotation_members(return_type)),
                    storage_type=return_type,
                    origin=f"interface slot {receiver_type}.{method_name}",
                ),
                max_members=self.max_variant_members,
            )
        return result if matched else None

    def _interface_slot_methods_for_type(self, receiver_type: TypeKey, method_name: str) -> tuple[FunctionDef, ...]:
        interface_name, _ = self._interface_constraint(str(receiver_type))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return tuple(
                self._substitute_hard_interface_slot_method(method, str(receiver_type), interface)
                for method in self._interface_methods(self._qualified_interface_name(interface))
                if method.name == method_name
            )
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return tuple(
                self._substitute_soft_interface_slot_method(method, str(receiver_type), soft_interface)
                for method in self._soft_interface_slot_methods(soft_interface)
                if method.name == method_name
            )
        return ()

    def _substitute_soft_interface_slot_method(
        self,
        method: FunctionDef,
        interface_name: str,
        interface_class: ClassDef,
    ) -> FunctionDef:
        return replace(
            method,
            params=tuple(
                replace(
                    param,
                    annotation=self._substitute_soft_interface_annotation(
                        param.annotation,
                        interface_class,
                        interface_class,
                        interface_name,
                    ),
                )
                for param in method.params
            ),
            return_annotation=self._substitute_soft_interface_annotation(
                method.return_annotation,
                interface_class,
                interface_class,
                interface_name,
            ),
        )

    def _substitute_hard_interface_slot_method(
        self,
        method: FunctionDef,
        interface_name: str,
        interface: InterfaceDef,
    ) -> FunctionDef:
        return replace(
            method,
            params=tuple(
                replace(
                    param,
                    annotation=self._substitute_hard_interface_slot_annotation(
                        param.annotation,
                        interface_name,
                        interface,
                    ),
                )
                for param in method.params
            ),
            return_annotation=self._substitute_hard_interface_slot_annotation(
                method.return_annotation,
                interface_name,
                interface,
            ),
        )

    def _substitute_hard_interface_slot_annotation(
        self,
        annotation: str | None,
        interface_name: str,
        interface: InterfaceDef,
    ) -> str | None:
        if annotation is None:
            return None
        base_name, required_bindings = self._interface_constraint(interface_name)
        bindings = {
            name: self._resolve_annotation(default) or default
            for name, default in self._interface_associated_types(self._qualified_interface_name(interface)).items()
            if default is not None
        }
        bindings.update(required_bindings)
        result = annotation
        interface_refs: set[str] = {base_name}
        for current in self._interface_mro(self._qualified_interface_name(interface)):
            interface_refs.add(current.name)
            interface_refs.add(self._qualified_interface_name(current))
        for name, value in sorted(bindings.items(), key=lambda item: len(item[0]), reverse=True):
            for interface_ref in sorted(interface_refs, key=len, reverse=True):
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
            if result == name:
                result = value
        if bindings:
            result = self._substitute_annotation(result, bindings) or result
        return result

    def _field_storage_type(self, receiver_value: AbstractValue, field_name: str) -> str:
        if receiver_value.type_set.is_top:
            return "unknown"
        slice_field = self._slice_field_storage_type(receiver_value.type_set, field_name)
        if slice_field is not None:
            return slice_field
        field_types: TypeSet = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            candidate_types = type_members_from_storage_type(typ.args[0]) if self._is_ref_like_type(typ) else (typ,)
            matched = False
            for candidate_type in candidate_types:
                if self._is_interface_type(candidate_type):
                    for class_def in self._dispatch_classes_for_type(candidate_type):
                        field = self._lookup_field(class_def, field_name)
                        if field is None:
                            continue
                        matched = True
                        annotation = self._substitute_annotation(
                            field.annotation,
                            self._class_type_arg_bindings(str(candidate_type), class_def),
                        ) or field.annotation
                        field_types = field_types.join(
                            TypeSet.from_iterable(self._annotation_members(annotation)),
                            max_members=self.max_variant_members,
                        )
                    if matched:
                        continue
                class_def = self._lookup_class_by_name(str(candidate_type))
                field = self._lookup_field(class_def, field_name) if class_def else None
                if field is None:
                    continue
                matched = True
                annotation = field.annotation
                if class_def is not None:
                    annotation = self._substitute_annotation(
                        annotation,
                        self._class_type_arg_bindings(str(candidate_type), class_def),
                    ) or annotation
                field_types = field_types.join(
                    TypeSet.from_iterable(self._annotation_members(annotation)),
                    max_members=self.max_variant_members,
                )
            if not matched:
                invalid.append(typ)
                continue
        if invalid:
            raise TypeFlowError(
                f"field '{field_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return field_types.to_storage_type()

    def _slice_field_storage_type(self, type_set: TypeSet, field_name: str) -> str | None:
        if type_set.is_top or type_set.is_bottom:
            return None
        if parse_type("slice") not in type_set.members:
            return None
        if any(member != parse_type("slice") for member in type_set.members):
            return None
        if field_name in {"start", "stop", "step"}:
            return "int64"
        if field_name in {"has_start", "has_stop", "has_step"}:
            return "bool"
        return None

    def _slice_field_value(
        self,
        receiver_value: AbstractValue,
        field_name: str,
        storage_type: str,
    ) -> AbstractValue | None:
        if storage_type not in {"int64", "bool"}:
            return None
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None
        if receiver_value.type_set.members != frozenset({parse_type("slice")}):
            return None
        if field_name not in {"start", "stop", "step", "has_start", "has_stop", "has_step"}:
            return None
        const_value = UNKNOWN_CONST
        if isinstance(receiver_value.const_value, SliceExpr):
            parts = {
                "start": receiver_value.const_value.start,
                "stop": receiver_value.const_value.stop,
                "step": receiver_value.const_value.step,
            }
            if field_name.startswith("has_"):
                const_value = parts[field_name[len("has_"):]] is not None
            else:
                part = parts[field_name]
                if part is None:
                    default_value = 1 if field_name == "step" else 0
                    return replace(
                        AbstractValue.of_type("int64", const_value=default_value, origin=f"slice field {field_name}"),
                        storage_type=storage_type,
                    )
                if isinstance(part, Literal) and isinstance(part.value, int) and not isinstance(part.value, bool):
                    return replace(
                        AbstractValue.of_type("int64", const_value=part.value, origin=f"slice field {field_name}"),
                        storage_type=storage_type,
                    )
        value = AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(storage_type)),
            storage_type=storage_type,
            origin=f"slice field {field_name}",
        )
        return replace(value, const_value=const_value)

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

    def _lookup_method_layers(self, class_def: ClassDef, method_name: str) -> tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]:
        layers: list[tuple[ClassDef, tuple[FunctionDef, ...]]] = []
        for current in self._class_mro(class_def):
            methods = tuple(method for method in current.methods if method.name == method_name)
            if methods:
                layers.append((current, methods))
        return tuple(layers)

    def _is_readonly_builtin_method(self, method_name: str) -> bool:
        return method_name in {
            "contains",
            "copy",
            "get",
            "keys",
            "values",
            "items",
            "index",
            "count",
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
            "issubset",
            "issuperset",
            "isdisjoint",
            "startswith",
            "__str__",
            "endswith",
            "find",
            "rfind",
            "rindex",
            "replace",
            "lower",
            "upper",
            "casefold",
            "capitalize",
            "title",
            "swapcase",
            "center",
            "ljust",
            "rjust",
            "zfill",
            "strip",
            "lstrip",
            "rstrip",
            "removeprefix",
            "removesuffix",
            "split",
            "rsplit",
            "splitlines",
            "partition",
            "rpartition",
            "join",
            "isascii",
            "isalnum",
            "isalpha",
            "isdecimal",
            "isdigit",
            "isnumeric",
            "isspace",
            "islower",
            "isupper",
            "byte_at",
            "byte_slice",
            "codepoint_at",
            "codepoint_len",
            "grapheme_len",
        }

    def _method_call_surface_receiver(self, receiver: AbstractValue, env: TypeEnv, method_name: str) -> AbstractValue:
        receiver = self._read_vref_surface_value(receiver)
        if self._has_cref_receiver(receiver):
            return self._read_cref_value(receiver, env)
        if self._ref_like_surface_has_method(receiver, method_name):
            return self._read_ref_like_value(receiver, env)
        if self._is_readonly_builtin_method(method_name):
            return self._read_ref_like_value(receiver, env)
        return receiver

    def _ref_like_surface_has_method(self, receiver: AbstractValue, method_name: str) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        saw_ref_like = False
        for member in receiver.type_set.members:
            if not self._is_ref_like_type(member):
                continue
            saw_ref_like = True
            for surface_type in type_members_from_storage_type(member.args[0]):
                if self._type_has_attr(surface_type, method_name):
                    return True
        return saw_ref_like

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
        return 0 in effects.mutates_params or 0 in effects.consumes_params or 0 in effects.deletes_params

    def _is_interface_type(self, typ: TypeKey) -> bool:
        interface_name, _ = self._interface_constraint(str(typ))
        return (
            self._lookup_interface_by_name(interface_name) is not None
            or self._lookup_soft_interface_class_by_name(interface_name) is not None
        )

    def _interface_type_has_method(self, typ: TypeKey, method_name: str) -> bool:
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(method.name == method_name for method in self._interface_methods(interface_name))
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(method.name == method_name for method in self._soft_interface_methods(soft_interface))
        return False

    def _type_has_attr(self, typ: TypeKey, attr_name: str) -> bool:
        class_def = self._lookup_class_by_name(str(typ))
        if class_def is not None:
            return self._lookup_field(class_def, attr_name) is not None or self._lookup_method(class_def, attr_name) is not None
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(method.name == attr_name for method in self._interface_methods(interface_name))
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(method.name == attr_name for method in self._soft_interface_methods(soft_interface))
        if typ.kind == TypeKind.PRIMITIVE and attr_name == "__str__":
            return True
        if typ.kind == TypeKind.PRIMITIVE and self._primitive_operator_method_exists(typ, attr_name):
            return True
        if typ == parse_type("slice"):
            return attr_name in {"start", "stop", "step", "has_start", "has_stop", "has_step"}
        if typ.kind == TypeKind.LIST:
            return attr_name in {
                "append",
                "extend",
                "insert",
                "remove",
                "pop",
                "reverse",
                "sort",
                "clear",
                "contains",
                "index",
                "count",
                "copy",
            }
        if typ.kind == TypeKind.ILIST:
            return attr_name in {"contains", "index", "count", "copy"}
        if typ.kind == TypeKind.DICT:
            return attr_name in {
                "get",
                "update",
                "remove",
                "pop",
                "popitem",
                "setdefault",
                "clear",
                "keys",
                "values",
                "items",
                "contains",
                "copy",
            }
        if typ.kind == TypeKind.SET:
            return attr_name in {
                "add",
                "update",
                "intersection_update",
                "difference_update",
                "symmetric_difference_update",
                "remove",
                "discard",
                "pop",
                "union",
                "intersection",
                "difference",
                "symmetric_difference",
                "issubset",
                "issuperset",
                "isdisjoint",
                "clear",
                "contains",
                "copy",
            }
        if typ == parse_type("range"):
            return attr_name in {"contains", "index", "count"}
        if typ.kind == TypeKind.TUPLE:
            return attr_name in {"contains", "index", "count"}
        if typ.kind in {TypeKind.ARRAY, TypeKind.ITER, TypeKind.DICT_KEYS, TypeKind.DICT_VALUES, TypeKind.DICT_ITEMS}:
            return attr_name == "contains"
        if typ == parse_type("str"):
            return attr_name in {
                "startswith",
                "endswith",
                "find",
                "rfind",
                "rindex",
                "replace",
                "lower",
                "upper",
                "casefold",
                "capitalize",
                "title",
                "swapcase",
                "center",
                "ljust",
                "rjust",
                "zfill",
                "strip",
                "lstrip",
                "rstrip",
                "removeprefix",
                "removesuffix",
                "split",
                "rsplit",
                "splitlines",
                "partition",
                "rpartition",
                "join",
                "isascii",
                "isalnum",
                "isalpha",
                "isdecimal",
                "isdigit",
                "isnumeric",
                "isspace",
                "islower",
                "isupper",
                "index",
                "count",
                "byte_at",
                "byte_slice",
                "codepoint_at",
                "codepoint_len",
                "grapheme_len",
            }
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
        class_def = self._lookup_class_by_name(str(typ))
        if class_def is not None and not self._is_soft_interface_class(class_def):
            return (class_def,)
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if interface is None and soft_interface is None:
            return ()
        return tuple(
            class_def
            for class_def in self._class_defs()
            if soft_interface is None or not self._is_soft_interface_class(class_def)
            if self._class_satisfies_interface(class_def, str(typ))
        )

    def _solve_method_summary(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        prepared = self._prepare_method_call(method, receiver, args, class_def=class_def)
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
            return self._materialize_summary_return_for_call(
                summary,
                key,
                call_args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                call_args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(method, key, call_args)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            call_args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _solve_static_method_summary(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        key = self._method_key(class_def, method, args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(method, key, args)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _solve_prepared_method_summary(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> AbstractValue:
        specialized = self._specialize_function(method, call_args)
        self._record_generic_specialization(
            method,
            specialized,
            call_args,
            owner_name=self._method_specialization_owner(class_def, method),
        )
        key = self._method_key(class_def, specialized, call_args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(summary, key, call_args)
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(summary, key, call_args)
        value = self._solve_function_summary(specialized, key, call_args)
        return self._materialize_summary_return_for_call(summary, key, call_args, fallback_value=value)

    def _method_expects_receiver(self, method: FunctionDef) -> bool:
        return bool(method.params and method.params[0].name == "self")

    def _method_key(self, class_def: ClassDef, method: FunctionDef, args: list[AbstractValue]) -> FunctionKey:
        return FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )

    def _method_specialization_owner(self, class_def: ClassDef, method: FunctionDef) -> str:
        return f"{self._qualified_class_name(class_def)}.{method.name}"

    def _prepare_method_call(
        self,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        *,
        class_def: ClassDef | None = None,
    ) -> tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None:
        call_args = [receiver, *args]
        call_exprs: tuple[Expr | None, ...] | None = None
        if arg_exprs is not None:
            call_exprs = (None, *arg_exprs)
        narrowed = self._narrow_or_bind_args_for_params(method, call_args, call_exprs, env)
        if narrowed is None:
            return None
        specialized = self._specialize_function(method, narrowed)
        self._record_generic_specialization(
            method,
            specialized,
            narrowed,
            owner_name=self._method_specialization_owner(class_def, method) if class_def is not None else None,
        )
        return specialized, narrowed[0], narrowed[1:]

    def _transfer_if(self, stmt: If, env: TypeEnv) -> _BlockResult:
        cond_value = self.infer_expr(stmt.condition, env)
        self._check_bool_like(cond_value, "if condition")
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
        self._check_bool_like(cond_value, "while condition")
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
        if isinstance(expr, UnaryOp) and expr.op == "not":
            operand_true, operand_false = self._refine_condition(expr.operand, env)
            return operand_false, operand_true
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
                true_const = literal.const_value if isinstance(literal.const_value, bool) else UNKNOWN_CONST
                true_env = self._refine_binding(env, binding, matching, "literal match true", const_value=true_const)
                false_env = env
                if self._literal_pattern_excludes_whole_type_on_false(literal, matching):
                    false_env = self._refine_binding(
                        env,
                        binding,
                        binding.value.type_set.subtract(matching),
                        "literal match false",
                    )
                bool_set = TypeSet.of("bool")
                if isinstance(literal.const_value, bool) and binding.value.type_set.meet(bool_set) == binding.value.type_set:
                    false_env = self._refine_binding(
                        env,
                        binding,
                        bool_set,
                        "literal match false",
                        const_value=not literal.const_value,
                    )
                return true_env, false_env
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
        if isinstance(expr, Call) and expr.name == "isinstance":
            refined = self._refine_isinstance_call_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, Call) and expr.name == "hasattr":
            refined = self._refine_hasattr_call_condition(expr, env)
            if refined is not None:
                return refined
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
        if isinstance(expr, IsInstance) and isinstance(expr.expr, IndexAccess):
            target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
            target = self._expand_target_type_set(target)
            refined = self._refine_index_access_isinstance_condition(expr.expr, target, env)
            if refined is not None:
                return refined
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

    def _refine_isinstance_call_condition(self, expr: Call, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, type_expr = expr.args
        type_arg = self.infer_expr(type_expr, env)
        target = self._isinstance_target_type_set(type_arg)
        if target is None:
            return env, env
        if isinstance(subject, IndexAccess):
            return self._refine_index_access_isinstance_condition(subject, target, env)
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = self._isinstance_refined_type_sets(binding.value, target, env)
        true_env = self._refine_binding(env, binding, true_set, f"isinstance true {target.to_storage_type()}")
        false_env = self._refine_binding(env, binding, false_set, f"isinstance false {target.to_storage_type()}")
        return true_env, false_env

    def _refine_index_access_isinstance_condition(
        self,
        expr: IndexAccess,
        target: TypeSet,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        true_set, false_set = self._isinstance_refined_type_sets(current, target, env)
        true_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, true_set, env, "isinstance index true")
        false_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, false_set, env, "isinstance index false")
        return true_env, false_env

    def _index_refinement_receiver(self, receiver_expr: Expr, env: TypeEnv) -> tuple[Expr | None, AbstractValue | None]:
        if isinstance(receiver_expr, Name):
            binding = env.lookup(receiver_expr.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{receiver_expr.name}' is not definitely initialized")
            receiver = binding.value
            if self._has_derefable_ref_type(receiver):
                receiver = self._read_ref_like_value(receiver, env)
            return receiver_expr, receiver
        if isinstance(receiver_expr, Deref) and isinstance(receiver_expr.ref, Name):
            binding = env.lookup(receiver_expr.ref.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{receiver_expr.ref.name}' is not definitely initialized")
            return receiver_expr.ref, self._deref_value(binding.value, env)
        if isinstance(receiver_expr, FieldAccess):
            return receiver_expr, self.infer_expr(receiver_expr, env)
        return None, None

    def _refine_static_index_access_env(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        current: AbstractValue,
        refined_set: TypeSet,
        env: TypeEnv,
        origin: str,
    ) -> TypeEnv:
        if refined_set.is_bottom:
            return TypeEnv.unreachable()
        refined_value = current.with_type_set(refined_set, origin=origin)
        if self._static_list_index_value(receiver, index) is None:
            return env
        return self._update_static_index_fact(receiver_expr, receiver, index, refined_value, env)

    def _refine_hasattr_call_condition(self, expr: Call, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, attr_expr = expr.args
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        attr_value = self.infer_expr(attr_expr, env)
        attr_name = attr_value.const_value
        if not isinstance(attr_name, str):
            raise TypeFlowError("hasattr(...) expects a statically known string attribute name")
        if binding.value.type_set.is_top:
            return env, env
        true_set = TypeSet.from_iterable(
            member
            for member in binding.value.type_set.members
            if self._type_has_attr_state(member, attr_name) in {True, None}
        )
        false_set = TypeSet.from_iterable(
            member
            for member in binding.value.type_set.members
            if self._type_has_attr_state(member, attr_name) in {False, None}
        )
        true_env = self._refine_binding(env, binding, true_set, f"hasattr true {attr_name}")
        false_env = self._refine_binding(env, binding, false_set, f"hasattr false {attr_name}")
        return true_env, false_env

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
        if isinstance(expr, UnaryOp) and expr.op == "not":
            operand_true, operand_false = self._refine_condition_for_statement(expr.operand, env)
            return operand_false, operand_true
        value, effect_env = self._infer_expr_for_statement(expr, env)
        self._check_bool_like(value, "condition")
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
        for storage_member in value.type_set.members:
            members = type_members_from_storage_type(storage_member)
            if not members:
                members = (storage_member,)
            for member in members:
                true_set, false_set = self._classify_isinstance_candidate(
                    value,
                    member,
                    target,
                    env,
                    true_set,
                    false_set,
                )
        return true_set, false_set

    def _classify_isinstance_candidate(
        self,
        value: AbstractValue,
        member: TypeKey,
        target: TypeSet,
        env: TypeEnv | None,
        true_set: TypeSet,
        false_set: TypeSet,
    ) -> tuple[TypeSet, TypeSet]:
            assignable_to_target = (
                False if target.is_top else self._type_assignable_to_any(member, tuple(target.members))
            )
            if assignable_to_target:
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                return true_set, false_set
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
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        if type_set.is_bottom:
            return TypeEnv.unreachable()
        value = binding.value.with_type_set(type_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            value = replace(value, const_value=const_value)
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

    def _record_param_delete(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_delete(name)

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

    def _infer_binop(
        self,
        op: str,
        left: AbstractValue,
        right: AbstractValue,
        *,
        site_key: str | None = None,
    ) -> AbstractValue:
        if op in {"is", "is not"}:
            return self._infer_identity_op(op, left, right)
        if op in {"in", "not in"}:
            return self._infer_membership_op(op, left, right)
        if op == "+":
            list_concat = self._infer_list_concat_op(left, right, site_key=site_key)
            if list_concat is not None:
                return list_concat
        if left.type_set.is_top or right.type_set.is_top:
            return AbstractValue.unknown(origin=f"binop {op}")
        result = AbstractValue.bottom()
        invalid: list[tuple[str, str]] = []
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        resolved = self._binop_result_type(op, expanded_left_type, expanded_right_type)
                        if resolved is not None:
                            const_value = self._static_binop_const(op, left, expanded_left_type, right, expanded_right_type, resolved)
                            result = result.join(
                                AbstractValue.of_type(resolved, const_value=const_value, origin=f"binop {op}"),
                                max_members=self.max_variant_members,
                            )
                            continue
                        overloaded = self._infer_class_binop_overload(op, left, expanded_left_type, right, expanded_right_type)
                        if overloaded is None:
                            overloaded = self._infer_class_reflected_binop_overload(
                                op,
                                left,
                                expanded_left_type,
                                right,
                                expanded_right_type,
                            )
                        if overloaded is None:
                            invalid.append((expanded_left_type, expanded_right_type))
                        else:
                            result = result.join(overloaded, max_members=self.max_variant_members)
        if invalid:
            pairs = ", ".join(f"{l} {op} {r}" for l, r in invalid)
            raise TypeFlowError(f"operator '{op}' is not valid for possible type pair(s): {pairs}")
        if op in {"==", "!="}:
            compared = self._static_equality_result(left, None, right, None)
            if compared is not UNKNOWN_CONST:
                return AbstractValue.of_type("bool", const_value=compared if op == "==" else not compared, origin=f"binop {op}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_identity_op(self, op: str, left: AbstractValue, right: AbstractValue) -> AbstractValue:
        const_value = self._static_identity_result(left, right)
        if const_value is not UNKNOWN_CONST and op == "is not":
            const_value = not const_value
        return AbstractValue.of_type("bool", const_value=const_value, origin=f"identity {op}")

    def _static_identity_result(self, left: AbstractValue, right: AbstractValue) -> object:
        if left.type_set.is_top or right.type_set.is_top:
            return UNKNOWN_CONST
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return UNKNOWN_CONST
        none_type = parse_type("NoneType")
        if left.type_set.is_singleton and right.type_set.is_singleton:
            left_type = left.type_set.singleton
            right_type = right.type_set.singleton
            if left_type == none_type or right_type == none_type:
                return left_type == right_type
            if left_type is not None and right_type is not None and left_type.kind == TypeKind.TYPE_OBJECT and right_type.kind == TypeKind.TYPE_OBJECT:
                return left_type == right_type
        left_identity = self._static_reference_identity(left)
        right_identity = self._static_reference_identity(right)
        if left_identity is not None and right_identity is not None:
            return left_identity == right_identity
        if left.object_ids and right.object_ids and left.object_ids.isdisjoint(right.object_ids):
            return False
        return UNKNOWN_CONST

    def _static_reference_identity(self, value: AbstractValue) -> tuple[str, object] | None:
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        if not all(self._is_ref_like_type(member) for member in value.type_set.members):
            return None
        identities: set[tuple[str, object]] = set()
        identities.update(("ref", target) for target in value.ref_targets)
        identities.update(("param", target) for target in value.param_ref_targets)
        identities.update(("lvalue", target) for target in value.lvalue_targets)
        if len(value.object_ids) == 1:
            identities.add(("object", next(iter(value.object_ids))))
        return next(iter(identities)) if len(identities) == 1 else None

    def _infer_list_concat_op(
        self,
        left: AbstractValue,
        right: AbstractValue,
        *,
        site_key: str | None = None,
    ) -> AbstractValue | None:
        if left.type_set.is_top or right.type_set.is_top:
            return None
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return None
        element_set = TypeSet.bottom()
        saw_pair = False
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        if expanded_left_type.kind != TypeKind.LIST or expanded_right_type.kind != TypeKind.LIST:
                            return None
                        if not expanded_left_type.args or not expanded_right_type.args:
                            return None
                        saw_pair = True
                        element_set = element_set.join(TypeSet.of(expanded_left_type.args[0]), max_members=self.max_variant_members)
                        element_set = element_set.join(TypeSet.of(expanded_right_type.args[0]), max_members=self.max_variant_members)
        if not saw_pair:
            return None
        element_storage = "unknown" if element_set.is_bottom or element_set.is_top else element_set.to_storage_type()
        left_entries = self._static_list_entries(left)
        right_entries = self._static_list_entries(right)
        entries = None if left_entries is None or right_entries is None else (*left_entries, *right_entries)
        if site_key is None:
            object_id = f"list_concat{self._next_container_site}"
            self._next_container_site += 1
        else:
            object_id = f"list_concat:{site_key}"
        return AbstractValue.of_type(
            f"list[{element_storage}]",
            object_ids=(object_id,),
            local_ref_targets=self._values_local_ref_targets(entries if entries is not None else (left, right)),
            const_value=entries if entries is not None else UNKNOWN_CONST,
            origin="list concat",
        )

    def _binop_candidate_types(self, typ: TypeKey) -> tuple[TypeKey, ...]:
        if typ.kind == TypeKind.VARIANT:
            return typ.args
        return (typ,)

    def _infer_class_binop_overload(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        method_names = _operator_method_names(op)
        if not method_names:
            return None
        receiver = left.with_type_set(TypeSet.of(left_type), origin=f"operator {op} receiver")
        argument = right.with_type_set(TypeSet.of(right_type), origin=f"operator {op} argument")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(left_type):
            for method_name in method_names:
                methods = self._lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = self._narrow_args_for_params(method, [receiver, argument], allow_owned_to_ref=True)
                    if narrowed is None:
                        continue
                    matched = True
                    value = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
                    if op in {"==", "!=", "<", "<=", ">", ">="} and not self._type_set_assignable_to(value.type_set, "bool"):
                        raise TypeFlowError(f"operator '{op}' method '{method_name}' must return bool, got {value.type_set.to_storage_type()}")
                    result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _infer_class_reflected_binop_overload(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        method_names = _reflected_operator_method_names(op)
        if not method_names:
            return None
        receiver = right.with_type_set(TypeSet.of(right_type), origin=f"operator {op} reflected receiver")
        argument = left.with_type_set(TypeSet.of(left_type), origin=f"operator {op} reflected argument")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(right_type):
            for method_name in method_names:
                methods = self._lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = self._narrow_args_for_params(method, [receiver, argument], allow_owned_to_ref=True)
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
                hash_context = self._membership_hash_context(container_type)
                if hash_context is not None:
                    self._check_hashable_value(item, hash_context)
                const_result = self._static_membership_result(item, container, container_type)
                if const_result is not None:
                    const_results.append(const_result if op == "in" else not const_result)
                    continue
                invalid.append(f"{container_type} has no comparable membership element")
                continue
            if self._type_sets_may_overlap(item.type_set, expected):
                hash_context = self._membership_hash_context(container_type)
                if hash_context is not None:
                    self._check_hashable_value(item, hash_context)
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

    def _membership_hash_context(self, container_type: TypeKey) -> str | None:
        if container_type.kind == TypeKind.SET:
            return "set element"
        if container_type.kind in {TypeKind.DICT, TypeKind.DICT_KEYS}:
            return "dict key"
        return None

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
        if container_type.kind == TypeKind.TUPLE:
            entries = self._static_tuple_search_entries(container, container_type)
            if entries is None:
                runtime_const = self._tuple_runtime_const(container)
                if not isinstance(runtime_const, tuple):
                    return None
                entries = tuple(
                    AbstractValue.of_type(str(element_type), const_value=value, origin="tuple membership item")
                    for element_type, value in zip(container_type.args, runtime_const, strict=True)
                )
            return self._static_entries_membership_result(item, entries)
        if container_type.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY}:
            entries = self._static_list_entries(container)
            if entries is None:
                return None
            return self._static_entries_membership_result(item, entries)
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
            return self._static_entries_membership_result(item, tuple(value for _, value in entries))
        if container_type.kind == TypeKind.DICT_ITEMS:
            entries = self._static_dict_view_entries(container)
            if entries is None:
                return None
            return self._static_dict_items_membership_result(item, entries)
        if container_type == parse_type("range"):
            bounds = self._static_range_bounds(container)
            if bounds is None or not isinstance(item.const_value, int) or isinstance(item.const_value, bool):
                return None
            return item.const_value in range(*bounds)
        if container_type.kind == TypeKind.ITER:
            entries = self._static_iter_entries(container)
            if entries is None:
                return None
            return self._static_entries_membership_result(item, entries)
        return None

    def _static_entries_membership_result(
        self,
        item: AbstractValue,
        entries: tuple[AbstractValue, ...],
    ) -> bool | None:
        possible_unknown_match = False
        for entry in entries:
            if entry.const_value is not UNKNOWN_CONST:
                if entry.const_value == item.const_value:
                    return True
                continue
            if self._type_sets_may_overlap(entry.type_set, item.type_set):
                possible_unknown_match = True
        if possible_unknown_match:
            return None
        return False

    def _static_dict_items_membership_result(
        self,
        item: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool | None:
        item_entries = self._static_tuple_entries(item)
        if item_entries is not None and len(item_entries) == 2:
            key_value, value_value = item_entries
        else:
            pair = self._tuple_runtime_const(item)
            if not isinstance(pair, tuple) or len(pair) != 2:
                return None
            key_value = AbstractValue.of_type(literal_type(pair[0]), const_value=pair[0], origin="dict items membership key")
            value_value = AbstractValue.of_type(literal_type(pair[1]), const_value=pair[1], origin="dict items membership value")
        target_key = key_value.const_value
        if target_key is UNKNOWN_CONST:
            return None
        possible_unknown_match = False
        for key, value in entries:
            if key != target_key:
                continue
            if value_value.const_value is not UNKNOWN_CONST:
                if value.const_value is not UNKNOWN_CONST and value.const_value == value_value.const_value:
                    return True
                if value.const_value is UNKNOWN_CONST and self._type_sets_may_overlap(value.type_set, value_value.type_set):
                    possible_unknown_match = True
                continue
            if self._type_sets_may_overlap(value.type_set, value_value.type_set):
                possible_unknown_match = True
        if possible_unknown_match:
            return None
        return False

    def _membership_item_type_set(self, container: AbstractValue, container_type: TypeKey) -> TypeSet | None:
        if container_type.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
        } and container_type.args:
            storage_element = self._single_container_element_storage(container, container_type.kind)
            if storage_element is not None:
                return TypeSet.from_iterable(type_members_from_storage_type(storage_element))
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
        if container_type == parse_type("range"):
            return TypeSet.of("int64")
        sequence_set = self._sequence_protocol_element_type_set(container, container_type)
        if sequence_set is not None:
            return sequence_set
        return self._iterator_protocol_element_type_set(container, container_type)

    def _infer_unaryop(self, op: str, operand: AbstractValue) -> AbstractValue:
        if op == "not":
            self._check_bool_like(operand, f"unary {op}")
            const_value = not operand.const_value if isinstance(operand.const_value, bool) else UNKNOWN_CONST
            return AbstractValue.of_type("bool", const_value=const_value, origin=f"unary {op}")
        if op in {"+", "-"}:
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid: list[TypeKey] = []
            result = AbstractValue.bottom()
            for member in operand.type_set.members:
                for operand_type in self._binop_candidate_types(member):
                    if self._primitive_supports_unary_operator(operand_type, op):
                        const_value = self._static_unary_const(op, operand, operand_type, str(operand_type))
                        result = result.join(
                            AbstractValue.of_type(operand_type, const_value=const_value, origin=f"unary {op}"),
                            max_members=self.max_variant_members,
                        )
                        continue
                    overloaded = self._infer_class_unary_overload(op, operand, operand_type)
                    if overloaded is None:
                        invalid.append(operand_type)
                    else:
                        result = result.join(overloaded, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(f"unary '{op}' is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        if op == "~":
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid: list[TypeKey] = []
            result = AbstractValue.bottom()
            for member in operand.type_set.members:
                for operand_type in self._binop_candidate_types(member):
                    if operand_type in _INTEGER_LIKE_PRIMITIVES:
                        const_value = self._static_unary_const(op, operand, operand_type, str(operand_type))
                        result = result.join(
                            AbstractValue.of_type(operand_type, const_value=const_value, origin=f"unary {op}"),
                            max_members=self.max_variant_members,
                        )
                        continue
                    overloaded = self._infer_class_unary_overload(op, operand, operand_type)
                    if overloaded is None:
                        invalid.append(operand_type)
                    else:
                        result = result.join(overloaded, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(f"unary '~' is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        raise TypeFlowError(f"unsupported unary operator '{op}'")

    def _infer_class_unary_overload(
        self,
        op: str,
        operand: AbstractValue,
        operand_type: TypeKey,
    ) -> AbstractValue | None:
        method_name = _unary_operator_method_name(op)
        if method_name is None:
            return None
        receiver = operand.with_type_set(TypeSet.of(operand_type), origin=f"unary {op} receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(operand_type):
            methods = self._lookup_methods(class_def, method_name)
            if not methods:
                continue
            for method in methods:
                narrowed = self._narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                value = self._solve_method_summary(class_def, method, narrowed[0], [])
                result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _static_binop_const(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
        resolved_type: str,
    ) -> object:
        resolved_key = parse_type(resolved_type)
        try:
            if op in {"==", "!=", "<", "<=", ">", ">="}:
                if op in {"==", "!="}:
                    compared = self._static_equality_result(left, left_type, right, right_type)
                    if compared is UNKNOWN_CONST:
                        return UNKNOWN_CONST
                    value = compared if op == "==" else not compared
                    return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
                if left_type.kind == TypeKind.TUPLE and right_type.kind == TypeKind.TUPLE:
                    value = self._static_tuple_ordering_result(op, left, left_type, right, right_type)
                    if value is not UNKNOWN_CONST:
                        return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
                if left.const_value is UNKNOWN_CONST or right.const_value is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                value = {
                    "<": left.const_value < right.const_value,
                    "<=": left.const_value <= right.const_value,
                    ">": left.const_value > right.const_value,
                    ">=": left.const_value >= right.const_value,
                }[op]
                return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
            if left.const_value is UNKNOWN_CONST or right.const_value is UNKNOWN_CONST:
                return UNKNOWN_CONST
            if op == "+" and left_type == parse_type("str") and right_type == parse_type("str"):
                if isinstance(left.const_value, str) and isinstance(right.const_value, str):
                    return left.const_value + right.const_value
                return UNKNOWN_CONST
            if resolved_key in _INTEGER_PRIMITIVES:
                if not self._is_static_int_const(left.const_value) or not self._is_static_int_const(right.const_value):
                    return UNKNOWN_CONST
                value = self._static_integer_binop_const(op, left.const_value, right.const_value)
                if value is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                return value if self._const_value_fits_type(value, resolved_key) else UNKNOWN_CONST
            if resolved_key in _FLOAT_PRIMITIVES:
                if not self._is_static_numeric_const(left.const_value) or not self._is_static_numeric_const(right.const_value):
                    return UNKNOWN_CONST
                if (
                    op == "/"
                    and right.const_value == 0
                    and left_type in _INTEGER_LIKE_PRIMITIVES
                    and right_type in _INTEGER_LIKE_PRIMITIVES
                ):
                    raise TypeFlowError("operator '/' division by zero")
                value = self._static_float_binop_const(op, left.const_value, right.const_value)
                return value if value is not UNKNOWN_CONST else UNKNOWN_CONST
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return UNKNOWN_CONST

    def _static_integer_binop_const(self, op: str, left: int, right: int) -> object:
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "//":
            if right == 0:
                raise TypeFlowError("operator '//' division by zero")
            return self._truncating_integer_division(left, right)
        if op == "%":
            if right == 0:
                raise TypeFlowError("operator '%' modulo by zero")
            return left - self._truncating_integer_division(left, right) * right
        if op == "**":
            if right < 0:
                return UNKNOWN_CONST
            return left**right
        if op == "&":
            return left & right
        if op == "|":
            return left | right
        if op == "^":
            return left ^ right
        if op == "<<":
            if right < 0:
                raise TypeFlowError("operator '<<' negative shift count")
            return left << right
        if op == ">>":
            if right < 0:
                raise TypeFlowError("operator '>>' negative shift count")
            return left >> right
        return UNKNOWN_CONST

    def _truncating_integer_division(self, left: int, right: int) -> int:
        quotient = abs(left) // abs(right)
        return -quotient if (left < 0) != (right < 0) else quotient

    def _static_float_binop_const(self, op: str, left: int | float, right: int | float) -> object:
        if op == "+":
            return float(left + right)
        if op == "-":
            return float(left - right)
        if op == "*":
            return float(left * right)
        if op == "/":
            return UNKNOWN_CONST if right == 0 else float(left / right)
        if op == "//":
            return UNKNOWN_CONST if right == 0 else float(math.trunc(left / right))
        if op == "**":
            return float(left**right)
        return UNKNOWN_CONST

    def _static_unary_const(self, op: str, operand: AbstractValue, operand_type: TypeKey, resolved_type: str) -> object:
        if operand.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        resolved_key = parse_type(resolved_type)
        try:
            if resolved_key == _BOOL_PRIMITIVE:
                if not isinstance(operand.const_value, bool):
                    return UNKNOWN_CONST
                if op == "+":
                    return operand.const_value
                if op == "~":
                    return not operand.const_value
                return UNKNOWN_CONST
            if resolved_key in _INTEGER_PRIMITIVES:
                if not self._is_static_int_const(operand.const_value):
                    return UNKNOWN_CONST
                if op == "+":
                    value = +operand.const_value
                elif op == "-":
                    value = -operand.const_value
                elif op == "abs":
                    value = abs(operand.const_value)
                elif op == "~":
                    value = ~operand.const_value
                else:
                    return UNKNOWN_CONST
                return value if self._const_value_fits_type(value, resolved_key) else UNKNOWN_CONST
            if resolved_key in _FLOAT_PRIMITIVES:
                if not self._is_static_numeric_const(operand.const_value) or op not in {"+", "-", "abs"}:
                    return UNKNOWN_CONST
                if op == "+":
                    value = +operand.const_value
                elif op == "-":
                    value = -operand.const_value
                else:
                    value = abs(operand.const_value)
                return float(value)
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return UNKNOWN_CONST

    def _static_tuple_ordering_result(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> object:
        left_entries = self._static_tuple_search_entries(left, left_type)
        right_entries = self._static_tuple_search_entries(right, right_type)
        if left_entries is None or right_entries is None or len(left_entries) != len(right_entries):
            return UNKNOWN_CONST
        for left_entry, right_entry in zip(left_entries, right_entries, strict=True):
            if left_entry.const_value is UNKNOWN_CONST or right_entry.const_value is UNKNOWN_CONST:
                return UNKNOWN_CONST
            try:
                if left_entry.const_value == right_entry.const_value:
                    continue
                return {
                    "<": left_entry.const_value < right_entry.const_value,
                    "<=": left_entry.const_value <= right_entry.const_value,
                    ">": left_entry.const_value > right_entry.const_value,
                    ">=": left_entry.const_value >= right_entry.const_value,
                }[op]
            except (ArithmeticError, OverflowError, TypeError, ValueError):
                return UNKNOWN_CONST
        return op in {"<=", ">="}

    def _static_equality_result(
        self,
        left: AbstractValue,
        left_type: TypeKey | None,
        right: AbstractValue,
        right_type: TypeKey | None,
    ) -> object:
        left_key = self._static_equality_key(left, left_type)
        if left_key is UNKNOWN_CONST:
            return UNKNOWN_CONST
        right_key = self._static_equality_key(right, right_type)
        if right_key is UNKNOWN_CONST:
            return UNKNOWN_CONST
        return left_key == right_key

    def _static_equality_key(self, value: AbstractValue, typ: TypeKey | None) -> object:
        if typ is None and value.type_set.is_singleton:
            typ = value.type_set.singleton
        if typ is None:
            return self._raw_const_equality_key(value.const_value)
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            entries = self._static_list_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            entry_keys = self._static_abstract_value_equality_keys(entries)
            if entry_keys is UNKNOWN_CONST:
                return UNKNOWN_CONST
            return (typ.kind.value, entry_keys)
        if typ.kind == TypeKind.SET:
            entries = self._static_list_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            entry_keys = self._static_abstract_value_equality_keys(entries)
            if entry_keys is UNKNOWN_CONST:
                return UNKNOWN_CONST
            return ("set", frozenset(entry_keys))
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            entries = self._static_dict_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            item_keys = []
            for key, item in entries:
                key_key = self._raw_const_equality_key(key)
                item_key = self._static_equality_key(item, None)
                if key_key is UNKNOWN_CONST or item_key is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                item_keys.append((key_key, item_key))
            return ("dict", frozenset(item_keys))
        if typ.kind == TypeKind.DICT_KEYS:
            entries = self._static_dict_view_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            key_keys = tuple(self._raw_const_equality_key(key) for key, _ in entries)
            if any(key is UNKNOWN_CONST for key in key_keys):
                return UNKNOWN_CONST
            return ("dict_keys", frozenset(key_keys))
        if typ.kind == TypeKind.DICT_ITEMS:
            entries = self._static_dict_view_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            item_keys = []
            for key, item in entries:
                key_key = self._raw_const_equality_key(key)
                item_key = self._static_equality_key(item, None)
                if key_key is UNKNOWN_CONST or item_key is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                item_keys.append((key_key, item_key))
            return ("dict_items", frozenset(item_keys))
        if typ.kind == TypeKind.DICT_VALUES:
            return UNKNOWN_CONST
        if typ.kind == TypeKind.TUPLE:
            entries = self._static_tuple_entries(value)
            if entries is not None:
                entry_keys = self._static_abstract_value_equality_keys(entries)
                if entry_keys is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                return ("tuple", entry_keys)
            runtime_const = self._tuple_runtime_const(value)
            return self._raw_const_equality_key(runtime_const)
        return self._raw_const_equality_key(value.const_value)

    def _static_abstract_value_equality_keys(self, values: tuple[AbstractValue, ...]) -> object:
        keys = tuple(self._static_equality_key(value, None) for value in values)
        if any(key is UNKNOWN_CONST for key in keys):
            return UNKNOWN_CONST
        return keys

    def _raw_const_equality_key(self, value: object) -> object:
        if value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if isinstance(value, tuple):
            item_keys = tuple(self._raw_const_equality_key(item) for item in value)
            if any(key is UNKNOWN_CONST for key in item_keys):
                return UNKNOWN_CONST
            return ("tuple", item_keys)
        if isinstance(value, (str, int, float, bool, type(None))):
            return ("const", type(value).__name__, value)
        return UNKNOWN_CONST

    def _is_static_int_const(self, value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool)

    def _is_static_numeric_const(self, value: object) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def _const_value_fits_type(self, value: object, typ: TypeKey) -> bool:
        if typ in _INTEGER_PRIMITIVES:
            return self._is_static_int_const(value) and self._integer_literal_fits_primitive(value, typ)
        if typ in _FLOAT_PRIMITIVES:
            return self._is_static_numeric_const(value)
        if typ == parse_type("bool"):
            return isinstance(value, bool)
        if typ == parse_type("str"):
            return isinstance(value, str)
        return True

    def _binop_result_type(self, op: str, left_type: TypeKey, right_type: TypeKey) -> str | None:
        int64 = parse_type("int64")
        string = parse_type("str")
        if op in {"+", "-", "*", "/", "//", "%", "**"}:
            numeric = self._numeric_binop_result_type(op, left_type, right_type)
            if numeric is not None:
                return numeric
        if op in {"&", "|", "^"} and left_type in _INTEGER_LIKE_PRIMITIVES and right_type in _INTEGER_LIKE_PRIMITIVES:
            if left_type == _BOOL_PRIMITIVE and right_type == _BOOL_PRIMITIVE:
                return "bool"
            return self._promote_integer_primitive(left_type, right_type)
        if op in {"<<", ">>"} and left_type in _INTEGER_LIKE_PRIMITIVES and right_type in _INTEGER_LIKE_PRIMITIVES:
            return str(left_type)
        if op == "-" and left_type.kind == TypeKind.REF and right_type.kind == TypeKind.REF and left_type.args == right_type.args:
            return "int64"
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
            if left_type.kind == TypeKind.TYPE_OBJECT and right_type.kind == TypeKind.TYPE_OBJECT:
                return True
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
        return typ in _INTEGER_LIKE_PRIMITIVES or typ in _FLOAT_PRIMITIVES

    def _numeric_binop_result_type(self, op: str, left_type: TypeKey, right_type: TypeKey) -> str | None:
        if op == "%":
            return self._modulo_result_type(left_type, right_type)
        if left_type in _FLOAT_PRIMITIVES or right_type in _FLOAT_PRIMITIVES:
            if op not in {"+", "-", "*", "/", "//", "**"}:
                return None
            if not self._primitive_is_numeric(left_type) or not self._primitive_is_numeric(right_type):
                return None
            return self._promote_float_primitive(left_type, right_type)
        if left_type in _INTEGER_LIKE_PRIMITIVES and right_type in _INTEGER_LIKE_PRIMITIVES:
            if op == "/":
                return "float64"
            return self._promote_integer_primitive(left_type, right_type)
        return None

    def _modulo_result_type(self, left_type: TypeKey, right_type: TypeKey) -> str | None:
        if left_type not in _INTEGER_PRIMITIVES or right_type not in _INTEGER_PRIMITIVES:
            return None
        left_signed, left_bits = self._integer_primitive_shape(left_type)
        right_signed, right_bits = self._integer_primitive_shape(right_type)
        if left_signed != right_signed:
            return None
        prefix = "int" if left_signed else "uint"
        return f"{prefix}{max(left_bits, right_bits)}"

    def _promote_float_primitive(self, left_type: TypeKey, right_type: TypeKey) -> str:
        if left_type == parse_type("float64") or right_type == parse_type("float64"):
            return "float64"
        return "float32"

    def _promote_integer_primitive(self, left_type: TypeKey, right_type: TypeKey) -> str:
        if left_type == _BOOL_PRIMITIVE and right_type == _BOOL_PRIMITIVE:
            return "int8"
        if left_type == _BOOL_PRIMITIVE:
            return str(right_type)
        if right_type == _BOOL_PRIMITIVE:
            return str(left_type)
        left_signed, left_bits = self._integer_primitive_shape(left_type)
        right_signed, right_bits = self._integer_primitive_shape(right_type)
        if left_signed == right_signed:
            prefix = "int" if left_signed else "uint"
            return f"{prefix}{max(left_bits, right_bits)}"
        return f"int{max(left_bits, right_bits)}"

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
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if member == parse_type("bool"):
                continue
            bool_result = self._infer_class_bool_overload(value, member)
            if bool_result is None:
                invalid.append(member)
                continue
            if not self._type_set_assignable_to(bool_result.type_set, "bool"):
                raise TypeFlowError(
                    f"{context} method '__bool__' must return bool, got {bool_result.type_set.to_storage_type()}"
                )
        if invalid:
            raise TypeFlowError(f"{context} expects bool, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _check_numeric_like(self, value: AbstractValue, context: str) -> None:
        if value.type_set.is_top:
            return
        invalid = [
            member
            for member in value.type_set.members
            if not self._primitive_is_numeric(member)
        ]
        if invalid:
            raise TypeFlowError(f"{context} expects numeric, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _infer_class_bool_overload(self, value: AbstractValue, value_type: TypeKey) -> AbstractValue | None:
        receiver = value.with_type_set(TypeSet.of(value_type), origin="bool-like receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(value_type):
            methods = self._lookup_methods(class_def, "__bool__")
            if not methods:
                continue
            for method in methods:
                narrowed = self._narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                value = self._solve_method_summary(class_def, method, narrowed[0], [])
                result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _infer_builtin_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        if not receiver.type_set.members:
            return None
        type_object_builtin = self._infer_builtin_type_object_method(name, receiver, args, call_expr)
        if type_object_builtin is not None:
            return type_object_builtin
        if name == "__str__":
            return self._infer_dunder_str_method(receiver, args)
        primitive_operator_method = self._infer_primitive_operator_method(name, receiver, args)
        if primitive_operator_method is not None:
            return primitive_operator_method
        if name == "copy":
            if args:
                raise TypeFlowError("copy expects 0 arguments")
            result = AbstractValue.bottom()
            handled = False
            for typ in receiver.type_set.members:
                if typ.kind not in {TypeKind.LIST, TypeKind.ILIST, TypeKind.DICT, TypeKind.SET}:
                    return None
                handled = True
                result_type = self._container_copy_result_type(receiver, typ)
                result_kind = TypeKind.LIST if typ.kind == TypeKind.ILIST else typ.kind
                object_ids = (self._container_site_id(call_expr, result_kind.value),) if call_expr is not None else ()
                const_value = UNKNOWN_CONST
                if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET}:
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
                    AbstractValue.of_type(
                        str(result_type),
                        object_ids=object_ids,
                        local_ref_targets=receiver.local_ref_targets,
                        const_value=const_value,
                        origin=f"{typ.kind.value}.copy",
                    ),
                    max_members=self.max_variant_members,
                )
            if handled:
                return result
        if name in {
            "startswith",
            "__str__",
            "endswith",
            "find",
            "rfind",
            "rindex",
            "replace",
            "lower",
            "upper",
            "casefold",
            "capitalize",
            "title",
            "swapcase",
            "center",
            "ljust",
            "rjust",
            "zfill",
            "strip",
            "lstrip",
            "rstrip",
            "removeprefix",
            "removesuffix",
            "split",
            "rsplit",
            "splitlines",
            "partition",
            "rpartition",
            "join",
            "isascii",
            "isalnum",
            "isalpha",
            "isdecimal",
            "isdigit",
            "isnumeric",
            "isspace",
            "islower",
            "isupper",
            "byte_at",
            "byte_slice",
            "codepoint_at",
            "codepoint_len",
            "grapheme_len",
        }:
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
                element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                if name == "append":
                    if len(args) != 1:
                        raise TypeFlowError("list.append expects 1 argument")
                    if not self._value_assignable_to_storage(args[0], element_type):
                        raise TypeFlowError(f"list.append cannot accept {args[0].type_set.to_storage_type()} for list element type {typ.args[0]}")
                elif name == "extend":
                    if len(args) != 1:
                        raise TypeFlowError("list.extend expects 1 argument")
                    if not self._iterable_value_assignable_to_storage(args[0], element_type):
                        element_set = self._iter_element_type_set(args[0])
                        raise TypeFlowError(f"list.extend cannot accept element type {element_set.to_storage_type()} for list element type {typ.args[0]}")
                elif name == "insert":
                    if len(args) != 2:
                        raise TypeFlowError("list.insert expects 2 arguments")
                    self._check_int_index(args[0], "list.insert")
                    if not self._value_assignable_to_storage(args[1], element_type):
                        raise TypeFlowError(f"list.insert cannot accept {args[1].type_set.to_storage_type()} for list element type {typ.args[0]}")
            return AbstractValue.of_type("NoneType", origin=f"list.{name}")
        if name in {"index", "count"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ == parse_type("str"):
                    result = result.join(
                        self._infer_str_method(name, receiver, args, call_expr),
                        max_members=self.max_variant_members,
                    )
                    continue
                if typ == parse_type("range"):
                    if len(args) != 1:
                        raise TypeFlowError(f"range.{name} expects 1 argument")
                    if not self._type_set_assignable_to(args[0].type_set, "int64"):
                        raise TypeFlowError(f"range.{name} cannot accept {args[0].type_set.to_storage_type()} for range value")
                    const_result = self._static_range_search_result(name, receiver, args[0])
                    if const_result is _STATIC_SEARCH_MISSING:
                        raise TypeFlowError(f"range.index missing static value {args[0].const_value!r}")
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"range.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("int64", origin=f"range.{name}"), max_members=self.max_variant_members)
                    continue
                if typ.kind == TypeKind.TUPLE:
                    if name == "count" and len(args) != 1:
                        raise TypeFlowError("tuple.count expects 1 argument")
                    if name == "index" and len(args) not in {1, 2, 3}:
                        raise TypeFlowError("tuple.index expects 1 to 3 arguments")
                    element_set = TypeSet.from_iterable(typ.args) if typ.args else TypeSet.bottom()
                    if typ.args and not self._type_sets_may_overlap(args[0].type_set, element_set):
                        raise TypeFlowError(
                            f"tuple.{name} cannot accept {args[0].type_set.to_storage_type()} for tuple element type {element_set.to_storage_type()}"
                        )
                    bounds: tuple[int, ...] | None = ()
                    if name == "index" and len(args) > 1:
                        self._check_optional_str_bounds(args[1:], "tuple.index")
                        bounds = self._static_str_bounds(args[1:])
                    const_result = (
                        self._static_sequence_search_result(name, self._static_tuple_search_entries(receiver, typ), args[0], bounds or ())
                        if bounds is not None
                        else None
                    )
                    if const_result is _STATIC_SEARCH_MISSING:
                        raise TypeFlowError(f"tuple.index missing static value {args[0].const_value!r}")
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"tuple.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("int64", origin=f"tuple.{name}"), max_members=self.max_variant_members)
                    continue
                if typ.kind not in {TypeKind.LIST, TypeKind.ILIST} or not typ.args:
                    return None
                if name == "count" and len(args) != 1:
                    raise TypeFlowError("list.count expects 1 argument")
                if name == "index" and len(args) not in {1, 2, 3}:
                    raise TypeFlowError("list.index expects 1 to 3 arguments")
                element_type = self._single_container_element_storage(receiver, typ.kind) or str(typ.args[0])
                if not self._type_set_assignable_to(args[0].type_set, element_type):
                    raise TypeFlowError(f"list.{name} cannot accept {args[0].type_set.to_storage_type()} for list element type {element_type}")
                bounds: tuple[int, ...] | None = ()
                if name == "index" and len(args) > 1:
                    self._check_optional_str_bounds(args[1:], "list.index")
                    bounds = self._static_str_bounds(args[1:])
                const_result = self._static_list_search_result(name, receiver, args[0], bounds or ()) if bounds is not None else None
                if const_result is _STATIC_SEARCH_MISSING:
                    raise TypeFlowError(f"list.index missing static value {args[0].const_value!r}")
                if const_result is not None:
                    result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"list.{name}"), max_members=self.max_variant_members)
                else:
                    result = result.join(AbstractValue.of_type("int64", origin=f"list.{name}"), max_members=self.max_variant_members)
            return result
        if name == "pop":
            result = AbstractValue.bottom()
            handled = False
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args:
                    handled = True
                    if len(args) > 1:
                        raise TypeFlowError("list.pop expects 0 or 1 argument")
                    element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                    value = self._static_list_pop_value(receiver, args, element_type)
                    result = result.join(value, max_members=self.max_variant_members)
                elif typ.kind == TypeKind.SET and typ.args:
                    handled = True
                    if args:
                        raise TypeFlowError("set.pop expects 0 arguments")
                    element_type = self._single_container_element_storage(receiver, TypeKind.SET) or str(typ.args[0])
                    value = self._static_set_pop_value(receiver, element_type)
                    result = result.join(value, max_members=self.max_variant_members)
                elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                    continue
                else:
                    return None
            if handled:
                return result.with_type_set(result.type_set, origin="pop")
        if name in {"get", "update", "pop", "popitem", "setdefault"} and any(typ.kind == TypeKind.DICT for typ in receiver.type_set.members):
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                key_type_key, value_type_key = self._dict_receiver_key_value_types(receiver, typ)
                key_type = str(key_type_key)
                value_type = str(value_type_key)
                if name == "get":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.get expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.get cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.get"), max_members=self.max_variant_members)
                    elif self._static_dict_entries(receiver) is not None and _is_static_dict_key(args[0].const_value):
                        fallback = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", origin="dict.get")
                        result = result.join(fallback.with_type_set(fallback.type_set, origin="dict.get"), max_members=self.max_variant_members)
                    else:
                        possible = self._dict_possible_read_value(receiver, value_type, "dict.get")
                        result = result.join(possible, max_members=self.max_variant_members)
                        if len(args) == 2:
                            result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.get"), max_members=self.max_variant_members)
                        else:
                            result = result.join(AbstractValue.of_type("NoneType", origin="dict.get"), max_members=self.max_variant_members)
                elif name == "pop":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.pop expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.pop cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.pop"), max_members=self.max_variant_members)
                    elif self._static_dict_entries(receiver) is not None and _is_static_dict_key(args[0].const_value):
                        if len(args) == 2:
                            result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.pop"), max_members=self.max_variant_members)
                        else:
                            raise TypeFlowError(f"dict.pop missing static key {args[0].const_value!r}")
                    else:
                        possible = self._dict_possible_read_value(receiver, value_type, "dict.pop")
                        result = result.join(possible, max_members=self.max_variant_members)
                        if len(args) == 2:
                            result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.pop"), max_members=self.max_variant_members)
                elif name == "popitem":
                    if args:
                        raise TypeFlowError("dict.popitem expects 0 arguments")
                    result = result.join(
                        self._static_dict_popitem_value(receiver, key_type, value_type),
                        max_members=self.max_variant_members,
                    )
                elif name == "setdefault":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.setdefault expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.setdefault cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    default = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", const_value=None, origin="dict.setdefault default")
                    if not self._type_set_assignable_to(default.type_set, value_type):
                        raise TypeFlowError(f"dict.setdefault cannot accept default type {default.type_set.to_storage_type()} for dict value type {value_type_key}")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                    elif self._static_dict_entries(receiver) is not None and _is_static_dict_key(args[0].const_value):
                        result = result.join(default.with_type_set(default.type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                    else:
                        possible = self._dict_possible_read_value(receiver, value_type, "dict.setdefault")
                        result = result.join(possible, max_members=self.max_variant_members)
                        result = result.join(default.with_type_set(default.type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                elif name == "update":
                    if len(args) != 1:
                        raise TypeFlowError("dict.update expects 1 argument")
                    for member in args[0].type_set.members:
                        if member.kind == TypeKind.DICT and len(member.args) == 2:
                            update_key_type, update_value_type = member.args
                        else:
                            pair_type = self._dict_constructor_pair_type(member)
                            if pair_type is None:
                                raise TypeFlowError(f"dict.update expects dict or iterable of key/value pairs, got {member}")
                            update_key_type, update_value_type = pair_type
                        if not self._type_assignable_to(update_key_type, key_type_key):
                            raise TypeFlowError(f"dict.update cannot accept key type {update_key_type} for dict key type {key_type_key}")
                        self._check_hashable_type(update_key_type, "dict key")
                        if not self._type_assignable_to(update_value_type, value_type_key):
                            raise TypeFlowError(f"dict.update cannot accept value type {update_value_type} for dict value type {value_type_key}")
            if name in {"get", "pop", "popitem", "setdefault"}:
                return result
            return AbstractValue.of_type("NoneType", origin="dict.update")
        if name in {"keys", "values", "items"}:
            result = TypeSet.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                if args:
                    raise TypeFlowError(f"dict.{name} expects 0 arguments")
                key_type, value_type = self._dict_receiver_key_value_types(receiver, typ)
                if name == "keys":
                    view_type = TypeKey(TypeKind.DICT_KEYS, args=(key_type,))
                elif name == "values":
                    view_type = TypeKey(TypeKind.DICT_VALUES, args=(value_type,))
                else:
                    view_type = TypeKey(TypeKind.DICT_ITEMS, args=(key_type, value_type))
                result = result.join(TypeSet.of(view_type), max_members=self.max_variant_members)
            view = AbstractValue.from_type_set(
                result,
                local_ref_targets=receiver.local_ref_targets if name in {"values", "items"} else (),
                origin=f"dict.{name}",
            )
            entries = self._static_dict_entries(receiver)
            if entries is not None:
                view = replace(
                    view,
                    const_value=("dict_view", name, entries),
                    local_ref_targets=(
                        self._dict_view_local_ref_targets(name, entries)
                        | (receiver.local_ref_targets if name in {"values", "items"} else frozenset())
                    ),
                )
            return view
        if name == "contains":
            if len(args) != 1:
                raise TypeFlowError("contains expects 1 argument")
            return self._infer_membership_op("in", args[0], receiver)
        if name in {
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
        }:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                if len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                element_type = self._single_container_element_storage(receiver, TypeKind.SET) or str(typ.args[0])
                arg_element_set = self._iter_element_type_set(args[0])
                if not self._iterable_value_assignable_to_storage(args[0], element_type):
                    raise TypeFlowError(f"set.{name} cannot accept element type {arg_element_set.to_storage_type()} for set element type {typ.args[0]}")
                self._check_hashable_type_set(arg_element_set, "set element")
                if name in {"update", "intersection_update", "difference_update", "symmetric_difference_update"}:
                    result = result.join(AbstractValue.of_type("NoneType", origin=f"set.{name}"), max_members=self.max_variant_members)
                    continue
                if name in {"issubset", "issuperset", "isdisjoint"}:
                    const_result = self._static_set_relation_result(name, receiver, args[0])
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("bool", const_value=const_result, origin=f"set.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("bool", origin=f"set.{name}"), max_members=self.max_variant_members)
                    continue
                const_entries = self._static_set_binary_entries(name, receiver, args[0])
                value = AbstractValue.of_type(f"set[{element_type}]", origin=f"set.{name}")
                if const_entries is not None:
                    value = replace(
                        value,
                        const_value=const_entries,
                        local_ref_targets=self._values_local_ref_targets(const_entries),
                    )
                result = result.join(value, max_members=self.max_variant_members)
            return result
        if name in {"add", "remove", "discard"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args and name == "remove":
                    if len(args) != 1:
                        raise TypeFlowError("list.remove expects 1 argument")
                    element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                    if not self._value_assignable_to_storage(args[0], element_type):
                        raise TypeFlowError(f"list.remove cannot accept {args[0].type_set.to_storage_type()} for list element type {element_type}")
                    result = result.join(AbstractValue.of_type("NoneType", origin="list.remove"), max_members=self.max_variant_members)
                    continue
                if typ.kind == TypeKind.DICT and len(typ.args) == 2 and name == "remove":
                    if len(args) != 1:
                        raise TypeFlowError("dict.remove expects 1 argument")
                    key_type_key, _ = self._dict_receiver_key_value_types(receiver, typ)
                    key_type = str(key_type_key)
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.remove cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    const_result = self._static_dict_key_present(receiver, args[0])
                    value = (
                        AbstractValue.of_type("bool", const_value=const_result, origin="dict.remove")
                        if const_result is not None
                        else AbstractValue.of_type("bool", origin="dict.remove")
                    )
                    result = result.join(value, max_members=self.max_variant_members)
                    continue
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                element_type = self._single_container_element_storage(receiver, TypeKind.SET) or str(typ.args[0])
                if len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                if not self._value_assignable_to_storage(args[0], element_type):
                    raise TypeFlowError(f"set.{name} cannot accept {args[0].type_set.to_storage_type()} for set element type {typ.args[0]}")
                self._check_hashable_value(args[0], "set element")
                if name in {"remove", "discard"}:
                    const_result = self._static_set_value_present(receiver, args[0])
                    value = (
                        AbstractValue.of_type("bool", const_value=const_result, origin=f"set.{name}")
                        if const_result is not None
                        else AbstractValue.of_type("bool", origin=f"set.{name}")
                    )
                    result = result.join(value, max_members=self.max_variant_members)
                else:
                    result = result.join(AbstractValue.of_type("NoneType", origin=f"set.{name}"), max_members=self.max_variant_members)
            return result
        if name in {"reverse", "sort"}:
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.LIST or not typ.args:
                    return None
                if args:
                    raise TypeFlowError(f"list.{name} expects 0 arguments")
            return AbstractValue.of_type("NoneType", origin=f"list.{name}")
        if name == "clear":
            for typ in receiver.type_set.members:
                if typ.kind not in {TypeKind.LIST, TypeKind.DICT, TypeKind.SET}:
                    return None
                if args:
                    raise TypeFlowError(f"{typ.kind.value}.clear expects 0 arguments")
            return AbstractValue.of_type("NoneType", origin="clear")
        return None

    def _infer_primitive_operator_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        if not all(self._primitive_is_numeric(member) for member in receiver.type_set.members):
            return None
        unary_op = _operator_method_unary_op(name)
        if unary_op is not None:
            if not all(self._primitive_supports_unary_operator(member, unary_op) for member in receiver.type_set.members):
                return None
            if args:
                raise TypeFlowError(f"{name} expects 0 arguments")
            return self._infer_unaryop(unary_op, receiver)
        binary_op = _operator_method_binary_op(name)
        if binary_op is not None:
            if not all(self._primitive_supports_binary_operator(member, binary_op) for member in receiver.type_set.members):
                return None
            if len(args) != 1:
                raise TypeFlowError(f"{name} expects 1 argument")
            return self._infer_binop(binary_op, receiver, args[0])
        reflected_binary_op = _operator_method_reflected_binary_op(name)
        if reflected_binary_op is not None:
            if not all(self._primitive_supports_binary_operator(member, reflected_binary_op) for member in receiver.type_set.members):
                return None
            if len(args) != 1:
                raise TypeFlowError(f"{name} expects 1 argument")
            return self._infer_binop(reflected_binary_op, args[0], receiver)
        return None

    def _primitive_operator_method_exists(self, typ: TypeKey, name: str) -> bool:
        unary_op = _operator_method_unary_op(name)
        if unary_op is not None:
            return self._primitive_supports_unary_operator(typ, unary_op)
        binary_op = _operator_method_binary_op(name)
        if binary_op is not None:
            return self._primitive_supports_binary_operator(typ, binary_op)
        reflected_binary_op = _operator_method_reflected_binary_op(name)
        return reflected_binary_op is not None and self._primitive_supports_binary_operator(typ, reflected_binary_op)

    def _primitive_supports_unary_operator(self, typ: TypeKey, op: str) -> bool:
        if op == "+":
            return self._primitive_is_numeric(typ)
        if op == "-":
            return self._primitive_is_numeric(typ) and typ != _BOOL_PRIMITIVE
        if op == "~":
            return typ in _INTEGER_LIKE_PRIMITIVES
        return False

    def _primitive_supports_binary_operator(self, typ: TypeKey, op: str) -> bool:
        if not self._primitive_is_numeric(typ):
            return False
        if op == "%":
            return typ in _INTEGER_PRIMITIVES
        return True

    def _infer_builtin_type_object_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue | None:
        if name != "fromkeys" or not self._is_dict_type_object_value(receiver):
            return None
        if len(args) not in {1, 2}:
            raise TypeFlowError("dict.fromkeys expects 1 or 2 arguments")
        keys = args[0]
        default = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", const_value=None, origin="dict.fromkeys default")
        key_set = self._iter_element_type_set(keys)
        self._check_hashable_type_set(key_set, "dict key")
        value_type = default.type_set.to_storage_type()
        result = AbstractValue.of_type(
            f"dict[{key_set.to_storage_type()}, {value_type}]",
            object_ids=(self._container_site_id(call_expr, "dict"),) if call_expr is not None else (),
            local_ref_targets=keys.local_ref_targets | default.local_ref_targets,
            origin="dict.fromkeys",
        )
        entries = self._static_dict_fromkeys_entries(keys, default)
        if entries is None:
            return result
        return replace(
            result,
            const_value=entries,
            local_ref_targets=keys.local_ref_targets | default.local_ref_targets | self._values_local_ref_targets(value for _, value in entries),
        )

    def _is_dict_type_object_value(self, value: AbstractValue) -> bool:
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        for member in value.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                return False
            target = member.args[0]
            if target.kind == TypeKind.DICT:
                continue
            if target.kind == TypeKind.CLASS and target.name == "dict" and not target.args:
                continue
            return False
        return True

    def _static_dict_fromkeys_entries(
        self,
        keys: AbstractValue,
        default: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        key_entries = self._static_iterable_entries(keys)
        if key_entries is None:
            return None
        entries: list[tuple[object, AbstractValue]] = []
        for key in key_entries:
            if not _is_static_dict_key(key.const_value):
                return None
            entries.append((key.const_value, default.with_type_set(default.type_set, origin="dict.fromkeys value")))
        return tuple(entries)

    def _infer_call(self, name: str, args: list[AbstractValue], env: TypeEnv, *, call_site: str | None = None) -> AbstractValue:
        primitive_constructor = self._direct_primitive_constructor_type(name)
        if primitive_constructor is not None:
            return self._infer_direct_primitive_constructor_call(primitive_constructor, args)
        if name == "str":
            return self._infer_str_constructor_call(args)
        if name == "NoneType":
            return self._infer_none_type_constructor_call(args)
        if name in {"list", "set", "tuple", "dict"}:
            return self._infer_container_constructor_call(name, args, call_site=call_site)
        if name == "slice":
            return self._infer_slice_call(args)
        if name == "alloc":
            return self._infer_alloc_call(args, env, call_site=call_site)
        if name == "dealloc":
            return self._infer_dealloc_call(args)
        if name == "iter":
            if len(args) != 1:
                raise TypeFlowError("iter(...) expects 1 argument")
            protocol_iter = self._explicit_iterator_protocol_value(args[0])
            if protocol_iter is not None:
                return protocol_iter
            element_set = self._iter_element_type_set(args[0])
            item_type = element_set.to_storage_type()
            return AbstractValue.of_type(
                f"iter[{item_type}]",
                local_ref_targets=args[0].local_ref_targets,
                const_value=self._static_iter_const(args[0]),
                origin="iter",
            )
        if name == "enumerate":
            if len(args) not in {1, 2}:
                raise TypeFlowError("enumerate(...) expects 1 or 2 arguments")
            start = args[1] if len(args) == 2 else AbstractValue.of_type("int64", const_value=0, origin="enumerate default start")
            if not self._type_set_assignable_to(start.type_set, "int64"):
                raise TypeFlowError(f"enumerate(...) start expects int64, got {start.type_set.to_storage_type()}")
            element_set = self._iter_element_type_set(args[0])
            item_type = element_set.to_storage_type()
            return AbstractValue.of_type(
                f"iter[tuple[int64, {item_type}]]",
                local_ref_targets=args[0].local_ref_targets,
                const_value=self._static_enumerate_iter_const(args[0], start),
                origin="enumerate",
            )
        if name == "zip":
            item_types = tuple(self._iter_element_type_set(arg).to_storage_type() for arg in args)
            return AbstractValue.of_type(
                f"iter[tuple[{', '.join(item_types)}]]",
                local_ref_targets=frozenset(target for arg in args for target in arg.local_ref_targets),
                const_value=self._static_zip_iter_const(args),
                origin="zip",
            )
        if name == "next":
            return self._infer_next_call(args)
        if name in {"sorted", "reversed"}:
            return self._infer_iterable_to_list_call(name, args, call_site=call_site)
        if name in {"all", "any"}:
            return self._infer_iterable_bool_reduction_call(name, args)
        if name == "sum":
            return self._infer_iterable_sum_call(args)
        if name == "abs":
            return self._infer_abs_call(args)
        if name == "round":
            return self._infer_round_call(args)
        if name in {"min", "max"}:
            return self._infer_min_max_call(name, args)
        if name == "pow":
            return self._infer_pow_call(args)
        if name == "divmod":
            return self._infer_divmod_call(args, call_site=call_site)
        if name == "ord":
            return self._infer_ord_call(args)
        if name == "chr":
            return self._infer_chr_call(args)
        if name == "print":
            return self._infer_print_call(args)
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
            if len(args) == 3 and args[2].const_value == 0:
                raise TypeFlowError("range(...) step cannot be 0")
            return AbstractValue.of_type("range", const_value=self._static_range_const(args), origin="range")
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

    def _infer_alloc_call(self, args: list[AbstractValue], env: TypeEnv, *, call_site: str | None = None) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("alloc(...) expects type object and count")
        type_arg, count = args
        if not self._type_set_assignable_to(count.type_set, "int64"):
            raise TypeFlowError(f"alloc(...) expects int64 count, got {count.type_set.to_storage_type()}")
        if type_arg.type_set.is_top:
            return AbstractValue.unknown(origin="alloc")
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for member in type_arg.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                invalid.append(member)
                continue
            object_ids: tuple[str, ...] = ()
            if call_site is not None:
                site_key = self._alloc_site_key(call_site, str(member.args[0]))
                object_id = self._alloc_object_id(site_key, env.allocation_generation(site_key))
                object_ids = (object_id,)
            result = result.join(
                AbstractValue.of_type(f"ref[{member.args[0]}]", object_ids=object_ids, origin="alloc"),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(f"alloc(...) expects type object, got {', '.join(str(item) for item in sorted(invalid))}")
        return result

    def _advance_alloc_generations_for_call(
        self,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> TypeEnv:
        if name != "alloc" or call_site is None or len(args) != 2 or not env.reachable:
            return env
        type_arg, _ = args
        if type_arg.type_set.is_top:
            return env
        current = env
        for member in type_arg.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                continue
            site_key = self._alloc_site_key(call_site, str(member.args[0]))
            current_generation = current.allocation_generation(site_key)
            if current_generation >= _WIDENED_ALLOC_GENERATION:
                continue
            current = current.with_allocation_generation(site_key, current_generation + 1)
        return current

    def _alloc_site_key(self, call_site: str, storage_type: str) -> tuple[str, str, str]:
        return ("alloc", call_site, storage_type)

    def _alloc_object_id(self, site_key: object, generation: int) -> str:
        base_id = self._allocation_sites.get(site_key)
        if base_id is None:
            base_id = f"alloc{self._next_allocation_site}"
            self._next_allocation_site += 1
            self._allocation_sites[site_key] = base_id
        if generation >= _WIDENED_ALLOC_GENERATION:
            return f"{base_id}@*"
        if generation <= 0:
            return base_id
        return f"{base_id}@{generation}"

    def _infer_dealloc_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("dealloc(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("NoneType", origin="dealloc")
        invalid = [
            member
            for member in value.type_set.members
            if not (
                (member.kind == TypeKind.REF and member.args)
                or member.kind == TypeKind.UREF
            )
        ]
        if invalid:
            raise TypeFlowError(f"dealloc(...) expects ref or uref, got {', '.join(str(item) for item in sorted(invalid))}")
        return AbstractValue.of_type("NoneType", origin="dealloc")

    def _infer_slice_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2, 3}:
            raise TypeFlowError("slice(...) expects 1 to 3 arguments")
        for index, arg in enumerate(args):
            self._check_slice_call_argument(arg, f"slice(...) argument {index + 1}")
        const_value: object = UNKNOWN_CONST
        parts = [None, None, None]
        if len(args) == 1:
            parts[1] = self._slice_call_const_expr(args[0])
        else:
            parts[0] = self._slice_call_const_expr(args[0])
            parts[1] = self._slice_call_const_expr(args[1])
            if len(args) == 3:
                parts[2] = self._slice_call_const_expr(args[2])
        if all(part is not _DYNAMIC_SLICE_BOUND for part in parts):
            const_value = SliceExpr(parts[0], parts[1], parts[2])
        return AbstractValue.of_type("slice", const_value=const_value, origin="slice")

    def _check_slice_call_argument(self, arg: AbstractValue, context: str) -> None:
        if arg.type_set.is_top:
            return
        allowed = TypeSet.of("int64", "NoneType")
        if not arg.type_set.is_subset_of(allowed):
            raise TypeFlowError(f"{context} expects int64 or NoneType, got {arg.type_set.to_storage_type()}")

    def _slice_call_const_expr(self, arg: AbstractValue) -> Expr | None | object:
        if isinstance(arg.const_value, int):
            return Literal(arg.const_value)
        if arg.const_value is None:
            return None
        return _DYNAMIC_SLICE_BOUND

    def _tuple_index_local_ref_targets(
        self,
        receiver: AbstractValue,
        element_types: tuple[TypeKey, ...],
    ) -> frozenset[str]:
        if not receiver.local_ref_targets:
            return frozenset()
        if any(self._type_may_carry_local_ref_target(element_type) for element_type in element_types):
            return receiver.local_ref_targets
        return frozenset()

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
            TypeKind.ILIST,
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
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is not None:
            self._check_function_visible(lookup_name)
            return self._infer_user_call_named(lookup_name, args, kwargs, env, positional_exprs, kwarg_exprs, call_site=call_site)
        type_object = self._type_object_call_target(name, env)
        if type_object is not None:
            return self._infer_type_object_call_named(
                name,
                type_object,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        if not kwargs:
            if name == "type":
                if len(args) != 1:
                    raise TypeFlowError("type(...) expects 1 argument")
                return self._type_of_value(args[0], env)
            if name == "hasattr":
                if len(args) != 2:
                    raise TypeFlowError("hasattr(...) expects value and attribute name")
                attr_name = args[1].const_value
                if not isinstance(attr_name, str):
                    raise TypeFlowError("hasattr(...) expects a statically known string attribute name")
                return self._has_attr_value(args[0], attr_name)
            if name == "isinstance":
                return self._infer_isinstance_call(args, env)
            if name == "issubclass":
                return self._infer_issubclass_call(args)
            if name == "callable":
                return self._infer_callable_builtin_call(args)
            if name == "hash":
                return self._infer_hash_call(args, env)
            if name == "len" and len(args) == 1:
                return self._infer_call(name, [self._read_ref_like_value(args[0], env)], env, call_site=call_site)
            if name == "map":
                return self._infer_map_call(args, env, call_site=call_site)
            if name == "filter":
                return self._infer_filter_call(args, env, call_site=call_site)
            return self._infer_call(name, args, env, call_site=call_site)
        raise TypeFlowError(f"call target '{name}' does not accept keyword arguments")

    def _infer_iterable_to_list_call(
        self,
        name: str,
        args: list[AbstractValue],
        *,
        call_site: str | None,
    ) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        element_set = self._iter_element_type_set(args[0])
        result = AbstractValue.of_type(
            f"list[{element_set.to_storage_type()}]",
            object_ids=(call_site,) if call_site is not None else (),
            local_ref_targets=args[0].local_ref_targets,
            origin=name,
        )
        entries = self._static_iterable_entries(args[0])
        if entries is None:
            return result
        if name == "reversed":
            entries = tuple(reversed(entries))
        else:
            sorted_entries = self._static_list_sort_entries(entries)
            if sorted_entries is None:
                return replace(
                    result,
                    local_ref_targets=self._values_local_ref_targets(entries),
                    const_value=UNKNOWN_CONST,
                )
            entries = sorted_entries
        return replace(
            result,
            local_ref_targets=self._values_local_ref_targets(entries),
            const_value=entries,
        )

    def _infer_next_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2}:
            raise TypeFlowError("next(...) expects 1 or 2 arguments")
        iterator = args[0]
        default = args[1] if len(args) == 2 else None
        if iterator.type_set.is_top:
            value = AbstractValue.unknown(origin="next")
            return value.join(default.with_type_set(default.type_set, origin="next default"), max_members=self.max_variant_members) if default is not None else value
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                value = AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    local_ref_targets=iterator.local_ref_targets,
                    origin="next",
                )
                result = result.join(value, max_members=self.max_variant_members)
                continue
            next_set = self._iterator_next_type_set(iterator, typ)
            if next_set is None:
                invalid.append(typ)
                continue
            result = result.join(
                AbstractValue.from_type_set(next_set, local_ref_targets=iterator.local_ref_targets, origin="next"),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(f"next(...) expects iterator, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        entries = self._static_iter_entries(iterator)
        if entries is not None:
            if entries:
                return entries[0].with_type_set(entries[0].type_set, origin="next")
            if default is not None:
                return default.with_type_set(default.type_set, origin="next default")
            return AbstractValue.bottom()
        if default is not None:
            result = result.join(default.with_type_set(default.type_set, origin="next default"), max_members=self.max_variant_members)
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_iterable_bool_reduction_call(self, name: str, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        entries = self._static_iterable_entries(args[0])
        if entries is not None:
            const_values: list[bool] = []
            for entry in entries:
                self._check_bool_like(entry, f"{name}(...) item")
                if not isinstance(entry.const_value, bool):
                    return AbstractValue.of_type("bool", origin=name)
                const_values.append(entry.const_value)
            const_value = all(const_values) if name == "all" else any(const_values)
            return AbstractValue.of_type("bool", const_value=const_value, origin=name)
        element_set = self._iter_element_type_set(args[0])
        self._check_bool_like(AbstractValue.from_type_set(element_set, origin=f"{name} item"), f"{name}(...) item")
        return AbstractValue.of_type("bool", origin=name)

    def _infer_iterable_sum_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2}:
            raise TypeFlowError("sum(...) expects 1 or 2 arguments")
        start = args[1] if len(args) == 2 else AbstractValue.of_type("int64", const_value=0, origin="sum start")
        self._check_numeric_like(start, "sum(...) start")
        entries = self._static_iterable_entries(args[0])
        if entries is not None:
            result = start
            for entry in entries:
                self._check_numeric_like(entry, "sum(...) item")
                result = self._infer_binop("+", result, entry)
            return result.with_type_set(result.type_set, origin="sum")
        element_set = self._iter_element_type_set(args[0])
        item = AbstractValue.from_type_set(element_set, origin="sum item")
        self._check_numeric_like(item, "sum(...) item")
        added = self._infer_binop("+", start, item)
        length = self._static_iterable_len(args[0])
        if length == 0:
            return start.with_type_set(start.type_set, origin="sum")
        if length is not None and length > 0:
            return added.with_type_set(added.type_set, origin="sum")
        return start.with_type_set(start.type_set, origin="sum").join(
            added.with_type_set(added.type_set, origin="sum"),
            max_members=self.max_variant_members,
        )

    def _infer_map_call(
        self,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> AbstractValue:
        if len(args) < 2:
            raise TypeFlowError("map(...) expects callable and at least 1 iterable")
        callback = args[0]
        iterables = args[1:]
        item_args = [AbstractValue.from_type_set(self._iter_element_type_set(value), origin="map item") for value in iterables]
        item = self._infer_invoke_with_values(
            callback,
            item_args,
            None,
            env,
            call_site=f"{call_site or 'map'}:item",
        )
        const_value = self._static_map_iter_const(callback, iterables, env, call_site=call_site)
        return AbstractValue.of_type(
            f"iter[{item.type_set.to_storage_type()}]",
            local_ref_targets=item.local_ref_targets | self._values_local_ref_targets(iterables),
            const_value=const_value,
            origin="map",
        )

    def _static_map_iter_const(
        self,
        callback: AbstractValue,
        iterables: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> object:
        lengths = [self._static_iterable_len(value) for value in iterables]
        if any(length == 0 for length in lengths if length is not None):
            return ("iter_static", ())
        entry_sets: list[tuple[AbstractValue, ...]] = []
        for value in iterables:
            entries = self._static_iterable_entries(value)
            if entries is None:
                if all(length is not None for length in lengths):
                    return ("iter_len", min(lengths))
                return UNKNOWN_CONST
            entry_sets.append(entries)
        mapped: list[AbstractValue] = []
        for index, group in enumerate(zip(*entry_sets)):
            item = self._infer_static_callable_item(
                callback,
                list(group),
                env,
                call_site=f"{call_site or 'map'}:item{index}",
            )
            mapped.append(item.with_type_set(item.type_set, origin="map item"))
        return ("iter_static", tuple(mapped))

    def _infer_filter_call(
        self,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("filter(...) expects predicate and iterable")
        predicate, iterable = args
        element_set = self._iter_element_type_set(iterable)
        item = AbstractValue.from_type_set(element_set, origin="filter item")
        self._check_filter_predicate(predicate, item, env, call_site=call_site)
        const_value = self._static_filter_iter_const(predicate, iterable, env, call_site=call_site)
        return AbstractValue.of_type(
            f"iter[{element_set.to_storage_type()}]",
            local_ref_targets=iterable.local_ref_targets,
            const_value=const_value,
            origin="filter",
        )

    def _check_filter_predicate(
        self,
        predicate: AbstractValue,
        item: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> None:
        if self._filter_predicate_is_none(predicate):
            self._check_bool_like(item, "filter(...) item")
            return
        result = self._infer_invoke_with_values(
            predicate,
            [item],
            None,
            env,
            call_site=f"{call_site or 'filter'}:predicate",
        )
        self._check_bool_like(result, "filter(...) predicate result")

    def _static_filter_iter_const(
        self,
        predicate: AbstractValue,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> object:
        entries = self._static_iterable_entries(iterable)
        if entries is None:
            return UNKNOWN_CONST
        filtered: list[AbstractValue] = []
        for index, entry in enumerate(entries):
            if self._filter_predicate_is_none(predicate):
                self._check_bool_like(entry, "filter(...) item")
                if not isinstance(entry.const_value, bool):
                    return UNKNOWN_CONST
                keep = entry.const_value
            else:
                result = self._infer_static_callable_item(
                    predicate,
                    [entry],
                    env,
                    call_site=f"{call_site or 'filter'}:predicate{index}",
                )
                self._check_bool_like(result, "filter(...) predicate result")
                if not isinstance(result.const_value, bool):
                    return UNKNOWN_CONST
                keep = result.const_value
            if keep:
                filtered.append(entry.with_type_set(entry.type_set, origin="filter item"))
        return ("iter_static", tuple(filtered))

    def _filter_predicate_is_none(self, predicate: AbstractValue) -> bool:
        return predicate.type_set == TypeSet.of("NoneType") and predicate.const_value is None

    def _infer_static_callable_item(
        self,
        callback: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> AbstractValue:
        self._static_callable_const_depth += 1
        try:
            return self._infer_invoke_with_values(
                callback,
                args,
                None,
                env,
                call_site=call_site,
            )
        finally:
            self._static_callable_const_depth -= 1

    def _infer_abs_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("abs(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="abs")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if self._primitive_is_numeric(operand_type):
                    const_value = self._static_unary_const("abs", value, operand_type, str(operand_type))
                    result = result.join(
                        AbstractValue.of_type(operand_type, const_value=const_value, origin="abs"),
                        max_members=self.max_variant_members,
                    )
                    continue
                overloaded = self._infer_class_unary_overload("abs", value, operand_type)
                if overloaded is None:
                    invalid.append(operand_type)
                else:
                    result = result.join(overloaded, max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"abs(...) expects numeric, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_round_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2}:
            raise TypeFlowError("round(...) expects 1 or 2 arguments")
        value = args[0]
        ndigits = args[1] if len(args) == 2 else None
        if ndigits is not None and not self._type_set_assignable_to(ndigits.type_set, "int64"):
            raise TypeFlowError(f"round(...) ndigits expects int64, got {ndigits.type_set.to_storage_type()}")
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="round")
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if not self._primitive_is_numeric(member):
                invalid.append(member)
                continue
            result_type = self._round_result_type(member, has_ndigits=ndigits is not None)
            result = result.join(
                AbstractValue.of_type(
                    result_type,
                    const_value=self._static_round_const(value, ndigits, result_type),
                    origin="round",
                ),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(f"round(...) expects numeric, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _round_result_type(self, value_type: TypeKey, *, has_ndigits: bool) -> str:
        if has_ndigits and value_type in _FLOAT_PRIMITIVES:
            return str(value_type)
        return "int64"

    def _static_round_const(
        self,
        value: AbstractValue,
        ndigits: AbstractValue | None,
        result_type: str,
    ) -> object:
        if value.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if ndigits is not None and ndigits.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if not self._is_static_numeric_const(value.const_value):
            return UNKNOWN_CONST
        if ndigits is not None and not self._is_static_int_const(ndigits.const_value):
            return UNKNOWN_CONST
        try:
            rounded = round(value.const_value) if ndigits is None else round(value.const_value, ndigits.const_value)
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        result_key = parse_type(result_type)
        if result_key in _INTEGER_PRIMITIVES:
            return rounded if self._const_value_fits_type(rounded, result_key) else UNKNOWN_CONST
        if result_key in _FLOAT_PRIMITIVES:
            return float(rounded) if self._const_value_fits_type(rounded, result_key) else UNKNOWN_CONST
        return UNKNOWN_CONST

    def _infer_min_max_call(self, name: str, args: list[AbstractValue]) -> AbstractValue:
        if not args:
            raise TypeFlowError(f"{name}(...) expects at least 1 argument")
        if len(args) == 1:
            entries = self._static_iterable_entries(args[0])
            if entries is not None:
                if not entries:
                    raise TypeFlowError(f"{name}(...) cannot accept a statically empty iterable")
                self._check_orderable_candidates(name, entries)
                return self._static_min_max_value(name, entries)
            element_set = self._iter_element_type_set(args[0])
            if element_set.is_top:
                return AbstractValue.unknown(origin=name)
            candidate = AbstractValue.from_type_set(element_set, origin=f"{name} item")
            self._check_orderable_candidates(name, (candidate,))
            return candidate.with_type_set(candidate.type_set, origin=name)
        self._check_orderable_candidates(name, tuple(args))
        return self._static_min_max_value(name, tuple(args))

    def _check_orderable_candidates(self, name: str, candidates: tuple[AbstractValue, ...]) -> None:
        invalid: list[str] = []
        for left in candidates:
            if left.type_set.is_top:
                continue
            for right in candidates:
                if right.type_set.is_top:
                    continue
                for left_type in left.type_set.members:
                    for expanded_left in self._binop_candidate_types(left_type):
                        for right_type in right.type_set.members:
                            for expanded_right in self._binop_candidate_types(right_type):
                                if not self._types_support_comparison("<", expanded_left, expanded_right):
                                    invalid.append(f"{expanded_left} < {expanded_right}")
        if invalid:
            raise TypeFlowError(f"{name}(...) values are not orderable: {', '.join(sorted(set(invalid)))}")

    def _static_min_max_value(self, name: str, candidates: tuple[AbstractValue, ...]) -> AbstractValue:
        result = AbstractValue.bottom()
        for candidate in candidates:
            result = result.join(candidate.with_type_set(candidate.type_set, origin=name), max_members=self.max_variant_members)
        if any(candidate.const_value is UNKNOWN_CONST for candidate in candidates):
            return result
        try:
            chosen = min(candidates, key=lambda candidate: candidate.const_value) if name == "min" else max(candidates, key=lambda candidate: candidate.const_value)
        except (TypeError, ValueError):
            return result
        return chosen.with_type_set(chosen.type_set, origin=name)

    def _infer_pow_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("pow(...) expects 2 arguments")
        value = self._infer_binop("**", args[0], args[1])
        return value.with_type_set(value.type_set, origin="pow")

    def _infer_divmod_call(self, args: list[AbstractValue], *, call_site: str | None = None) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("divmod(...) expects 2 arguments")
        site_prefix = call_site or "divmod"
        quotient = self._infer_binop("//", args[0], args[1], site_key=f"{site_prefix}:quotient")
        remainder = self._infer_binop("%", args[0], args[1], site_key=f"{site_prefix}:remainder")
        return self._tuple_literal_from_values([quotient, remainder])

    def _infer_ord_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("ord(...) expects 1 argument")
        value = args[0]
        if not self._type_set_assignable_to(value.type_set, "str"):
            raise TypeFlowError(f"ord(...) expects str, got {value.type_set.to_storage_type()}")
        const_value: object = UNKNOWN_CONST
        if isinstance(value.const_value, str):
            if len(value.const_value) != 1:
                raise TypeFlowError("ord(...) expects a single Unicode scalar")
            const_value = ord(value.const_value)
        return AbstractValue.of_type("int64", const_value=const_value, origin="ord")

    def _infer_chr_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("chr(...) expects 1 argument")
        value = args[0]
        if not self._type_set_assignable_to(value.type_set, "int64"):
            raise TypeFlowError(f"chr(...) expects int64, got {value.type_set.to_storage_type()}")
        const_value: object = UNKNOWN_CONST
        if self._is_static_int_const(value.const_value):
            if not self._is_valid_unicode_scalar(value.const_value):
                raise TypeFlowError(f"chr(...) expects a valid Unicode scalar, got {value.const_value!r}")
            const_value = chr(value.const_value)
        return AbstractValue.of_type("str", const_value=const_value, origin="chr")

    def _is_valid_unicode_scalar(self, value: int) -> bool:
        return 0 <= value <= 0x10FFFF and not 0xD800 <= value <= 0xDFFF

    def _infer_print_call(self, args: list[AbstractValue]) -> AbstractValue:
        for arg in args:
            converted = self._infer_str_constructor_call([arg])
            if converted.type_set.is_bottom:
                return AbstractValue.bottom()
        return AbstractValue.of_type("NoneType", origin="print")

    def _direct_primitive_constructor_type(self, name: str) -> TypeKey | None:
        try:
            typ = parse_type(name)
        except ValueError:
            return None
        if typ in _INTEGER_LIKE_PRIMITIVES or typ in _FLOAT_PRIMITIVES:
            return typ
        return None

    def _infer_direct_primitive_constructor_call(self, typ: TypeKey, args: list[AbstractValue]) -> AbstractValue:
        if typ == parse_type("bool"):
            return self._infer_bool_constructor_call(args)
        if len(args) > 1:
            raise TypeFlowError(f"{typ}(...) expects 0 or 1 arguments")
        if not args:
            return self._primitive_zero_value(typ)
        coerced = self._coerce_numeric_value_to_declared_primitive((typ,), args[0])
        if coerced is None:
            raise TypeFlowError(f"{typ}(...) expects numeric primitive, got {args[0].type_set.to_storage_type()}")
        return coerced.with_type_set(coerced.type_set, origin=f"{typ} constructor")

    def _infer_none_type_constructor_call(self, args: list[AbstractValue]) -> AbstractValue:
        if args:
            raise TypeFlowError("NoneType(...) expects 0 arguments")
        return self._primitive_zero_value(parse_type("NoneType"))

    def _infer_bool_constructor_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) > 1:
            raise TypeFlowError("bool(...) expects 0 or 1 arguments")
        if not args:
            return self._primitive_zero_value(parse_type("bool"))
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="bool constructor")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if self._primitive_is_numeric(member):
                coerced = self._coerce_numeric_value_to_declared_primitive((parse_type("bool"),), value.with_type_set(TypeSet.of(member), origin="bool constructor"))
                if coerced is None:
                    invalid.append(member)
                else:
                    result = result.join(coerced.with_type_set(coerced.type_set, origin="bool constructor"), max_members=self.max_variant_members)
                continue
            overloaded = self._infer_class_bool_overload(value, member)
            if overloaded is None:
                invalid.append(member)
                continue
            if not self._type_set_assignable_to(overloaded.type_set, "bool"):
                raise TypeFlowError(f"bool(...) method '__bool__' must return bool, got {overloaded.type_set.to_storage_type()}")
            result = result.join(overloaded.with_type_set(overloaded.type_set, origin="bool constructor"), max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"bool(...) expects numeric primitive or __bool__ method, got {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_str_constructor_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) > 1:
            raise TypeFlowError("str(...) expects 0 or 1 arguments")
        if not args:
            return AbstractValue.of_type("str", const_value="", origin="str constructor")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("str", origin="str constructor")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.PRIMITIVE:
                primitive = self._infer_dunder_str_method(value.with_type_set(TypeSet.of(member), origin="str constructor"), [])
                if primitive is None:
                    invalid.append(member)
                else:
                    result = result.join(primitive.with_type_set(primitive.type_set, origin="str constructor"), max_members=self.max_variant_members)
                continue
            overloaded = self._infer_class_str_overload(value, member)
            if overloaded is None:
                invalid.append(member)
            else:
                result = result.join(overloaded.with_type_set(overloaded.type_set, origin="str constructor"), max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"str(...) is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_container_constructor_call(
        self,
        name: str,
        args: list[AbstractValue],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        if len(args) > 1:
            raise TypeFlowError(f"{name}(...) expects 0 or 1 arguments")
        if name == "dict":
            return self._infer_dict_constructor_call(args, call_site=call_site)
        if name == "tuple":
            if not args:
                return self._tuple_literal_from_values([])
            entries = self._static_iterable_entries(args[0])
            if entries is not None:
                return self._tuple_literal_from_values(list(entries))
            if not args[0].type_set.is_top and len(args[0].type_set.members) == 1:
                typ = next(iter(args[0].type_set.members))
                if typ.kind == TypeKind.TUPLE:
                    return args[0].with_type_set(args[0].type_set, origin="tuple constructor")
            raise TypeFlowError("tuple(...) requires a statically sized iterable")
        if not args:
            return AbstractValue.of_type(
                f"{name}[unknown]",
                object_ids=(call_site,) if call_site is not None else (),
                const_value=(),
                origin=f"{name} constructor",
            )
        element_set = self._iter_element_type_set(args[0])
        element_storage_type = self._container_constructor_element_storage(name, args[0], element_set)
        if name == "set":
            self._check_hashable_type_set(TypeSet.from_iterable(type_members_from_storage_type(element_storage_type)), "set element")
        result = AbstractValue.of_type(
            f"{name}[{element_storage_type}]",
            object_ids=(call_site,) if call_site is not None else (),
            local_ref_targets=args[0].local_ref_targets,
            origin=f"{name} constructor",
        )
        entries = self._static_iterable_entries(args[0])
        if entries is None:
            return result
        if name == "set":
            entries = _join_static_set_entries((), entries)
        return replace(
            result,
            local_ref_targets=self._values_local_ref_targets(entries),
            const_value=entries,
        )

    def _container_constructor_element_storage(
        self,
        name: str,
        source: AbstractValue,
        fallback: TypeSet,
    ) -> str:
        if source.storage_type is None:
            return fallback.to_storage_type()
        storage = parse_type(source.storage_type)
        if storage.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY, TypeKind.ITER, TypeKind.DICT_KEYS, TypeKind.DICT_VALUES} and storage.args:
            return str(storage.args[0])
        if storage.kind == TypeKind.DICT and len(storage.args) == 2:
            return str(storage.args[0])
        if storage.kind == TypeKind.DICT_ITEMS and len(storage.args) == 2:
            return str(TypeKey(TypeKind.TUPLE, args=(storage.args[0], storage.args[1])))
        if name == "list" and storage.kind == TypeKind.TUPLE:
            return TypeSet.from_iterable(storage.args).to_storage_type()
        return fallback.to_storage_type()

    def _infer_dict_constructor_call(
        self,
        args: list[AbstractValue],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        object_ids = (call_site,) if call_site is not None else ()
        if not args:
            return AbstractValue.of_type(
                "dict[unknown, unknown]",
                object_ids=object_ids,
                const_value=(),
                origin="dict constructor",
            )
        source = args[0]
        result = AbstractValue.bottom()
        handled = False
        for typ in source.type_set.members:
            if typ.kind == TypeKind.DICT and len(typ.args) == 2:
                handled = True
                key_type, value_type = self._dict_constructor_storage_types(source, typ.args[0], typ.args[1])
                self._check_hashable_type(key_type, "dict key")
                entries = self._static_dict_entries(source)
                local_ref_targets = source.local_ref_targets
                const_value: object = UNKNOWN_CONST
                if entries is not None:
                    const_value = entries
                    local_ref_targets = local_ref_targets | self._values_local_ref_targets(value for _, value in entries)
                result = result.join(
                    AbstractValue.of_type(
                        f"dict[{key_type}, {value_type}]",
                        object_ids=object_ids,
                        local_ref_targets=local_ref_targets,
                        const_value=const_value,
                        origin="dict constructor",
                    ),
                    max_members=self.max_variant_members,
                )
                continue
            pair_type = self._dict_constructor_pair_type(typ)
            if pair_type is None:
                continue
            handled = True
            key_type, value_type = pair_type
            key_type, value_type = self._dict_constructor_storage_types(source, key_type, value_type)
            self._check_hashable_type(key_type, "dict key")
            value = AbstractValue.of_type(
                f"dict[{key_type}, {value_type}]",
                object_ids=object_ids,
                local_ref_targets=source.local_ref_targets,
                origin="dict constructor",
            )
            entries = self._static_dict_constructor_entries(source)
            if entries is not None:
                value = replace(
                    value,
                    const_value=entries,
                    local_ref_targets=source.local_ref_targets | self._values_local_ref_targets(item for _, item in entries),
                )
            result = result.join(value, max_members=self.max_variant_members)
        if handled:
            return result
        if source.type_set.is_top:
            return AbstractValue.of_type(
                "dict[unknown, unknown]",
                object_ids=object_ids,
                local_ref_targets=source.local_ref_targets,
                origin="dict constructor",
            )
        raise TypeFlowError("dict(...) expects a dict or iterable of key/value pairs")

    def _dict_constructor_storage_types(
        self,
        source: AbstractValue,
        fallback_key: TypeKey,
        fallback_value: TypeKey,
    ) -> tuple[TypeKey, TypeKey]:
        if source.storage_type is None:
            return fallback_key, fallback_value
        storage = parse_type(source.storage_type)
        if storage.kind in {TypeKind.DICT, TypeKind.DICT_ITEMS} and len(storage.args) == 2:
            return storage.args[0], storage.args[1]
        if storage.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY, TypeKind.ITER} and storage.args:
            pair_type = self._dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        if storage.kind == TypeKind.TUPLE:
            pair_type = self._dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        return fallback_key, fallback_value

    def _dict_constructor_pair_type(self, typ: TypeKey) -> tuple[TypeKey, TypeKey] | None:
        if self._is_ref_like_type(typ):
            inner = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            if len(inner.members) != 1:
                return None
            return self._dict_constructor_pair_type(next(iter(inner.members)))
        if typ.kind == TypeKind.DICT_ITEMS and len(typ.args) == 2:
            return typ.args[0], typ.args[1]
        if typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.ITER,
        } and typ.args:
            element_members = type_members_from_storage_type(typ.args[0])
        elif typ.kind == TypeKind.TUPLE:
            element_members = typ.args
        else:
            return None
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        for element_type in element_members:
            if element_type.kind != TypeKind.TUPLE or len(element_type.args) != 2:
                return None
            key_set = key_set.join(TypeSet.of(element_type.args[0]), max_members=self.max_variant_members)
            value_set = value_set.join(TypeSet.of(element_type.args[1]), max_members=self.max_variant_members)
        if key_set.is_bottom or value_set.is_bottom:
            return None
        return parse_type(key_set.to_storage_type()), parse_type(value_set.to_storage_type())

    def _static_dict_constructor_entries(self, source: AbstractValue) -> tuple[tuple[object, AbstractValue], ...] | None:
        entries = self._static_iterable_entries(source)
        if entries is None:
            return None
        dict_entries: list[tuple[object, AbstractValue]] = []
        for entry in entries:
            pair = self._static_pair_values(entry)
            if pair is None:
                return None
            key_value, item_value = pair
            if not _is_static_dict_key(key_value.const_value):
                return None
            dict_entries.append((key_value.const_value, item_value))
        return tuple(dict_entries)

    def _static_pair_values(self, value: AbstractValue) -> tuple[AbstractValue, AbstractValue] | None:
        entries = self._static_tuple_entries(value)
        if entries is not None:
            if len(entries) != 2:
                return None
            return entries[0], entries[1]
        runtime_const = self._tuple_runtime_const(value)
        if not isinstance(runtime_const, tuple) or len(runtime_const) != 2:
            return None
        if any(item is UNKNOWN_CONST for item in runtime_const):
            return None
        if value.type_set.is_top or len(value.type_set.members) != 1:
            key_type = literal_type(runtime_const[0])
            value_type = literal_type(runtime_const[1])
        else:
            typ = next(iter(value.type_set.members))
            if typ.kind != TypeKind.TUPLE or len(typ.args) != 2:
                return None
            key_type = str(typ.args[0])
            value_type = str(typ.args[1])
        return (
            AbstractValue.of_type(key_type, const_value=runtime_const[0], origin="dict constructor key"),
            AbstractValue.of_type(value_type, const_value=runtime_const[1], origin="dict constructor value"),
        )

    def _infer_class_str_overload(self, value: AbstractValue, value_type: TypeKey) -> AbstractValue | None:
        receiver = value.with_type_set(TypeSet.of(value_type), origin="str receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(value_type):
            methods = self._lookup_methods(class_def, "__str__")
            if not methods:
                continue
            for method in methods:
                narrowed = self._narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                str_value = self._solve_method_summary(class_def, method, narrowed[0], [])
                if not self._type_set_assignable_to(str_value.type_set, "str"):
                    raise TypeFlowError(f"str(...) method '__str__' must return str, got {str_value.type_set.to_storage_type()}")
                result = result.join(str_value, max_members=self.max_variant_members)
        return result if matched else None

    def _type_object_call_target(self, name: str, env: TypeEnv) -> AbstractValue | None:
        binding = env.lookup(name)
        if binding is None or not binding.initialized or binding.deleted or binding.moved:
            return None
        if self._is_type_object_value(binding.value):
            return binding.value
        return None

    def _infer_type_object_call_named(
        self,
        name: str,
        type_object: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        for typ in self._type_object_constructible_primitive_types(name, type_object):
            result = result.join(
                self._infer_type_object_primitive_constructor_call(typ, args, kwargs),
                max_members=self.max_variant_members,
            )
        for class_name in self._type_object_constructible_class_names(name, type_object):
            expr = NewObject(class_name, tuple(), tuple(), tuple())
            constructed = self._infer_new_object_with_values(
                expr,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                allocation_site_key=("type-object-call", call_site, class_name),
            )
            result = result.join(constructed, max_members=self.max_variant_members)
        return result

    def _infer_type_object_primitive_constructor_call(
        self,
        typ: TypeKey,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> AbstractValue:
        if kwargs:
            raise TypeFlowError(f"type-object call target '{typ}' does not accept keyword arguments")
        if typ == parse_type("str"):
            return self._infer_str_constructor_call(args)
        if typ == parse_type("NoneType"):
            return self._infer_none_type_constructor_call(args)
        return self._infer_direct_primitive_constructor_call(typ, args)

    def _type_object_constructible_primitive_types(self, name: str, type_object: AbstractValue) -> tuple[TypeKey, ...]:
        result: list[TypeKey] = []
        for member in sorted(self._type_object_value_members(type_object), key=str):
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                continue
            target = member.args[0]
            if self._primitive_zero_const(target) is not UNKNOWN_CONST:
                result.append(target)
        return tuple(result)

    def _primitive_zero_value(self, typ: TypeKey) -> AbstractValue:
        return AbstractValue.of_type(typ, const_value=self._primitive_zero_const(typ), origin=f"type object zero {typ}")

    def _primitive_zero_const(self, typ: TypeKey) -> object:
        if typ in _INTEGER_PRIMITIVES:
            return 0
        if typ in _FLOAT_PRIMITIVES:
            return 0.0
        if typ == parse_type("bool"):
            return False
        if typ == parse_type("str"):
            return ""
        if typ == parse_type("NoneType"):
            return None
        return UNKNOWN_CONST

    def _type_object_constructible_class_names(self, name: str, type_object: AbstractValue) -> tuple[str, ...]:
        class_names: list[str] = []
        invalid: list[str] = []
        for member in sorted(self._type_object_value_members(type_object), key=str):
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                invalid.append(str(member))
                continue
            target = member.args[0]
            class_name = str(target)
            if self._primitive_zero_const(target) is not UNKNOWN_CONST:
                continue
            if self._is_interface_type(target):
                dispatch_classes = self._type_object_dispatch_classes_for_target(target)
                if not dispatch_classes:
                    invalid.append(str(member))
                    continue
                class_names.extend(
                    self._constructible_class_name_for_type_object_target(target, class_def)
                    for class_def in dispatch_classes
                )
                continue
            if target.kind == TypeKind.CLASS and self._lookup_class_by_name(class_name) is not None:
                class_names.append(class_name)
                continue
            invalid.append(str(member))
        if invalid:
            raise TypeFlowError(f"type-object call target '{name}' contains non-constructible type object(s): {', '.join(invalid)}")
        return tuple(dict.fromkeys(class_names))

    def _constructible_class_name_for_type_object_target(self, target: TypeKey, class_def: ClassDef) -> str:
        if target.kind == TypeKind.CLASS and self._lookup_class_by_name(str(target)) is class_def:
            return str(target)
        return self._qualified_class_name(class_def)

    def _supports_len(self, typ: TypeKey) -> bool:
        if self._is_ref_like_type(typ):
            inner_types = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            return all(self._supports_len(inner) for inner in inner_types.members)
        return typ == parse_type("str") or typ == parse_type("range") or typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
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
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST}:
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
        if typ.kind == TypeKind.ITER:
            return self._static_iter_len_value(value)
        if typ == parse_type("range"):
            bounds = self._static_range_bounds(value)
            if bounds is None:
                return None
            try:
                return len(range(*bounds))
            except ValueError:
                return None
        if typ == parse_type("str") and isinstance(value.const_value, str):
            return len(value.const_value.encode("utf-8"))
        return None

    def _static_iter_len_value(self, value: AbstractValue) -> int | None:
        entries = self._static_iter_entries(value)
        if entries is not None:
            return len(entries)
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 2:
            return None
        marker, length = value.const_value
        if marker != "iter_len" or not isinstance(length, int) or isinstance(length, bool):
            return None
        return length

    def _static_iter_const(self, value: AbstractValue) -> object:
        entries = self._static_iterable_entries(value)
        if entries is not None:
            return ("iter_static", entries)
        length = self._static_iterable_len(value)
        return ("iter_len", length) if length is not None else UNKNOWN_CONST

    def _static_enumerate_iter_const(self, value: AbstractValue, start: AbstractValue) -> object:
        entries = self._static_iterable_entries(value)
        if entries is not None:
            static_start = start.const_value if isinstance(start.const_value, int) and not isinstance(start.const_value, bool) else None
            enumerated = tuple(self._static_enumerate_entry(index, entry, static_start) for index, entry in enumerate(entries))
            return ("iter_static", enumerated)
        length = self._static_iterable_len(value)
        return ("iter_len", length) if length is not None else UNKNOWN_CONST

    def _static_enumerate_entry(
        self,
        index: int,
        entry: AbstractValue,
        static_start: int | None,
    ) -> AbstractValue:
        index_value = AbstractValue.of_type(
            "int64",
            const_value=static_start + index if static_start is not None else UNKNOWN_CONST,
            origin="enumerate index",
        )
        values = (index_value, entry)
        const_value = self._tuple_const_from_values(values)
        if static_start is None and const_value is UNKNOWN_CONST:
            const_value = ("tuple_static", UNKNOWN_CONST, values)
        return AbstractValue.of_type(
            f"tuple[int64, {entry.type_set.to_storage_type()}]",
            local_ref_targets=entry.local_ref_targets,
            const_value=const_value,
            origin="enumerate item",
        )

    def _static_zip_iter_const(self, values: list[AbstractValue]) -> object:
        if not values:
            return ("iter_static", ())
        lengths = [self._static_iterable_len(value) for value in values]
        if any(length == 0 for length in lengths if length is not None):
            return ("iter_static", ())
        entry_sets: list[tuple[AbstractValue, ...]] = []
        for value in values:
            entries = self._static_iterable_entries(value)
            if entries is None:
                if all(length is not None for length in lengths):
                    return ("iter_len", min(lengths))
                return UNKNOWN_CONST
            entry_sets.append(entries)
        zipped_entries = tuple(
            AbstractValue.of_type(
                f"tuple[{', '.join(entry.type_set.to_storage_type() for entry in group)}]",
                local_ref_targets=frozenset(target for entry in group for target in entry.local_ref_targets),
                const_value=self._tuple_const_from_values(group),
                origin="zip item",
            )
            for group in zip(*entry_sets)
        )
        return ("iter_static", zipped_entries)

    def _static_iter_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 2:
            return None
        marker, entries = value.const_value
        if marker != "iter_static" or not isinstance(entries, tuple):
            return None
        if not all(isinstance(entry, AbstractValue) for entry in entries):
            return None
        return entries

    def _static_iterable_len(self, value: AbstractValue) -> int | None:
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        lengths: list[int] = []
        for typ in value.type_set.members:
            length = self._static_len_value(value, typ)
            if length is None:
                return None
            lengths.append(length)
        if not lengths or len(set(lengths)) != 1:
            return None
        return lengths[0]

    def _static_iterable_nonempty(self, expr: Expr, env: TypeEnv) -> bool | None:
        value = self.infer_expr(expr, env)
        length = self._static_iterable_len(value)
        if length is None:
            return None
        return length > 0

    def _static_iterable_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if value.type_set.is_top or value.type_set.is_bottom or len(value.type_set.members) != 1:
            return None
        typ = next(iter(value.type_set.members))
        if typ.kind == TypeKind.ITER:
            return self._static_iter_entries(value)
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
                    AbstractValue.of_type(str(arg_type), const_value=item, origin="tuple iter item")
                    for arg_type, item in zip(typ.args, runtime_const, strict=True)
                )
        if typ.kind == TypeKind.DICT:
            entries = self._static_dict_entries(value)
            if entries is not None and self._static_entries_within_limit(entries):
                key_type = str(typ.args[0])
                return tuple(AbstractValue.of_type(key_type, const_value=key, origin="dict iter key") for key, _ in entries)
        if typ.kind == TypeKind.DICT_KEYS:
            entries = self._static_dict_view_entries(value)
            if entries is not None and self._static_entries_within_limit(entries):
                key_type = str(typ.args[0])
                return tuple(AbstractValue.of_type(key_type, const_value=key, origin="dict keys iter item") for key, _ in entries)
        if typ.kind == TypeKind.DICT_VALUES:
            entries = self._static_dict_view_entries(value)
            if entries is not None and self._static_entries_within_limit(entries):
                return tuple(item for _, item in entries)
        if typ.kind == TypeKind.DICT_ITEMS:
            entries = self._static_dict_view_entries(value)
            if entries is not None and self._static_entries_within_limit(entries):
                key_type = str(typ.args[0])
                value_type = str(typ.args[1])
                return tuple(
                    AbstractValue.of_type(
                        f"tuple[{key_type}, {value_type}]",
                        const_value=self._tuple_const_from_values(
                            (AbstractValue.of_type(key_type, const_value=key, origin="dict item key"), item)
                        ),
                        origin="dict items iter item",
                    )
                    for key, item in entries
                )
        if typ == parse_type("range"):
            bounds = self._static_range_bounds(value)
            if bounds is not None:
                length = len(range(*bounds))
                if length > self.max_static_iter_entries:
                    return None
                return tuple(AbstractValue.of_type("int64", const_value=item, origin="range iter item") for item in range(*bounds))
        return None

    def _static_entries_within_limit(self, entries: tuple[object, ...] | None) -> bool:
        return entries is not None and len(entries) <= self.max_static_iter_entries

    def _static_range_const(self, args: list[AbstractValue]) -> object:
        if not all(isinstance(arg.const_value, int) and not isinstance(arg.const_value, bool) for arg in args):
            return UNKNOWN_CONST
        if len(args) == 1:
            bounds = (0, args[0].const_value, 1)
        elif len(args) == 2:
            bounds = (args[0].const_value, args[1].const_value, 1)
        else:
            bounds = (args[0].const_value, args[1].const_value, args[2].const_value)
        if bounds[2] == 0:
            return UNKNOWN_CONST
        return ("range", *bounds)

    def _static_range_bounds(self, value: AbstractValue) -> tuple[int, int, int] | None:
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 4:
            return None
        marker, start, stop, step = value.const_value
        if marker != "range":
            return None
        if not all(isinstance(item, int) and not isinstance(item, bool) for item in (start, stop, step)):
            return None
        if step == 0:
            return None
        return start, stop, step

    def _static_range_search_result(self, name: str, receiver: AbstractValue, target: AbstractValue) -> int | object | None:
        bounds = self._static_range_bounds(receiver)
        if bounds is None or not isinstance(target.const_value, int) or isinstance(target.const_value, bool):
            return None
        value = target.const_value
        if value not in range(*bounds):
            return 0 if name == "count" else _STATIC_SEARCH_MISSING
        if name == "count":
            return 1
        if name == "index":
            start, _, step = bounds
            return (value - start) // step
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
        *,
        call_site: str | None = None,
    ) -> TypeEnv:
        builtin_effect = self._apply_builtin_call_effects(name, arg_exprs, args, env)
        if builtin_effect is not None:
            return builtin_effect
        if name == "len":
            return env
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is None:
            type_object = self._type_object_call_target(name, env)
            if type_object is not None:
                return self._apply_type_object_call_effects_named(
                    name,
                    type_object,
                    arg_exprs,
                    (),
                    args,
                    (),
                    env,
                    call_site=call_site,
                )
            if self.policy.unknown_external_calls == "allow":
                current = env
                for arg_expr, arg in zip(arg_exprs, args, strict=True):
                    if isinstance(arg_expr, Name):
                        self._record_param_escape(arg_expr.name)
                    current = self._escape_value(arg, current)
                return current
            return env
        current = env
        for function in self.functions[lookup_name]:
            ordered = self._complete_call_args(function.params, args, (), env)
            ordered_exprs = self._complete_call_exprs(function.params, arg_exprs, ())
            if ordered is None:
                continue
            narrowed_args = self._narrow_or_bind_args_for_params(function, ordered, ordered_exprs, env)
            if narrowed_args is None:
                continue
            specialized = self._specialize_function(function, narrowed_args)
            self._record_generic_specialization(function, specialized, narrowed_args)
            key = self._function_key(specialized, narrowed_args)
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_function_candidate(function, narrowed_args)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(
                    summary,
                    ordered_exprs or arg_exprs,
                    narrowed_args,
                    current,
                    materialization_site=call_site,
                )
        return current

    def _apply_builtin_call_effects(
        self,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        if name != "dealloc":
            return None
        if len(args) != 1 or len(arg_exprs) != 1:
            return env
        value = args[0]
        if not value.object_ids:
            return env
        if isinstance(arg_exprs[0], Name):
            self._record_param_delete(arg_exprs[0].name)
        return self._mark_region_deleted(value, env)

    def _mark_region_deleted(self, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if not value.object_ids:
            return env
        current = env
        for binding_name, binding in sorted(env.bindings.items()):
            if binding.deleted or binding.moved:
                continue
            if binding.value.object_ids & value.object_ids:
                current = current.mark_deleted(binding_name)
        return current.mark_object_ids_deleted(value.object_ids)

    def _reject_deallocated_region_value(
        self,
        value: AbstractValue,
        env: TypeEnv | None,
        context: str,
    ) -> AbstractValue:
        if env is None or not env.reachable or not value.object_ids:
            return value
        deleted_ids = value.object_ids & env.deleted_object_ids
        if deleted_ids:
            regions = ", ".join(sorted(deleted_ids))
            raise TypeFlowError(f"{context} references deallocated allocation region(s): {regions}")
        return value

    def _apply_call_effects_named(
        self,
        name: str,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> TypeEnv:
        if not kwargs:
            return self._apply_call_effects(name, positional_exprs, args, env, call_site=call_site)
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is None:
            type_object = self._type_object_call_target(name, env)
            if type_object is not None:
                return self._apply_type_object_call_effects_named(
                    name,
                    type_object,
                    positional_exprs,
                    kwarg_exprs,
                    args,
                    kwargs,
                    env,
                    call_site=call_site,
                )
            return env
        current = env
        for function in self.functions[lookup_name]:
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = self._complete_call_exprs(function.params, positional_exprs, kwarg_exprs)
            if ordered is None or ordered_exprs is None:
                continue
            narrowed_args = self._narrow_or_bind_args_for_params(function, ordered, ordered_exprs, env)
            if narrowed_args is None:
                continue
            specialized = self._specialize_function(function, narrowed_args)
            self._record_generic_specialization(function, specialized, narrowed_args)
            key = self._function_key(specialized, narrowed_args)
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_function_candidate(function, narrowed_args)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(
                    summary,
                    ordered_exprs,
                    narrowed_args,
                    current,
                    materialization_site=call_site,
                )
        return current

    def _apply_type_object_call_effects_named(
        self,
        name: str,
        type_object: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> TypeEnv:
        current = env
        for class_name in self._type_object_constructible_class_names(name, type_object):
            expr = NewObject(class_name, tuple(), tuple(), tuple())
            receiver = self._infer_new_object_with_values(
                expr,
                args,
                kwargs,
                current,
                positional_exprs,
                kwarg_exprs,
                allocation_site_key=("type-object-call", call_site, class_name),
            )
            current = self._apply_constructor_effects(
                expr,
                receiver,
                positional_exprs,
                kwarg_exprs,
                args,
                kwargs,
                current,
            )
        return current

    def _apply_method_call_effects(
        self,
        expr: MethodCall,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> TypeEnv:
        receiver = args[0]
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver)
            root_name = self._field_assignment_root_name(expr.receiver)
            if root_name is not None:
                self._record_param_mutation(root_name)
            return current
        if self._infer_builtin_method(expr.method_name, receiver, args[1:]) is not None:
            if self._builtin_method_mutates_receiver(expr.method_name, receiver):
                root_name = self._field_assignment_root_name(expr.receiver)
                if root_name is not None:
                    self._record_param_mutation(root_name)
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
                prepared = self._prepare_method_call(
                    method,
                    receiver,
                    ordered_tail,
                    ordered_tail_exprs,
                    env,
                    class_def=class_def,
                )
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
                    current = self._apply_summary_effects(
                        summary,
                        call_exprs,
                        call_args,
                        current,
                        materialization_site=call_site,
                    )
        return current

    def _apply_method_call_effects_named(
        self,
        expr: MethodCall,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> TypeEnv:
        if not kwargs:
            call_exprs = (expr.receiver, *positional_exprs)
            return self._apply_method_call_effects(expr, call_exprs, args, env, call_site=call_site)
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
                prepared = self._prepare_method_call(
                    method,
                    receiver,
                    ordered_tail,
                    ordered_tail_exprs,
                    env,
                    class_def=class_def,
                )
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
                    current = self._apply_summary_effects(
                        summary,
                        call_exprs,
                        call_args,
                        current,
                        materialization_site=call_site,
                    )
        return current

    def _builtin_method_mutates_receiver(self, name: str, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top:
            return False
        for typ in receiver.type_set.members:
            if typ.kind == TypeKind.LIST and name in {"append", "extend", "insert", "remove", "pop", "reverse", "sort", "clear"}:
                return True
            if typ.kind == TypeKind.DICT and name in {"update", "remove", "pop", "popitem", "setdefault", "clear"}:
                return True
            if typ.kind == TypeKind.SET and name in {
                "add",
                "update",
                "intersection_update",
                "difference_update",
                "symmetric_difference_update",
                "remove",
                "discard",
                "pop",
                "clear",
            }:
                return True
        return False

    def _builtin_mutation_written_values(self, name: str, args: list[AbstractValue]) -> tuple[AbstractValue, ...]:
        if name in {"append", "extend", "add", "update", "symmetric_difference_update"} and len(args) == 1:
            return (args[0],)
        if name == "insert" and len(args) == 2:
            return (args[1],)
        if name == "setdefault":
            if len(args) == 2:
                return (args[1],)
            if len(args) == 1:
                return (AbstractValue.of_type("NoneType", const_value=None, origin="dict.setdefault default"),)
        return ()

    def _dict_receiver_key_value_types(self, receiver: AbstractValue, typ: TypeKey) -> tuple[TypeKey, TypeKey]:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return storage.args[0], storage.args[1]
        return typ.args[0], typ.args[1]

    def _container_copy_result_type(self, receiver: AbstractValue, typ: TypeKey) -> TypeKey:
        storage: TypeKey | None = None
        if receiver.storage_type is not None:
            parsed = parse_type(receiver.storage_type)
            if parsed.kind == typ.kind:
                storage = parsed
        if typ.kind == TypeKind.ILIST:
            source = storage if storage is not None else typ
            return TypeKey(TypeKind.LIST, args=source.args)
        return storage if storage is not None else typ

    def _single_container_element_storage(self, receiver: AbstractValue, kind: TypeKind) -> str | None:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind == kind and storage.args:
                return str(storage.args[0])
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        element_types = {
            str(member.args[0])
            for member in receiver.type_set.members
            if member.kind == kind and member.args
        }
        if len(element_types) != 1:
            return None
        return next(iter(element_types))

    def _coerce_value_for_static_container_storage(
        self,
        value: AbstractValue,
        storage_type: str | None,
    ) -> AbstractValue:
        if storage_type is None:
            return value
        expected_members = self._annotation_members(storage_type)
        coerced = self._coerce_numeric_value_to_declared_primitive(expected_members, value)
        if coerced is not None:
            return coerced
        if self._empty_container_assignable_to(value, storage_type):
            return self._coerce_value_for_declared_storage(storage_type, value)
        return value

    def _update_static_builtin_method_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        list_entries = self._static_list_entries(receiver)
        if list_entries is not None and self._receiver_has_kind(receiver, TypeKind.LIST):
            list_element_type = self._single_container_element_storage(receiver, TypeKind.LIST)
            if expr.method_name == "append" and len(args) == 1:
                item = self._coerce_value_for_static_container_storage(args[0], list_element_type)
                return self._replace_static_container_facts(expr.receiver, receiver, (*list_entries, item), env)
            if expr.method_name == "extend" and len(args) == 1:
                extension = self._static_iterable_entries(args[0])
                if extension is not None:
                    if list_element_type is not None:
                        extension = tuple(
                            self._coerce_value_for_static_container_storage(item, list_element_type)
                            for item in extension
                        )
                    return self._replace_static_container_facts(expr.receiver, receiver, (*list_entries, *extension), env)
                return self._replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    self._list_prefix_const(list_entries),
                    env,
                    extra_values=(args[0],),
                )
            if expr.method_name == "insert" and len(args) == 2:
                if not isinstance(args[0].const_value, int):
                    return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(args[1],))
                position = self._normalize_list_insert_index(args[0].const_value, len(list_entries))
                updated = list(list_entries)
                updated.insert(position, self._coerce_value_for_static_container_storage(args[1], list_element_type))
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
            if expr.method_name == "sort" and not args:
                updated = self._static_list_sort_entries(list_entries)
                if updated is None:
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        list_prefix = self._static_list_prefix_entries(receiver)
        if list_prefix is not None and self._receiver_has_kind(receiver, TypeKind.LIST):
            if expr.method_name in {"append", "extend"} and len(args) == 1:
                return self._replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    self._list_prefix_const(list_prefix),
                    env,
                    extra_values=(args[0],),
                )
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
            if expr.method_name == "insert" and len(args) == 2:
                return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(args[1],))
            if expr.method_name in {"remove", "reverse", "sort"}:
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        if self._receiver_has_kind(receiver, TypeKind.SET):
            set_entries = self._static_list_entries(receiver)
            if set_entries is not None:
                set_element_type = self._single_container_element_storage(receiver, TypeKind.SET)
                if expr.method_name == "add" and len(args) == 1:
                    item = self._coerce_value_for_static_container_storage(args[0], set_element_type)
                    if item.const_value is UNKNOWN_CONST:
                        return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(item,))
                    if any(entry.const_value == item.const_value for entry in set_entries):
                        return self._replace_static_container_facts(expr.receiver, receiver, set_entries, env)
                    return self._replace_static_container_facts(expr.receiver, receiver, (*set_entries, item), env)
                if expr.method_name == "update" and len(args) == 1:
                    updated = self._static_set_update_entries(set_entries, args[0])
                    if updated is None:
                        return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(args[0],))
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name in {"intersection_update", "difference_update", "symmetric_difference_update"} and len(args) == 1:
                    op_name = expr.method_name.removesuffix("_update")
                    updated = self._static_set_binary_entries(op_name, receiver, args[0])
                    if updated is None:
                        extra_values = (args[0],) if expr.method_name == "symmetric_difference_update" else ()
                        return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=extra_values)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name in {"remove", "discard"} and len(args) == 1:
                    if args[0].const_value is UNKNOWN_CONST:
                        return self._clear_static_container_facts(expr.receiver, receiver, env)
                    updated = tuple(entry for entry in set_entries if entry.const_value != args[0].const_value)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name == "pop" and not args:
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._dynamic_static_set_pop_entries(set_entries),
                        env,
                    )
                if expr.method_name == "clear" and not args:
                    return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            if expr.method_name == "update" and len(args) == 1:
                updates = self._static_dict_entries(args[0])
                if updates is None:
                    updates = self._static_dict_constructor_entries(args[0])
                if updates is not None:
                    updated = [(key, item) for key, item in dict_entries if key not in {update_key for update_key, _ in updates}]
                    updated.extend(updates)
                    return self._replace_static_container_facts(expr.receiver, receiver, tuple(updated), env)
                return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(args[0],))
            if expr.method_name == "remove" and len(args) == 1 and _is_static_dict_key(args[0].const_value):
                updated = tuple((key, item) for key, item in dict_entries if key != args[0].const_value)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "pop" and len(args) in {1, 2}:
                if not _is_static_dict_key(args[0].const_value):
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                updated = tuple((key, item) for key, item in dict_entries if key != args[0].const_value)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "popitem" and not args:
                updated = dict_entries[:-1] if dict_entries else dict_entries
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "setdefault" and len(args) in {1, 2}:
                default = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", const_value=None, origin="dict.setdefault default")
                if not _is_static_dict_key(args[0].const_value):
                    return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(default,))
                if any(key == args[0].const_value for key, _ in dict_entries):
                    return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
                return self._replace_static_container_facts(expr.receiver, receiver, (*dict_entries, (args[0].const_value, default)), env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        return self._clear_static_container_facts(
            expr.receiver,
            receiver,
            env,
            extra_values=self._builtin_mutation_written_values(expr.method_name, args),
        )

    def _apply_summary_effects(
        self,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        materialization_site: str | None = None,
    ) -> TypeEnv:
        current = self._apply_effect_set(summary.effects, arg_exprs, args, env)
        for name, binding in summary.global_writes.items():
            existing = current.lookup(name)
            if existing is not None and existing.scope != "global":
                continue
            current = current.with_binding(
                self._materialize_summary_binding(
                    binding,
                    summary.key,
                    args,
                    materialization_site=materialization_site,
                )
            )
        for name, binding in summary.captured_writes.items():
            existing = current.lookup(name)
            if existing is None:
                continue
            materialized = self._materialize_summary_binding(
                binding,
                summary.key,
                args,
                materialization_site=materialization_site,
            )
            current = current.with_binding(replace(materialized, scope=existing.scope))
        for (index, field_name), value in summary.param_field_writes.items():
            if index >= len(args):
                continue
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                materialization_site=materialization_site,
            )
            current = current.with_value_field(args[index], field_name, materialized)
        for (object_id, field_name), value in summary.return_field_writes.items():
            materialized_object = self._materialize_summary_return(
                replace(AbstractValue.bottom(), object_ids=frozenset({object_id})),
                summary.key,
                args,
                materialization_site=materialization_site,
            )
            materialized_value = self._materialize_summary_return(
                value,
                summary.key,
                args,
                materialization_site=materialization_site,
            )
            current = current.with_value_field(materialized_object, field_name, materialized_value)
        for index in sorted(summary.param_deletes):
            if index >= len(args):
                continue
            current = self._mark_region_deleted(args[index], current)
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
            current = self._apply_ref_argument_mutation(args[index], current)
            current = current.invalidate_value_fields(args[index])
        for index in sorted(effects.consumes_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_consume(arg_exprs[index].name)
                current = self._consume_argument(arg_exprs[index].name, current)
        for index in sorted(effects.deletes_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_delete(arg_exprs[index].name)
            current = self._mark_region_deleted(args[index], current)
        for index in sorted(effects.escapes_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_escape(arg_exprs[index].name)
                current = current.mark_value_escaped(arg_exprs[index].name)
            current = self._escape_value(args[index], current)
        return current

    def _apply_ref_argument_mutation(self, arg: AbstractValue, env: TypeEnv) -> TypeEnv:
        if not self._is_writable_typed_ref_value(arg):
            return env
        item_set = self._writable_ref_value_type_set(arg)
        if item_set is None or item_set.is_bottom:
            return env
        value = AbstractValue.from_type_set(item_set, origin="mutated ref parameter")
        current = env
        for target in sorted(arg.ref_targets):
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
        for target in sorted(arg.lvalue_targets, key=repr):
            current = self._assign_ref_lvalue_target(target, value, current)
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

    def _infer_user_call(
        self,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        candidates = []
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, (), env)
            if ordered is None:
                continue
            narrowed_args = self._narrow_or_bind_args_for_params(function, ordered, None, None)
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
                self._infer_function_candidate(function, narrowed_args, env=env, materialization_site=call_site),
                max_members=self.max_variant_members,
            )
        return result

    def _infer_user_call_named(
        self,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        candidates = []
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = (
                self._complete_call_exprs(function.params, positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            if ordered is None:
                continue
            narrowed_args = self._narrow_or_bind_args_for_params(function, ordered, ordered_exprs, env)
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
                self._infer_function_candidate(function, narrowed_args, env=env, materialization_site=call_site),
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
        if any(param.is_args or param.is_kwargs for param in params):
            return self._complete_variadic_call_args(params, positional, kwargs, env)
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

    def _complete_variadic_call_args(
        self,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None:
        args_index = next((index for index, param in enumerate(params) if param.is_args), None)
        kwargs_index = next((index for index, param in enumerate(params) if param.is_kwargs), None)
        if any(param.is_args for param in params[(args_index or 0) + 1 :]) or any(
            param.is_kwargs for param in params[(kwargs_index or 0) + 1 :]
        ):
            return None
        if args_index is not None and kwargs_index is not None and args_index > kwargs_index:
            return None

        dynamic_kwargs = tuple(arg for name, arg in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, arg) for name, arg in kwargs if name != _DYNAMIC_KWARGS_NAME)
        fixed_params = tuple(param for param in params if not param.is_args and not param.is_kwargs)
        ordered: list[AbstractValue | None] = [None] * len(params)

        positional_limit = args_index if args_index is not None else len(fixed_params)
        if args_index is None and len(positional) > positional_limit:
            return None
        for index, arg in enumerate(positional[:positional_limit]):
            if index >= len(params) or params[index].is_kwargs:
                return None
            ordered[index] = arg

        if args_index is not None:
            rest = tuple(positional[positional_limit:])
            vararg_param = params[args_index]
            ordered[args_index] = self._variadic_args_value(vararg_param, rest)

        name_to_index = {param.name: index for index, param in enumerate(params) if not param.is_args and not param.is_kwargs}
        kwarg_entries: list[tuple[str, AbstractValue]] = []
        for name, arg in named_kwargs:
            index = name_to_index.get(name)
            if index is None:
                if kwargs_index is None:
                    return None
                kwarg_entries.append((name, arg))
                continue
            if ordered[index] is not None:
                return None
            ordered[index] = arg

        if dynamic_kwargs:
            if kwargs_index is None:
                explicit_names = [params[index].name for index, value in enumerate(ordered) if value is not None and not params[index].is_args]
                explicit_names.extend(name for name, _ in named_kwargs)
                self._record_dynamic_kwargs_overlap(explicit_names)
                self._record_multiple_dynamic_kwargs(len(dynamic_kwargs))
                dynamic_value = self._join_dynamic_kwargs(dynamic_kwargs)
                for index, param in enumerate(params):
                    if param.is_args or param.is_kwargs or ordered[index] is not None:
                        continue
                    if param.default is None:
                        ordered[index] = dynamic_value
                        continue
                    default_value = self._default_param_value(param, env)
                    ordered[index] = default_value.join(dynamic_value, max_members=self.max_variant_members)
            else:
                kwarg_entries.append((_DYNAMIC_KWARGS_NAME, self._join_dynamic_kwargs(dynamic_kwargs)))
                self._record_multiple_dynamic_kwargs(len(dynamic_kwargs))

        if kwargs_index is not None:
            ordered[kwargs_index] = self._variadic_kwargs_value(params[kwargs_index], tuple(kwarg_entries))
        elif kwarg_entries:
            return None

        for index, param in enumerate(params):
            if param.is_args or param.is_kwargs:
                continue
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = self._default_param_value(param, env)
        return [arg for arg in ordered if arg is not None]

    def _variadic_args_value(self, param: FunctionParam, values: tuple[AbstractValue, ...]) -> AbstractValue:
        annotation = param.annotation or self._variadic_args_annotation(values)
        if not annotation.startswith("tuple["):
            annotation = self._variadic_args_annotation(values)
        if not values:
            return AbstractValue.of_type(annotation, const_value=(), origin=f"*{param.name}")
        return AbstractValue.of_type(
            annotation,
            const_value=self._tuple_const_from_values(values),
            local_ref_targets=self._values_local_ref_targets(values),
            origin=f"*{param.name}",
        )

    def _variadic_args_annotation(self, values: tuple[AbstractValue, ...]) -> str:
        if not values:
            return "tuple[]"
        return "tuple[" + ", ".join(value.type_set.to_storage_type() for value in values) + "]"

    def _variadic_kwargs_value(self, param: FunctionParam, entries: tuple[tuple[str, AbstractValue], ...]) -> AbstractValue:
        if not entries and param.annotation is not None:
            annotation = param.annotation if param.annotation.startswith("dict[") else f"dict[str, {param.annotation}]"
        else:
            annotation = param.annotation if param.annotation is not None and param.annotation.startswith("dict[") else self._variadic_kwargs_annotation(entries)
        static_entries = tuple((name, value) for name, value in entries if name != _DYNAMIC_KWARGS_NAME)
        dynamic_entries = tuple(value for name, value in entries if name == _DYNAMIC_KWARGS_NAME)
        if dynamic_entries:
            value = AbstractValue.of_type(annotation, origin=f"**{param.name}")
            return replace(
                value,
                local_ref_targets=self._values_local_ref_targets(tuple(value for _, value in static_entries))
                | self._values_local_ref_targets(dynamic_entries),
            )
        return AbstractValue.of_type(
            annotation,
            const_value=static_entries,
            local_ref_targets=self._values_local_ref_targets(tuple(value for _, value in static_entries)),
            origin=f"**{param.name}",
        )

    def _variadic_kwargs_annotation(self, entries: tuple[tuple[str, AbstractValue], ...]) -> str:
        values = tuple(value for _, value in entries)
        if not values:
            return "dict[str, NoneType]"
        value_set = TypeSet.bottom()
        for value in values:
            value_set = value_set.join(value.type_set, max_members=self.max_variant_members)
        return f"dict[str, {value_set.to_storage_type()}]"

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
        if any(param.is_args or param.is_kwargs for param in params):
            return self._complete_variadic_call_exprs(params, positional, kwargs)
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

    def _complete_variadic_call_exprs(
        self,
        params: tuple[FunctionParam, ...],
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> tuple[Expr, ...] | None:
        args_index = next((index for index, param in enumerate(params) if param.is_args), None)
        kwargs_index = next((index for index, param in enumerate(params) if param.is_kwargs), None)
        fixed_params = tuple(param for param in params if not param.is_args and not param.is_kwargs)
        positional_limit = args_index if args_index is not None else len(fixed_params)
        if args_index is None and len(positional) > positional_limit:
            return None
        ordered: list[Expr | None] = [None] * len(params)
        for index, expr in enumerate(positional[:positional_limit]):
            if index >= len(params) or params[index].is_kwargs:
                return None
            ordered[index] = expr
        if args_index is not None:
            ordered[args_index] = TupleLiteral(tuple(positional[positional_limit:]))
        dynamic_kwargs = tuple(expr for name, expr in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, expr) for name, expr in kwargs if name != _DYNAMIC_KWARGS_NAME)
        name_to_index = {param.name: index for index, param in enumerate(params) if not param.is_args and not param.is_kwargs}
        kwarg_entries: list[tuple[Expr, Expr]] = []
        for name, expr in named_kwargs:
            index = name_to_index.get(name)
            if index is None:
                if kwargs_index is None:
                    return None
                kwarg_entries.append((Literal(name), expr))
                continue
            if ordered[index] is not None:
                return None
            ordered[index] = expr
        if dynamic_kwargs and kwargs_index is None:
            dynamic_expr = dynamic_kwargs[0]
            for index, expr in enumerate(ordered):
                if expr is None and not params[index].is_args and not params[index].is_kwargs:
                    ordered[index] = dynamic_expr
        elif dynamic_kwargs:
            kwarg_entries.extend((Literal(_DYNAMIC_KWARGS_NAME), expr) for expr in dynamic_kwargs)
        if kwargs_index is not None:
            ordered[kwargs_index] = DictLiteral(tuple(kwarg_entries))
        elif kwarg_entries:
            return None
        for index, param in enumerate(params):
            if param.is_args or param.is_kwargs:
                continue
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = param.default
        return tuple(expr for expr in ordered if expr is not None)

    def _infer_function_candidate(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        original = function
        function = self._specialize_function(function, args)
        self._record_generic_specialization(original, function, args)
        key = self._function_key(function, args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(function, key, args)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _solve_function_summary(
        self,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue:
        summary = self._summaries[key]
        previous_module = self.current_module
        try:
            if function.module is not None:
                self.current_module = function.module
            if function.external:
                return_value = self._external_function_return(function)
                summary.return_value = return_value
                summary.effects = function.declared_effects or EffectSet.empty()
                summary.status = SummaryStatus.SOLVED
                summary.iterations = 1
                return summary.return_value
            previous = summary.return_value
            summary.return_param_field = self._direct_return_param_field(function)
            previous_effects = summary.effects
            previous_global_writes = dict(summary.global_writes)
            previous_captured_writes = dict(summary.captured_writes)
            previous_param_field_writes = dict(summary.param_field_writes)
            previous_return_field_writes = dict(summary.return_field_writes)
            previous_param_deletes = summary.param_deletes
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
                        original_arg = arg
                        param_annotation = self._resolve_annotation(self._effective_param_annotation(param, arg))
                        if param_annotation is not None:
                            self._check_assignable(param_annotation, arg)
                            arg = self._coerce_value_for_declared_storage(param_annotation, arg)
                        placeholder_ids = (
                            frozenset({_summary_param_object_id(key, index)}) if arg.object_ids else frozenset()
                        )
                        const_source = original_arg if param.is_args or param.is_kwargs else arg
                        const_value = self._param_const_value(param, param_annotation, const_source)
                        param_ref_targets = (
                            frozenset({param.name})
                            if self._is_param_ref_boundary(param_annotation, arg)
                            else frozenset()
                        )
                        arg = replace(
                            arg,
                            const_value=const_value,
                            object_ids=placeholder_ids,
                            ref_targets=frozenset(),
                            borrow_targets=frozenset(),
                            lvalue_targets=frozenset(),
                            local_ref_targets=frozenset({_summary_param_local_ref_id(key, index)}),
                            param_ref_targets=param_ref_targets,
                        )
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
                    if return_value.type_set.is_bottom:
                        return_value = AbstractValue.from_type_set(
                            TypeSet.from_iterable(self._annotation_members(return_annotation)),
                            storage_type=return_annotation,
                            origin=f"return {function.name}",
                        )
                    self._check_assignable(return_annotation, return_value)
                    return_value = self._coerce_value_for_declared_storage(return_annotation, return_value)
                current_global_writes = self._global_writes_from_result(function_base_env, result.effect_env)
                next_global_writes = self._join_global_writes(previous_global_writes, current_global_writes)
                current_captured_writes = self._captured_writes_from_result(function_base_env, result.effect_env)
                next_captured_writes = self._join_global_writes(previous_captured_writes, current_captured_writes)
                current_param_field_writes = self._param_field_writes_from_result(key, result.effect_env)
                next_param_field_writes = self._join_field_writes(
                    previous_param_field_writes,
                    current_param_field_writes,
                )
                current_param_deletes = self._param_deletes_from_result(key, result.effect_env)
                next_param_deletes = previous_param_deletes | current_param_deletes
                inferred_effects = effect_context.effects.join(EffectSet(deletes_params=current_param_deletes))
                summary_effects = inferred_effects
                if function.declared_effects is not None:
                    if not self._effect_subset(inferred_effects, function.declared_effects):
                        raise TypeFlowError(f"function '{function.name}' effects exceed declared effect contract")
                    summary_effects = function.declared_effects
                next_value = previous.join(return_value, max_members=self.max_variant_members)
                next_effects = previous_effects.join(summary_effects)
                current_return_field_writes = self._return_field_writes_from_result(
                    key,
                    return_value,
                    result.effect_env,
                    extra_roots=(
                        *current_param_field_writes.values(),
                        *(binding.value for binding in current_global_writes.values()),
                        *(binding.value for binding in current_captured_writes.values()),
                    ),
                )
                next_return_field_writes = self._join_return_field_writes(
                    previous_return_field_writes,
                    current_return_field_writes,
                )
                if (
                    next_value == previous
                    and next_effects == previous_effects
                    and next_global_writes == previous_global_writes
                    and next_captured_writes == previous_captured_writes
                    and next_param_field_writes == previous_param_field_writes
                    and next_return_field_writes == previous_return_field_writes
                    and next_param_deletes == previous_param_deletes
                ):
                    summary.return_value = next_value
                    summary.effects = next_effects
                    summary.global_writes = next_global_writes
                    summary.captured_writes = next_captured_writes
                    summary.param_field_writes = next_param_field_writes
                    summary.return_field_writes = next_return_field_writes
                    summary.param_deletes = next_param_deletes
                    summary.status = SummaryStatus.SOLVED
                    return summary.return_value
                summary.return_value = next_value
                summary.effects = next_effects
                summary.global_writes = next_global_writes
                summary.captured_writes = next_captured_writes
                summary.param_field_writes = next_param_field_writes
                summary.return_field_writes = next_return_field_writes
                summary.param_deletes = next_param_deletes
                previous = next_value
                previous_effects = next_effects
                previous_global_writes = next_global_writes
                previous_captured_writes = next_captured_writes
                previous_param_field_writes = next_param_field_writes
                previous_return_field_writes = next_return_field_writes
                previous_param_deletes = next_param_deletes
            summary.status = SummaryStatus.FAILED
            raise TypeFlowError(
                f"function summary '{function.name}' did not converge after {self.max_summary_iterations} iteration(s)"
            )
        finally:
            self.current_module = previous_module

    def _external_function_return(self, function: FunctionDef) -> AbstractValue:
        return_annotation = self._resolve_annotation(function.return_annotation)
        if return_annotation is None:
            return AbstractValue.unknown(origin=f"external summary {function.name}")
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(return_annotation)),
            storage_type=return_annotation,
            origin=f"external summary {function.name}",
        )

    def _direct_return_param_field(self, function: FunctionDef) -> tuple[int, str] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, FieldAccess):
            return None
        receiver = stmt.value.receiver
        if not isinstance(receiver, Name):
            return None
        for index, param in enumerate(function.params):
            if param.name == receiver.name:
                return index, stmt.value.field_name
        return None

    def _materialize_summary_return_for_call(
        self,
        summary: FunctionSummary,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
        fallback_value: AbstractValue | None = None,
    ) -> AbstractValue:
        if summary.return_param_field is not None and env is not None:
            index, field_name = summary.return_param_field
            if index < len(args):
                storage_type = self._field_storage_type(args[index], field_name)
                field_value = self._lookup_value_field(args[index], field_name, env, storage_type)
                if field_value is not None:
                    return field_value
        return self._materialize_summary_return(
            fallback_value if fallback_value is not None else summary.return_value,
            key,
            args,
            materialization_site=materialization_site,
        )

    def _materialize_summary_return(
        self,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        materialization_site: str | None = None,
    ) -> AbstractValue:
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
                mapped_ids.add(_summary_return_object_id(key, materialization_site, object_id))
                changed = True
        mapped_local_ref_targets: set[str] = set()
        for target in value.local_ref_targets:
            mapped = False
            for index, arg in enumerate(args):
                if target == _summary_param_local_ref_id(key, index):
                    mapped_local_ref_targets.update(arg.local_ref_targets)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_local_ref_targets.add(target)
        materialized_const = self._materialize_summary_const_value(
            value.const_value,
            key,
            args,
            materialization_site=materialization_site,
        )
        if materialized_const is not value.const_value:
            changed = True
        if changed:
            return replace(
                value,
                object_ids=frozenset(mapped_ids),
                local_ref_targets=frozenset(mapped_local_ref_targets),
                const_value=materialized_const,
            )
        return value

    def _materialize_summary_const_value(
        self,
        const_value: object,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        materialization_site: str | None = None,
    ) -> object:
        if const_value is UNKNOWN_CONST:
            return const_value
        if isinstance(const_value, AbstractValue):
            return self._materialize_summary_return(
                const_value,
                key,
                args,
                materialization_site=materialization_site,
            )
        if isinstance(const_value, tuple):
            changed = False
            items: list[object] = []
            for item in const_value:
                materialized = self._materialize_summary_const_value(
                    item,
                    key,
                    args,
                    materialization_site=materialization_site,
                )
                if materialized is not item:
                    changed = True
                items.append(materialized)
            return tuple(items) if changed else const_value
        return const_value

    def _materialize_summary_binding(
        self,
        binding: BindingFact,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        materialization_site: str | None = None,
    ) -> BindingFact:
        value = self._materialize_summary_return(
            binding.value,
            key,
            args,
            materialization_site=materialization_site,
        )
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

    def _param_deletes_from_result(self, key: FunctionKey, result_env: TypeEnv) -> frozenset[int]:
        deletes: set[int] = set()
        for binding in result_env.bindings.values():
            if not binding.deleted:
                continue
            for object_id in binding.value.object_ids:
                index = self._summary_param_index_for_object_id(key, object_id)
                if index is not None:
                    deletes.add(index)
        return frozenset(deletes)

    def _return_field_writes_from_result(
        self,
        key: FunctionKey,
        return_value: AbstractValue,
        result_env: TypeEnv,
        *,
        extra_roots: Iterable[AbstractValue] = (),
    ) -> dict[tuple[str, str], AbstractValue]:
        writes: dict[tuple[str, str], AbstractValue] = {}
        pending = list(return_value.object_ids)
        for value in extra_roots:
            pending.extend(value.object_ids)
        if not pending:
            return writes
        visited: set[str] = set()
        while pending:
            object_id = pending.pop()
            if object_id in visited:
                continue
            visited.add(object_id)
            for (field_object_id, field_name), value in result_env.field_facts.items():
                if field_object_id != object_id:
                    continue
                writes[(object_id, field_name)] = value
                for child_object_id in sorted(value.object_ids):
                    if child_object_id not in visited:
                        pending.append(child_object_id)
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

    def _join_return_field_writes(
        self,
        left: dict[tuple[str, str], AbstractValue],
        right: dict[tuple[str, str], AbstractValue],
    ) -> dict[tuple[str, str], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result

    def _function_base_env(self, function: FunctionDef) -> TypeEnv:
        env = TypeEnv() if function.module is None else self._initialize_module(function.module)
        for name, annotation in sorted(function.generic_bindings.items()):
            env = env.assign(
                name,
                AbstractValue.of_type(
                    f"type[{annotation}]",
                    const_value=annotation,
                    origin=f"generic type parameter {name}",
                ),
                declared_type=f"type[{annotation}]",
                storage_type=f"type[{annotation}]",
                scope="local",
            )
        return env

    def _function_lookup_name(self, function: FunctionDef) -> str:
        return f"{function.module}.{function.name}" if function.module else function.name

    def _resolve_function_lookup(self, name: str) -> str | None:
        name = self._resolve_import_alias_name(name)
        if name in self.functions:
            return name
        if self.current_module is not None:
            module_name = f"{self.current_module}.{name}"
            if module_name in self.functions:
                return module_name
            if "." not in name:
                imported = self._unique_imported_function_lookup(name)
                if imported is not None:
                    return imported
        return None

    def _unique_imported_function_lookup(self, name: str) -> str | None:
        if self.current_module is None:
            return None
        current = self.modules.get(self.current_module)
        if current is None:
            return None
        matches = tuple(
            f"{imported}.{name}"
            for imported in current.imports
            if f"{imported}.{name}" in self.functions
        )
        return matches[0] if len(matches) == 1 else None

    def _static_function_value(self, name: str) -> AbstractValue | None:
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is None:
            return None
        members: list[TypeKey] = []
        for function in self.functions.get(lookup_name, ()):
            param_types = tuple(self._function_value_annotation(function, param.annotation) for param in function.params)
            return_type = self._function_value_annotation(function, function.return_annotation)
            members.append(parse_type(f"callable[[{', '.join(param_types)}], {return_type}]"))
        if not members:
            return None
        type_set = TypeSet.from_iterable(members)
        return AbstractValue.from_type_set(
            type_set,
            storage_type=str(storage_type_from_members(tuple(members))),
            origin=f"function value {lookup_name}",
        )

    def _function_value_annotation(self, function: FunctionDef, annotation: str | None) -> str:
        if annotation is None:
            return "unknown"
        previous_module = self.current_module
        self.current_module = function.module
        try:
            return self._resolve_annotation(annotation) or "unknown"
        finally:
            self.current_module = previous_module

    def _resolve_import_alias_name(self, name: str) -> str:
        if self.current_module is None:
            return name
        current = self.modules.get(self.current_module)
        if current is None:
            return name
        if "." not in name:
            imported = current.import_symbols.get(name)
            if imported is not None:
                return imported
            if self._current_module_defines_symbol(name):
                return name
            wildcard = self._wildcard_import_symbol_name(name, current)
            return wildcard or name
        if not current.import_aliases:
            return name
        prefix, rest = name.split(".", 1)
        target = current.import_aliases.get(prefix)
        if target is None:
            return name
        return f"{target}.{rest}"

    def _resolve_import_alias_type(self, typ: TypeKey) -> TypeKey:
        if typ.args:
            return TypeKey(
                typ.kind,
                name=self._resolve_import_alias_name(typ.name) if typ.name is not None else None,
                args=tuple(self._resolve_import_alias_type(arg) for arg in typ.args),
                module=self._resolve_import_alias_name(typ.module) if typ.module is not None else None,
            )
        if typ.kind == TypeKind.CLASS and typ.name is not None:
            return TypeKey(typ.kind, name=self._resolve_import_alias_name(typ.name), module=typ.module)
        return typ

    def _normalize_import_alias_annotation(self, annotation: str) -> str:
        return str(self._resolve_import_alias_type(parse_type(annotation)))

    def _current_module_defines_symbol(self, name: str) -> bool:
        if self.current_module is None:
            return False
        return self._module_exports_symbol(self.current_module, name)

    def _wildcard_import_symbol_name(self, name: str, module: ModuleDef) -> str | None:
        matches = [
            f"{imported}.{name}"
            for imported in module.import_wildcards
            if self._module_exports_symbol(imported, name)
        ]
        if not matches:
            return None
        unique = tuple(dict.fromkeys(matches))
        if len(unique) > 1:
            raise TypeFlowError(
                f"wildcard import name '{name}' is ambiguous: {', '.join(unique)}"
            )
        return unique[0]

    def _module_exports_symbol(self, module_name: str, name: str) -> bool:
        qualified = f"{module_name}.{name}"
        if qualified in self.functions:
            return True
        if qualified in self._classes_by_qualified_name:
            return True
        if qualified in self._interfaces_by_qualified_name:
            return True
        if qualified in self.type_resolver.aliases:
            return True
        return False

    def _combined_type_aliases(
        self,
        type_aliases: dict[str, str] | None,
        modules: Iterable[ModuleDef],
    ) -> dict[str, str]:
        aliases = dict(type_aliases or {})
        for module in modules:
            for name, target in module.type_aliases.items():
                key = name if "." in name else f"{module.name}.{name}"
                aliases[key] = target
        return aliases

    def _alias_module(self, alias: str) -> str | None:
        if "." not in alias:
            return None
        return alias.rsplit(".", 1)[0]

    def _alias_lookup_key(self, name: str) -> str | None:
        if name in self.type_resolver.aliases:
            return name
        resolved_name = self._resolve_import_alias_name(name)
        if resolved_name in self.type_resolver.aliases:
            return resolved_name
        if self.current_module is not None and "." not in name:
            qualified = f"{self.current_module}.{name}"
            if qualified in self.type_resolver.aliases:
                return qualified
        return None

    def _check_alias_annotation_visible(self, annotation: str) -> None:
        if self.current_module is None:
            return
        for alias in self._alias_refs_in_annotation(annotation):
            key = self._alias_lookup_key(alias)
            if key is None or "." not in key:
                continue
            module_name = key.rsplit(".", 1)[0]
            if module_name == self.current_module:
                continue
            current = self.modules.get(self.current_module)
            if current is not None and module_name in current.imports:
                continue
            raise TypeFlowError(f"module '{self.current_module}' cannot use type alias '{key}' without import")

    def _alias_refs_in_annotation(self, annotation: str) -> tuple[str, ...]:
        try:
            root = parse_type(annotation)
        except Exception:
            return ()
        refs: list[str] = []

        def visit(typ: TypeKey) -> None:
            if typ.kind == TypeKind.CLASS and typ.name:
                refs.append(typ.name)
            for arg in typ.args:
                visit(arg)

        visit(root)
        return tuple(refs)

    def _validate_type_aliases(self) -> None:
        try:
            for alias in self.type_resolver.aliases:
                self.type_resolver.resolve(alias, module=self._alias_module(alias))
        except ValueError as exc:
            raise TypeFlowError(str(exc)) from exc

    def _resolve_annotation(self, annotation: str | None) -> str | None:
        if annotation is None:
            return None
        self._check_alias_annotation_visible(annotation)
        resolved = self._resolve_annotation_storage(annotation)
        self._check_type_annotation_visible(resolved)
        self._validate_vref_annotation(resolved)
        return resolved

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]:
        self._check_alias_annotation_visible(annotation)
        resolved = self._resolve_annotation_storage(annotation)
        self._check_type_annotation_visible(resolved)
        self._validate_vref_annotation(resolved)
        return self.type_resolver.members(resolved, module=self.current_module)

    def _resolve_annotation_storage(self, annotation: str) -> str:
        resolved = self.type_resolver.storage_type(annotation, module=self.current_module)
        normalized = self._normalize_import_alias_annotation(resolved)
        if normalized != resolved:
            normalized = self.type_resolver.storage_type(normalized, module=self.current_module)
            normalized = self._normalize_import_alias_annotation(normalized)
        return normalized

    def _validate_vref_annotation(self, annotation: str) -> None:
        for member in self.type_resolver.members(annotation, module=self.current_module):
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
            if self._lookup_class_by_name(name) is None and self._lookup_interface_by_name(interface_name) is None:
                raise TypeFlowError(f"vref target '{inner}' must be a class or interface surface")
            if self._lookup_interface_by_name(interface_name) is not None:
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
        for member in self.type_resolver.members(annotation, module=self.current_module):
            self._check_type_visible(member)

    def _check_type_visible(self, typ: TypeKey) -> None:
        if typ.args:
            for arg in typ.args:
                self._check_type_visible(arg)
        if typ.module is not None:
            module_name = typ.module
        elif typ.name and "." in typ.name:
            module_name = self._qualified_lookup_module_name(typ.name)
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
        module_name = self._qualified_lookup_module_name(lookup_name)
        if module_name == self.current_module:
            return
        current = self.modules.get(self.current_module)
        if current is not None and module_name in current.imports:
            return
        raise TypeFlowError(f"module '{self.current_module}' cannot access '{lookup_name}' without import")

    def _qualified_lookup_module_name(self, lookup_name: str) -> str:
        for module_name in sorted(self.modules, key=len, reverse=True):
            if lookup_name == module_name or lookup_name.startswith(f"{module_name}."):
                return module_name
        return lookup_name.split(".", 1)[0]

    def _validate_class_inheritance(self) -> None:
        for class_def in self._class_defs():
            self._class_mro(class_def)

    def _class_mro(self, class_def: ClassDef, stack: tuple[str, ...] = ()) -> tuple[ClassDef, ...]:
        class_key = self._qualified_class_name(class_def)
        if class_key in stack:
            cycle = " -> ".join((*stack, class_key))
            raise TypeFlowError(f"cyclic class inheritance: {cycle}")
        result = [class_def]
        for base_name in class_def.bases:
            base = self._lookup_class_by_name(base_name, module=class_def.module)
            if base is None:
                raise TypeFlowError(f"class '{class_def.name}' extends unknown base '{base_name}'")
            result.extend(self._class_mro(base, (*stack, class_key)))
        deduped: list[ClassDef] = []
        seen: set[str] = set()
        for item in result:
            item_key = self._qualified_class_name(item)
            if item_key not in seen:
                deduped.append(item)
                seen.add(item_key)
        return tuple(deduped)

    def _class_is_subclass(self, actual_name: str, expected_name: str) -> bool:
        class_def = self._lookup_class_by_name(actual_name)
        if class_def is None:
            return False
        return any(self._class_name_matches(base, expected_name) for base in self._class_mro(class_def))

    def _class_name_matches(self, class_def: ClassDef, name: str) -> bool:
        if class_def.name == name or self._qualified_class_name(class_def) == name:
            return True
        target = self._lookup_class_by_name(name)
        return target is class_def

    def _validate_interface_inheritance(self) -> None:
        for interface in self._interface_defs():
            self._interface_mro(self._qualified_interface_name(interface))

    def _interface_mro(self, interface_name: str, stack: tuple[str, ...] = ()) -> tuple[InterfaceDef, ...]:
        base_name, _ = self._interface_constraint(interface_name)
        interface = self._lookup_interface_by_name(base_name)
        if interface is None:
            raise TypeFlowError(f"unknown interface '{interface_name}'")
        interface_key = self._qualified_interface_name(interface)
        if interface_key in stack:
            cycle = " -> ".join((*stack, interface_key))
            raise TypeFlowError(f"cyclic interface inheritance: {cycle}")
        result = [interface]
        for inherited in interface.bases:
            inherited_name, _ = self._interface_constraint(inherited)
            inherited_interface = self._lookup_interface_by_name(inherited_name, module=interface.module)
            if inherited_interface is None:
                raise TypeFlowError(f"interface '{base_name}' extends unknown interface '{inherited}'")
            result.extend(self._interface_mro(self._qualified_interface_name(inherited_interface), (*stack, interface_key)))
        deduped: list[InterfaceDef] = []
        seen: set[str] = set()
        for item in result:
            item_key = self._qualified_interface_name(item)
            if item_key not in seen:
                deduped.append(item)
                seen.add(item_key)
        return tuple(deduped)

    def _interface_satisfies(
        self,
        actual_name: str,
        expected_name: str,
        *,
        actual_module: str | None = None,
        expected_module: str | None = None,
    ) -> bool:
        actual_base, _ = self._interface_constraint(actual_name)
        expected_base, _ = self._interface_constraint(expected_name)
        actual_interface = self._lookup_interface_by_name(actual_base, module=actual_module)
        expected_interface = self._lookup_interface_by_name(expected_base, module=expected_module)
        if actual_interface is None or expected_interface is None:
            return False
        if actual_interface is expected_interface:
            return True
        return any(
            interface is expected_interface
            for interface in self._interface_mro(self._qualified_interface_name(actual_interface))
        )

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

    def _lookup_soft_interface_class_by_name(self, name: str, module: str | None = None) -> ClassDef | None:
        class_def = self._lookup_class_by_name(name, module=module)
        if class_def is not None and self._is_soft_interface_class(class_def):
            return class_def
        return None

    def _is_soft_interface_class(self, class_def: ClassDef) -> bool:
        if any(method.external and not method.name.startswith("__") for method in class_def.methods):
            return True
        if class_def.fields:
            return False
        if any(not method.external for method in class_def.methods):
            return False
        return any(
            self._is_soft_interface_class(base)
            for base in self._class_mro(class_def)[1:]
        )

    def _soft_interface_methods(self, interface_class: ClassDef) -> tuple[FunctionDef, ...]:
        by_name: dict[str, FunctionDef] = {}
        order: list[str] = []
        for current in reversed(self._class_mro(interface_class)):
            for method in current.methods:
                if not method.external or method.name.startswith("__"):
                    continue
                if method.name not in by_name:
                    order.append(method.name)
                by_name[method.name] = method
        return tuple(by_name[name] for name in order)

    def _soft_interface_slot_methods(self, interface_class: ClassDef) -> tuple[FunctionDef, ...]:
        methods: list[FunctionDef] = []
        seen: set[tuple[str, tuple[str | None, ...], str | None]] = set()
        for current in reversed(self._class_mro(interface_class)):
            for method in current.methods:
                if not method.external or method.name.startswith("__"):
                    continue
                key = (method.name, tuple(param.annotation for param in method.params), method.return_annotation)
                if key in seen:
                    continue
                seen.add(key)
                methods.append(method)
        return tuple(methods)

    def _soft_interface_associated_types(self, interface_class: ClassDef) -> dict[str, str | None]:
        merged: dict[str, str | None] = {}
        for current in reversed(self._class_mro(interface_class)):
            if current.associated_types:
                merged.update(current.associated_types)
        return merged

    def _class_implements(self, class_def: ClassDef, interface_name: str) -> bool:
        target_name, required_bindings = self._interface_constraint(interface_name)
        if not any(
            self._interface_satisfies(
                self._interface_constraint(implemented)[0],
                target_name,
                actual_module=current.module,
            )
            for current in self._class_mro(class_def)
            for implemented in current.implements
        ):
            return False
        if not required_bindings:
            return True
        actual_bindings = self._class_associated_bindings_for_interface(class_def, target_name)
        return all(actual_bindings.get(name) == expected for name, expected in required_bindings.items())

    def _class_satisfies_interface(self, class_def: ClassDef, interface_name: str) -> bool:
        if self._class_implements(class_def, interface_name):
            return True
        target_name, required_bindings = self._interface_constraint(interface_name)
        interface = self._lookup_interface_by_name(target_name, module=class_def.module)
        if interface is None:
            soft_interface = self._lookup_soft_interface_class_by_name(target_name, module=class_def.module)
            if soft_interface is None:
                return False
            return self._class_satisfies_soft_interface(class_def, soft_interface, interface_name, required_bindings)
        if self._is_soft_interface_class(class_def) and self._class_name_matches(class_def, target_name):
            return False
        if required_bindings:
            actual_bindings = self._class_associated_bindings_for_interface(class_def, target_name)
            if any(actual_bindings.get(name) != expected for name, expected in required_bindings.items()):
                return False
        resolved_interface_name = self._qualified_interface_name(interface)
        for requirement in self._interface_methods(resolved_interface_name):
            implementation = self._lookup_method(class_def, requirement.name)
            if implementation is None:
                return False
            if not self._signature_accepts_all_required_arities(implementation.params, requirement.params):
                return False
            try:
                self._validate_interface_method_signature(class_def, interface_name, requirement, implementation)
            except TypeFlowError:
                return False
        return True

    def _class_satisfies_soft_interface(
        self,
        class_def: ClassDef,
        interface_class: ClassDef,
        interface_name: str,
        required_bindings: dict[str, str],
    ) -> bool:
        if self._class_name_matches(class_def, interface_class.name):
            return True
        associated_types = self._soft_interface_associated_types(interface_class)
        if required_bindings:
            actual_bindings = self._class_associated_bindings_for_soft_interface(class_def, associated_types)
            if any(actual_bindings.get(name) != expected for name, expected in required_bindings.items()):
                return False
        for requirement in self._soft_interface_methods(interface_class):
            implementation = self._lookup_method(class_def, requirement.name)
            if implementation is None:
                return False
            if not self._signature_accepts_all_required_arities(implementation.params, requirement.params):
                return False
            if not self._soft_interface_method_signature_compatible(class_def, interface_class, interface_name, requirement, implementation):
                return False
        return True

    def _class_associated_bindings_for_soft_interface(
        self,
        class_def: ClassDef,
        associated_types: dict[str, str | None],
    ) -> dict[str, str]:
        bindings: dict[str, str] = {
            name: self._resolve_annotation(annotation) or annotation
            for name, annotation in associated_types.items()
            if annotation is not None
        }
        for current in reversed(self._class_mro(class_def)):
            if current.associated_types:
                bindings.update(
                    {
                        name: self._resolve_annotation(annotation) or annotation
                        for name, annotation in current.associated_types.items()
                        if annotation is not None
                    }
                )
        return bindings

    def _substitute_soft_interface_annotation(
        self,
        annotation: str | None,
        interface_class: ClassDef,
        class_def: ClassDef,
        interface_name: str | None = None,
    ) -> str | None:
        if annotation is None:
            return None
        bindings = self._class_associated_bindings_for_soft_interface(
            class_def,
            self._soft_interface_associated_types(interface_class),
        )
        if interface_name is not None:
            _, required_bindings = self._interface_constraint(interface_name)
            bindings.update(required_bindings)
            bindings.update(self._class_type_arg_bindings(interface_name, interface_class))
        result = annotation
        interface_refs = {interface_class.name, self._qualified_class_name(interface_class)}
        for name, value in sorted(bindings.items(), key=lambda item: len(item[0]), reverse=True):
            for interface_ref in sorted(interface_refs, key=len, reverse=True):
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
            if result == name:
                result = value
        if bindings:
            result = self._substitute_annotation(result, bindings) or result
        return result

    def _soft_interface_method_signature_compatible(
        self,
        class_def: ClassDef,
        interface_class: ClassDef,
        interface_name: str,
        requirement: FunctionDef,
        implementation: FunctionDef,
    ) -> bool:
        interface_self_types = {interface_class.name, self._qualified_class_name(interface_class), self._interface_constraint(interface_name)[0]}
        for index, (required_param, implemented_param) in enumerate(zip(requirement.params, implementation.params)):
            required_annotation = self._resolve_annotation(
                self._substitute_soft_interface_annotation(
                    required_param.annotation,
                    interface_class,
                    class_def,
                    interface_name,
                )
            )
            implemented_annotation = self._resolve_annotation(implemented_param.annotation)
            if required_annotation is None or implemented_annotation is None:
                continue
            if index == 0 and required_annotation in interface_self_types and self._class_name_matches(class_def, implemented_annotation):
                continue
            if not self._annotation_assignable_to(required_annotation, implemented_annotation):
                return False
        required_return = self._resolve_annotation(
            self._substitute_soft_interface_annotation(
                requirement.return_annotation,
                interface_class,
                class_def,
                interface_name,
            )
        )
        implemented_return = self._resolve_annotation(implementation.return_annotation)
        if required_return is not None and (implemented_return is None or not self._annotation_assignable_to(implemented_return, required_return)):
            return False
        required_effects = requirement.declared_effects or EffectSet.empty()
        implemented_effects = implementation.declared_effects
        if implemented_effects is None:
            implemented_effects = self._infer_method_effects(class_def, interface_name, implementation)
        return self._effect_subset(implemented_effects, required_effects)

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
                if self._interface_satisfies(implemented_name, interface_name, actual_module=current.module):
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
        interface_refs: set[str] = {base_name}
        for interface in self._interface_mro(base_name):
            interface_refs.add(interface.name)
            interface_refs.add(self._qualified_interface_name(interface))
        interface_names = sorted(interface_refs, key=len, reverse=True)
        for name, value in sorted(bindings.items(), key=lambda item: len(item[0]), reverse=True):
            for interface_ref in interface_names:
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
        return result

    def _validate_interface_implementations(self) -> None:
        for class_def in self._class_defs():
            for interface_name in class_def.implements:
                base_name, _ = self._interface_constraint(interface_name)
                interface = self._lookup_interface_by_name(base_name, module=class_def.module)
                if interface is None:
                    raise TypeFlowError(f"class '{class_def.name}' implements unknown interface '{interface_name}'")
                resolved_interface_name = self._qualified_interface_name(interface)
                self._validate_interface_constraint_keys(interface_name, module=class_def.module)
                associated_types = self._interface_associated_types(resolved_interface_name)
                if associated_types:
                    bindings = self._class_associated_bindings_for_interface(class_def, resolved_interface_name)
                    missing = [
                        name
                        for name, default in associated_types.items()
                        if default is None and name not in bindings
                    ]
                    if missing:
                        raise TypeFlowError(
                            f"class '{class_def.name}' is missing associated type binding(s) for interface '{base_name}': {', '.join(missing)}"
                        )
                for requirement in self._interface_methods(resolved_interface_name):
                    implementation = self._lookup_method(class_def, requirement.name)
                    if implementation is None:
                        raise TypeFlowError(
                            f"class '{class_def.name}' does not implement method '{requirement.name}' from interface '{interface_name}'"
                        )
                    if not self._signature_accepts_all_required_arities(implementation.params, requirement.params):
                        raise TypeFlowError(
                            f"class '{class_def.name}' method '{requirement.name}' has incompatible arity for interface '{interface_name}'"
                        )
                    self._validate_interface_method_signature(class_def, resolved_interface_name, requirement, implementation)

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
            interface_self_types = {
                name
                for interface in self._interface_mro(base_interface_name)
                for name in (interface.name, self._qualified_interface_name(interface))
            }
            if index == 0 and required_annotation in interface_self_types and self._class_name_matches(class_def, implemented_annotation):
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
            annotation = self._substitute_interface_method_annotation(param.annotation, interface_name, class_def)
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
        prepared = self._prepare_method_call(method, receiver, args, class_def=class_def)
        if prepared is None:
            return EffectSet.empty()
        specialized, narrowed_receiver, narrowed_args = prepared
        _ = self._solve_method_summary(class_def, specialized, narrowed_receiver, narrowed_args)
        call_args = [narrowed_receiver, *narrowed_args]
        summary = self._summaries.get(self._method_key(class_def, specialized, call_args))
        return summary.effects if summary is not None else EffectSet.empty()

    def _substitute_interface_method_annotation(
        self,
        annotation: str | None,
        interface_name: str,
        class_def: ClassDef,
    ) -> str | None:
        if annotation is None:
            return None
        base_name, _ = self._interface_constraint(interface_name)
        if self._lookup_interface_by_name(base_name, module=class_def.module) is not None:
            return self._substitute_associated_annotation(annotation, interface_name, class_def)
        soft_interface = self._lookup_soft_interface_class_by_name(base_name, module=class_def.module)
        if soft_interface is not None:
            return self._substitute_soft_interface_annotation(annotation, soft_interface, class_def, interface_name)
        return annotation

    def _is_heap_annotation(self, annotation: str) -> bool:
        try:
            typ = self._resolve_import_alias_type(self.type_resolver.resolve(annotation, module=self.current_module))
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
        if not actual.deletes_params <= allowed.deletes_params:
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
        required = sum(1 for param in params if not param.is_args and not param.is_kwargs and param.default is None)
        if any(param.is_args for param in params):
            return required, 1_000_000
        positional = sum(1 for param in params if not param.is_kwargs)
        return required, positional

    def _register_function(self, name: str, function: FunctionDef) -> None:
        self.functions.setdefault(name, []).append(function)

    def _function_key(self, function: FunctionDef, args: list[AbstractValue]) -> FunctionKey:
        return FunctionKey(
            name=function.name,
            arg_storage_types=tuple(arg.type_set.to_storage_type() for arg in args),
            module=function.module,
            param_signature=tuple(self._param_signature_item(param) for param in function.params),
            arg_static_values=self._arg_static_signature(function, args),
        )

    def _param_signature_item(self, param: FunctionParam) -> str | None:
        if not param.is_args and not param.is_kwargs:
            return param.annotation
        prefix = "*" if param.is_args else "**"
        return f"{prefix}{param.name}:{param.annotation or ''}"

    def _arg_static_signature(self, function: FunctionDef, args: list[AbstractValue]) -> tuple[str, ...]:
        return tuple(
            self._static_const_signature(arg.const_value)
            if self._preserve_param_const(param, arg)
            else ""
            for param, arg in zip(function.params, args, strict=False)
        )

    def _preserve_param_const(self, param: FunctionParam, arg: AbstractValue) -> bool:
        if arg.const_value is UNKNOWN_CONST or param.annotation is None:
            return False
        if param.is_args or param.is_kwargs:
            return isinstance(arg.const_value, tuple)
        try:
            pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param.annotation, module=self.current_module))
        except (TypeFlowError, ValueError):
            return False
        if pattern == parse_type("slice") and isinstance(arg.const_value, SliceExpr):
            return True
        if self._is_static_scalar_param_const(arg.const_value):
            narrowed = self._narrow_type_set_to_annotation(arg.type_set, str(pattern))
            if self._static_callable_const_depth and pattern.kind == TypeKind.PRIMITIVE and not narrowed.is_bottom and narrowed == arg.type_set:
                return True
            if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} and not narrowed.is_bottom and narrowed == arg.type_set:
                return True
        return pattern.kind == TypeKind.CREF and bool(pattern.args)

    def _is_static_scalar_param_const(self, value: object) -> bool:
        if isinstance(value, bool):
            return True
        if isinstance(value, int) and not isinstance(value, bool):
            return True
        return isinstance(value, (float, str)) or value is None

    def _param_const_value(
        self,
        param: FunctionParam,
        param_annotation: str | None,
        arg: AbstractValue,
    ) -> object:
        if self._preserve_param_const(param, arg):
            return arg.const_value
        if param_annotation is None:
            return UNKNOWN_CONST
        try:
            pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param_annotation, module=self.current_module))
        except (TypeFlowError, ValueError):
            return UNKNOWN_CONST
        return self._static_array_slot_const_for_param(pattern)

    def _static_array_slot_const_for_param(self, pattern: TypeKey) -> object:
        target = pattern
        if pattern.kind == TypeKind.CREF and pattern.args:
            target = pattern.args[0]
        if target.kind != TypeKind.ARRAY or len(target.args) != 1:
            return UNKNOWN_CONST
        try:
            size = int(target.name) if target.name is not None else None
        except ValueError:
            return UNKNOWN_CONST
        if size is None or size < 0 or size > self.max_static_iter_entries:
            return UNKNOWN_CONST
        element_type = target.args[0]
        element_set = TypeSet.from_iterable(type_members_from_storage_type(element_type))
        return tuple(
            AbstractValue.from_type_set(
                element_set,
                storage_type=str(element_type),
                origin="array parameter slot",
            )
            for _ in range(size)
        )

    def _is_param_ref_boundary(self, annotation: str | None, arg: AbstractValue) -> bool:
        if annotation is not None:
            try:
                pattern = parse_type(annotation)
            except ValueError:
                pattern = None
            if pattern is not None and pattern.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}:
                return True
        if arg.type_set.is_top:
            return False
        return any(member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF} for member in arg.type_set.members)

    def _static_const_signature(self, value: object) -> str:
        if value is UNKNOWN_CONST:
            return ""
        if isinstance(value, AbstractValue):
            return f"{value.type_set.to_storage_type()}:{self._static_const_signature(value.const_value)}"
        if isinstance(value, tuple):
            return "(" + ",".join(self._static_const_signature(item) for item in value) + ")"
        return repr(value)

    def _record_generic_specialization(
        self,
        function: FunctionDef,
        specialized: FunctionDef,
        args: list[AbstractValue],
        *,
        owner_name: str | None = None,
    ) -> None:
        if not function.type_params:
            return
        display_name = owner_name or function.name
        owner_key = (
            function.module,
            display_name,
            function.type_params,
            tuple(self._param_signature_item(param) for param in function.params),
            function.return_annotation,
        )
        specialization_key = (
            tuple(arg.type_set.to_storage_type() for arg in args),
            tuple(param.annotation for param in specialized.params),
            specialized.return_annotation,
        )
        seen = self._generic_specializations.setdefault(owner_key, set())
        if specialization_key in seen:
            return
        if len(seen) >= self.max_generic_specializations:
            raise TypeFlowError(
                f"generic specialization limit exceeded for '{display_name}' "
                f"(limit {self.max_generic_specializations})"
            )
        seen.add(specialization_key)

    def _narrow_or_bind_args_for_params(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr | None, ...] | None,
        env: TypeEnv | None,
    ) -> list[AbstractValue] | None:
        if arg_exprs is None or env is None:
            return self._narrow_args_for_params(function, args)
        if len(args) != len(arg_exprs):
            return None
        prepared: list[AbstractValue] = []
        for param, arg, arg_expr in zip(function.params, args, arg_exprs, strict=True):
            if arg_expr is not None:
                bound = self._autobind_cref_param_arg(function, param, arg, arg_expr, env)
                if bound is not None:
                    prepared.append(bound)
                    continue
            prepared.append(arg)
        return self._narrow_args_for_params(function, prepared)

    def _autobind_cref_param_arg(
        self,
        function: FunctionDef,
        param: FunctionParam,
        arg: AbstractValue,
        arg_expr: Expr,
        env: TypeEnv,
    ) -> AbstractValue | None:
        if param.annotation is None or arg.type_set.is_top:
            return None
        if not self._narrow_type_set_to_annotation(arg.type_set, param.annotation).is_bottom:
            return None
        target_type = self._cref_param_target_annotation(function, param.annotation)
        if target_type is _NOT_CREF_PARAM:
            return None
        if not self._is_potential_lvalue_expr(arg_expr):
            return None
        try:
            bound = self._infer_ref_of(
                RefOf(arg_expr, kind="cref", target_type=None if target_type is None else str(target_type)),
                env,
            )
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

    def _cref_param_target_annotation(self, function: FunctionDef, annotation: str) -> object:
        try:
            pattern = self._resolve_import_alias_type(self.type_resolver.resolve(annotation, module=self.current_module))
        except (TypeFlowError, ValueError):
            return _NOT_CREF_PARAM
        if pattern.kind != TypeKind.CREF or not pattern.args:
            return _NOT_CREF_PARAM
        type_params = set(function.type_params)
        if type_params and self._type_contains_generic(pattern.args[0], type_params):
            return None
        return pattern.args[0]

    def _is_potential_lvalue_expr(self, expr: Expr) -> bool:
        if isinstance(expr, Name):
            return True
        if isinstance(expr, FieldAccess):
            return isinstance(expr.receiver, Name)
        if isinstance(expr, IndexAccess):
            return isinstance(expr.receiver, Name)
        return False

    def _narrow_args_for_params(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        allow_owned_to_ref: bool = False,
    ) -> list[AbstractValue] | None:
        if len(args) != len(function.params):
            return None
        type_params = set(function.type_params)
        generic_bindings: dict[str, TypeSet] = {}
        narrowed: list[AbstractValue] = []
        for param, arg in zip(function.params, args, strict=True):
            param_annotation = self._effective_param_annotation(param, arg)
            if param_annotation is None or arg.type_set.is_top:
                narrowed.append(arg)
                continue
            if type_params and self._annotation_contains_generic(param_annotation, type_params):
                pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param_annotation, module=self.current_module))
                if not self._bind_generic_annotation(pattern, arg.type_set, type_params, generic_bindings):
                    return None
                narrowed.append(arg)
                continue
            narrowed_set = self._narrow_type_set_to_annotation(arg.type_set, param_annotation)
            if narrowed_set.is_bottom:
                ref_upcast = self._coerce_ref_param_upcast(arg, param_annotation)
                if ref_upcast is not None:
                    narrowed.append(ref_upcast)
                    continue
                numeric = self._coerce_numeric_value_to_declared_primitive(
                    self._annotation_members(param_annotation),
                    arg,
                )
                if numeric is not None:
                    narrowed.append(numeric)
                    continue
                empty_dict = self._coerce_empty_unknown_dict_to_declared_storage(param_annotation, arg)
                if empty_dict is not None:
                    narrowed.append(empty_dict)
                    continue
                if allow_owned_to_ref and self._value_assignable_to_storage(arg, param_annotation):
                    narrowed.append(self._coerce_value_for_declared_storage(param_annotation, arg))
                    continue
                return None
            type_object_coercion = self._coerce_type_object_to_declared_storage(param_annotation, arg)
            if type_object_coercion is not None:
                narrowed.append(type_object_coercion)
                continue
            narrowed.append(arg.with_type_set(narrowed_set, origin=f"overload {function.name}"))
        for generic_name, bound in function.type_param_bounds.items():
            binding = generic_bindings.get(generic_name)
            if binding is not None and not self._type_set_assignable_to(binding, bound):
                return None
        return narrowed

    def _effective_param_annotation(self, param: FunctionParam, arg: AbstractValue) -> str | None:
        if param.annotation is None:
            return None
        if param.is_args:
            try:
                pattern = parse_type(param.annotation)
            except ValueError:
                pattern = None
            if pattern is not None and pattern.kind == TypeKind.TUPLE:
                return param.annotation
            entries = arg.const_value if isinstance(arg.const_value, tuple) else ()
            return "tuple[" + ", ".join(param.annotation for _ in entries) + "]"
        if param.is_kwargs:
            try:
                pattern = parse_type(param.annotation)
            except ValueError:
                pattern = None
            if pattern is not None and pattern.kind == TypeKind.DICT:
                return param.annotation
            return f"dict[str, {param.annotation}]"
        return param.annotation

    def _coerce_empty_unknown_dict_to_declared_storage(
        self,
        annotation: str,
        arg: AbstractValue,
    ) -> AbstractValue | None:
        if arg.const_value != ():
            return None
        if arg.type_set.is_top or arg.type_set.is_bottom or len(arg.type_set.members) != 1:
            return None
        actual = next(iter(arg.type_set.members))
        if actual.kind != TypeKind.DICT or len(actual.args) != 2:
            return None
        if actual.args != (parse_type("unknown"), parse_type("unknown")):
            return None
        try:
            target = self._resolve_import_alias_type(self.type_resolver.resolve(annotation, module=self.current_module))
        except (TypeFlowError, ValueError):
            return None
        if target.kind != TypeKind.DICT or len(target.args) != 2:
            return None
        self._check_hashable_type(target.args[0], "dict key")
        return replace(
            AbstractValue.from_type_set(
                TypeSet.of(target),
                storage_type=str(target),
                object_ids=arg.object_ids,
                ref_targets=arg.ref_targets,
                borrow_targets=arg.borrow_targets,
                lvalue_targets=arg.lvalue_targets,
                local_ref_targets=arg.local_ref_targets,
                param_ref_targets=arg.param_ref_targets,
                callable_ids=arg.callable_ids,
                origin="empty dict context",
            ),
            const_value=(),
        )

    def _coerce_ref_param_upcast(self, arg: AbstractValue, expected: str) -> AbstractValue | None:
        expected_members = self._annotation_members(expected)
        if len(expected_members) != 1:
            return None
        expected_type = expected_members[0]
        if expected_type.kind not in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} or not expected_type.args:
            return None
        if arg.type_set.is_top or arg.type_set.is_bottom:
            return None
        if not all(self._ref_type_param_upcastable(member, expected_type) for member in arg.type_set.members):
            return None
        coerced = AbstractValue.from_type_set(
            TypeSet.of(expected_type),
            storage_type=expected,
            object_ids=arg.object_ids,
            ref_targets=arg.ref_targets,
            borrow_targets=arg.borrow_targets,
            lvalue_targets=arg.lvalue_targets,
            local_ref_targets=arg.local_ref_targets,
            param_ref_targets=arg.param_ref_targets,
            callable_ids=arg.callable_ids,
            origin=f"ref param upcast {expected}",
        )
        return replace(coerced, const_value=arg.const_value)

    def _ref_type_param_upcastable(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        if actual_type.kind != expected_type.kind or not actual_type.args or not expected_type.args:
            return False
        actual_inner = actual_type.args[0]
        expected_inner = expected_type.args[0]
        return self._type_assignable_to(actual_inner, expected_inner)

    def _specialize_function(self, function: FunctionDef, args: list[AbstractValue]) -> FunctionDef:
        if not function.type_params:
            return function
        type_params = set(function.type_params)
        bindings: dict[str, TypeSet] = {}
        for param, arg in zip(function.params, args, strict=True):
            param_annotation = self._effective_param_annotation(param, arg)
            if param_annotation is None:
                continue
            pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param_annotation, module=self.current_module))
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
        body = tuple(self._substitute_ir_type_annotations(stmt, storage_bindings) for stmt in function.body)
        return replace(
            function,
            params=params,
            body=body,
            return_annotation=return_annotation,
            type_params=(),
            generic_bindings=storage_bindings,
        )

    def _substitute_ir_type_annotations(self, value: object, bindings: dict[str, str]) -> object:
        type_fields = {
            "annotation",
            "binding_annotation",
            "class_name",
            "element_type",
            "return_annotation",
            "target_type",
            "type_name",
            "variant_type",
        }
        if isinstance(value, str):
            return value
        if isinstance(value, tuple):
            return tuple(self._substitute_ir_type_annotations(item, bindings) for item in value)
        if isinstance(value, list):
            return [self._substitute_ir_type_annotations(item, bindings) for item in value]
        if not is_dataclass(value):
            return value
        updates: dict[str, object] = {}
        for item in dataclass_fields(value):
            current = getattr(value, item.name)
            if item.name in type_fields and isinstance(current, str):
                updates[item.name] = self._substitute_annotation(current, bindings) or current
            else:
                updated = self._substitute_ir_type_annotations(current, bindings)
                if updated is not current:
                    updates[item.name] = updated
        return replace(value, **updates) if updates else value

    def _annotation_contains_generic(self, annotation: str, type_params: set[str]) -> bool:
        return self._type_contains_generic(
            self._resolve_import_alias_type(self.type_resolver.resolve(annotation, module=self.current_module)),
            type_params,
        )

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
            if not self._bind_generic_member(pattern, actual_member, type_params, bindings, invariant_context=False):
                return False
        return True

    def _bind_generic_member(
        self,
        pattern: TypeKey,
        actual: TypeKey,
        type_params: set[str],
        bindings: dict[str, TypeSet],
        *,
        invariant_context: bool,
    ) -> bool:
        generic_name = self._generic_name_for_type(pattern, type_params)
        if generic_name is not None:
            value = TypeSet.of(actual)
            if invariant_context and generic_name in bindings and bindings[generic_name] != value:
                return False
            bindings[generic_name] = (
                bindings[generic_name].join(value, max_members=self.max_variant_members)
                if generic_name in bindings
                else value
            )
            return True
        if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for option in pattern.args:
                trial = dict(bindings)
                if self._bind_generic_member(option, actual, type_params, trial, invariant_context=invariant_context):
                    bindings.update(trial)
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
                if not self._bind_generic_member(
                    pattern_arg,
                    actual_arg,
                    type_params,
                    bindings,
                    invariant_context=nested_invariant,
                ):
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
        return str(
            self._substitute_type_key(
                self._resolve_import_alias_type(self.type_resolver.resolve(annotation, module=self.current_module)),
                bindings,
            )
        )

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
        self._check_storage_hashability(expected)
        if actual.type_set.is_top:
            return
        if self._empty_container_assignable_to(actual, expected):
            return
        if self._coerce_numeric_value_to_declared_primitive(self._annotation_members(expected), actual) is not None:
            return
        if self._owned_value_assignable_to_ref(expected, actual):
            return
        if self._coerce_ref_like_storage_upcast(actual, expected) is not None:
            return
        if self._callable_value_assignable_to_expected(actual, expected):
            return
        if not self._type_set_assignable_to(actual.type_set, expected, allow_storage_container_variance=True):
            raise TypeFlowError(
                f"cannot assign {actual.type_set.to_storage_type()} to {expected}"
            )

    def _value_assignable_to_storage(self, actual: AbstractValue, expected: str) -> bool:
        if actual.type_set.is_top:
            return True
        if self._empty_container_assignable_to(actual, expected):
            return True
        if self._coerce_numeric_value_to_declared_primitive(self._annotation_members(expected), actual) is not None:
            return True
        if self._owned_value_assignable_to_ref(expected, actual):
            return True
        if self._coerce_ref_like_storage_upcast(actual, expected) is not None:
            return True
        if self._callable_value_assignable_to_expected(actual, expected):
            return True
        return self._type_set_assignable_to(actual.type_set, expected)

    def _iterable_value_assignable_to_storage(self, actual: AbstractValue, expected_element: str) -> bool:
        entries = self._static_iterable_entries(actual)
        if entries is not None:
            return all(self._value_assignable_to_storage(entry, expected_element) for entry in entries)
        if self._empty_container_assignable_to(actual, f"list[{expected_element}]"):
            return True
        return self._type_set_assignable_to(self._iter_element_type_set(actual), expected_element)

    def _coerce_value_for_declared_storage(self, expected: str, actual: AbstractValue) -> AbstractValue:
        if self._empty_container_assignable_to(actual, expected):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(expected)),
                storage_type=expected,
                object_ids=actual.object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        expected_members = self._annotation_members(expected)
        primitive = self._coerce_numeric_value_to_declared_primitive(expected_members, actual)
        if primitive is not None:
            return primitive
        type_object = self._coerce_type_object_to_declared_storage(expected, actual)
        if type_object is not None:
            return type_object
        ilist = self._coerce_ilist_list_storage(expected, actual)
        if ilist is not None:
            return ilist
        ref_upcast = self._coerce_ref_like_storage_upcast(actual, expected)
        if ref_upcast is not None:
            return ref_upcast
        if self._owned_value_assignable_to_ref(expected, actual):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(expected_members),
                storage_type=expected,
                object_ids=actual.object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        if self._callable_value_assignable_to_expected(actual, expected):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(expected_members),
                storage_type=expected,
                object_ids=actual.object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared callable storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        if not expected_members or not all(member.kind == TypeKind.VREF for member in expected_members):
            if len(expected_members) == 1 and expected_members[0].kind == TypeKind.UREF and not expected_members[0].args:
                return AbstractValue.from_type_set(
                    TypeSet.of("uref"),
                    storage_type="uref",
                    ref_targets=actual.ref_targets,
                    borrow_targets=actual.borrow_targets,
                    lvalue_targets=actual.lvalue_targets,
                    local_ref_targets=actual.local_ref_targets,
                    param_ref_targets=actual.param_ref_targets,
                    origin="declared storage uref",
            )
            return actual
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(expected_members),
            storage_type=expected,
            object_ids=actual.object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"declared storage {expected}",
        )

    def _coerce_ref_like_storage_upcast(self, actual: AbstractValue, expected: str) -> AbstractValue | None:
        expected_members = self._annotation_members(expected)
        if len(expected_members) != 1:
            return None
        expected_type = expected_members[0]
        if expected_type.kind not in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} or not expected_type.args:
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if not all(self._ref_type_storage_upcastable(member, expected_type) for member in actual.type_set.members):
            return None
        coerced = AbstractValue.from_type_set(
            TypeSet.of(expected_type),
            storage_type=expected,
            object_ids=actual.object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"ref storage upcast {expected}",
        )
        return replace(coerced, const_value=actual.const_value)

    def _coerce_ilist_list_storage(self, expected: str, actual: AbstractValue) -> AbstractValue | None:
        expected_members = self._annotation_members(expected)
        if len(expected_members) != 1:
            return None
        expected_type = expected_members[0]
        if expected_type.kind not in {TypeKind.LIST, TypeKind.ILIST} or not expected_type.args:
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if not all(
            member.kind in {TypeKind.LIST, TypeKind.ILIST}
            and member.args
            and self._type_assignable_to(member.args[0], expected_type.args[0])
            and self._type_assignable_to(expected_type.args[0], member.args[0])
            for member in actual.type_set.members
        ):
            return None
        coerced = AbstractValue.from_type_set(
            TypeSet.of(expected_type),
            storage_type=expected,
            object_ids=actual.object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"declared storage {expected}",
        )
        return replace(coerced, const_value=actual.const_value)

    def _ref_type_storage_upcastable(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        if actual_type.kind != expected_type.kind or not actual_type.args or not expected_type.args:
            return False
        actual_inner = actual_type.args[0]
        expected_inner = expected_type.args[0]
        if actual_inner.kind != TypeKind.CLASS or expected_inner.kind != TypeKind.CLASS:
            return False
        class_def = self._lookup_class_by_name(str(actual_inner))
        if class_def is None:
            return False
        mro = self._class_mro(class_def)
        for index, base in enumerate(mro):
            if index > 1 and self._class_name_matches(base, str(expected_inner)):
                return True
        return False

    def _coerce_type_object_to_declared_storage(self, expected: str, actual: AbstractValue) -> AbstractValue | None:
        expected_members = self._annotation_members(expected)
        if not expected_members or any(member.kind != TypeKind.TYPE_OBJECT for member in expected_members):
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if any(member.kind != TypeKind.TYPE_OBJECT for member in actual.type_set.members):
            return None
        if not self._type_set_assignable_to(actual.type_set, expected):
            return None
        if not self._type_object_storage_coercion_preserves_witness(actual.type_set, expected_members):
            return None
        const_value = actual.const_value
        coerced_type_set = actual.type_set
        if len(expected_members) == 1:
            coerced_type_set = TypeSet.of(expected_members[0])
            if expected_members[0].args:
                const_value = str(expected_members[0].args[0])
        coerced = AbstractValue.from_type_set(
            coerced_type_set,
            storage_type=expected,
            object_ids=actual.object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"declared type-object storage {expected}",
        )
        return replace(coerced, const_value=const_value)

    def _type_object_storage_coercion_preserves_witness(
        self,
        actual: TypeSet,
        expected_members: tuple[TypeKey, ...],
    ) -> bool:
        if actual.is_top or actual.is_bottom:
            return False
        for actual_member in actual.members:
            if actual_member.kind != TypeKind.TYPE_OBJECT or not actual_member.args:
                return False
            actual_target = actual_member.args[0]
            if not any(
                expected.kind == TypeKind.TYPE_OBJECT
                and expected.args
                and self._type_object_targets_share_class_identity(actual_target, expected.args[0])
                for expected in expected_members
            ):
                return False
        return True

    def _type_object_targets_share_class_identity(self, actual_target: TypeKey, expected_target: TypeKey) -> bool:
        if actual_target.kind != TypeKind.CLASS or expected_target.kind != TypeKind.CLASS:
            return False
        return self._lookup_class_by_name(str(actual_target)) is self._lookup_class_by_name(str(expected_target))

    def _callable_value_assignable_to_expected(self, actual: AbstractValue, expected: str) -> bool:
        if not actual.callable_ids:
            return False
        expected_members = self._annotation_members(expected)
        if not expected_members or any(member.kind != TypeKind.CALLABLE or not member.args for member in expected_members):
            return False
        for callable_id in actual.callable_ids:
            if not any(self._callable_id_assignable_to_type(callable_id, member) for member in expected_members):
                return False
        return True

    def _callable_id_assignable_to_type(self, callable_id: str, expected_type: TypeKey) -> bool:
        function_info = self._lambda_defs.get(callable_id)
        if function_info is None or expected_type.kind != TypeKind.CALLABLE or not expected_type.args:
            return False
        function, captured_env = function_info
        param_types = expected_type.args[:-1]
        return_type = expected_type.args[-1]
        if len(function.params) != len(param_types):
            return False
        args = [self._abstract_value_for_callable_param_type(param_type) for param_type in param_types]
        try:
            result = self._infer_callable_candidate(
                function,
                captured_env,
                args,
                None,
                None,
                materialization_site=f"callable-check:{callable_id}:{expected_type}",
            )
        except TypeFlowError:
            return False
        return self._type_set_assignable_to(result.type_set, str(return_type))

    def _abstract_value_for_callable_param_type(self, param_type: TypeKey) -> AbstractValue:
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(param_type)),
            storage_type=str(param_type),
            origin=f"callable param {param_type}",
        )

    def _owned_value_assignable_to_ref(self, expected: str, actual: AbstractValue) -> bool:
        expected_members = self._annotation_members(expected)
        if len(expected_members) != 1:
            return False
        expected_type = expected_members[0]
        if expected_type.kind not in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} or not expected_type.args:
            return False
        if actual.type_set.is_top:
            return True
        if actual.type_set.is_bottom:
            return False
        inner_storage = str(expected_type.args[0])
        return self._type_set_assignable_to(actual.type_set, inner_storage)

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
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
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
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                callable_ids=actual.callable_ids,
            )
        return None

    def _coerce_numeric_value_to_declared_primitive(
        self,
        expected_members: tuple[TypeKey, ...],
        actual: AbstractValue,
    ) -> AbstractValue | None:
        if len(expected_members) != 1:
            return None
        expected = expected_members[0]
        if expected.kind != TypeKind.PRIMITIVE or not self._primitive_is_numeric(expected):
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if not all(member.kind == TypeKind.PRIMITIVE and self._primitive_is_numeric(member) for member in actual.type_set.members):
            return None
        literal = self._coerce_numeric_literal_to_declared_primitive(expected_members, actual)
        if literal is not None:
            return literal
        const_value = UNKNOWN_CONST
        if actual.const_value is not UNKNOWN_CONST and actual.type_set.is_singleton and actual.type_set.singleton == expected:
            const_value = actual.const_value
        coerced = AbstractValue.of_type(
            str(expected),
            const_value=const_value,
            origin=f"declared numeric storage {expected}",
        )
        return replace(
            coerced,
            object_ids=actual.object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
        )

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
        if actual_type.kind == TypeKind.LIST and expected_members and all(member.kind == TypeKind.ILIST for member in expected_members):
            return True
        return bool(expected_members) and all(member.kind == actual_type.kind for member in expected_members)

    def _type_set_assignable_to(
        self,
        actual: TypeSet,
        expected: str,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        if actual.is_bottom:
            return True
        if actual.is_top:
            return True
        expected_storage = parse_type(self._resolve_annotation_storage(expected))
        for actual_type in actual.members:
            if self._type_assignable_to(
                actual_type,
                expected_storage,
                allow_storage_container_variance=allow_storage_container_variance,
            ):
                continue
            if self._type_assignable_to_any(
                actual_type,
                self._annotation_members(expected),
                allow_storage_container_variance=allow_storage_container_variance,
            ):
                continue
            return False
        return True

    def _type_sets_may_overlap(self, left: TypeSet, right: TypeSet) -> bool:
        if left.is_bottom or right.is_bottom:
            return False
        if left.is_top or right.is_top:
            return True
        return any(
            self._type_equivalent_for_overlap(left_type, right_type)
            for left_type in left.members
            for right_type in right.members
        )

    def _type_equivalent_for_overlap(self, left_type: TypeKey, right_type: TypeKey) -> bool:
        if left_type == right_type:
            return True
        if self._types_have_equivalent_class_identity(left_type, right_type):
            return True
        if self._type_assignable_to(left_type, right_type):
            return True
        if self._type_assignable_to(right_type, left_type):
            return True
        return False

    def _annotation_assignable_to(self, actual: str, expected: str) -> bool:
        return self._type_set_assignable_to(TypeSet.from_iterable(self._annotation_members(actual)), expected)

    def _type_assignable_to_any(
        self,
        actual_type: TypeKey,
        expected_members: tuple[TypeKey, ...],
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        return any(
            self._type_assignable_to(
                actual_type,
                expected,
                allow_storage_container_variance=allow_storage_container_variance,
            )
            for expected in expected_members
        )

    def _type_assignable_to(
        self,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        if actual_type == expected_type:
            return True
        if (
            actual_type.kind in {TypeKind.LIST, TypeKind.ILIST}
            and expected_type.kind in {TypeKind.LIST, TypeKind.ILIST}
            and actual_type.kind != expected_type.kind
            and actual_type.args
            and len(actual_type.args) == len(expected_type.args)
        ):
            return self._type_args_equivalent_for_invariant_storage(actual_type.args, expected_type.args)
        if self._types_have_equivalent_class_identity(actual_type, expected_type):
            return True
        if str(expected_type) == "ExceptionRecord" and self._class_is_subclass(str(actual_type), "BaseException"):
            return True
        if actual_type == parse_type("NoneType") and expected_type.kind in {TypeKind.REF, TypeKind.VREF, TypeKind.UREF}:
            return True
        if expected_type.kind == TypeKind.UREF and not expected_type.args:
            return actual_type.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
        if expected_type.kind == TypeKind.UNION_CONSTRAINT:
            if actual_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                return all(
                    self._type_assignable_to(
                        member,
                        expected_type,
                        allow_storage_container_variance=allow_storage_container_variance,
                    )
                    for member in actual_type.args
                )
            return self._type_assignable_to_any(
                actual_type,
                expected_type.args,
                allow_storage_container_variance=allow_storage_container_variance,
            )
        if expected_type.kind == TypeKind.VARIANT:
            if actual_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                return all(
                    self._type_assignable_to(
                        member,
                        expected_type,
                        allow_storage_container_variance=allow_storage_container_variance,
                    )
                    for member in actual_type.args
                )
            return self._type_assignable_to_any(
                actual_type,
                expected_type.args,
                allow_storage_container_variance=allow_storage_container_variance,
            )
        if actual_type.kind == TypeKind.TYPE_OBJECT and expected_type.kind == TypeKind.TYPE_OBJECT:
            return self._type_object_assignable_to(actual_type, expected_type)
        if actual_type.kind == TypeKind.ARRAY and expected_type.kind == TypeKind.ARRAY and expected_type.name not in {None, "..."} and actual_type.name != expected_type.name:
            return False
        if actual_type.kind == TypeKind.CALLABLE and expected_type.kind == TypeKind.CALLABLE:
            return self._callable_assignable_to(actual_type, expected_type)
        if actual_type.kind == expected_type.kind and actual_type.args and len(actual_type.args) == len(expected_type.args):
            return self._generic_type_args_assignable(
                actual_type,
                expected_type,
                allow_storage_container_variance=allow_storage_container_variance,
            )
        expected_name = str(expected_type)
        expected_class = self._lookup_class_by_name(expected_name)
        if expected_class is not None:
            if self._class_is_subclass(str(actual_type), expected_name):
                return True
            actual_class = self._lookup_class_by_name(str(actual_type))
            if (
                actual_class is not None
                and self._is_soft_interface_class(expected_class)
                and self._class_satisfies_soft_interface(actual_class, expected_class, expected_name, {})
            ):
                return True
        interface_name, _ = self._interface_constraint(expected_name)
        if self._lookup_interface_by_name(interface_name) is not None:
            self._validate_interface_constraint_keys(expected_name)
            class_def = self._lookup_class_by_name(str(actual_type))
            if class_def is not None and self._class_satisfies_interface(class_def, expected_name):
                return True
            return str(actual_type) == expected_name
        return False

    def _type_object_assignable_to(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        if not actual_type.args or not expected_type.args:
            return False
        actual_target = actual_type.args[0]
        expected_target = expected_type.args[0]
        if self._type_assignable_to(actual_target, expected_target):
            return True
        if self._types_have_equivalent_class_identity(actual_target, expected_target):
            return True
        if (
            actual_target.kind == TypeKind.CLASS
            and expected_target.kind == TypeKind.CLASS
            and self._lookup_class_by_name(str(actual_target)) is self._lookup_class_by_name(str(expected_target))
        ):
            return True
        expected_name = str(expected_target)
        if expected_target.kind == TypeKind.CLASS and self._lookup_class_by_name(expected_name) is not None:
            return self._type_assignable_to(actual_target, expected_target)
        interface_name, _ = self._interface_constraint(expected_name)
        if self._lookup_interface_by_name(interface_name) is not None:
            class_def = self._lookup_class_by_name(str(actual_target))
            if class_def is not None and self._class_satisfies_interface(class_def, expected_name):
                return True
            return str(actual_target) == expected_name
        return False

    def _type_identity_key(self, typ: TypeKey) -> str:
        if typ.kind == TypeKind.TYPE_OBJECT and typ.args:
            return f"type[{self._type_identity_key(typ.args[0])}]"
        if typ.kind == TypeKind.CLASS and typ.name is not None:
            return self._canonical_class_identity_name(typ.name)
        if not typ.args:
            return str(typ)
        return f"{typ.kind.value}[{', '.join(self._type_identity_key(arg) for arg in typ.args)}]"

    def _canonical_class_identity_name(self, name: str) -> str:
        if "[" not in name or not name.endswith("]"):
            return name
        base, raw_args = name.split("[", 1)
        args = raw_args[:-1]
        parts = [
            part.strip()
            .replace("[", "__")
            .replace("]", "")
            .replace(", ", "__")
            .replace(",", "__")
            .replace(".", "__")
            for part in args.split(",")
        ]
        return "__".join((base, *parts))

    def _types_have_equivalent_class_identity(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        identity_kinds = {TypeKind.CLASS, TypeKind.TYPE_OBJECT}
        if actual_type.kind not in identity_kinds or expected_type.kind not in identity_kinds:
            return False
        if actual_type.kind == TypeKind.TYPE_OBJECT and expected_type.kind == TypeKind.TYPE_OBJECT:
            if actual_type.args and expected_type.args:
                return self._types_have_equivalent_class_identity(actual_type.args[0], expected_type.args[0])
            return False
        if actual_type.kind == TypeKind.CLASS and expected_type.kind == TypeKind.CLASS:
            actual_class = self._lookup_class_by_name(str(actual_type))
            expected_class = self._lookup_class_by_name(str(expected_type))
            if actual_class is not None and actual_class is expected_class:
                return True
        return self._type_identity_key(actual_type) == self._type_identity_key(expected_type)

    def _validate_interface_constraint_keys(self, interface_ref: str, module: str | None = None) -> None:
        interface_name, bindings = self._interface_constraint(interface_ref)
        interface = self._lookup_interface_by_name(interface_name, module=module)
        if interface is None or not bindings:
            return
        allowed = set(self._interface_associated_types(self._qualified_interface_name(interface)))
        unknown = sorted(name for name in bindings if name not in allowed)
        if unknown:
            raise TypeFlowError(
                f"interface '{interface_name}' has no associated type binding(s): {', '.join(unknown)}"
            )

    def _generic_type_args_assignable(
        self,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        invariant_kinds = {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.REF,
            TypeKind.UREF,
        }
        storage_checked_container_kinds = {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.ARRAY,
        }
        if allow_storage_container_variance and actual_type.kind in storage_checked_container_kinds and any(
            self._type_contains_storage_sum(expected_arg) for expected_arg in expected_type.args
        ):
            return all(
                self._type_assignable_to(
                    actual_arg,
                    expected_arg,
                    allow_storage_container_variance=allow_storage_container_variance,
                )
                for actual_arg, expected_arg in zip(actual_type.args, expected_type.args, strict=True)
            )
        if actual_type.kind in invariant_kinds:
            return self._type_args_equivalent_for_invariant_storage(actual_type.args, expected_type.args)
        return all(
            self._type_assignable_to(
                actual_arg,
                expected_arg,
                allow_storage_container_variance=allow_storage_container_variance,
            )
            for actual_arg, expected_arg in zip(actual_type.args, expected_type.args, strict=True)
        )

    def _type_args_equivalent_for_invariant_storage(
        self,
        actual_args: tuple[TypeKey, ...],
        expected_args: tuple[TypeKey, ...],
    ) -> bool:
        return len(actual_args) == len(expected_args) and all(
            self._type_equivalent_for_invariant_storage(actual_arg, expected_arg)
            for actual_arg, expected_arg in zip(actual_args, expected_args, strict=True)
        )

    def _type_equivalent_for_invariant_storage(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        if actual_type == expected_type:
            return True
        if self._types_have_equivalent_class_identity(actual_type, expected_type):
            return True
        if (
            actual_type.kind == expected_type.kind
            and actual_type.args
            and len(actual_type.args) == len(expected_type.args)
        ):
            return self._type_args_equivalent_for_invariant_storage(actual_type.args, expected_type.args)
        return False

    def _type_contains_storage_sum(self, typ: TypeKey) -> bool:
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            return True
        return any(self._type_contains_storage_sum(arg) for arg in typ.args)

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
        expected_storage = parse_type(self._resolve_annotation_storage(expected))
        kept = [
            member
            for member in actual.members
            if self._type_assignable_to(member, expected_storage)
            or self._type_assignable_to_any(member, self._annotation_members(expected))
        ]
        return TypeSet.from_iterable(kept)

    def _expand_target_type_set(self, target: TypeSet) -> TypeSet:
        if target.is_top or target.is_bottom:
            return target
        expanded = target
        for member in target.members:
            interface_name, _ = self._interface_constraint(str(member))
            interface = self._lookup_interface_by_name(interface_name)
            if interface is not None:
                implementors = [
                    class_def.name
                    for class_def in self._class_defs()
                    if self._class_implements(class_def, str(member))
                ]
                expanded = expanded.join(TypeSet.from_iterable(implementors), max_members=self.max_variant_members)
                continue
            if self._lookup_class_by_name(str(member)) is not None:
                subclasses = [
                    class_def.name
                    for class_def in self._class_defs()
                    if self._class_is_subclass(class_def.name, str(member))
                ]
                expanded = expanded.join(TypeSet.from_iterable(subclasses), max_members=self.max_variant_members)
        return expanded

    def _widen_env(self, env: TypeEnv) -> TypeEnv:
        widened = env
        for site_key, generation in env.allocation_generations.items():
            if 0 < generation < _WIDENED_ALLOC_GENERATION:
                widened = widened.with_allocation_generation(site_key, _WIDENED_ALLOC_GENERATION)
        for name, binding in env.bindings.items():
            if binding.version:
                widened = widened.with_binding(replace(binding, version=0))
                binding = replace(binding, version=0)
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

    def _expr_may_raise_stop_iteration(self, expr: Expr, env: TypeEnv | None = None) -> bool:
        if isinstance(expr, Call):
            if any(self._expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(self._expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(self._expr_may_raise_stop_iteration(_kwstar_value(value), env) for value in expr.kwarg_unpacks):
                return True
            if expr.name == "next" and not expr.kwargs and not expr.kwarg_unpacks and len(expr.args) == 1:
                return True
            lookup_name = self._resolve_function_lookup(expr.name)
            if lookup_name is not None:
                for function in self.functions.get(lookup_name, ()):
                    if self._function_may_raise_stop_iteration(function):
                        return True
            return False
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
            class_def = self._lookup_class_by_name(expr.class_name)
            if class_def is not None:
                init = self._lookup_method(class_def, "__init__")
                return init is not None and self._function_may_raise_stop_iteration(init)
            return False
        if isinstance(expr, PlacementNew):
            if any(self._expr_may_raise_stop_iteration(arg, env) for arg in expr.args):
                return True
            if any(self._expr_may_raise_stop_iteration(value, env) for _, value in expr.kwargs):
                return True
            if any(self._expr_may_raise_stop_iteration(_kwstar_value(value), env) for value in expr.kwarg_unpacks):
                return True
            class_def = self._lookup_class_by_name(expr.class_name)
            if class_def is not None:
                init = self._lookup_method(class_def, "__init__")
                if init is not None and self._function_may_raise_stop_iteration(init):
                    return True
            return self._expr_may_raise_stop_iteration(expr.placement, env)
        if isinstance(expr, PlacementArray):
            return self._expr_may_raise_stop_iteration(expr.array, env) or self._expr_may_raise_stop_iteration(expr.placement, env)
        if isinstance(expr, ConditionalExpr):
            return self._conditional_expr_may_raise_stop_iteration(expr, env)
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                return self._short_circuit_boolop_may_raise_stop_iteration(expr, env)
            return self._expr_may_raise_stop_iteration(expr.left, env) or self._expr_may_raise_stop_iteration(expr.right, env)
        if isinstance(expr, UnaryOp):
            return self._expr_may_raise_stop_iteration(expr.operand, env)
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
            return self._expr_may_raise_stop_iteration(expr.receiver, env) or self._expr_may_raise_stop_iteration(expr.index, env)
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
            return self._expr_may_raise_stop_iteration(expr.subject, env) or any(
                self._expr_may_raise_stop_iteration(literal, env)
                for literal in self._match_pattern_literal_exprs(expr.elements)
            )
        if isinstance(expr, ClassPatternMatch):
            return self._expr_may_raise_stop_iteration(expr.subject, env) or any(
                self._expr_may_raise_stop_iteration(literal, env)
                for literal in self._match_pattern_literal_exprs((expr.pattern,))
            )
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

    def _conditional_expr_may_raise_stop_iteration(self, expr: ConditionalExpr, env: TypeEnv | None) -> bool:
        if self._expr_may_raise_stop_iteration(expr.condition, env):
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
        if self._expr_may_raise_stop_iteration(expr.left, env):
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

    def _apply_stop_iteration_prefix_effects(self, expr: Expr, env: TypeEnv) -> TypeEnv:
        if not env.reachable:
            return env
        try:
            return self._apply_stop_iteration_prefix_effects_inner(expr, env)
        except TypeFlowError:
            return env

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
                arg, current = self._infer_expr_for_statement(kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, kwarg_expr))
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
                arg, current = self._infer_expr_for_statement(kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, kwarg_expr))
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
                arg, current = self._infer_expr_for_statement(kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, kwarg_expr))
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
            )
        if isinstance(expr, NewObject):
            current = env
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(arg_expr, current)
                _, current = self._infer_call_arg_for_statement(arg_expr, current)
            for _, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(kwarg_expr, current)
                _, current = self._infer_expr_for_statement(kwarg_expr, current)
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = _kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(unpack_value, current)
                _, _, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
            return current
        if isinstance(expr, PlacementNew):
            current = env
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(arg_expr, current)
                _, _, current = self._infer_call_arg_for_statement(arg_expr, current)
            for _, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(kwarg_expr, current)
                _, current = self._infer_expr_for_statement(kwarg_expr, current)
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = _kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(unpack_value, current)
                _, _, current = self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
            if self._expr_may_raise_stop_iteration(expr.placement, current):
                return self._apply_stop_iteration_prefix_effects_inner(expr.placement, current)
            return current
        if isinstance(expr, ConditionalExpr):
            if self._expr_may_raise_stop_iteration(expr.condition, env):
                return self._apply_stop_iteration_prefix_effects_inner(expr.condition, env)
            condition_value, condition_env = self._infer_expr_for_statement(expr.condition, env)
            true_env, false_env = self._refine_condition_after_statement(expr.condition, condition_value, condition_env)
            result = TypeEnv.unreachable()
            if true_env.reachable and self._expr_may_raise_stop_iteration(expr.true_expr, true_env):
                result = result.join(self._apply_stop_iteration_prefix_effects_inner(expr.true_expr, true_env), max_members=self.max_variant_members)
            if false_env.reachable and self._expr_may_raise_stop_iteration(expr.false_expr, false_env):
                result = result.join(self._apply_stop_iteration_prefix_effects_inner(expr.false_expr, false_env), max_members=self.max_variant_members)
            return result if result.reachable else env
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            if self._expr_may_raise_stop_iteration(expr.left, env):
                return self._apply_stop_iteration_prefix_effects_inner(expr.left, env)
            left_value, left_out = self._infer_expr_for_statement(expr.left, env)
            if expr.op == "and":
                right_env, _ = self._refine_condition_after_statement(expr.left, left_value, left_out)
            else:
                _, right_env = self._refine_condition_after_statement(expr.left, left_value, left_out)
            if right_env.reachable and self._expr_may_raise_stop_iteration(expr.right, right_env):
                return self._apply_stop_iteration_prefix_effects_inner(expr.right, right_env)
            return env
        subexprs: tuple[Expr, ...] = ()
        if isinstance(expr, BinOp):
            subexprs = (expr.left, expr.right)
        elif isinstance(expr, UnaryOp):
            subexprs = (expr.operand,)
        elif isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral, ArrayLiteral)):
            subexprs = expr.elements
        elif isinstance(expr, DictLiteral):
            subexprs = tuple(part for entry in expr.entries for part in entry)
        elif isinstance(expr, FieldAccess):
            subexprs = (expr.receiver,)
        elif isinstance(expr, IndexAccess):
            subexprs = (expr.receiver, expr.index)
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
        try:
            receiver_value = self.infer_expr(expr.receiver, env or TypeEnv())
        except TypeFlowError:
            if env is None:
                return True
            return False
        if receiver_value.type_set.is_top:
            return env is None
        for typ in receiver_value.type_set.members:
            for class_def in self._dispatch_classes_for_type(typ):
                for method_owner, methods in self._lookup_method_layers(class_def, expr.method_name):
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, typ, method_owner)
                        if self._function_may_raise_stop_iteration(method):
                            return True
        return False

    def _invoke_may_raise_stop_iteration(self, expr: Invoke, env: TypeEnv | None = None) -> bool:
        callable_expr = expr.callable_expr
        if isinstance(callable_expr, (LambdaExpr, LocalFunctionExpr)):
            return self._stmts_contain_stop_iteration_raise(callable_expr.body)
        try:
            callable_value = self.infer_expr(callable_expr, env or TypeEnv())
        except TypeFlowError:
            if env is None:
                return True
            return False
        if callable_value.type_set.is_top:
            return True
        if callable_value.callable_ids:
            for callable_id in sorted(callable_value.callable_ids):
                lambda_def = self._lambda_defs.get(callable_id)
                if lambda_def is None:
                    return True
                function, _ = lambda_def
                if self._function_may_raise_stop_iteration(function):
                    return True
        for typ in self._callable_signature_members(callable_value):
            if self._callable_effects(typ).raises_stop_iteration:
                return True
        return False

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


def _is_variant_candidate(value: AbstractValue) -> bool:
    return not value.type_set.is_top and not value.type_set.is_bottom and len(value.type_set.members) > 1


def _join_return_site_values(
    left: dict[int, AbstractValue],
    right: dict[int, AbstractValue],
    *,
    max_members: int,
) -> dict[int, AbstractValue]:
    result = dict(left)
    for key, value in right.items():
        result[key] = result.get(key, AbstractValue.bottom()).join(value, max_members=max_members)
    return result


def _normalize_static_dict_entries(
    entries: tuple[tuple[object, AbstractValue], ...],
) -> tuple[tuple[object, AbstractValue], ...]:
    order: list[object] = []
    latest: dict[object, AbstractValue] = {}
    for key, value in entries:
        if key not in latest:
            order.append(key)
        latest[key] = value
    return tuple((key, latest[key]) for key in order)


def _join_static_set_entries(
    left: tuple[AbstractValue, ...],
    right: tuple[AbstractValue, ...],
) -> tuple[AbstractValue, ...]:
    entries = list(left)
    known = {
        entry.const_value
        for entry in left
        if entry.const_value is not UNKNOWN_CONST
    }
    for entry in right:
        if entry.const_value is UNKNOWN_CONST:
            entries.append(entry)
            continue
        if entry.const_value not in known:
            entries.append(entry)
            known.add(entry.const_value)
    return tuple(entries)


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
    static = ",".join(key.arg_static_values)
    return f"summary-param:{module}:{key.name}:{signature}:{args}:{static}:{index}"


def _summary_param_local_ref_id(key: FunctionKey, index: int) -> str:
    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    return f"summary-param-local-ref:{module}:{key.name}:{signature}:{args}:{static}:{index}"


def _summary_return_object_id(key: FunctionKey, materialization_site: str | None, object_id: str) -> str:
    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    site = materialization_site or "summary"
    return f"summary-return:{module}:{key.name}:{signature}:{args}:{static}:{site}:{object_id}"


def _kwstar_value(expr: Expr) -> Expr:
    if isinstance(expr, KwStarArg):
        return expr.value
    return expr


def _target_names(target: str | tuple[str, ...]) -> tuple[str, ...]:
    return (target,) if isinstance(target, str) else target


def _operator_method_names(op: str) -> tuple[str, ...]:
    return {
        "+": ("__add__",),
        "-": ("__sub__",),
        "*": ("__mul__",),
        "/": ("__div__",),
        "//": ("__truncdiv__",),
        "%": ("__mod__",),
        "**": ("__pow__",),
        "&": ("__and__",),
        "|": ("__or__",),
        "^": ("__xor__",),
        "<<": ("__lshift__",),
        ">>": ("__rshift__",),
        "==": ("__eq__",),
        "!=": ("__ne__",),
        "<": ("__lt__",),
        "<=": ("__le__",),
        ">": ("__gt__",),
        ">=": ("__ge__",),
    }.get(op, ())


def _unary_operator_method_name(op: str) -> str | None:
    return {
        "+": "__pos__",
        "-": "__neg__",
        "~": "__invert__",
        "abs": "__abs__",
    }.get(op)


def _operator_method_unary_op(name: str) -> str | None:
    return {
        "__pos__": "+",
        "__neg__": "-",
        "__invert__": "~",
    }.get(name)


def _operator_method_binary_op(name: str) -> str | None:
    for op in ("+", "-", "*", "/", "//", "%", "**", "&", "|", "^", "<<", ">>", "==", "!=", "<", "<=", ">", ">="):
        if name in _operator_method_names(op):
            return op
    return None


def _operator_method_reflected_binary_op(name: str) -> str | None:
    for op in ("+", "-", "*", "/", "//", "%", "**", "&", "|", "^", "<<", ">>"):
        if name in _reflected_operator_method_names(op):
            return op
    return None


def _reflected_operator_method_names(op: str) -> tuple[str, ...]:
    return {
        "+": ("__radd__",),
        "-": ("__rsub__",),
        "*": ("__rmul__",),
        "/": ("__rdiv__",),
        "//": ("__rtruncdiv__",),
        "%": ("__rmod__",),
        "**": ("__rpow__",),
        "&": ("__rand__",),
        "|": ("__ror__",),
        "^": ("__rxor__",),
        "<<": ("__rlshift__",),
        ">>": ("__rrshift__",),
        "==": ("__eq__",),
        "!=": ("__ne__",),
        "<": ("__gt__",),
        "<=": ("__ge__",),
        ">": ("__lt__",),
        ">=": ("__le__",),
    }.get(op, ())


def _slice_const(expr: Expr | None) -> int | None:
    if expr is None:
        return None
    if isinstance(expr, Literal) and isinstance(expr.value, int):
        return expr.value
    return None
