"""TypeFlow symbol lookup and annotation visibility responsibilities."""

from __future__ import annotations

__all__ = ["SymbolResolution"]

from collections.abc import Callable, Iterable
from typing import Protocol

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    FunctionDef,
    ModuleDef,
    module_import_dependencies,
)
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
    storage_type_from_members,
    type_members_from_storage_type,
)


class _SymbolResolutionHost(Protocol):
    """Minimal host contract required for symbol, module, and annotation visibility analysis."""

    _initializing_module_globals: bool
    current_module: str | None = None
    _initialize_module: Callable[[str], TypeEnv]
    functions: dict[str, list[FunctionDef]]
    modules: dict[str, ModuleDef]
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]
    _lambda_captures: dict[str, frozenset[str]]
    _classes_by_qualified_name: dict[str, ClassDef]
    _interfaces_by_qualified_name: dict[str, InterfaceDef]
    type_resolver: TypeAliasResolver
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _canonical_class_value_name: Callable[..., str]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _closed_class_value_name: Callable[..., str]
    _interface_constraint: Callable[..., tuple[str, dict[str, str]]]
    _lookup_interface_by_name: Callable[..., InterfaceDef | None]
    _validate_interface_constraint_keys: Callable[..., None]
    _interface_associated_types: Callable[..., dict[str, str | None]]
    _class_defs: Callable[..., tuple[ClassDef, ...]]
    _class_mro: Callable[..., tuple[ClassDef, ...]]

    _module_init_summary_base_env: Callable[..., TypeEnv | None]
    _function_base_env: Callable[..., TypeEnv]
    _function_lookup_name: Callable[..., str]
    _resolve_function_lookup: Callable[..., str | None]
    _unique_imported_function_lookup: Callable[..., str | None]
    _static_function_value: Callable[..., AbstractValue | None]
    _static_function_callable_id: Callable[..., str]
    _function_value_annotation: Callable[..., str]
    _resolve_import_alias_name: Callable[..., str]
    _resolve_import_alias_type: Callable[..., TypeKey]
    _normalize_import_alias_annotation: Callable[..., str]
    _current_module_defines_symbol: Callable[..., bool]
    _wildcard_import_symbol_name: Callable[..., str | None]
    _module_exports_symbol: Callable[..., bool]
    _combined_type_aliases: Callable[..., dict[str, str]]
    _alias_module: Callable[..., str | None]
    _alias_lookup_key: Callable[..., str | None]
    _check_alias_annotation_visible: Callable[..., None]
    _alias_refs_in_annotation: Callable[..., tuple[str, ...]]
    _validate_type_aliases: Callable[..., None]
    _resolve_annotation: Callable[..., str | None]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _resolve_annotation_storage: Callable[..., str]
    _close_class_defaults_in_type_key: Callable[..., TypeKey]
    _validate_vref_annotation: Callable[..., None]
    _validate_vref_member: Callable[..., None]
    _check_type_annotation_visible: Callable[..., None]
    _check_type_visible: Callable[..., None]
    _check_type_key_class_bounds: Callable[..., None]
    _check_class_type_key_bounds: Callable[..., None]
    _check_function_visible: Callable[..., None]
    _qualified_lookup_module_name: Callable[..., str]
    _module_dependencies: Callable[..., tuple[str, ...]]
    _validate_class_inheritance: Callable[..., None]


class SymbolResolution:
    """Resolve functions, module symbols, aliases, and visible type annotations."""

    def _module_init_summary_base_env(
        self: _SymbolResolutionHost,
        function: FunctionDef,
        env: TypeEnv | None,
    ) -> TypeEnv | None:
        """Provide the current global environment for same-module calls during module initialization."""
        initializing_module_globals = (
            # Cross-responsibility host contract.
            self._initializing_module_globals  # pyright: ignore[reportPrivateUsage]
        )

        if (
            env is not None
            and initializing_module_globals
            and function.module == self.current_module
        ):
            return env
        return None

    def _function_base_env(
        self: _SymbolResolutionHost, function: FunctionDef
    ) -> TypeEnv:
        initialize_module = (
            # Cross-responsibility host contract.
            self._initialize_module  # pyright: ignore[reportPrivateUsage]
        )
        env = (
            TypeEnv() if function.module is None else initialize_module(function.module)
        )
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

    def _function_lookup_name(
        self: _SymbolResolutionHost, function: FunctionDef
    ) -> str:
        return (
            f"{function.module}.{function.name}" if function.module else function.name
        )

    def _resolve_function_lookup(self: _SymbolResolutionHost, name: str) -> str | None:
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        unique_imported_function_lookup = (
            # Cross-responsibility host contract.
            self._unique_imported_function_lookup  # pyright: ignore[reportPrivateUsage]
        )
        name = resolve_import_alias_name(name)
        if name in self.functions:
            return name
        if self.current_module is not None:
            module_name = f"{self.current_module}.{name}"
            if module_name in self.functions:
                return module_name
            if "." not in name:
                imported = unique_imported_function_lookup(name)
                if imported is not None:
                    return imported
        return None

    def _unique_imported_function_lookup(
        self: _SymbolResolutionHost, name: str
    ) -> str | None:
        module_dependencies = (
            # Cross-responsibility host contract.
            self._module_dependencies  # pyright: ignore[reportPrivateUsage]
        )
        if self.current_module is None:
            return None
        current = self.modules.get(self.current_module) if self.current_module else None
        if current is None:
            return None
        matches = tuple(
            f"{imported}.{name}"
            for imported in module_dependencies(current)
            if f"{imported}.{name}" in self.functions
        )
        return matches[0] if len(matches) == 1 else None

    def _static_function_value(
        self: _SymbolResolutionHost, name: str
    ) -> AbstractValue | None:
        resolve_function_lookup = (
            # Cross-responsibility host contract.
            self._resolve_function_lookup  # pyright: ignore[reportPrivateUsage]
        )
        function_value_annotation = (
            # Cross-responsibility host contract.
            self._function_value_annotation  # pyright: ignore[reportPrivateUsage]
        )
        static_function_callable_id = (
            # Cross-responsibility host contract.
            self._static_function_callable_id  # pyright: ignore[reportPrivateUsage]
        )
        lambda_defs = (
            # Cross-responsibility host contract.
            self._lambda_defs  # pyright: ignore[reportPrivateUsage]
        )
        function_base_env = (
            # Cross-responsibility host contract.
            self._function_base_env  # pyright: ignore[reportPrivateUsage]
        )
        lambda_captures = (
            # Cross-responsibility host contract.
            self._lambda_captures  # pyright: ignore[reportPrivateUsage]
        )
        lookup_name = resolve_function_lookup(name)
        if lookup_name is None:
            return None
        members: list[TypeKey] = []
        callable_ids: list[str] = []
        for index, function in enumerate(self.functions.get(lookup_name, ())):
            param_types = tuple(
                function_value_annotation(function, param.annotation)
                for param in function.params
            )
            return_type = function_value_annotation(
                function, function.return_annotation
            )
            members.append(
                parse_type(f"callable[[{', '.join(param_types)}], {return_type}]")
            )
            callable_id = static_function_callable_id(lookup_name, index)
            lambda_defs[callable_id] = (
                function,
                function_base_env(function),
            )
            lambda_captures[callable_id] = frozenset()
            callable_ids.append(callable_id)
        if not members:
            return None
        type_set = TypeSet.from_iterable(members)
        return AbstractValue.from_type_set(
            type_set,
            storage_type=str(storage_type_from_members(tuple(members))),
            callable_ids=callable_ids,
            origin=f"function value {lookup_name}",
        )

    def _static_function_callable_id(
        self: _SymbolResolutionHost, lookup_name: str, index: int
    ) -> str:
        return f"function:{lookup_name}:{index}"

    def _function_value_annotation(
        self: _SymbolResolutionHost, function: FunctionDef, annotation: str | None
    ) -> str:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if annotation is None:
            return "unknown"
        previous_module = self.current_module
        object.__setattr__(self, "current_module", function.module)
        try:
            return resolve_annotation(annotation) or "unknown"
        finally:
            object.__setattr__(self, "current_module", previous_module)

    def _resolve_import_alias_name(self: _SymbolResolutionHost, name: str) -> str:
        current_module_defines_symbol = (
            # Cross-responsibility host contract.
            self._current_module_defines_symbol  # pyright: ignore[reportPrivateUsage]
        )
        wildcard_import_symbol_name = (
            # Cross-responsibility host contract.
            self._wildcard_import_symbol_name  # pyright: ignore[reportPrivateUsage]
        )
        if self.current_module is None:
            return name
        current = self.modules.get(self.current_module) if self.current_module else None
        if current is None:
            return name
        if "." not in name:
            imported = current.import_symbols.get(name)
            if imported is not None:
                return imported
            if current_module_defines_symbol(name):
                return name
            wildcard = wildcard_import_symbol_name(name, current)
            return wildcard or name
        if not current.import_aliases:
            return name
        prefix, rest = name.split(".", 1)
        target = current.import_aliases.get(prefix)
        if target is None:
            return name
        return f"{target}.{rest}"

    def _resolve_import_alias_type(
        self: _SymbolResolutionHost, typ: TypeKey
    ) -> TypeKey:
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        if typ.args:
            return TypeKey(
                typ.kind,
                name=resolve_import_alias_name(typ.name)
                if typ.name is not None
                else None,
                args=tuple(resolve_import_alias_type(arg) for arg in typ.args),
                module=resolve_import_alias_name(typ.module)
                if typ.module is not None
                else None,
            )
        if typ.kind == TypeKind.CLASS and typ.name is not None:
            return TypeKey(
                typ.kind,
                name=resolve_import_alias_name(typ.name),
                module=typ.module,
            )
        return typ

    def _normalize_import_alias_annotation(
        self: _SymbolResolutionHost, annotation: str
    ) -> str:
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        return str(resolve_import_alias_type(parse_type(annotation)))

    def _current_module_defines_symbol(self: _SymbolResolutionHost, name: str) -> bool:
        module_exports_symbol = (
            # Cross-responsibility host contract.
            self._module_exports_symbol  # pyright: ignore[reportPrivateUsage]
        )
        if self.current_module is None:
            return False
        return module_exports_symbol(self.current_module, name)

    def _wildcard_import_symbol_name(
        self: _SymbolResolutionHost, name: str, module: ModuleDef
    ) -> str | None:
        module_exports_symbol = (
            # Cross-responsibility host contract.
            self._module_exports_symbol  # pyright: ignore[reportPrivateUsage]
        )
        matches = [
            f"{imported}.{name}"
            for imported in module.import_wildcards
            if module_exports_symbol(imported, name)
        ]
        if not matches:
            return None
        unique = tuple(dict.fromkeys(matches))
        if len(unique) > 1:
            raise TypeFlowError(
                f"wildcard import name '{name}' is ambiguous: {', '.join(unique)}"
            )
        return matches[0]

    def _module_exports_symbol(
        self: _SymbolResolutionHost, module_name: str, name: str
    ) -> bool:
        classes_by_qualified_name = (
            # Cross-responsibility host contract.
            self._classes_by_qualified_name  # pyright: ignore[reportPrivateUsage]
        )
        interfaces_by_qualified_name = (
            # Cross-responsibility host contract.
            self._interfaces_by_qualified_name  # pyright: ignore[reportPrivateUsage]
        )
        qualified = f"{module_name}.{name}"
        if qualified in self.functions:
            return True
        if qualified in classes_by_qualified_name:
            return True
        if qualified in interfaces_by_qualified_name:
            return True
        return qualified in self.type_resolver.aliases

    def _combined_type_aliases(
        self: _SymbolResolutionHost,
        type_aliases: dict[str, str] | None,
        modules: Iterable[ModuleDef],
    ) -> dict[str, str]:
        aliases = dict(type_aliases or {})
        for module in modules:
            for name, target in module.type_aliases.items():
                key = name if "." in name else f"{module.name}.{name}"
                aliases[key] = target
        return aliases

    def _alias_module(self: _SymbolResolutionHost, alias: str) -> str | None:
        if "." not in alias:
            return None
        return alias.rsplit(".", 1)[0]

    def _alias_lookup_key(self: _SymbolResolutionHost, name: str) -> str | None:
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        if name in self.type_resolver.aliases:
            return name
        resolved_name = resolve_import_alias_name(name)
        if resolved_name in self.type_resolver.aliases:
            return resolved_name
        if self.current_module is not None and "." not in name:
            qualified = f"{self.current_module}.{name}"
            if qualified in self.type_resolver.aliases:
                return qualified
        return None

    def _check_alias_annotation_visible(
        self: _SymbolResolutionHost, annotation: str
    ) -> None:
        alias_refs_in_annotation = (
            # Cross-responsibility host contract.
            self._alias_refs_in_annotation  # pyright: ignore[reportPrivateUsage]
        )
        alias_lookup_key = (
            # Cross-responsibility host contract.
            self._alias_lookup_key  # pyright: ignore[reportPrivateUsage]
        )
        module_dependencies = (
            # Cross-responsibility host contract.
            self._module_dependencies  # pyright: ignore[reportPrivateUsage]
        )
        if self.current_module is None:
            return
        for alias in alias_refs_in_annotation(annotation):
            key = alias_lookup_key(alias)
            if key is None or "." not in key:
                continue
            module_name = key.rsplit(".", 1)[0]
            if module_name == self.current_module:
                continue
            current = self.modules.get(self.current_module)
            if current is not None and module_name in module_dependencies(current):
                continue
            raise TypeFlowError(
                f"module '{self.current_module}' cannot use type alias '{key}' without import"
            )

    def _alias_refs_in_annotation(
        self: _SymbolResolutionHost, annotation: str
    ) -> tuple[str, ...]:
        try:
            root = parse_type(annotation)
        except (TypeError, ValueError):
            return ()
        refs: list[str] = []

        def visit(typ: TypeKey) -> None:
            if typ.kind == TypeKind.CLASS and typ.name:
                refs.append(typ.name)
            for arg in typ.args:
                visit(arg)

        visit(root)
        return tuple(refs)

    def _validate_type_aliases(self: _SymbolResolutionHost) -> None:
        alias_module = (
            # Cross-responsibility host contract.
            self._alias_module  # pyright: ignore[reportPrivateUsage]
        )
        try:
            for alias in self.type_resolver.aliases:
                _ = self.type_resolver.resolve(alias, module=alias_module(alias))
        except ValueError as exc:
            raise TypeFlowError(str(exc)) from exc

    def _resolve_annotation(
        self: _SymbolResolutionHost, annotation: str | None
    ) -> str | None:
        check_alias_annotation_visible = (
            # Cross-responsibility host contract.
            self._check_alias_annotation_visible  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation_storage = (
            # Cross-responsibility host contract.
            self._resolve_annotation_storage  # pyright: ignore[reportPrivateUsage]
        )
        check_type_annotation_visible = (
            # Cross-responsibility host contract.
            self._check_type_annotation_visible  # pyright: ignore[reportPrivateUsage]
        )
        validate_vref_annotation = (
            # Cross-responsibility host contract.
            self._validate_vref_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if annotation is None:
            return None
        check_alias_annotation_visible(annotation)
        resolved = resolve_annotation_storage(annotation)
        check_type_annotation_visible(resolved)
        validate_vref_annotation(resolved)
        return resolved

    def _annotation_members(
        self: _SymbolResolutionHost, annotation: str
    ) -> tuple[TypeKey, ...]:
        check_alias_annotation_visible = (
            # Cross-responsibility host contract.
            self._check_alias_annotation_visible  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation_storage = (
            # Cross-responsibility host contract.
            self._resolve_annotation_storage  # pyright: ignore[reportPrivateUsage]
        )
        check_type_annotation_visible = (
            # Cross-responsibility host contract.
            self._check_type_annotation_visible  # pyright: ignore[reportPrivateUsage]
        )
        validate_vref_annotation = (
            # Cross-responsibility host contract.
            self._validate_vref_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_alias_annotation_visible(annotation)
        resolved = resolve_annotation_storage(annotation)
        check_type_annotation_visible(resolved)
        validate_vref_annotation(resolved)
        return self.type_resolver.members(resolved, module=self.current_module)

    def _resolve_annotation_storage(
        self: _SymbolResolutionHost, annotation: str
    ) -> str:
        normalize_import_alias_annotation = (
            # Cross-responsibility host contract.
            self._normalize_import_alias_annotation  # pyright: ignore[reportPrivateUsage]
        )
        close_class_defaults_in_type_key = (
            # Cross-responsibility host contract.
            self._close_class_defaults_in_type_key  # pyright: ignore[reportPrivateUsage]
        )
        resolved = self.type_resolver.storage_type(
            annotation, module=self.current_module
        )
        normalized = normalize_import_alias_annotation(resolved)
        if normalized != resolved:
            normalized = self.type_resolver.storage_type(
                normalized, module=self.current_module
            )
            normalized = normalize_import_alias_annotation(normalized)
        return str(close_class_defaults_in_type_key(parse_type(normalized)))

    def _close_class_defaults_in_type_key(
        self: _SymbolResolutionHost, typ: TypeKey
    ) -> TypeKey:
        close_class_defaults_in_type_key = (
            # Cross-responsibility host contract.
            self._close_class_defaults_in_type_key  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_arg_bindings = (
            # Cross-responsibility host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        closed_class_value_name = (
            # Cross-responsibility host contract.
            self._closed_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        closed_args = tuple(close_class_defaults_in_type_key(arg) for arg in typ.args)
        if typ.kind != TypeKind.CLASS or not typ.name:
            if closed_args == typ.args:
                return typ
            return TypeKey(typ.kind, name=typ.name, args=closed_args, module=typ.module)
        class_name = str(
            TypeKey(typ.kind, name=typ.name, args=closed_args, module=typ.module)
        )
        class_def = lookup_class_by_name(class_name)
        if class_def is None or not class_def.type_params:
            if closed_args == typ.args:
                return typ
            return TypeKey(typ.kind, name=typ.name, args=closed_args, module=typ.module)
        canonical_name = canonical_class_value_name(class_name, class_def)
        bindings = class_type_arg_bindings(canonical_name, class_def)
        return parse_type(closed_class_value_name(canonical_name, class_def, bindings))

    def _validate_vref_annotation(self: _SymbolResolutionHost, annotation: str) -> None:
        validate_vref_member = (
            # Cross-responsibility host contract.
            self._validate_vref_member  # pyright: ignore[reportPrivateUsage]
        )
        for member in self.type_resolver.members(
            annotation, module=self.current_module
        ):
            validate_vref_member(member)

    def _validate_vref_member(self: _SymbolResolutionHost, member: TypeKey) -> None:
        validate_vref_member = (
            # Cross-responsibility host contract.
            self._validate_vref_member  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        validate_interface_constraint_keys = (
            # Cross-responsibility host contract.
            self._validate_interface_constraint_keys  # pyright: ignore[reportPrivateUsage]
        )
        interface_associated_types = (
            # Cross-responsibility host contract.
            self._interface_associated_types  # pyright: ignore[reportPrivateUsage]
        )
        if member.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for arg in member.args:
                validate_vref_member(arg)
            return
        if member.kind != TypeKind.VREF:
            return
        if not member.args:
            raise TypeFlowError("vref target type must be explicit")
        for inner in type_members_from_storage_type(member.args[0]):
            name = str(inner)
            interface_name, bindings = interface_constraint(name)
            if (
                lookup_class_by_name(name) is None
                and lookup_interface_by_name(interface_name) is None
            ):
                raise TypeFlowError(
                    f"vref target '{inner}' must be a class or interface surface"
                )
            if lookup_interface_by_name(interface_name) is not None:
                validate_interface_constraint_keys(name)
                missing = [
                    assoc_name
                    for assoc_name, default in interface_associated_types(
                        interface_name
                    ).items()
                    if default is None and assoc_name not in bindings
                ]
                if missing:
                    missing_names = ", ".join(missing)
                    raise TypeFlowError(
                        f"vref target '{inner}' is not closed; missing "
                        +
                        f"associated type binding(s): {missing_names}"
                    )

    def _check_type_annotation_visible(
        self: _SymbolResolutionHost, annotation: str
    ) -> None:
        check_type_visible = (
            # Cross-responsibility host contract.
            self._check_type_visible  # pyright: ignore[reportPrivateUsage]
        )
        if self.current_module is None:
            return
        for member in self.type_resolver.members(
            annotation, module=self.current_module
        ):
            check_type_visible(member)

    def _check_type_visible(self: _SymbolResolutionHost, typ: TypeKey) -> None:
        check_type_visible = (
            # Cross-responsibility host contract.
            self._check_type_visible  # pyright: ignore[reportPrivateUsage]
        )
        check_class_type_key_bounds = (
            # Cross-responsibility host contract.
            self._check_class_type_key_bounds  # pyright: ignore[reportPrivateUsage]
        )
        qualified_lookup_module_name = (
            # Cross-responsibility host contract.
            self._qualified_lookup_module_name  # pyright: ignore[reportPrivateUsage]
        )
        module_dependencies = (
            # Cross-responsibility host contract.
            self._module_dependencies  # pyright: ignore[reportPrivateUsage]
        )
        if typ.args:
            for arg in typ.args:
                check_type_visible(arg)
        check_class_type_key_bounds(typ)
        if typ.module is not None:
            module_name = typ.module
        elif typ.name and "." in typ.name:
            module_name = qualified_lookup_module_name(typ.name)
        else:
            return
        if module_name == self.current_module:
            return
        current = self.modules.get(self.current_module) if self.current_module else None
        if current is not None and module_name in module_dependencies(current):
            return
        raise TypeFlowError(
            f"module '{self.current_module}' cannot use type '{typ}' without import"
        )

    def _check_type_key_class_bounds(self: _SymbolResolutionHost, typ: TypeKey) -> None:
        check_type_key_class_bounds = (
            # Cross-responsibility host contract.
            self._check_type_key_class_bounds  # pyright: ignore[reportPrivateUsage]
        )
        check_class_type_key_bounds = (
            # Cross-responsibility host contract.
            self._check_class_type_key_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if typ.args:
            for arg in typ.args:
                check_type_key_class_bounds(arg)
        check_class_type_key_bounds(typ)

    def _check_class_type_key_bounds(self: _SymbolResolutionHost, typ: TypeKey) -> None:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_arg_bindings = (
            # Cross-responsibility host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind != TypeKind.CLASS or not typ.name:
            return
        class_def = lookup_class_by_name(typ.name)
        if class_def is None or not class_def.type_params:
            return
        class_name = canonical_class_value_name(typ.name, class_def)
        _ = class_type_arg_bindings(class_name, class_def)

    def _check_function_visible(self: _SymbolResolutionHost, lookup_name: str) -> None:
        qualified_lookup_module_name = (
            # Cross-responsibility host contract.
            self._qualified_lookup_module_name  # pyright: ignore[reportPrivateUsage]
        )
        module_dependencies = (
            # Cross-responsibility host contract.
            self._module_dependencies  # pyright: ignore[reportPrivateUsage]
        )
        if self.current_module is None or "." not in lookup_name:
            return
        module_name = qualified_lookup_module_name(lookup_name)
        if module_name == self.current_module:
            return
        current = self.modules.get(self.current_module)
        if current is not None and module_name in module_dependencies(current):
            return
        raise TypeFlowError(
            f"module '{self.current_module}' cannot access '{lookup_name}' without import"
        )

    def _qualified_lookup_module_name(
        self: _SymbolResolutionHost, lookup_name: str
    ) -> str:
        for module_name in sorted(self.modules, key=len, reverse=True):
            if lookup_name == module_name or lookup_name.startswith(f"{module_name}."):
                return module_name
        return lookup_name.split(".", 1)[0]

    def _module_dependencies(
        self: _SymbolResolutionHost, module: ModuleDef
    ) -> tuple[str, ...]:
        return module_import_dependencies(module, self.modules)

    def _validate_class_inheritance(self: _SymbolResolutionHost) -> None:
        class_defs = (
            # Cross-responsibility host contract.
            self._class_defs  # pyright: ignore[reportPrivateUsage]
        )
        class_mro = (
            # Cross-responsibility host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        for class_def in class_defs():
            _ = class_mro(class_def)
