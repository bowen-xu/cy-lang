"""TypeFlow engine state and declaration initialization responsibilities."""

from __future__ import annotations

__all__ = ["EngineInitialization", "EngineInitializationHost"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol

from typeflow.classes import (
    ClassDef,
    InterfaceDef,
)
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_model import EffectContext
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    ModuleDef,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
)


class _EngineInitializationHost(Protocol):
    """Declare composition root state and collaborators accessed during initialization."""

    policy: TypeFlowPolicy
    max_variant_members: int
    max_loop_iterations: int
    max_static_iter_entries: int
    max_summary_iterations: int
    max_generic_specializations: int
    classes: dict[str, ClassDef]
    _classes_by_short_name: dict[str, list[ClassDef]]
    _classes_by_qualified_name: dict[str, ClassDef]
    interfaces: dict[str, InterfaceDef]
    _interfaces_by_short_name: dict[str, list[InterfaceDef]]
    _interfaces_by_qualified_name: dict[str, InterfaceDef]
    modules: dict[str, ModuleDef]
    type_resolver: TypeAliasResolver
    current_module: str | None
    _module_envs: dict[str, TypeEnv]
    _initializing_module_globals: bool
    functions: dict[str, list[FunctionDef]]
    _summaries: dict[FunctionKey, FunctionSummary]
    _seeded_summary_keys: set[FunctionKey]
    _active_summaries: set[FunctionKey]
    _generic_specializations: dict[tuple[object, ...], set[tuple[object, ...]]]
    _allocation_sites: dict[object, str]
    _next_allocation_site: int
    _container_sites: dict[int, str]
    _next_container_site: int
    _lambda_sites: dict[int, str]
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]
    _lambda_captures: dict[str, frozenset[str]]
    _next_lambda_site: int
    _effect_stack: list[EffectContext]
    _effect_escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]]
    _stop_iteration_effect_stack: set[int]
    _static_callable_const_depth: int
    _return_annotation_stack: list[str | None]
    diagnostics: list[str]

    def _combined_type_aliases(
        self, type_aliases: dict[str, str] | None, modules: Iterable[ModuleDef]
    ) -> dict[str, str]: ...

    def _validate_type_aliases(self) -> None: ...

    def _function_lookup_name(self, function: FunctionDef) -> str: ...

    def _register_function(self, name: str, function: FunctionDef) -> None: ...

    def _resolve_import_alias_name(self, name: str) -> str: ...

    def _validate_class_inheritance(self) -> None: ...

    def _validate_interface_inheritance(self) -> None: ...

    def _validate_interface_implementations(self) -> None: ...

    def _class_defs(self) -> tuple[ClassDef, ...]: ...

    def _interface_defs(self) -> tuple[InterfaceDef, ...]: ...

    def _class_with_declaring_module_methods(self, class_def: ClassDef) -> ClassDef: ...

    def _interface_with_declaring_module_methods(
        self, interface: InterfaceDef
    ) -> InterfaceDef: ...

    def _qualified_class_name(self, class_def: ClassDef) -> str: ...

    def _canonical_class_identity_name(self, name: str) -> str: ...

    def _canonical_class_value_name(
        self, class_name: str, class_def: ClassDef
    ) -> str: ...

    def _class_type_base_matches(self, base: str, class_def: ClassDef) -> bool: ...

    def _lookup_class_by_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _lookup_direct_class_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _qualified_interface_name(self, interface: InterfaceDef) -> str: ...

    def _lookup_interface_by_name(
        self, name: str, module: str | None = None
    ) -> InterfaceDef | None: ...

    def _interface_associated_types(
        self, interface_name: str
    ) -> dict[str, str | None]: ...

    def _is_soft_interface_class(self, class_def: ClassDef) -> bool: ...

    def _soft_interface_associated_types(
        self, interface_class: ClassDef
    ) -> dict[str, str | None]: ...

    def _interface_name_matches(self, interface: InterfaceDef, name: str) -> bool: ...

    def _resolve_annotation(self, annotation: str | None) -> str | None: ...

    def _check_storage_hashability(self, storage: str | None) -> None: ...

    def _annotation_mentions_associated_placeholder(
        self, annotation: str, associated_names: set[str], owner_refs: set[str]
    ) -> bool: ...

    def _substitute_annotation(
        self, annotation: str | None, bindings: dict[str, str]
    ) -> str | None: ...

    def _validate_definition_storage_annotations(self) -> None: ...

    def _validate_class_storage_annotations(self, class_def: ClassDef) -> None: ...

    def _validate_interface_storage_annotations(
        self, interface: InterfaceDef
    ) -> None: ...

    def _validate_function_storage_annotations(self, function: FunctionDef) -> None: ...

    def _validate_owner_method_storage_annotations(
        self,
        function: FunctionDef,
        associated_types: dict[str, str | None],
        owner_refs: set[str],
    ) -> None: ...

    def _check_owner_method_storage_hashability(
        self,
        annotation: str | None,
        bindings: dict[str, str],
        associated_names: set[str],
        owner_refs: set[str],
    ) -> None: ...

    def _substitute_owner_associated_annotation(
        self,
        annotation: str,
        bindings: dict[str, str],
        owner_refs: set[str],
    ) -> str: ...


EngineInitializationHost = _EngineInitializationHost


class EngineInitialization:
    """Initialize the TypeFlow policy, declaration index, and type resolution context."""

    def __init__(
        self: _EngineInitializationHost,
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
    ) -> None:
        class_with_declaring_module_methods = (
            # Cross-responsibility host contract.
            self._class_with_declaring_module_methods  # pyright: ignore[reportPrivateUsage]
        )
        interface_with_declaring_module_methods = (
            # Cross-responsibility host contract.
            self._interface_with_declaring_module_methods  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        qualified_interface_name = (
            # Cross-responsibility host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        combined_type_aliases = (
            # Cross-responsibility host contract.
            self._combined_type_aliases  # pyright: ignore[reportPrivateUsage]
        )
        validate_type_aliases = (
            # Cross-responsibility host contract.
            self._validate_type_aliases  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        class_defs = (
            # Cross-responsibility host contract.
            self._class_defs  # pyright: ignore[reportPrivateUsage]
        )
        register_function = (
            # Cross-responsibility host contract.
            self._register_function  # pyright: ignore[reportPrivateUsage]
        )
        function_lookup_name = (
            # Cross-responsibility host contract.
            self._function_lookup_name  # pyright: ignore[reportPrivateUsage]
        )
        validate_class_inheritance = (
            # Cross-responsibility host contract.
            self._validate_class_inheritance  # pyright: ignore[reportPrivateUsage]
        )
        validate_interface_inheritance = (
            # Cross-responsibility host contract.
            self._validate_interface_inheritance  # pyright: ignore[reportPrivateUsage]
        )
        validate_interface_implementations = (
            # Cross-responsibility host contract.
            self._validate_interface_implementations  # pyright: ignore[reportPrivateUsage]
        )
        validate_definition_storage_annotations = (
            # Cross-responsibility host contract.
            self._validate_definition_storage_annotations  # pyright: ignore[reportPrivateUsage]
        )
        self.policy: TypeFlowPolicy = policy or TypeFlowPolicy.research()
        self.max_variant_members: int = (
            self.policy.max_variant_members if policy else max_variant_members
        )
        self.max_loop_iterations: int = (
            self.policy.max_loop_iterations if policy else max_loop_iterations
        )
        self.max_static_iter_entries: int = self.policy.max_union_combinations
        self.max_summary_iterations: int = max_summary_iterations
        self.max_generic_specializations: int = (
            self.policy.max_generic_specializations
            if policy
            else max_generic_specializations
        )
        prepared_classes = tuple(
            class_with_declaring_module_methods(class_def) for class_def in classes
        )
        self.classes: dict[str, ClassDef] = {
            qualified_class_name(class_def): class_def for class_def in prepared_classes
        }
        # Cross-responsibility host contract.
        self._classes_by_short_name: dict[str, list[ClassDef]] = {}  # pyright: ignore[reportPrivateUsage]
        for class_def in self.classes.values():
            # Cross-responsibility host contract.
            self._classes_by_short_name.setdefault(class_def.name, []).append(class_def)  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        self._classes_by_qualified_name: dict[str, ClassDef] = {}  # pyright: ignore[reportPrivateUsage]
        for class_def in self.classes.values():
            qualified = qualified_class_name(class_def)
            if qualified != class_def.name:
                # Cross-responsibility host contract.
                self._classes_by_qualified_name[qualified] = class_def  # pyright: ignore[reportPrivateUsage]
            elif "." in class_def.name:
                # Cross-responsibility host contract.
                self._classes_by_qualified_name[class_def.name] = class_def  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        for short_name, matches in self._classes_by_short_name.items():  # pyright: ignore[reportPrivateUsage]
            if len(matches) == 1 and short_name not in self.classes:
                self.classes[short_name] = matches[0]
        prepared_interfaces = tuple(
            interface_with_declaring_module_methods(interface)
            for interface in interfaces
        )
        self.interfaces: dict[str, InterfaceDef] = {
            qualified_interface_name(interface): interface
            for interface in prepared_interfaces
        }
        # Cross-responsibility host contract.
        self._interfaces_by_short_name: dict[str, list[InterfaceDef]] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        interfaces_by_short_name = self._interfaces_by_short_name  # pyright: ignore[reportPrivateUsage]  # Cross-responsibility contract
        for interface in self.interfaces.values():
            interfaces_by_short_name.setdefault(interface.name, []).append(interface)
        # Cross-responsibility host contract.
        self._interfaces_by_qualified_name: dict[str, InterfaceDef] = {}  # pyright: ignore[reportPrivateUsage]
        for interface in self.interfaces.values():
            qualified = qualified_interface_name(interface)
            if qualified != interface.name:
                # Cross-responsibility host contract.
                self._interfaces_by_qualified_name[qualified] = interface  # pyright: ignore[reportPrivateUsage]
            elif "." in interface.name:
                # Cross-responsibility host contract.
                self._interfaces_by_qualified_name[interface.name] = interface  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        for short_name, matches in self._interfaces_by_short_name.items():  # pyright: ignore[reportPrivateUsage]
            if len(matches) == 1 and short_name not in self.interfaces:
                self.interfaces[short_name] = matches[0]
        self.modules: dict[str, ModuleDef] = {module.name: module for module in modules}
        self.type_resolver: TypeAliasResolver = TypeAliasResolver(
            combined_type_aliases(type_aliases, self.modules.values())
        )
        self.current_module: str | None = None
        validate_type_aliases()
        # Cross-responsibility host contract.
        self._module_envs: dict[str, TypeEnv] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        self._initializing_module_globals: bool = False  # pyright: ignore[reportPrivateUsage]
        self.functions: dict[str, list[FunctionDef]] = {}
        # Cross-responsibility host contract.
        self._summaries: dict[FunctionKey, FunctionSummary] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        self._seeded_summary_keys: set[FunctionKey] = set()  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        self._active_summaries: set[FunctionKey] = set()  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._generic_specializations: dict[  # pyright: ignore[reportPrivateUsage]
            tuple[object, ...], set[tuple[object, ...]]
        ] = {}
        # Cross-concern host contract.
        self._allocation_sites: dict[object, str] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._next_allocation_site: int = 0  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._container_sites: dict[int, str] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._next_container_site: int = 0  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._lambda_sites: dict[int, str] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._lambda_captures: dict[str, frozenset[str]] = {}  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._next_lambda_site: int = 0  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._effect_stack: list[EffectContext] = []  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._effect_escape_site_contexts: dict[  # pyright: ignore[reportPrivateUsage]
            int, tuple[str, AbstractValue, TypeEnv]
        ] = {}
        # Cross-concern host contract.
        self._stop_iteration_effect_stack: set[int] = set()  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._static_callable_const_depth: int = 0  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        self._return_annotation_stack: list[str | None] = []  # pyright: ignore[reportPrivateUsage]
        self.diagnostics: list[str] = []
        for class_def in class_defs():
            for method in class_def.methods:
                register_function(f"{class_def.name}.{method.name}", method)
        for function in functions:
            register_function(function_lookup_name(function), function)
        for module in modules:
            for function in module.functions:
                module_function = (
                    function
                    if function.module == module.name
                    else replace(function, module=module.name)
                )
                register_function(
                    function_lookup_name(module_function), module_function
                )
        validate_class_inheritance()
        validate_interface_inheritance()
        validate_interface_implementations()
        validate_definition_storage_annotations()

    def _class_defs(self: _EngineInitializationHost) -> tuple[ClassDef, ...]:
        result: list[ClassDef] = []
        seen: set[int] = set()
        for class_def in self.classes.values():
            key = id(class_def)
            if key not in seen:
                result.append(class_def)
                seen.add(key)
        return tuple(result)

    def _interface_defs(self: _EngineInitializationHost) -> tuple[InterfaceDef, ...]:
        result: list[InterfaceDef] = []
        seen: set[int] = set()
        for interface in self.interfaces.values():
            key = id(interface)
            if key not in seen:
                result.append(interface)
                seen.add(key)
        return tuple(result)

    def _class_with_declaring_module_methods(
        self: _EngineInitializationHost, class_def: ClassDef
    ) -> ClassDef:
        if class_def.module is None:
            return class_def
        methods = tuple(
            method
            if method.module is not None
            else replace(method, module=class_def.module)
            for method in class_def.methods
        )
        return (
            class_def
            if methods == class_def.methods
            else replace(class_def, methods=methods)
        )

    def _interface_with_declaring_module_methods(
        self: _EngineInitializationHost, interface: InterfaceDef
    ) -> InterfaceDef:
        if interface.module is None:
            return interface
        methods = tuple(
            method
            if method.module is not None
            else replace(method, module=interface.module)
            for method in interface.methods
        )
        return (
            interface
            if methods == interface.methods
            else replace(interface, methods=methods)
        )

    def _qualified_class_name(
        self: _EngineInitializationHost, class_def: ClassDef
    ) -> str:
        if class_def.module is None or "." in class_def.name:
            return class_def.name
        return f"{class_def.module}.{class_def.name}"

    def _canonical_class_value_name(
        self: _EngineInitializationHost, class_name: str, class_def: ClassDef
    ) -> str:
        qualified_class_name = (
            # Cross-concern host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_base_matches = (
            # Cross-concern host contract.
            self._class_type_base_matches  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-concern host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        qualified = qualified_class_name(class_def)
        if "[" in class_name and class_name.endswith("]"):
            base, raw_args = class_name.split("[", 1)
            if class_type_base_matches(base, class_def):
                return f"{qualified}[{raw_args}"
        if "__" in class_name:
            base, raw_args = class_name.split("__", 1)
            if class_type_base_matches(base, class_def):
                return f"{qualified}__{raw_args}"
        if lookup_class_by_name(class_name) is class_def:
            return qualified
        return class_name

    def _class_type_base_matches(
        self: _EngineInitializationHost, base: str, class_def: ClassDef
    ) -> bool:
        canonical_class_identity_name = (
            # Cross-concern host contract.
            self._canonical_class_identity_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-concern host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        return (
            canonical_class_identity_name(base)
            == canonical_class_identity_name(class_def.name)
            or lookup_class_by_name(base) is class_def
        )

    def _lookup_class_by_name(
        self: _EngineInitializationHost, name: str, module: str | None = None
    ) -> ClassDef | None:
        resolve_import_alias_name = (
            # Cross-concern host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_direct_class_name = (
            # Cross-concern host contract.
            self._lookup_direct_class_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_identity_name = (
            # Cross-concern host contract.
            self._canonical_class_identity_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-concern host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        name = resolve_import_alias_name(name)
        direct = lookup_direct_class_name(name, module=module)
        if direct is not None:
            return direct
        if "[" in name and name.endswith("]"):
            concrete = lookup_direct_class_name(
                canonical_class_identity_name(name), module=module
            )
            if concrete is not None:
                return concrete
        parsed_name: TypeKey | None = None
        try:
            parsed_name = parse_type(name)
        except ValueError:
            parsed_name = None
        if (
            parsed_name is not None
            and parsed_name.kind == TypeKind.CLASS
            and parsed_name.name
        ):
            generic_base = (
                parsed_name.name.split("[", 1)[0] if "[" in parsed_name.name else None
            )
            if parsed_name.args:
                generic_base = parsed_name.name
            generic = (
                lookup_class_by_name(generic_base, module=module)
                if generic_base
                else None
            )
            if generic is not None:
                return generic
        if "__" in name:
            generic_base = name.split("__", 1)[0]
            generic = lookup_class_by_name(generic_base, module=module)
            if generic is not None:
                return generic
        return None

    def _lookup_direct_class_name(
        self: _EngineInitializationHost, name: str, module: str | None = None
    ) -> ClassDef | None:
        classes_by_qualified_name = (
            # Cross-concern host contract.
            self._classes_by_qualified_name  # pyright: ignore[reportPrivateUsage]
        )
        classes_by_short_name = (
            # Cross-concern host contract.
            self._classes_by_short_name  # pyright: ignore[reportPrivateUsage]
        )
        direct = self.classes.get(name)
        if direct is not None:
            return direct
        qualified = classes_by_qualified_name.get(name)
        if qualified is not None:
            return qualified
        if module is not None and "." not in name:
            qualified = classes_by_qualified_name.get(f"{module}.{name}")
            if qualified is not None:
                return qualified
        if self.current_module is not None and "." not in name:
            qualified = classes_by_qualified_name.get(f"{self.current_module}.{name}")
            if qualified is not None:
                return qualified
        matches = classes_by_short_name.get(name, ())
        if len(matches) == 1:
            return matches[0]
        return None

    def _qualified_interface_name(
        self: _EngineInitializationHost, interface: InterfaceDef
    ) -> str:
        if interface.module is None or "." in interface.name:
            return interface.name
        return f"{interface.module}.{interface.name}"

    def _lookup_interface_by_name(
        self: _EngineInitializationHost, name: str, module: str | None = None
    ) -> InterfaceDef | None:
        resolve_import_alias_name = (
            # Cross-concern host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        interfaces_by_qualified_name = (
            # Cross-concern host contract.
            self._interfaces_by_qualified_name  # pyright: ignore[reportPrivateUsage]
        )
        interfaces_by_short_name = (
            # Cross-concern host contract.
            self._interfaces_by_short_name  # pyright: ignore[reportPrivateUsage]
        )
        name = resolve_import_alias_name(name)
        direct = self.interfaces.get(name)
        if direct is not None:
            return direct
        qualified = interfaces_by_qualified_name.get(name)
        if qualified is not None:
            return qualified
        if module is not None and "." not in name:
            qualified = interfaces_by_qualified_name.get(f"{module}.{name}")
            if qualified is not None:
                return qualified
        if self.current_module is not None and "." not in name:
            qualified = interfaces_by_qualified_name.get(
                f"{self.current_module}.{name}"
            )
            if qualified is not None:
                return qualified
        matches = interfaces_by_short_name.get(name, ())
        if len(matches) == 1:
            return matches[0]
        return None

    def _interface_name_matches(
        self: _EngineInitializationHost, interface: InterfaceDef, name: str
    ) -> bool:
        qualified_interface_name = (
            # Cross-concern host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-concern host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        if interface.name == name or qualified_interface_name(interface) == name:
            return True
        target = lookup_interface_by_name(name)
        return target is interface

    def _validate_definition_storage_annotations(
        self: _EngineInitializationHost,
    ) -> None:
        # Cross-concern host contract.
        class_defs = (
            # Cross-concern host contract.
            self._class_defs  # pyright: ignore[reportPrivateUsage]
        )
        validate_class_storage_annotations = (
            # Cross-concern host contract.
            self._validate_class_storage_annotations  # pyright: ignore[reportPrivateUsage]
        )
        interface_defs = (
            # Cross-concern host contract.
            self._interface_defs  # pyright: ignore[reportPrivateUsage]
        )
        validate_interface_storage_annotations = (
            # Cross-concern host contract.
            self._validate_interface_storage_annotations  # pyright: ignore[reportPrivateUsage]
        )
        validate_function_storage_annotations = (
            # Cross-concern host contract.
            self._validate_function_storage_annotations  # pyright: ignore[reportPrivateUsage]
        )
        owner_method_ids: set[int] = set()
        for class_def in class_defs():
            validate_class_storage_annotations(class_def)
            owner_method_ids.update(id(method) for method in class_def.methods)
        for interface in interface_defs():
            validate_interface_storage_annotations(interface)
            owner_method_ids.update(id(method) for method in interface.methods)
        seen: set[int] = set()
        for overloads in self.functions.values():
            for function in overloads:
                key = id(function)
                if key in seen or key in owner_method_ids:
                    continue
                seen.add(key)
                validate_function_storage_annotations(function)

    def _validate_class_storage_annotations(
        self: _EngineInitializationHost, class_def: ClassDef
    ) -> None:
        check_storage_hashability = (
            # Cross-concern host contract.
            self._check_storage_hashability  # pyright: ignore[reportPrivateUsage]
        )
        soft_interface_associated_types = (
            # Cross-concern host contract.
            self._soft_interface_associated_types  # pyright: ignore[reportPrivateUsage]
        )
        is_soft_interface_class = (
            # Cross-concern host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-concern host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        validate_owner_method_storage_annotations = (
            # Cross-responsibility host contract.
            self._validate_owner_method_storage_annotations  # pyright: ignore[reportPrivateUsage]
        )
        previous_module = self.current_module
        self.current_module = class_def.module
        try:
            for field in class_def.fields:
                check_storage_hashability(field.annotation)
            for associated_type in (class_def.associated_types or {}).values():
                check_storage_hashability(associated_type)
            associated_types = (
                soft_interface_associated_types(class_def)
                if is_soft_interface_class(class_def)
                else (class_def.associated_types or {})
            )
            owner_refs = {class_def.name, qualified_class_name(class_def), "Self"}
            for method in class_def.methods:
                validate_owner_method_storage_annotations(
                    method, associated_types, owner_refs
                )
        finally:
            self.current_module = previous_module

    def _validate_interface_storage_annotations(
        self: _EngineInitializationHost, interface: InterfaceDef
    ) -> None:
        check_storage_hashability = (
            # Cross-responsibility host contract.
            self._check_storage_hashability  # pyright: ignore[reportPrivateUsage]
        )
        interface_associated_types = (
            # Cross-responsibility host contract.
            self._interface_associated_types  # pyright: ignore[reportPrivateUsage]
        )
        qualified_interface_name = (
            # Cross-responsibility host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        validate_owner_method_storage_annotations = (
            # Cross-responsibility host contract.
            self._validate_owner_method_storage_annotations  # pyright: ignore[reportPrivateUsage]
        )
        previous_module = self.current_module
        self.current_module = interface.module
        try:
            for associated_type in (interface.associated_types or {}).values():
                check_storage_hashability(associated_type)
            associated_types = interface_associated_types(
                qualified_interface_name(interface)
            )
            owner_refs = {
                interface.name,
                qualified_interface_name(interface),
                "Self",
            }
            for method in interface.methods:
                validate_owner_method_storage_annotations(
                    method, associated_types, owner_refs
                )
        finally:
            self.current_module = previous_module

    def _validate_function_storage_annotations(
        self: _EngineInitializationHost, function: FunctionDef
    ) -> None:
        check_storage_hashability = (
            # Cross-responsibility host contract.
            self._check_storage_hashability  # pyright: ignore[reportPrivateUsage]
        )
        previous_module = self.current_module
        self.current_module = function.module
        try:
            for bound in function.type_param_bounds.values():
                check_storage_hashability(bound)
            for param in function.params:
                check_storage_hashability(param.annotation)
            check_storage_hashability(function.return_annotation)
        finally:
            self.current_module = previous_module

    def _validate_owner_method_storage_annotations(
        self: _EngineInitializationHost,
        function: FunctionDef,
        associated_types: dict[str, str | None],
        owner_refs: set[str],
    ) -> None:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_owner_method_storage_hashability = (
            # Cross-responsibility host contract.
            self._check_owner_method_storage_hashability  # pyright: ignore[reportPrivateUsage]
        )
        bindings = {
            name: resolve_annotation(annotation) or annotation
            for name, annotation in associated_types.items()
            if annotation is not None
        }
        for bound in function.type_param_bounds.values():
            check_owner_method_storage_hashability(
                bound, bindings, set(associated_types), owner_refs
            )
        for param in function.params:
            check_owner_method_storage_hashability(
                param.annotation, bindings, set(associated_types), owner_refs
            )
        check_owner_method_storage_hashability(
            function.return_annotation, bindings, set(associated_types), owner_refs
        )

    def _check_owner_method_storage_hashability(
        self: _EngineInitializationHost,
        annotation: str | None,
        bindings: dict[str, str],
        associated_names: set[str],
        owner_refs: set[str],
    ) -> None:
        if annotation is None:
            return
        substitute_owner_associated_annotation = (
            # Cross-responsibility host contract.
            self._substitute_owner_associated_annotation  # pyright: ignore[reportPrivateUsage]
        )
        annotation_mentions_associated_placeholder = (
            # Cross-responsibility host contract.
            self._annotation_mentions_associated_placeholder  # pyright: ignore[reportPrivateUsage]
        )
        check_storage_hashability = (
            # Cross-responsibility host contract.
            self._check_storage_hashability  # pyright: ignore[reportPrivateUsage]
        )
        resolved = substitute_owner_associated_annotation(
            annotation, bindings, owner_refs
        )
        if annotation_mentions_associated_placeholder(
            resolved, associated_names, owner_refs
        ):
            return
        check_storage_hashability(resolved)

    def _substitute_owner_associated_annotation(
        self: _EngineInitializationHost,
        annotation: str,
        bindings: dict[str, str],
        owner_refs: set[str],
    ) -> str:
        result = annotation
        for name, value in sorted(
            bindings.items(), key=lambda item: len(item[0]), reverse=True
        ):
            for owner_ref in sorted(owner_refs, key=len, reverse=True):
                result = result.replace(f"{owner_ref}.{name}", value)
            if result == name:
                result = value
        if bindings:
            substitute_annotation = (
                # Cross-responsibility host contract.
                self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
            )
            result = substitute_annotation(result, bindings) or result
        return result
