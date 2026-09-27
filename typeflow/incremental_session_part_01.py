"""TypeFlowIncrementalSession 的第 1 个有界职责分片。"""

from __future__ import annotations

from collections.abc import Iterable

__all__: list[str] = [
    "TypeFlowIncrementalSessionPart01",
]

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import TypeEnv
from typeflow.engine import TypeFlowEngine
from typeflow.functions import FunctionDef, ModuleDef, ModuleSummary
from typeflow.incremental import (
    UNSET_OPTION,
    IncrementalAnalysisResult,
    IncrementalModuleSummary,
)
from typeflow.model import Stmt
from typeflow.policy import TypeFlowPolicy


class TypeFlowIncrementalSessionPart01:
    """保留原协作类方法契约的内部实现分片。"""

    def __init__(
        self,
        *,
        modules: Iterable[ModuleDef] = (),
        functions: Iterable[FunctionDef] = (),
        classes: Iterable[ClassDef] = (),
        interfaces: Iterable[InterfaceDef] = (),
        type_aliases: dict[str, str] | None = None,
        policy: TypeFlowPolicy | None = None,
        max_summary_iterations: int = 32,
    ) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._functions = tuple(functions)
        self._classes = tuple(classes)
        self._interfaces = tuple(interfaces)
        self._type_aliases = dict(type_aliases or {})
        self._policy = policy
        self._max_summary_iterations = max_summary_iterations
        self._definitions_revision = 0
        self._options_revision = 0
        self._revisions: dict[str, int] = {}
        self._reverse_imports: dict[str, set[str]] = {}
        self._dirty_modules: set[str] = set()
        self._summary_cache: dict[str, IncrementalModuleSummary] = {}
        for module in modules:
            self.update_module(module)

    @property
    def dirty_modules(self) -> tuple[str, ...]:
        """提供 TypeFlow 的 dirty_modules 操作。"""
        return tuple(sorted(self._dirty_modules))

    @property
    def module_revisions(self) -> dict[str, int]:
        """提供 TypeFlow 的 module_revisions 操作。"""
        return {name: self._revisions.get(name, 0) for name in sorted(self._modules)}

    def update_module(self, module: ModuleDef) -> None:
        """Add or replace a module and mark dependent summaries dirty."""

        old = self._modules.get(module.name)
        if old == module:
            return
        self._modules[module.name] = module
        self._revisions[module.name] = self._revisions.get(module.name, 0) + 1
        self._replace_reverse_import_edges(
            module.name,
            self._module_dependencies(old) if old is not None else (),
            self._module_dependencies(module),
        )
        self.mark_dirty(module.name)

    def update_definitions(
        self,
        *,
        functions: Iterable[FunctionDef] | None = None,
        classes: Iterable[ClassDef] | None = None,
        interfaces: Iterable[InterfaceDef] | None = None,
        type_aliases: dict[str, str] | None = None,
    ) -> None:
        """Replace non-module analysis inputs and invalidate cached summaries."""

        changed = False
        if functions is not None:
            next_functions = tuple(functions)
            if next_functions != self._functions:
                self._functions = next_functions
                changed = True
        if classes is not None:
            next_classes = tuple(classes)
            if next_classes != self._classes:
                self._classes = next_classes
                changed = True
        if interfaces is not None:
            next_interfaces = tuple(interfaces)
            if next_interfaces != self._interfaces:
                self._interfaces = next_interfaces
                changed = True
        if type_aliases is not None:
            next_type_aliases = dict(type_aliases)
            if next_type_aliases != self._type_aliases:
                self._type_aliases = next_type_aliases
                changed = True
        if not changed:
            return
        self._definitions_revision += 1
        self._dirty_modules.update(self._modules)

    def update_options(
        self,
        *,
        policy: TypeFlowPolicy | None | object = UNSET_OPTION,
        max_summary_iterations: int | None = None,
    ) -> None:
        """Replace analysis options and invalidate cached summaries."""

        changed = False
        if policy is not UNSET_OPTION and policy != self._policy:
            self._policy = policy
            changed = True
        if (
            max_summary_iterations is not None
            and max_summary_iterations != self._max_summary_iterations
        ):
            self._max_summary_iterations = max_summary_iterations
            changed = True
        if not changed:
            return
        self._options_revision += 1
        self._dirty_modules.update(self._modules)

    def remove_module(self, module_name: str) -> None:
        """Remove a module and invalidate previous dependents."""

        old = self._modules.pop(module_name, None)
        if old is None:
            return
        self._revisions[module_name] = self._revisions.get(module_name, 0) + 1
        self._summary_cache.pop(module_name, None)
        self._replace_reverse_import_edges(
            module_name, self._module_dependencies(old), ()
        )
        self.mark_dirty(module_name)

    def mark_dirty(self, module_name: str) -> None:
        """Mark a module and all transitive import dependents dirty."""

        worklist = [module_name]
        seen: set[str] = set()
        while worklist:
            current = worklist.pop()
            if current in seen:
                continue
            seen.add(current)
            if current in self._modules:
                self._dirty_modules.add(current)
            worklist.extend(sorted(self._reverse_imports.get(current, ())))

    def module_summary(self, module_name: str) -> IncrementalModuleSummary:
        """Return a cached or freshly recomputed summary for one module."""

        if module_name not in self._modules:
            raise KeyError(f"unknown module '{module_name}'")
        recomputed: list[str] = []
        self._refresh_reachable_summaries(module_name, recomputed=recomputed)
        cached = self._summary_cache.get(module_name)
        if self._cached_summary_valid(module_name, cached):
            return cached
        engine = self._new_engine(seed_modules=self._reachable_revisions(module_name))
        entry = self._cache_module_summary(
            module_name, self._module_summary_from_engine(engine, module_name)
        )
        return entry

    def analyze_module(
        self,
        module_name: str,
        statements: list[Stmt],
        *,
        initial_env: TypeEnv | None = None,
    ) -> IncrementalAnalysisResult:
        """Analyze module statements after ensuring affected summaries are fresh."""

        if module_name not in self._modules:
            raise KeyError(f"unknown module '{module_name}'")
        recomputed: list[str] = []
        self._refresh_reachable_summaries(module_name, recomputed=recomputed)
        reachable = set(self._reachable_revisions(module_name))
        engine = self._new_engine(seed_modules=reachable)
        result = engine.analyze_module(module_name, statements, initial_env=initial_env)
        recomputed_tuple = tuple(sorted(dict.fromkeys(recomputed)))
        recomputed_set = set(recomputed_tuple)
        for name in self._dependency_first_order(module_name):
            if name in self._modules:
                engine_summary = engine.module_summary(name)
                cached = self._summary_cache.get(name)
                engine_signature = self._module_summary_signature(engine_summary)
                cached_signature = self._cached_summary_signature(cached)
                if (
                    cached is None
                    or name in recomputed_set
                    or engine_signature != cached_signature
                ):
                    self._cache_module_summary(name, engine_summary)
                elif not self._cached_summary_valid(name, cached):
                    self._summary_cache[name] = IncrementalModuleSummary(
                        module_name=name,
                        summary=cached.summary,
                        revisions=self._reachable_revisions(name),
                        dependency_signatures=self._reachable_dependency_signatures(
                            name
                        ),
                        definitions_revision=self._definitions_revision,
                        options_revision=self._options_revision,
                    )
                    self._dirty_modules.discard(name)
        reused = tuple(
            sorted(
                name
                for name in reachable
                if name not in recomputed_tuple
                and name in self._summary_cache
                and self._cached_summary_valid(name, self._summary_cache.get(name))
            )
        )
        return IncrementalAnalysisResult(
            module_name=module_name,
            result=result,
            reused_modules=reused,
            recomputed_modules=recomputed_tuple,
            revisions=self._reachable_revisions(module_name),
        )

    def _new_engine(self, *, seed_modules: Iterable[str] = ()) -> TypeFlowEngine:
        engine = TypeFlowEngine(
            functions=self._functions,
            modules=tuple(self._modules.values()),
            classes=self._classes,
            interfaces=self._interfaces,
            type_aliases=self._type_aliases,
            policy=self._policy,
            max_summary_iterations=self._max_summary_iterations,
        )
        for module_name in sorted(seed_modules):
            cached = self._summary_cache.get(module_name)
            if self._cached_summary_valid(module_name, cached):
                engine.seed_module_summary(cached.summary)
        return engine

    def _cached_summary_valid(
        self, module_name: str, cached: IncrementalModuleSummary | None
    ) -> bool:
        if cached is None:
            return False
        if module_name in self._dirty_modules:
            return False
        if cached.revisions.get(module_name) != self._revisions.get(module_name, 0):
            return False
        if cached.definitions_revision != self._definitions_revision:
            return False
        if cached.options_revision != self._options_revision:
            return False
        return cached.dependency_signatures == self._reachable_dependency_signatures(
            module_name
        )

    def _refresh_reachable_summaries(
        self, module_name: str, *, recomputed: list[str]
    ) -> None:
        """Refresh dirty/stale summaries in dependency order.

        A changed dependency only forces an importer recompute when its exported
        summary signature changes.  Revision changes that settle to the same
        public summary merely refresh the importer's revision vector and keep
        the cached summary reusable.
        """

        reachable = set(self._reachable_revisions(module_name))
        order = self._dependency_first_order(module_name)
        while True:
            stale = [
                name
                for name in order
                if name in reachable
                and name in self._modules
                and not self._cached_summary_valid(name, self._summary_cache.get(name))
            ]
            if not stale:
                return
            changed = False
            for name in stale:
                cached = self._summary_cache.get(name)
                if self._cached_summary_can_refresh_without_recompute(name, cached):
                    self._summary_cache[name] = IncrementalModuleSummary(
                        module_name=name,
                        summary=cached.summary,
                        revisions=self._reachable_revisions(name),
                        dependency_signatures=self._reachable_dependency_signatures(
                            name
                        ),
                        definitions_revision=self._definitions_revision,
                        options_revision=self._options_revision,
                    )
                    self._dirty_modules.discard(name)
                    changed = True
                    continue
                seed_modules = set(self._reachable_revisions(name))
                seed_modules.discard(name)
                engine = self._new_engine(seed_modules=seed_modules)
                previous_signature = self._cached_summary_signature(cached)
                entry = self._cache_module_summary(
                    name,
                    self._module_summary_from_engine(
                        engine,
                        name,
                        previous=cached.summary if cached is not None else None,
                    ),
                )
                if self._module_summary_signature(entry.summary) != previous_signature:
                    changed = True
                recomputed.append(name)
            if not changed:
                return

    def _cached_summary_can_refresh_without_recompute(
        self,
        module_name: str,
        cached: IncrementalModuleSummary | None,
    ) -> bool:
        if cached is None:
            return False
        if cached.revisions.get(module_name) != self._revisions.get(module_name, 0):
            return False
        if cached.definitions_revision != self._definitions_revision:
            return False
        if cached.options_revision != self._options_revision:
            return False
        return cached.dependency_signatures == self._reachable_dependency_signatures(
            module_name
        )

    def _cache_module_summary(
        self, module_name: str, summary: ModuleSummary
    ) -> IncrementalModuleSummary:
        entry = IncrementalModuleSummary(
            module_name=module_name,
            summary=summary,
            revisions=self._reachable_revisions(module_name),
            dependency_signatures=self._reachable_dependency_signatures(module_name),
            definitions_revision=self._definitions_revision,
            options_revision=self._options_revision,
        )
        self._summary_cache[module_name] = entry
        self._dirty_modules.discard(module_name)
        return entry

    def _module_summary_from_engine(
        self,
        engine: TypeFlowEngine,
        module_name: str,
        *,
        previous: ModuleSummary | None = None,
    ) -> ModuleSummary:
        if previous is not None:
            self._replay_previous_function_summaries(engine, module_name, previous)
        return engine.module_summary(module_name)
