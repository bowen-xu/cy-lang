"""TypeFlow analysis entry points and CFG orchestration responsibilities."""

from __future__ import annotations

__all__ = ["AnalysisOrchestration", "AnalysisOrchestrationHost"]

from collections.abc import Iterable
from copy import deepcopy
from typing import ClassVar, Protocol

from typeflow.cfg import (
    CFGBuilder,
    ControlFlowGraph,
    ExceptionRoute,
)
from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_model import (
    BlockResult,
    TypeFlowError,
    TypeFlowResult,
)
from typeflow.functions import (
    FunctionKey,
    FunctionSummary,
    ModuleDef,
    ModuleSummary,
    SummaryStatus,
)
from typeflow.model import (
    Call,
    ExceptHandler,
    Expr,
    NewObject,
    Stmt,
    TypeLiteral,
    UnsafeCast,
    VarDecl,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _AnalysisOrchestrationHost(Protocol):
    """Minimal host contract required for public analysis entry points and module initialization."""

    modules: dict[str, ModuleDef]
    current_module: str | None
    _summaries: dict[FunctionKey, FunctionSummary]
    _seeded_summary_keys: set[FunctionKey]
    _module_envs: dict[str, TypeEnv]
    _initializing_module_globals: bool
    _effect_escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]]
    diagnostics: list[str]

    def _module_dependencies(self, module: ModuleDef) -> tuple[str, ...]: ...

    def _analyze_cfg(
        self, cfg: ControlFlowGraph, initial_env: TypeEnv
    ) -> BlockResult: ...

    def _apply_policy(self, result: TypeFlowResult) -> None: ...

    def _apply_lowering_validation(self, result: TypeFlowResult) -> None: ...

    def _stop_iteration_carrier_may_raise_stop_iteration(
        self, carrier: Expr | Stmt, env: TypeEnv | None = None
    ) -> bool: ...

    def _condition_may_raise_stop_iteration(
        self, expr: Expr, env: TypeEnv | None = None
    ) -> bool: ...

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _type_assignable_to(
        self, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool: ...

    def _is_stop_iteration_expr(self, expr: Expr) -> bool: ...

    def _exception_surface_members_from_types(
        self, types: Iterable[TypeKey]
    ) -> tuple[TypeKey, ...]: ...

    def _resolve_import_alias_name(self, name: str) -> str: ...

    def _lookup_class_by_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _build_cfg(self, statements: list[Stmt]) -> ControlFlowGraph: ...

    def _select_exception_route(
        self, value: Expr | None, handlers: tuple[ExceptHandler, ...]
    ) -> ExceptionRoute: ...

    def _static_exception_types(
        self, value: Expr | None
    ) -> tuple[TypeKey, ...] | None: ...

    def _conservative_exception_route(
        self, handlers: tuple[ExceptHandler, ...]
    ) -> ExceptionRoute: ...

    def _first_matching_exception_handler(
        self, raised_type: TypeKey, handlers: tuple[ExceptHandler, ...]
    ) -> int | None: ...

    def _static_exception_class_types(
        self, name: str
    ) -> tuple[TypeKey, ...] | None: ...

    def _annotation_mentions_associated_placeholder(
        self, annotation: str, associated_names: set[str], owner_refs: set[str]
    ) -> bool: ...

    def _type_mentions_associated_placeholder(
        self, typ: TypeKey, associated_names: set[str], owner_refs: set[str]
    ) -> bool: ...

    def analyze_cfg(
        self, statements: list[Stmt], *, initial_env: TypeEnv | None = None
    ) -> TypeFlowResult:
        """Analyze a statement CFG and return a stable TypeFlow result."""

        ...

    def _initialize_module(
        self, module_name: str, stack: tuple[str, ...] = ()
    ) -> TypeEnv: ...


AnalysisOrchestrationHost = _AnalysisOrchestrationHost


class AnalysisOrchestration:
    """Orchestrate public analysis entry points, module environments, and exception routing."""

    current_module: str | None = None
    diagnostics: ClassVar[list[str]] = []
    _effect_escape_site_contexts: ClassVar[
        dict[int, tuple[str, AbstractValue, TypeEnv]]
    ] = {}
    _initializing_module_globals: bool = False

    def _annotation_mentions_associated_placeholder(
        self: _AnalysisOrchestrationHost,
        annotation: str,
        associated_names: set[str],
        owner_refs: set[str],
    ) -> bool:
        if not associated_names:
            return False
        type_mentions = (
            # Cross-responsibility host contract.
            self._type_mentions_associated_placeholder  # pyright: ignore[reportPrivateUsage]
        )
        try:
            typ = parse_type(annotation)
        except ValueError:
            return annotation in associated_names or any(
                annotation == f"{owner_ref}.{name}"
                for owner_ref in owner_refs
                for name in associated_names
            )
        return type_mentions(typ, associated_names, owner_refs)

    def _type_mentions_associated_placeholder(
        self: _AnalysisOrchestrationHost,
        typ: TypeKey,
        associated_names: set[str],
        owner_refs: set[str],
    ) -> bool:
        type_mentions = (
            # Cross-responsibility host contract.
            self._type_mentions_associated_placeholder  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind == TypeKind.CLASS and typ.name is not None:
            if typ.name in associated_names:
                return True
            if any(
                typ.name == f"{owner_ref}.{name}"
                for owner_ref in owner_refs
                for name in associated_names
            ):
                return True
        return any(type_mentions(arg, associated_names, owner_refs) for arg in typ.args)

    def analyze(
        self: _AnalysisOrchestrationHost,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """Provide the TypeFlow analyze operation."""
        return self.analyze_cfg(statements, initial_env=initial_env)

    def analyze_module(
        self: _AnalysisOrchestrationHost,
        module_name: str,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """Provide the TypeFlow analyze_module operation."""
        if module_name not in self.modules:
            raise TypeFlowError(f"unknown module '{module_name}'")
        initialize_module = (
            # Cross-responsibility host contract.
            self._initialize_module  # pyright: ignore[reportPrivateUsage]
        )
        previous_module = self.current_module
        self.current_module = module_name
        try:
            module_env = initialize_module(module_name)
            env = module_env.overlay(initial_env) if initial_env else module_env
            return self.analyze_cfg(statements, initial_env=env)
        finally:
            self.current_module = previous_module

    def module_summary(
        self: _AnalysisOrchestrationHost, module_name: str
    ) -> ModuleSummary:
        """Provide the TypeFlow module_summary operation."""
        module = self.modules.get(module_name)
        if module is None:
            raise TypeFlowError(f"unknown module '{module_name}'")
        initialize_module = (
            # Cross-responsibility host contract.
            self._initialize_module  # pyright: ignore[reportPrivateUsage]
        )
        module_dependencies = (
            # Cross-responsibility host contract.
            self._module_dependencies  # pyright: ignore[reportPrivateUsage]
        )
        summaries_store = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        env = initialize_module(module_name)
        globals_ = {
            stmt.name: binding
            for stmt in module.globals
            if isinstance(stmt, VarDecl)
            for binding in (env.lookup(stmt.name),)
            if binding is not None
        }
        summaries = tuple(
            summary
            for summary in summaries_store.values()
            if summary.key.module == module_name
        )
        return ModuleSummary(
            module_name,
            env,
            imports=module_dependencies(module),
            globals=globals_,
            function_summaries=summaries,
        )

    def seed_module_summary(
        self: _AnalysisOrchestrationHost, summary: ModuleSummary
    ) -> None:
        """Seed cached module env and solved function summaries into this engine."""

        if summary.name not in self.modules:
            raise TypeFlowError(f"unknown module '{summary.name}'")
        module_envs = (
            # Cross-responsibility host contract.
            self._module_envs  # pyright: ignore[reportPrivateUsage]
        )
        summaries_store = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        seeded_keys = (
            # Cross-responsibility host contract.
            self._seeded_summary_keys  # pyright: ignore[reportPrivateUsage]
        )
        module_envs[summary.name] = summary.env
        for function_summary in summary.function_summaries:
            if function_summary.status == SummaryStatus.SOLVED:
                summaries_store[function_summary.key] = deepcopy(function_summary)
                seeded_keys.add(function_summary.key)

    def analyze_cfg(
        self: _AnalysisOrchestrationHost,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> TypeFlowResult:
        """Analyze statements through explicit CFG and incremental worklist propagation."""

        build_cfg = (
            # Cross-responsibility host contract.
            self._build_cfg  # pyright: ignore[reportPrivateUsage]
        )
        analyze_cfg_impl = (
            # Cross-responsibility host contract.
            self._analyze_cfg  # pyright: ignore[reportPrivateUsage]
        )
        apply_policy = (
            # Cross-responsibility host contract.
            self._apply_policy  # pyright: ignore[reportPrivateUsage]
        )
        apply_lowering = (
            # Cross-responsibility host contract.
            self._apply_lowering_validation  # pyright: ignore[reportPrivateUsage]
        )
        self.diagnostics = []
        previous_effect_escape_site_contexts = (
            # Cross-responsibility host contract.
            self._effect_escape_site_contexts  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        self._effect_escape_site_contexts = {}  # pyright: ignore[reportPrivateUsage]
        cfg = build_cfg(statements)
        try:
            result = analyze_cfg_impl(cfg, initial_env or TypeEnv())
            escape_site_contexts = dict(result.escape_sites)
            # Cross-responsibility host contract.
            escape_site_contexts.update(self._effect_escape_site_contexts)  # pyright: ignore[reportPrivateUsage]
            final = TypeFlowResult(
                env=result.env,
                return_value=result.returns,
                diagnostics=list(self.diagnostics),
                return_env=result.effect_env,
                return_site_values=dict(result.return_sites),
                return_site_envs=dict(result.return_site_envs),
                escape_site_contexts=escape_site_contexts,
            )
            apply_policy(final)
            apply_lowering(final)
            final.diagnostics = list(self.diagnostics)
            return final
        finally:
            # Cross-responsibility host contract.
            self._effect_escape_site_contexts = previous_effect_escape_site_contexts  # pyright: ignore[reportPrivateUsage]

    def _build_cfg(
        self: _AnalysisOrchestrationHost, statements: list[Stmt]
    ) -> ControlFlowGraph:
        stop_carrier = (
            # Cross-responsibility host contract.
            self._stop_iteration_carrier_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        condition_may_raise = (
            # Cross-responsibility host contract.
            self._condition_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        select_route = (
            # Cross-responsibility host contract.
            self._select_exception_route  # pyright: ignore[reportPrivateUsage]
        )
        return CFGBuilder(
            stop_carrier,
            condition_may_raise,
            select_route,
        ).build(statements)

    def _select_exception_route(
        self: _AnalysisOrchestrationHost,
        value: Expr | None,
        handlers: tuple[ExceptHandler, ...],
    ) -> ExceptionRoute:
        static_exception_types = (
            # Cross-responsibility host contract.
            self._static_exception_types  # pyright: ignore[reportPrivateUsage]
        )
        conservative_route = (
            # Cross-responsibility host contract.
            self._conservative_exception_route  # pyright: ignore[reportPrivateUsage]
        )
        first_handler = (
            # Cross-responsibility host contract.
            self._first_matching_exception_handler  # pyright: ignore[reportPrivateUsage]
        )
        raised_types = static_exception_types(value)
        if raised_types is None:
            return conservative_route(handlers)

        indices: list[int] = []
        may_unhandled = False
        for raised_type in raised_types:
            match = first_handler(raised_type, handlers)
            if match is None:
                may_unhandled = True
                continue
            if match not in indices:
                indices.append(match)
        return ExceptionRoute(tuple(indices), may_unhandled=may_unhandled)

    def _conservative_exception_route(
        self: _AnalysisOrchestrationHost, handlers: tuple[ExceptHandler, ...]
    ) -> ExceptionRoute:
        candidates: list[int] = []
        for index, handler in enumerate(handlers):
            candidates.append(index)
            if handler.type_name is None:
                return ExceptionRoute(tuple(candidates), may_unhandled=False)
        return ExceptionRoute(tuple(candidates), may_unhandled=True)

    def _first_matching_exception_handler(
        self: _AnalysisOrchestrationHost,
        raised_type: TypeKey,
        handlers: tuple[ExceptHandler, ...],
    ) -> int | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        for index, handler in enumerate(handlers):
            if handler.type_name is None:
                return index
            for expected in annotation_members(handler.type_name):
                if type_assignable(raised_type, expected):
                    return index
        return None

    def _static_exception_types(
        self: _AnalysisOrchestrationHost, value: Expr | None
    ) -> tuple[TypeKey, ...] | None:
        if value is None:
            return None
        is_stop_iteration = (
            # Cross-responsibility host contract.
            self._is_stop_iteration_expr  # pyright: ignore[reportPrivateUsage]
        )
        static_exception_classes = (
            # Cross-responsibility host contract.
            self._static_exception_class_types  # pyright: ignore[reportPrivateUsage]
        )
        exception_surface = (
            # Cross-responsibility host contract.
            self._exception_surface_members_from_types  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if is_stop_iteration(value):
            return (parse_type("StopIteration"),)
        if isinstance(value, TypeLiteral):
            return static_exception_classes(value.type_name)
        if isinstance(value, NewObject):
            return static_exception_classes(value.class_name)
        if isinstance(value, Call):
            return static_exception_classes(value.name)
        if isinstance(value, UnsafeCast):
            return exception_surface(annotation_members(value.target_type))
        return None

    def _static_exception_class_types(
        self: _AnalysisOrchestrationHost, name: str
    ) -> tuple[TypeKey, ...] | None:
        resolve_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolved_name = resolve_alias_name(name)
        if lookup_class(resolved_name) is None:
            return None
        return tuple(annotation_members(resolved_name))

    def _initialize_module(
        self: _AnalysisOrchestrationHost, module_name: str, stack: tuple[str, ...] = ()
    ) -> TypeEnv:
        module_envs = (
            # Cross-responsibility host contract.
            self._module_envs  # pyright: ignore[reportPrivateUsage]
        )
        module_dependencies = (
            # Cross-responsibility host contract.
            self._module_dependencies  # pyright: ignore[reportPrivateUsage]
        )
        initialize_module = (
            # Cross-responsibility host contract.
            self._initialize_module  # pyright: ignore[reportPrivateUsage]
        )
        analyze_cfg_impl = (
            # Cross-responsibility host contract.
            self._analyze_cfg  # pyright: ignore[reportPrivateUsage]
        )
        build_cfg = (
            # Cross-responsibility host contract.
            self._build_cfg  # pyright: ignore[reportPrivateUsage]
        )
        cached = module_envs.get(module_name)
        if cached is not None:
            return cached
        if module_name in stack:
            cycle = " -> ".join((*stack, module_name))
            cycle_members = stack[stack.index(module_name) :]
            if not any(self.modules[name].globals for name in cycle_members):
                return TypeEnv()
            raise TypeFlowError(f"cyclic module initialization: {cycle}")
        module = self.modules.get(module_name)
        if module is None:
            raise TypeFlowError(f"unknown module '{module_name}'")
        env = TypeEnv()
        for imported in module_dependencies(module):
            imported_env = initialize_module(imported, (*stack, module_name))
            env = env.overlay(imported_env)
        env = env.assign(
            "__name__",
            AbstractValue.of_type(
                "str", origin=f"module metadata {module_name}.__name__"
            ),
            declared_type="str",
            storage_type="str",
            initialized=True,
            scope="global",
        )
        previous_module = self.current_module
        previous_initializing = (
            # Cross-responsibility host contract.
            self._initializing_module_globals  # pyright: ignore[reportPrivateUsage]
        )
        self.current_module = module_name
        # Cross-responsibility host contract.
        self._initializing_module_globals = True  # pyright: ignore[reportPrivateUsage]
        module_envs[module_name] = env
        succeeded = False
        try:
            result = analyze_cfg_impl(build_cfg(list(module.globals)), env)
            succeeded = True
        finally:
            if not succeeded and module_envs.get(module_name) == env:
                del module_envs[module_name]
            self.current_module = previous_module
            # Cross-responsibility host contract.
            self._initializing_module_globals = previous_initializing  # pyright: ignore[reportPrivateUsage]
        module_envs[module_name] = result.env
        return result.env
