"""Explicit responsibility implementations for the TypeFlow incremental session."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Protocol, TypeVar, cast

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import AbstractValue, BindingFact, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine
from typeflow.engine_api import TypeFlowEngineAPI, TypeFlowEngineFactory
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionParam,
    FunctionSummary,
    ModuleDef,
    ModuleSummary,
    module_import_dependencies,
)
from typeflow.incremental_models import (
    NO_STATIC_CONST,
    UNSET_OPTION,
    UNSUPPORTED_STATIC_SIGNATURE,
    IncrementalAnalysisResult,
    IncrementalModuleSummary,
    hashable,
)
from typeflow.model import Stmt
from typeflow.policy import TypeFlowPolicy
from typeflow.types import type_members_from_storage_type

__all__: list[str] = ["TypeFlowIncrementalSession"]

_MapKey = TypeVar("_MapKey")
_MapValue = TypeVar("_MapValue")


class _IncrementalEngineAPI(TypeFlowEngineAPI, Protocol):
    """Internal engine capabilities required for incremental summary replay."""

    functions: dict[str, list[FunctionDef]]
    _summaries: dict[FunctionKey, FunctionSummary]

    def _solve_function_summary(
        self,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue: ...

    def _specialize_function(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionDef: ...

    def _param_signature_item(self, param: FunctionParam) -> str | None: ...


class TypeFlowIncrementalSession:
    """Manage module dependencies, cached summaries, and incremental recomputation."""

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
        self._functions: tuple[FunctionDef, ...] = tuple(functions)
        self._classes: tuple[ClassDef, ...] = tuple(classes)
        self._interfaces: tuple[InterfaceDef, ...] = tuple(interfaces)
        self._type_aliases: dict[str, str] = dict(type_aliases or {})
        self._policy: TypeFlowPolicy | None = policy
        self._max_summary_iterations: int = max_summary_iterations
        self._definitions_revision: int = 0
        self._options_revision: int = 0
        self._revisions: dict[str, int] = {}
        self._reverse_imports: dict[str, set[str]] = {}
        self._dirty_modules: set[str] = set()
        self._summary_cache: dict[str, IncrementalModuleSummary] = {}
        for module in modules:
            self.update_module(module)

    @property
    def dirty_modules(self) -> tuple[str, ...]:
        """Provide the TypeFlow dirty_modules operation."""
        return tuple(sorted(self._dirty_modules))

    @property
    def module_revisions(self) -> dict[str, int]:
        """Provide the TypeFlow module_revisions operation."""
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
        if policy is not UNSET_OPTION:
            assert policy is None or isinstance(policy, TypeFlowPolicy)
            if policy != self._policy:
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
        _ = self._summary_cache.pop(module_name, None)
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
            assert cached is not None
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
                    _ = self._cache_module_summary(name, engine_summary)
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

    def _new_engine(self, *, seed_modules: Iterable[str] = ()) -> _IncrementalEngineAPI:
        engine_factory = cast(TypeFlowEngineFactory, cast(object, TypeFlowEngine))
        engine = cast(
            _IncrementalEngineAPI,
            engine_factory(
                functions=self._functions,
                modules=tuple(self._modules.values()),
                classes=self._classes,
                interfaces=self._interfaces,
                type_aliases=self._type_aliases,
                policy=self._policy,
                max_summary_iterations=self._max_summary_iterations,
            ),
        )
        for module_name in sorted(seed_modules):
            cached = self._summary_cache.get(module_name)
            if self._cached_summary_valid(module_name, cached):
                assert cached is not None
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
                    assert cached is not None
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
        engine: _IncrementalEngineAPI,
        module_name: str,
        *,
        previous: ModuleSummary | None = None,
    ) -> ModuleSummary:
        if previous is not None:
            self._replay_previous_function_summaries(engine, module_name, previous)
        return engine.module_summary(module_name)

    def _replay_previous_function_summaries(
        self,
        engine: _IncrementalEngineAPI,
        module_name: str,
        previous: ModuleSummary,
    ) -> None:
        for summary in previous.function_summaries:
            key = summary.key
            if key.module != module_name:
                continue
            args = self._args_for_summary_key(key)
            if args is None:
                continue
            function = self._function_for_summary_key(engine, module_name, key, args)
            if function is None:
                continue
            # Cross-responsibility host contract.
            summaries = engine._summaries  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            solve_function_summary = engine._solve_function_summary  # pyright: ignore[reportPrivateUsage]
            summaries[key] = FunctionSummary(key=key)
            try:
                _ = solve_function_summary(function, key, args)
            except (TypeFlowError, ValueError):
                _ = summaries.pop(key, None)

    def _function_for_summary_key(
        self,
        engine: _IncrementalEngineAPI,
        module_name: str,
        key: FunctionKey,
        args: list[AbstractValue],
    ) -> FunctionDef | None:
        # Cross-responsibility host contract.
        specialize_function = engine._specialize_function  # pyright: ignore[reportPrivateUsage]
        lookup_names = (f"{module_name}.{key.name}", key.name)
        for lookup_name in lookup_names:
            for function in engine.functions.get(lookup_name, ()):
                if function.module != module_name:
                    continue
                if (
                    self._function_param_signature(engine, function)
                    == key.param_signature
                ):
                    return function
                if not function.type_params:
                    continue
                try:
                    specialized = specialize_function(function, args)
                except (TypeFlowError, ValueError):
                    continue
                if (
                    self._function_param_signature(engine, specialized)
                    == key.param_signature
                ):
                    return specialized
        return None

    def _function_param_signature(
        self, engine: _IncrementalEngineAPI, function: FunctionDef
    ) -> tuple[str | None, ...]:
        # Cross-responsibility host contract.
        param_signature_item = engine._param_signature_item  # pyright: ignore[reportPrivateUsage]
        return tuple(param_signature_item(param) for param in function.params)

    def _args_for_summary_key(self, key: FunctionKey) -> list[AbstractValue] | None:
        args = [
            self._abstract_arg_from_storage_type(storage_type)
            for storage_type in key.arg_storage_types
        ]
        for index, static_value in enumerate(key.arg_static_values):
            if not static_value:
                continue
            if index >= len(args):
                return None
            const_value = self._const_value_from_static_signature(static_value)
            if const_value is UNSUPPORTED_STATIC_SIGNATURE:
                return None
            args[index] = self._abstract_arg_from_storage_type(
                key.arg_storage_types[index],
                const_value=const_value,
            )
        return args

    def _abstract_arg_from_storage_type(
        self,
        storage_type: str,
        *,
        const_value: object = NO_STATIC_CONST,
    ) -> AbstractValue:
        value = AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(storage_type)),
            storage_type=storage_type,
            origin=f"incremental replay arg {storage_type}",
        )
        if const_value is not NO_STATIC_CONST:
            return replace(value, const_value=const_value)
        return value

    def _const_value_from_static_signature(self, signature: str) -> object:
        if signature.startswith("("):
            return self._tuple_const_value_from_static_signature(signature)
        storage_signature = self._split_top_level_storage_signature(signature)
        if storage_signature is not None:
            storage_type, inner_signature = storage_signature
            inner = self._const_value_from_static_signature(inner_signature)
            if inner is UNSUPPORTED_STATIC_SIGNATURE:
                return UNSUPPORTED_STATIC_SIGNATURE
            return self._abstract_arg_from_storage_type(storage_type, const_value=inner)
        try:
            return cast(object, ast.literal_eval(signature))
        except (SyntaxError, ValueError):
            return UNSUPPORTED_STATIC_SIGNATURE

    def _tuple_const_value_from_static_signature(self, signature: str) -> object:
        try:
            value = cast(object, ast.literal_eval(signature))
        except (SyntaxError, ValueError):
            value = UNSUPPORTED_STATIC_SIGNATURE
        if isinstance(value, tuple):
            return cast(tuple[object, ...], value)
        if value is not UNSUPPORTED_STATIC_SIGNATURE:
            return UNSUPPORTED_STATIC_SIGNATURE
        if not signature.endswith(")"):
            return UNSUPPORTED_STATIC_SIGNATURE
        body = signature[1:-1]
        if not body:
            return ()
        entries: list[object] = []
        for item in self._split_top_level_static_items(body):
            const_value = self._const_value_from_static_signature(item)
            if const_value is UNSUPPORTED_STATIC_SIGNATURE:
                return UNSUPPORTED_STATIC_SIGNATURE
            entries.append(const_value)
        return tuple(entries)

    def _split_top_level_storage_signature(
        self, signature: str
    ) -> tuple[str, str] | None:
        quote: str | None = None
        escaped = False
        paren_depth = 0
        bracket_depth = 0
        for index, char in enumerate(signature):
            if quote is not None:
                if escaped:
                    escaped = False
                    continue
                if char == "\\":
                    escaped = True
                    continue
                if char == quote:
                    quote = None
                continue
            if char in {"'", '"'}:
                quote = char
                continue
            if char == "(":
                paren_depth += 1
                continue
            if char == ")":
                paren_depth -= 1
                if paren_depth < 0:
                    return None
                continue
            if char == "[":
                bracket_depth += 1
                continue
            if char == "]":
                bracket_depth -= 1
                if bracket_depth < 0:
                    return None
                continue
            if char == ":" and paren_depth == 0 and bracket_depth == 0:
                storage_type = signature[:index]
                inner_signature = signature[index + 1 :]
                if not storage_type or not inner_signature:
                    return None
                return storage_type, inner_signature
        return None

    def _split_top_level_static_items(self, body: str) -> tuple[str, ...]:
        items: list[str] = []
        start = 0
        quote: str | None = None
        escaped = False
        paren_depth = 0
        bracket_depth = 0
        for index, char in enumerate(body):
            if quote is not None:
                if escaped:
                    escaped = False
                    continue
                if char == "\\":
                    escaped = True
                    continue
                if char == quote:
                    quote = None
                continue
            if char in {"'", '"'}:
                quote = char
                continue
            if char == "(":
                paren_depth += 1
                continue
            if char == ")":
                paren_depth -= 1
                continue
            if char == "[":
                bracket_depth += 1
                continue
            if char == "]":
                bracket_depth -= 1
                continue
            if char == "," and paren_depth == 0 and bracket_depth == 0:
                items.append(body[start:index])
                start = index + 1
        items.append(body[start:])
        return tuple(item.strip() for item in items if item.strip())

    def _dependency_first_order(self, module_name: str) -> tuple[str, ...]:
        order: list[str] = []
        visiting: set[str] = set()
        seen: set[str] = set()

        def visit(name: str) -> None:
            if name in seen:
                return
            if name in visiting:
                return
            visiting.add(name)
            module = self._modules.get(name)
            if module is not None:
                for dependency in self._module_dependencies(module):
                    visit(dependency)
            visiting.remove(name)
            seen.add(name)
            order.append(name)

        visit(module_name)
        return tuple(order)

    def _reachable_dependency_signatures(self, module_name: str) -> dict[str, object]:
        signatures: dict[str, object] = {}
        for name in self._reachable_revisions(module_name):
            if name == module_name:
                continue
            cached = self._summary_cache.get(name)
            if cached is not None:
                signatures[name] = self._module_summary_signature(cached.summary)
        return dict(sorted(signatures.items()))

    def _cached_summary_signature(
        self, cached: IncrementalModuleSummary | None
    ) -> object:
        if cached is None:
            return None
        return self._module_summary_signature(cached.summary)

    def _binding_map_signature(self, values: Mapping[_MapKey, BindingFact]) -> object:
        return tuple(
            sorted(
                (
                    (key, self._binding_signature(value))
                    for key, value in values.items()
                ),
                key=lambda item: repr(item[0]),
            )
        )

    def _value_map_signature(self, values: Mapping[_MapKey, AbstractValue]) -> object:
        return tuple(
            sorted(
                ((key, self._value_signature(value)) for key, value in values.items()),
                key=lambda item: repr(item[0]),
            )
        )

    def _stable_set_signature(self, values: Iterable[object]) -> object:
        return tuple(sorted(values, key=repr))

    def _plain_map_signature(self, values: Mapping[_MapKey, _MapValue]) -> object:
        return tuple(sorted(values.items(), key=lambda item: repr(item[0])))

    def _module_summary_signature(self, summary: ModuleSummary) -> object:
        return (
            summary.name,
            tuple(summary.imports),
            self._binding_map_signature(summary.globals),
            tuple(
                self._function_summary_signature(item)
                for item in summary.function_summaries
            ),
            self._env_signature(summary.env),
        )

    def _env_signature(self, env: TypeEnv) -> object:
        return (
            env.reachable,
            self._binding_map_signature(env.bindings),
            self._value_map_signature(env.field_facts),
            self._value_map_signature(env.maybe_field_facts),
            self._value_map_signature(env.param_index_write_facts),
            self._value_map_signature(env.maybe_param_index_write_facts),
            self._value_map_signature(env.param_field_index_write_facts),
            self._value_map_signature(env.maybe_param_field_index_write_facts),
            self._value_map_signature(env.param_index_field_write_facts),
            self._value_map_signature(env.maybe_param_index_field_write_facts),
            self._value_map_signature(env.param_field_index_field_write_facts),
            self._value_map_signature(env.maybe_param_field_index_field_write_facts),
            self._stable_set_signature(env.global_declarations),
            self._stable_set_signature(env.nonlocal_declarations),
            self._stable_set_signature(env.deleted_object_ids),
            self._stable_set_signature(env.maybe_deleted_object_ids),
            self._stable_set_signature(env.deleted_param_child_paths),
            self._stable_set_signature(env.maybe_deleted_param_child_paths),
            self._plain_map_signature(env.allocation_generations),
        )

    def _function_summary_signature(self, summary: FunctionSummary) -> object:
        return (
            summary.key,
            summary.status,
            summary.iterations,
            self._value_signature(summary.return_value),
            summary.return_param,
            summary.return_param_contained,
            summary.return_param_field,
            summary.return_param_field_path,
            summary.return_param_field_index,
            summary.return_param_field_index_param,
            summary.return_param_field_index_param_field,
            summary.return_param_field_index_field,
            summary.return_param_contained_field,
            summary.return_param_index,
            summary.return_param_index_param,
            summary.return_param_index_param_field,
            summary.return_param_index_field,
            summary.return_deref_param,
            summary.param_names,
            summary.effects,
            self._binding_map_signature(summary.global_writes),
            self._binding_map_signature(summary.maybe_global_writes),
            self._binding_map_signature(summary.captured_writes),
            self._value_map_signature(summary.param_field_writes),
            self._value_map_signature(summary.maybe_param_field_writes),
            self._value_map_signature(summary.param_index_writes),
            self._value_map_signature(summary.maybe_param_index_writes),
            self._value_map_signature(summary.param_field_index_writes),
            self._value_map_signature(summary.maybe_param_field_index_writes),
            self._value_map_signature(summary.param_index_field_writes),
            self._value_map_signature(summary.maybe_param_index_field_writes),
            self._value_map_signature(summary.param_field_index_field_writes),
            self._value_map_signature(summary.maybe_param_field_index_field_writes),
            self._value_map_signature(summary.param_contained_field_writes),
            self._value_map_signature(summary.maybe_param_contained_field_writes),
            self._value_map_signature(summary.return_field_writes),
            self._value_map_signature(summary.maybe_return_field_writes),
            self._stable_set_signature(summary.param_deletes),
            self._stable_set_signature(summary.maybe_param_deletes),
            self._stable_set_signature(summary.param_field_deletes),
            self._stable_set_signature(summary.param_index_deletes),
            self._stable_set_signature(summary.param_field_index_deletes),
            self._stable_set_signature(summary.param_index_field_deletes),
            self._stable_set_signature(summary.param_field_index_field_deletes),
            self._stable_set_signature(summary.maybe_param_field_deletes),
            self._stable_set_signature(summary.maybe_param_index_deletes),
            self._stable_set_signature(summary.maybe_param_field_index_deletes),
            self._stable_set_signature(summary.maybe_param_index_field_deletes),
            self._stable_set_signature(summary.maybe_param_field_index_field_deletes),
        )

    def _binding_signature(self, binding: BindingFact) -> object:
        return (
            binding.name,
            binding.declared_type,
            binding.storage_type,
            self._value_signature(binding.value),
            binding.scope,
            binding.initialized,
            binding.escaped,
            binding.value_escaped,
            tuple(sorted(binding.escaped_local_ref_targets)),
            binding.deleted,
            binding.moved,
            binding.version,
        )

    def _value_signature(self, value: AbstractValue) -> object:
        return (
            value.type_set,
            value.storage_type,
            value.current_type,
            self._stable_set_signature(value.object_ids),
            self._stable_set_signature(value.contained_object_ids),
            self._stable_set_signature(value.ref_targets),
            self._stable_set_signature(value.borrow_targets),
            self._stable_set_signature(value.lvalue_targets),
            self._stable_set_signature(value.local_ref_targets),
            self._stable_set_signature(value.param_ref_targets),
            self._stable_set_signature(value.callable_ids),
            value.lazy_iterator_effects,
            value.const_value
            if hashable(value.const_value)
            else repr(value.const_value),
            value.variant,
            value.certainty,
        )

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
            _ = dependents.discard(module_name)
            if not dependents:
                _ = self._reverse_imports.pop(imported, None)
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
