"""TypeFlow 引擎组合入口；具体职责由内部 mixin 模块实现。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    CFGBuilder,
    Call,
    ClassDef,
    ControlFlowGraph,
    ExceptHandler,
    ExceptionRoute,
    Expr,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    InterfaceDef,
    Iterable,
    ModuleDef,
    ModuleSummary,
    NewObject,
    Stmt,
    SummaryStatus,
    TypeAliasResolver,
    TypeEnv,
    TypeFlowError,
    TypeFlowPolicy,
    TypeFlowResult,
    TypeKey,
    TypeKind,
    TypeLiteral,
    UnsafeCast,
    VarDecl,
    _EffectContext,
    deepcopy,
    field,
    parse_type,
    replace,
)
from typeflow._engine_expression import _ExpressionInferenceMixin
from typeflow._engine_control import _ControlFlowMixin
from typeflow._engine_bindings import _BindingFlowMixin
from typeflow._engine_values import _ValueInferenceMixin
from typeflow._engine_refinement import _RefinementMixin
from typeflow._engine_builtins import _BuiltinInferenceMixin
from typeflow._engine_summaries import _SummaryMixin
from typeflow._engine_types import _TypeSystemMixin
from typeflow._engine_stop_iteration import _StopIterationMixin

__all__ = ["TypeFlowEngine", "TypeFlowError", "TypeFlowResult"]


class TypeFlowEngine(
    _ExpressionInferenceMixin,
    _ControlFlowMixin,
    _BindingFlowMixin,
    _ValueInferenceMixin,
    _RefinementMixin,
    _BuiltinInferenceMixin,
    _SummaryMixin,
    _TypeSystemMixin,
    _StopIterationMixin,
):
    """组合 TypeFlow 的分析、推导、摘要、类型与迭代器职责。"""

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
        self._effect_escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]] = {}
        self._stop_iteration_effect_stack: set[int] = set()
        self._static_callable_const_depth = 0
        self._return_annotation_stack: list[str | None] = []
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
        return self.analyze_cfg(statements, initial_env=initial_env)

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
            imports=self._module_dependencies(module),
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
        previous_effect_escape_site_contexts = self._effect_escape_site_contexts
        self._effect_escape_site_contexts = {}
        cfg = self._build_cfg(statements)
        try:
            result = self._analyze_cfg(cfg, initial_env or TypeEnv())
            escape_site_contexts = dict(result.escape_sites)
            escape_site_contexts.update(self._effect_escape_site_contexts)
            final = TypeFlowResult(
                env=result.env,
                return_value=result.returns,
                diagnostics=list(self.diagnostics),
                return_env=result.effect_env,
                return_site_values=dict(result.return_sites),
                return_site_envs=dict(result.return_site_envs),
                escape_site_contexts=escape_site_contexts,
            )
            self._apply_policy(final)
            self._apply_lowering_validation(final)
            final.diagnostics = list(self.diagnostics)
            return final
        finally:
            self._effect_escape_site_contexts = previous_effect_escape_site_contexts

    def _build_cfg(self, statements: list[Stmt]) -> ControlFlowGraph:
        return CFGBuilder(
            self._stop_iteration_carrier_may_raise_stop_iteration,
            self._condition_may_raise_stop_iteration,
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
        if isinstance(value, TypeLiteral):
            return self._static_exception_class_types(value.type_name)
        if isinstance(value, NewObject):
            return self._static_exception_class_types(value.class_name)
        if isinstance(value, Call):
            return self._static_exception_class_types(value.name)
        if isinstance(value, UnsafeCast):
            return self._exception_surface_members_from_types(self._annotation_members(value.target_type))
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
        for imported in self._module_dependencies(module):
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
