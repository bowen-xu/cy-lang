"""TypeFlowIncrementalSession 的第 2 个有界职责分片。"""

from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import replace
from typing import Any

__all__: list[str] = [
    "TypeFlowIncrementalSessionPart02",
]

from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary, ModuleSummary
from typeflow.incremental import (
    NO_STATIC_CONST,
    UNSUPPORTED_STATIC_SIGNATURE,
    IncrementalModuleSummary,
)
from typeflow.types import type_members_from_storage_type


class TypeFlowIncrementalSessionPart02:
    """保留原协作类方法契约的内部实现分片。"""

    def _replay_previous_function_summaries(
        self,
        engine: TypeFlowEngine,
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
            engine._summaries[key] = FunctionSummary(key=key)
            try:
                engine._solve_function_summary(function, key, args)
            except (TypeFlowError, ValueError):
                engine._summaries.pop(key, None)

    def _function_for_summary_key(
        self,
        engine: TypeFlowEngine,
        module_name: str,
        key: FunctionKey,
        args: list[AbstractValue],
    ) -> FunctionDef | None:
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
                    specialized = engine._specialize_function(function, args)
                except (TypeFlowError, ValueError):
                    continue
                if (
                    self._function_param_signature(engine, specialized)
                    == key.param_signature
                ):
                    return specialized
        return None

    def _function_param_signature(
        self, engine: TypeFlowEngine, function: FunctionDef
    ) -> tuple[str | None, ...]:
        return tuple(engine._param_signature_item(param) for param in function.params)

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
            return ast.literal_eval(signature)
        except (SyntaxError, ValueError):
            return UNSUPPORTED_STATIC_SIGNATURE

    def _tuple_const_value_from_static_signature(self, signature: str) -> object:
        try:
            value = ast.literal_eval(signature)
        except (SyntaxError, ValueError):
            value = UNSUPPORTED_STATIC_SIGNATURE
        if isinstance(value, tuple):
            return value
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

    def _binding_map_signature(self, values: dict[Any, Any]) -> object:
        return tuple(
            sorted(
                (
                    (key, self._binding_signature(value))
                    for key, value in values.items()
                ),
                key=lambda item: repr(item[0]),
            )
        )

    def _value_map_signature(self, values: dict[Any, AbstractValue]) -> object:
        return tuple(
            sorted(
                ((key, self._value_signature(value)) for key, value in values.items()),
                key=lambda item: repr(item[0]),
            )
        )

    def _stable_set_signature(self, values: Iterable[Any]) -> object:
        return tuple(sorted(values, key=repr))

    def _plain_map_signature(self, values: dict[Any, Any]) -> object:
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
