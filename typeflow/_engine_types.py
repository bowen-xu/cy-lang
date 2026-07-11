"""符号解析、泛型特化、可赋值性与 widening。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    Any,
    BindingFact,
    ClassDef,
    EffectSet,
    Expr,
    FieldAccess,
    FunctionDef,
    FunctionKey,
    FunctionParam,
    IndexAccess,
    InterfaceDef,
    Iterable,
    ModuleDef,
    Name,
    RefOf,
    SliceExpr,
    TypeEnv,
    TypeFlowError,
    TypeFlowResult,
    TypeKey,
    TypeKind,
    TypeSet,
    UNKNOWN_CONST,
    VariantPolicy,
    _FLOAT_PRIMITIVES,
    _INTEGER_PRIMITIVES,
    _NOT_CREF_PARAM,
    _WIDENED_ALLOC_GENERATION,
    _is_variant_candidate,
    dataclass_fields,
    is_dataclass,
    module_import_dependencies,
    parse_type,
    replace,
    storage_type_from_members,
    type_members_from_storage_type,
)


class _TypeSystemMixin:
    """符号解析、泛型特化、可赋值性与 widening。"""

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
            for imported in self._module_dependencies(current)
            if f"{imported}.{name}" in self.functions
        )
        return matches[0] if len(matches) == 1 else None

    def _static_function_value(self, name: str) -> AbstractValue | None:
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is None:
            return None
        members: list[TypeKey] = []
        callable_ids: list[str] = []
        for index, function in enumerate(self.functions.get(lookup_name, ())):
            param_types = tuple(self._function_value_annotation(function, param.annotation) for param in function.params)
            return_type = self._function_value_annotation(function, function.return_annotation)
            members.append(parse_type(f"callable[[{', '.join(param_types)}], {return_type}]"))
            callable_id = self._static_function_callable_id(lookup_name, index)
            self._lambda_defs[callable_id] = (function, self._function_base_env(function))
            self._lambda_captures[callable_id] = frozenset()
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

    def _static_function_callable_id(self, lookup_name: str, index: int) -> str:
        return f"function:{lookup_name}:{index}"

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
            if current is not None and module_name in self._module_dependencies(current):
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
        return str(self._close_class_defaults_in_type_key(parse_type(normalized)))

    def _close_class_defaults_in_type_key(self, typ: TypeKey) -> TypeKey:
        closed_args = tuple(self._close_class_defaults_in_type_key(arg) for arg in typ.args)
        if typ.kind != TypeKind.CLASS or not typ.name:
            if closed_args == typ.args:
                return typ
            return TypeKey(typ.kind, name=typ.name, args=closed_args, module=typ.module)
        class_name = str(TypeKey(typ.kind, name=typ.name, args=closed_args, module=typ.module))
        class_def = self._lookup_class_by_name(class_name)
        if class_def is None or not class_def.type_params:
            if closed_args == typ.args:
                return typ
            return TypeKey(typ.kind, name=typ.name, args=closed_args, module=typ.module)
        canonical_name = self._canonical_class_value_name(class_name, class_def)
        bindings = self._class_type_arg_bindings(canonical_name, class_def)
        return parse_type(self._closed_class_value_name(canonical_name, class_def, bindings))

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
        self._check_class_type_key_bounds(typ)
        if typ.module is not None:
            module_name = typ.module
        elif typ.name and "." in typ.name:
            module_name = self._qualified_lookup_module_name(typ.name)
        else:
            return
        if module_name == self.current_module:
            return
        current = self.modules.get(self.current_module)
        if current is not None and module_name in self._module_dependencies(current):
            return
        raise TypeFlowError(f"module '{self.current_module}' cannot use type '{typ}' without import")

    def _check_type_key_class_bounds(self, typ: TypeKey) -> None:
        if typ.args:
            for arg in typ.args:
                self._check_type_key_class_bounds(arg)
        self._check_class_type_key_bounds(typ)

    def _check_class_type_key_bounds(self, typ: TypeKey) -> None:
        if typ.kind != TypeKind.CLASS or not typ.name:
            return
        class_def = self._lookup_class_by_name(typ.name)
        if class_def is None or not class_def.type_params:
            return
        class_name = self._canonical_class_value_name(typ.name, class_def)
        self._class_type_arg_bindings(class_name, class_def)

    def _check_function_visible(self, lookup_name: str) -> None:
        if self.current_module is None or "." not in lookup_name:
            return
        module_name = self._qualified_lookup_module_name(lookup_name)
        if module_name == self.current_module:
            return
        current = self.modules.get(self.current_module)
        if current is not None and module_name in self._module_dependencies(current):
            return
        raise TypeFlowError(f"module '{self.current_module}' cannot access '{lookup_name}' without import")

    def _qualified_lookup_module_name(self, lookup_name: str) -> str:
        for module_name in sorted(self.modules, key=len, reverse=True):
            if lookup_name == module_name or lookup_name.startswith(f"{module_name}."):
                return module_name
        return lookup_name.split(".", 1)[0]

    def _module_dependencies(self, module: ModuleDef) -> tuple[str, ...]:
        return module_import_dependencies(module, self.modules)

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

    def _class_is_subclass(
        self,
        actual_name: str,
        expected_name: str,
        stack: tuple[str, ...] = (),
    ) -> bool:
        class_def = self._lookup_class_by_name(actual_name)
        if class_def is None:
            return False
        actual_surface = self._class_type_surface_name(actual_name, class_def)
        if self._class_type_names_match(actual_surface, expected_name):
            return True
        class_key = self._qualified_class_name(class_def)
        if class_key in stack:
            return False
        bindings = self._class_type_arg_bindings(actual_surface, class_def)
        for base_name in class_def.bases:
            substituted_base = self._substitute_annotation(base_name, bindings) or base_name
            base = self._lookup_class_by_name(substituted_base, module=class_def.module)
            if base is None:
                continue
            base_surface = self._class_type_surface_name(substituted_base, base)
            if self._class_is_subclass(base_surface, expected_name, (*stack, class_key)):
                return True
        return False

    def _class_type_names_match(self, actual_name: str, expected_name: str) -> bool:
        actual_class = self._lookup_class_by_name(actual_name)
        expected_class = self._lookup_class_by_name(expected_name)
        if actual_class is not None and actual_class is expected_class:
            if not actual_class.type_params:
                return True
            if not self._class_type_name_has_explicit_args(expected_name, expected_class):
                return True
            if not self._class_type_name_has_explicit_args(actual_name, actual_class):
                return False
            return (
                self._class_type_surface_name(actual_name, actual_class)
                == self._class_type_surface_name(expected_name, expected_class)
            )
        try:
            return self._type_identity_key(parse_type(actual_name)) == self._type_identity_key(parse_type(expected_name))
        except ValueError:
            return actual_name == expected_name

    def _class_type_surface_name(self, class_name: str, class_def: ClassDef) -> str:
        canonical = self._canonical_class_value_name(class_name, class_def)
        bindings = self._class_type_arg_bindings(canonical, class_def)
        return self._closed_class_value_name(canonical, class_def, bindings)

    def _class_type_name_has_explicit_args(self, class_name: str, class_def: ClassDef) -> bool:
        canonical = self._canonical_class_value_name(class_name, class_def)
        return (
            ("[" in canonical and canonical.endswith("]"))
            or ("__" in canonical and self._class_type_base_matches(canonical.split("__", 1)[0], class_def))
        )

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

    def _class_implements(
        self,
        class_def: ClassDef,
        interface_name: str,
        *,
        class_name: str | None = None,
    ) -> bool:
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
        actual_bindings = self._class_associated_bindings_for_interface(
            class_def,
            target_name,
            class_name=class_name,
        )
        return all(actual_bindings.get(name) == expected for name, expected in required_bindings.items())

    def _class_satisfies_interface(
        self,
        class_def: ClassDef,
        interface_name: str,
        *,
        class_name: str | None = None,
    ) -> bool:
        if self._class_implements(class_def, interface_name, class_name=class_name):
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
            actual_bindings = self._class_associated_bindings_for_interface(
                class_def,
                target_name,
                class_name=class_name,
            )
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
                self._validate_interface_method_signature(
                    class_def,
                    interface_name,
                    requirement,
                    implementation,
                    class_name=class_name,
                )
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

    def _class_type_param_bindings_for_surface(
        self,
        class_def: ClassDef,
        class_name: str | None,
    ) -> dict[str, str]:
        if not class_def.type_params:
            return {}
        if class_name is not None:
            canonical = self._canonical_class_value_name(class_name, class_def)
            bindings = self._class_type_arg_bindings(canonical, class_def)
            if bindings:
                return bindings
        return {name: name for name in class_def.type_params}

    def _substitute_class_type_annotation(
        self,
        annotation: str | None,
        class_bindings: dict[str, str],
    ) -> str | None:
        if annotation is None:
            return None
        if class_bindings:
            substituted = self._substitute_annotation(annotation, class_bindings) or annotation
        else:
            substituted = annotation
        return self._resolve_annotation(substituted) or substituted

    def _class_associated_bindings_for_interface(
        self,
        class_def: ClassDef,
        interface_name: str,
        *,
        class_name: str | None = None,
    ) -> dict[str, str]:
        bindings: dict[str, str] = {}
        for name, annotation in self._interface_associated_types(interface_name).items():
            if annotation is not None:
                bindings[name] = self._resolve_annotation(annotation) or annotation
        for current, class_bindings in self._class_associated_binding_layers(class_def, class_name=class_name):
            for implemented in current.implements:
                implemented_name, implemented_bindings = self._interface_constraint(implemented)
                if self._interface_satisfies(implemented_name, interface_name, actual_module=current.module):
                    bindings.update(
                        {
                            name: self._substitute_class_type_annotation(annotation, class_bindings) or annotation
                            for name, annotation in implemented_bindings.items()
                        }
                    )
            if current.associated_types:
                bindings.update(
                    {
                        name: self._substitute_class_type_annotation(annotation, class_bindings) or annotation
                        for name, annotation in current.associated_types.items()
                    }
                )
        return bindings

    def _class_associated_binding_layers(
        self,
        class_def: ClassDef,
        *,
        class_name: str | None = None,
        stack: tuple[str, ...] = (),
    ) -> tuple[tuple[ClassDef, dict[str, str]], ...]:
        class_key = self._qualified_class_name(class_def)
        if class_key in stack:
            return ()
        class_bindings = self._class_type_param_bindings_for_surface(class_def, class_name)
        layers: list[tuple[ClassDef, dict[str, str]]] = []
        for base_name in class_def.bases:
            substituted_base = self._substitute_annotation(base_name, class_bindings) or base_name
            base = self._lookup_class_by_name(substituted_base, module=class_def.module)
            if base is None:
                continue
            layers.extend(
                self._class_associated_binding_layers(
                    base,
                    class_name=substituted_base,
                    stack=(*stack, class_key),
                )
            )
        layers.append((class_def, class_bindings))
        return tuple(layers)

    def _substitute_associated_annotation(
        self,
        annotation: str | None,
        interface_name: str,
        class_def: ClassDef,
        *,
        class_name: str | None = None,
    ) -> str | None:
        if annotation is None:
            return None
        base_name, _ = self._interface_constraint(interface_name)
        bindings = self._class_associated_bindings_for_interface(
            class_def,
            base_name,
            class_name=class_name,
        )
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
        *,
        class_name: str | None = None,
    ) -> None:
        base_interface_name, _ = self._interface_constraint(interface_name)
        class_bindings = self._class_type_param_bindings_for_surface(class_def, class_name)
        for index, (required_param, implemented_param) in enumerate(zip(requirement.params, implementation.params)):
            required_annotation = self._resolve_annotation(
                self._substitute_associated_annotation(
                    required_param.annotation,
                    interface_name,
                    class_def,
                    class_name=class_name,
                )
            )
            implemented_annotation = self._resolve_annotation(
                self._substitute_class_type_annotation(implemented_param.annotation, class_bindings)
            )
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
            self._substitute_associated_annotation(
                requirement.return_annotation,
                interface_name,
                class_def,
                class_name=class_name,
            )
        )
        implemented_return = self._resolve_annotation(
            self._substitute_class_type_annotation(implementation.return_annotation, class_bindings)
        )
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
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            return FunctionKey(
                name=function.name,
                arg_storage_types=self._arg_storage_signature(args),
                module=function.module,
                param_signature=tuple(self._param_signature_item(param) for param in function.params),
                arg_static_values=self._arg_static_signature(function, args),
            )
        finally:
            self.current_module = previous_module

    def _arg_storage_signature(self, args: list[AbstractValue]) -> tuple[str, ...]:
        return tuple(arg.storage_type or arg.type_set.to_storage_type() for arg in args)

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
            return self._is_potential_lvalue_expr(expr.receiver)
        if isinstance(expr, IndexAccess):
            return self._is_potential_lvalue_expr(expr.receiver)
        return False

    def _narrow_args_for_params(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        allow_owned_to_ref: bool = False,
    ) -> list[AbstractValue] | None:
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            return self._narrow_args_for_params_in_current_module(
                function,
                args,
                allow_owned_to_ref=allow_owned_to_ref,
            )
        finally:
            self.current_module = previous_module

    def _narrow_args_for_params_in_current_module(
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
        invariant_generic_bindings: set[str] = set()
        narrowed: list[AbstractValue] = []
        for param, arg in zip(function.params, args, strict=True):
            param_annotation = self._effective_param_annotation(param, arg)
            if param_annotation is None or arg.type_set.is_top:
                narrowed.append(arg)
                continue
            if type_params and self._annotation_contains_generic(param_annotation, type_params):
                pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param_annotation, module=self.current_module))
                if not self._bind_generic_annotation(
                    pattern,
                    arg.type_set,
                    type_params,
                    generic_bindings,
                    invariant_generic_bindings,
                ):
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
                contained_object_ids=arg.contained_object_ids,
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
            contained_object_ids=arg.contained_object_ids,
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
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            return self._specialize_function_in_current_module(function, args)
        finally:
            self.current_module = previous_module

    def _specialize_function_in_current_module(self, function: FunctionDef, args: list[AbstractValue]) -> FunctionDef:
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
        storage_bindings = self._generic_storage_bindings_with_defaults(function, bindings)
        if not storage_bindings:
            return function
        self._check_generic_default_bounds(function, storage_bindings)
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
            declared_param_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_param_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_maybe_param_field_writes,
                storage_bindings,
            ),
            declared_param_index_writes=self._substitute_declared_index_write_annotations(
                function.declared_param_index_writes,
                storage_bindings,
            ),
            declared_maybe_param_index_writes=self._substitute_declared_index_write_annotations(
                function.declared_maybe_param_index_writes,
                storage_bindings,
            ),
            declared_param_field_index_writes=self._substitute_declared_write_annotations(
                function.declared_param_field_index_writes,
                storage_bindings,
            ),
            declared_maybe_param_field_index_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_writes,
                storage_bindings,
            ),
            declared_param_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_param_index_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_index_field_writes,
                storage_bindings,
            ),
            declared_param_field_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_param_field_index_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_field_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_field_writes,
                storage_bindings,
            ),
            declared_param_contained_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_param_contained_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_contained_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_maybe_param_contained_field_writes,
                storage_bindings,
            ),
            declared_return_field_writes=self._substitute_declared_return_field_specs(
                function.declared_return_field_writes,
                storage_bindings,
            ),
            declared_maybe_return_field_writes=self._substitute_declared_return_field_specs(
                function.declared_maybe_return_field_writes,
                storage_bindings,
            ),
            declared_global_writes=self._substitute_declared_global_write_annotations(
                function.declared_global_writes,
                storage_bindings,
            ),
            declared_maybe_global_writes=self._substitute_declared_global_write_annotations(
                function.declared_maybe_global_writes,
                storage_bindings,
            ),
        )

    def _generic_storage_bindings_with_defaults(
        self,
        function: FunctionDef,
        bindings: dict[str, TypeSet],
    ) -> dict[str, str]:
        storage_bindings = {
            name: binding.to_storage_type()
            for name, binding in bindings.items()
        }
        for name in function.type_params:
            if name in storage_bindings:
                continue
            default = function.type_param_defaults.get(name)
            if default is None:
                continue
            storage_bindings[name] = self._substitute_annotation(default, storage_bindings) or default
        return storage_bindings

    def _check_generic_default_bounds(self, function: FunctionDef, storage_bindings: dict[str, str]) -> None:
        for generic_name, bound in function.type_param_bounds.items():
            binding = storage_bindings.get(generic_name)
            if binding is None:
                continue
            binding_set = TypeSet.from_iterable(self._annotation_members(binding))
            if not self._type_set_assignable_to(binding_set, bound):
                raise TypeFlowError(f"generic default {generic_name}={binding} does not satisfy bound {bound}")

    def _substitute_declared_field_write_annotations(
        self,
        writes: dict[tuple[int, str], str],
        bindings: dict[str, str],
    ) -> dict[tuple[int, str], str]:
        return {
            key: self._substitute_annotation(annotation, bindings) or annotation
            for key, annotation in writes.items()
        }

    def _substitute_declared_global_write_annotations(
        self,
        writes: dict[str, str],
        bindings: dict[str, str],
    ) -> dict[str, str]:
        return {
            name: self._substitute_annotation(annotation, bindings) or annotation
            for name, annotation in writes.items()
        }

    def _substitute_declared_index_write_annotations(
        self,
        writes: dict[tuple[int, object], str],
        bindings: dict[str, str],
    ) -> dict[tuple[int, object], str]:
        return self._substitute_declared_write_annotations(writes, bindings)

    def _substitute_declared_write_annotations(
        self,
        writes: dict[Any, str],
        bindings: dict[str, str],
    ) -> dict[Any, str]:
        return {
            key: self._substitute_annotation(annotation, bindings) or annotation
            for key, annotation in writes.items()
        }

    def _substitute_declared_return_field_specs(
        self,
        writes: dict[str, object],
        bindings: dict[str, str],
    ) -> dict[str, object]:
        return {
            field_name: self._substitute_declared_return_field_spec(spec, bindings)
            for field_name, spec in writes.items()
        }

    def _substitute_declared_return_field_spec(self, spec: object, bindings: dict[str, str]) -> object:
        if isinstance(spec, str):
            return self._substitute_annotation(spec, bindings) or spec
        if not isinstance(spec, dict):
            return spec
        result = dict(spec)
        for key in ("annotation", "type"):
            value = result.get(key)
            if isinstance(value, str):
                result[key] = self._substitute_annotation(value, bindings) or value
        for key in ("fields", "field_writes", "return_field_writes"):
            nested = result.get(key)
            if isinstance(nested, dict):
                result[key] = self._substitute_declared_return_field_specs(nested, bindings)
        return result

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
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        if actual.is_bottom:
            return True
        if actual.is_top:
            return True
        merged = dict(bindings)
        merged_invariant_bindings: set[str] = set(invariant_bindings or ())
        for actual_member in self._generic_actual_members(actual):
            trial = dict(bindings)
            trial_invariant_bindings = set(invariant_bindings or ())
            if not self._bind_generic_member(
                pattern,
                actual_member,
                type_params,
                trial,
                invariant_context=False,
                invariant_bindings=trial_invariant_bindings,
            ):
                return False
            for name, value in trial.items():
                merged[name] = (
                    merged[name].join(value, max_members=self.max_variant_members)
                    if name in merged
                    else value
                )
            merged_invariant_bindings.update(trial_invariant_bindings)
        bindings.update(merged)
        if invariant_bindings is not None:
            invariant_bindings.update(merged_invariant_bindings)
        return True

    def _generic_actual_members(self, actual: TypeSet) -> tuple[TypeKey, ...]:
        members: list[TypeKey] = []
        for member in actual.members:
            if member.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                members.extend(member.args)
            else:
                members.append(member)
        return tuple(members)

    def _bind_generic_member(
        self,
        pattern: TypeKey,
        actual: TypeKey,
        type_params: set[str],
        bindings: dict[str, TypeSet],
        *,
        invariant_context: bool,
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        generic_name = self._generic_name_for_type(pattern, type_params)
        if generic_name is not None:
            if self._callable_generic_name(actual) is not None:
                return True
            value = TypeSet.of(actual)
            if (
                (invariant_context or (invariant_bindings is not None and generic_name in invariant_bindings))
                and generic_name in bindings
                and bindings[generic_name] != value
            ):
                return False
            if invariant_context and invariant_bindings is not None:
                invariant_bindings.add(generic_name)
            bindings[generic_name] = (
                bindings[generic_name].join(value, max_members=self.max_variant_members)
                if generic_name in bindings
                else value
            )
            return True
        if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for option in pattern.args:
                trial = dict(bindings)
                trial_invariant_bindings = set(invariant_bindings or ())
                if self._bind_generic_member(
                    option,
                    actual,
                    type_params,
                    trial,
                    invariant_context=invariant_context,
                    invariant_bindings=trial_invariant_bindings,
                ):
                    bindings.update(trial)
                    if invariant_bindings is not None:
                        invariant_bindings.update(trial_invariant_bindings)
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
                    invariant_bindings=invariant_bindings,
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
        if typ.kind == TypeKind.CLASS and typ.name:
            class_def = self._lookup_class_by_name(typ.name)
            if class_def is not None and class_def.type_params:
                class_name = self._canonical_class_value_name(typ.name, class_def)
                class_bindings = self._class_type_arg_bindings(class_name, class_def)
                if class_bindings:
                    substituted = {
                        name: self._substitute_annotation(annotation, bindings) or annotation
                        for name, annotation in class_bindings.items()
                    }
                    return parse_type(self._closed_class_value_name(class_name, class_def, substituted))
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
        element_value = self._iter_element_value_from_storage(actual, "iterable item")
        return self._value_assignable_to_storage(element_value, expected_element)

    def _coerce_value_for_declared_storage(self, expected: str, actual: AbstractValue) -> AbstractValue:
        if self._empty_container_assignable_to(actual, expected):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(expected)),
                storage_type=expected,
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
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
                contained_object_ids=actual.contained_object_ids,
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
                contained_object_ids=actual.contained_object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                param_ref_targets=actual.param_ref_targets,
                callable_ids=actual.callable_ids,
                origin=f"declared callable storage {expected}",
            )
            return replace(coerced, const_value=actual.const_value)
        if (
            expected_members
            and all(member.kind == TypeKind.CALLABLE for member in expected_members)
            and any(
                member.kind == TypeKind.CALLABLE and self._callable_type_contains_generic(member)
                for member in self._callable_signature_members(actual)
            )
            and self._type_set_assignable_to(actual.type_set, expected)
        ):
            coerced = AbstractValue.from_type_set(
                TypeSet.from_iterable(expected_members),
                storage_type=expected,
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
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
                    object_ids=actual.object_ids,
                    contained_object_ids=actual.contained_object_ids,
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
            contained_object_ids=actual.contained_object_ids,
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
            contained_object_ids=actual.contained_object_ids,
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
            contained_object_ids=actual.contained_object_ids,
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
            contained_object_ids=actual.contained_object_ids,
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
                contained_object_ids=actual.contained_object_ids,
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
                contained_object_ids=actual.contained_object_ids,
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
            contained_object_ids=actual.contained_object_ids,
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
            if class_def is not None and self._class_satisfies_interface(class_def, expected_name, class_name=str(actual_type)):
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
            if class_def is not None and self._class_satisfies_interface(class_def, expected_name, class_name=str(actual_target)):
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
                if not actual_class.type_params:
                    return True
                if not self._class_type_name_has_explicit_args(str(expected_type), expected_class):
                    return True
                if not self._class_type_name_has_explicit_args(str(actual_type), actual_class):
                    return False
                return (
                    self._class_type_surface_name(str(actual_type), actual_class)
                    == self._class_type_surface_name(str(expected_type), expected_class)
                )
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
        actual_type = self._resolve_callable_signature_type(actual_type)
        expected_type = self._resolve_callable_signature_type(expected_type)
        if len(actual_type.args) != len(expected_type.args):
            return False
        if self._callable_type_contains_generic(actual_type):
            return self._generic_callable_assignable_to(actual_type, expected_type)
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

    def _generic_callable_assignable_to(self, actual_type: TypeKey, expected_type: TypeKey) -> bool:
        actual_params = actual_type.args[:-1]
        expected_params = expected_type.args[:-1]
        bindings: dict[str, TypeSet] = {}
        for actual_param, expected_param in zip(actual_params, expected_params, strict=True):
            if not self._bind_callable_generic_member(actual_param, expected_param, bindings, invariant_context=False):
                return False
        actual_return = actual_type.args[-1]
        if self._callable_type_contains_generic(actual_return):
            expected_return = TypeSet.from_iterable(type_members_from_storage_type(expected_type.args[-1]))
            if not self._bind_callable_generic_annotation(actual_return, expected_return, bindings):
                return False
        storage_bindings = {name: binding.to_storage_type() for name, binding in bindings.items()}
        instantiated_params = tuple(
            self._substitute_callable_type_key(param, storage_bindings)
            for param in actual_params
        )
        instantiated_return = self._substitute_callable_type_key(actual_return, storage_bindings)
        if not all(
            self._type_assignable_to(expected_param, instantiated_param)
            for instantiated_param, expected_param in zip(instantiated_params, expected_params, strict=True)
        ):
            return False
        if not self._type_assignable_to(instantiated_return, expected_type.args[-1]):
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

    def _widening_changes_user_visible_env(self, before: TypeEnv, after: TypeEnv) -> bool:
        return self._env_without_binding_versions(before) != self._env_without_binding_versions(after)

    def _env_without_binding_versions(self, env: TypeEnv) -> TypeEnv:
        if not env.reachable:
            return env
        bindings = {
            name: replace(binding, version=0) if binding.version else binding
            for name, binding in env.bindings.items()
        }
        return replace(env, bindings=bindings)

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
