"""Incremental TypeFlow session over module-level summaries.

The core engine is already incremental inside a CFG through its worklist.  This
module adds the next granularity: a reusable session that tracks module import
dependencies, invalidates affected module summaries after edits, and reuses
clean summaries between requests.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import TypeEnv
from typeflow.engine import TypeFlowEngine, TypeFlowResult
from typeflow.functions import FunctionDef, ModuleDef, ModuleSummary, module_import_dependencies
from typeflow.model import Stmt
from typeflow.policy import TypeFlowPolicy


@dataclass(frozen=True)
class IncrementalModuleSummary:
    """Cached module summary plus the revision vector that produced it."""

    module_name: str
    summary: ModuleSummary
    revisions: dict[str, int]


@dataclass(frozen=True)
class IncrementalAnalysisResult:
    """Result of a session-level module analysis."""

    module_name: str
    result: TypeFlowResult
    reused_modules: tuple[str, ...]
    recomputed_modules: tuple[str, ...]
    revisions: dict[str, int]


class TypeFlowIncrementalSession:
    """Maintain module-level TypeFlow summaries across edits.

    The session invalidates a changed module and every module that imports it
    directly or indirectly.  Clean module summaries are returned from cache; dirty
    summaries are recomputed with a fresh engine for the current module graph.
    """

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
        self._revisions: dict[str, int] = {}
        self._reverse_imports: dict[str, set[str]] = {}
        self._dirty_modules: set[str] = set()
        self._summary_cache: dict[str, IncrementalModuleSummary] = {}
        for module in modules:
            self.update_module(module)

    @property
    def dirty_modules(self) -> tuple[str, ...]:
        return tuple(sorted(self._dirty_modules))

    @property
    def module_revisions(self) -> dict[str, int]:
        return {
            name: self._revisions.get(name, 0)
            for name in sorted(self._modules)
        }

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

    def remove_module(self, module_name: str) -> None:
        """Remove a module and invalidate previous dependents."""

        old = self._modules.pop(module_name, None)
        if old is None:
            return
        self._revisions[module_name] = self._revisions.get(module_name, 0) + 1
        self._summary_cache.pop(module_name, None)
        self._replace_reverse_import_edges(module_name, self._module_dependencies(old), ())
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
                self._summary_cache.pop(current, None)
            worklist.extend(sorted(self._reverse_imports.get(current, ())))

    def module_summary(self, module_name: str) -> IncrementalModuleSummary:
        """Return a cached or freshly recomputed summary for one module."""

        if module_name not in self._modules:
            raise KeyError(f"unknown module '{module_name}'")
        cached = self._summary_cache.get(module_name)
        if self._cached_summary_valid(module_name, cached):
            return cached
        reachable = set(self._reachable_revisions(module_name))
        dirty_before = self._dirty_or_stale_modules(reachable)
        seed_modules = reachable - dirty_before
        engine = self._new_engine(seed_modules=seed_modules)
        for name in sorted(dirty_before):
            if name not in self._modules:
                continue
            summary = engine.module_summary(name)
            self._summary_cache[name] = IncrementalModuleSummary(
                module_name=name,
                summary=summary,
                revisions=self._reachable_revisions(name),
            )
            self._dirty_modules.discard(name)
        cached = self._summary_cache.get(module_name)
        if cached is not None:
            return cached
        summary = engine.module_summary(module_name)
        entry = IncrementalModuleSummary(
            module_name=module_name,
            summary=summary,
            revisions=self._reachable_revisions(module_name),
        )
        self._summary_cache[module_name] = entry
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
        reachable = set(self._reachable_revisions(module_name))
        dirty_before = self._dirty_or_stale_modules(reachable)
        engine = self._new_engine(seed_modules=reachable - dirty_before)
        result = engine.analyze_module(module_name, statements, initial_env=initial_env)
        recomputed = tuple(sorted(name for name in dirty_before if name in self._modules))
        for name in recomputed:
            summary = engine.module_summary(name)
            self._summary_cache[name] = IncrementalModuleSummary(
                module_name=name,
                summary=summary,
                revisions=self._reachable_revisions(name),
            )
            self._dirty_modules.discard(name)
        reused = tuple(
            sorted(
                name
                for name in reachable
                if name not in dirty_before and name in self._summary_cache
                and self._cached_summary_valid(name, self._summary_cache.get(name))
            )
        )
        return IncrementalAnalysisResult(
            module_name=module_name,
            result=result,
            reused_modules=reused,
            recomputed_modules=recomputed,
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

    def _cached_summary_valid(self, module_name: str, cached: IncrementalModuleSummary | None) -> bool:
        if cached is None:
            return False
        if module_name in self._dirty_modules:
            return False
        return cached.revisions == self._reachable_revisions(module_name)

    def _dirty_or_stale_modules(self, module_names: Iterable[str]) -> set[str]:
        result: set[str] = set()
        for name in module_names:
            if name not in self._modules:
                continue
            cached = self._summary_cache.get(name)
            if (
                name in self._dirty_modules
                or cached is None
                or cached.revisions != self._reachable_revisions(name)
            ):
                result.add(name)
        return result

    def _replace_reverse_import_edges(
        self,
        module_name: str,
        old_imports: Iterable[str],
        new_imports: Iterable[str],
    ) -> None:
        for imported in old_imports:
            dependents = self._reverse_imports.get(imported)
            if dependents is None:
                continue
            dependents.discard(module_name)
            if not dependents:
                self._reverse_imports.pop(imported, None)
        for imported in new_imports:
            self._reverse_imports.setdefault(imported, set()).add(module_name)

    def _reachable_revisions(self, module_name: str) -> dict[str, int]:
        result: dict[str, int] = {}
        worklist = [module_name]
        while worklist:
            current = worklist.pop()
            if current in result:
                continue
            if current not in self._modules:
                continue
            result[current] = self._revisions.get(current, 0)
            worklist.extend(reversed(self._module_dependencies(self._modules[current])))
        return dict(sorted(result.items()))

    def _module_dependencies(self, module: ModuleDef) -> tuple[str, ...]:
        return module_import_dependencies(
            module,
            self._modules,
            include_symbol_prefix_candidates=True,
        )
