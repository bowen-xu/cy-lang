"""Module lowering orchestration."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

from cyc.hir.symbol_identity import function_owner_symbol_name, set_function_owner

__all__: list[str] = [
    "FunctionModuleOrchestrationMixin",
    "MirModuleLoweringOrchestrator",
]

from cyc.cylib.forced_truncation import (
    is_forced_dynamic_module,
    record_forced_specialization,
)
from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.class_layout import ordered_class_field_names
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirModule,
    HirNode,
    HirProtocol,
    HirType,
    HirVarDecl,
)
from cyc.mir.function_external_dependency_types import (
    collect_external_dependency_value_type_origins,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirModule
from cyc.mir.module_abi import MirCallableAbiMetadata
from cyc.mir.prelude_definition_demand import (
    PreludeDefinitionDemand,
    is_prelude_definition,
)


@dataclass(slots=True)
class MirModuleLoweringOrchestrator:
    """Owns the stable phase ordering for MIR module lowering."""

    host: FunctionLoweringHost

    def run(self, hir_module: HirModule) -> MirModule:
        """Lower a module through preparation, declarations, function values, and finalization.

        The prelude definitions nothing refers to yet are left out along the way. They are the last
        step: the MIR lowered before them decides which of them has to be lowered after all.
        """

        self.host._zero_cost_analysis_cache.clear_module_eligibility()
        try:
            self.host._prepare_module_lowering(hir_module)
            demand = PreludeDefinitionDemand(self.host)
            mir = MirModule(
                name=hir_module.name,
                callable_abi_metadata=MirCallableAbiMetadata(
                    class_callable_field_storage=dict(
                        self.host.function_class_callable_storage
                    ),
                    vref_clean_callable_param_indices=dict(
                        self.host._vref_clean_callable_param_indices
                    ),
                ),
                legacy_callable_storage_target_names=tuple(
                    sorted(self.host._legacy_callable_storage_target_names)
                ),
                external_dependency_value_type_origins=tuple(
                    sorted(self.host._external_dependency_value_type_origins.items())
                ),
            )
            mir.global_vars.extend(self.host._collect_module_globals(hir_module))
            self.host._lower_module_declarations(hir_module, mir, demand)
            self.host._lower_module_function_values(hir_module, mir, demand)
            self.host._finalize_module_lowering(mir)
            demand.resolve(mir)
            return mir
        finally:
            self.host._zero_cost_analysis_cache.clear_module_eligibility()


class FunctionModuleOrchestrationMixin:
    """Encapsulates MIR lowering behavior related to module_surface."""

    def _function_effective_return_type(
        self: FunctionLoweringHost,
        func: HirFunction,
    ) -> HirType | None:
        return (
            func.return_type or func.return_constraint_type or func.surface_return_type
        )

    def _build_class_fields(
        self: FunctionLoweringHost,
        hir_module: HirModule,
    ) -> None:
        """Pre-scan classes to build field index maps."""
        classes = {
            decl.name: decl
            for decl in self._iter_class_surface_declarations(hir_module)
            if isinstance(decl, HirClass) and not self._is_generic_class_template(decl)
        }
        protocols = {
            decl.name: decl
            for decl in self._iter_class_surface_declarations(hir_module)
            if isinstance(decl, HirProtocol)
        }
        module_state = self.capture_function_module_state()
        self.apply_function_module_state(
            replace(module_state, classes=classes, protocols=protocols)
        )
        for decl in self._iter_class_surface_declarations(hir_module):
            if isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                methods: set[str] = set()
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        set_function_owner(member, decl.name)
                        methods.add(member.name)
                        methods.add(function_owner_symbol_name(member))
                field_names = ordered_class_field_names(decl, self._classes)
                fields = {name: idx for idx, name in enumerate(field_names)}
                self._class_fields[decl.name] = fields
                self._class_methods[decl.name] = methods

    def _iter_class_surface_declarations(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> Iterator[HirNode]:
        for decl in hir_module.declarations:
            yield decl
            if isinstance(decl, HirModule):
                yield from decl.declarations

    def _prepare_module_lowering(
        self: FunctionLoweringHost,
        hir_module: HirModule,
    ) -> None:
        """Install module-level class, dependency, lifecycle, and vref lowering state."""

        module_state = self.capture_function_module_state()
        self.apply_function_module_state(
            replace(
                module_state,
                module_name=hir_module.name,
                lowered_class_ids=set(),
                lowered_class_keys=set(),
            )
        )
        execution_state = self.capture_function_execution_state()
        self.apply_function_execution_state(
            replace(execution_state, grounding=grounding_for_module(hir_module.name))
        )
        self._build_class_fields(hir_module)
        external_origins = self._collect_external_dependency_value_type_origins(
            hir_module
        )
        module_state = self.capture_function_module_state()
        self.apply_function_module_state(
            replace(
                module_state,
                external_value_type_origins=external_origins,
                external_value_type_names=set(external_origins),
                nested_functions=[],
                lowered_protocol_default_names=set(),
                module_global_declarations=self._collect_module_global_decls(
                    hir_module
                ),
                lifecycle_zero_cost_enabled=(
                    self._module_lifecycle_supports_zero_cost_fast_path(hir_module)
                ),
            )
        )
        self._mark_clean_callable_field_storage(hir_module)
        # Every vref target of the module is read by the three preparations below; the
        # walk over all declared and expression types is done once and shared.
        vref_target_names = self._collect_runtime_vref_target_names(hir_module)
        self._prepare_vref_callable_param_abi_metadata(hir_module, vref_target_names)
        module_state = self.capture_function_module_state()
        self.apply_function_module_state(
            replace(
                module_state,
                legacy_callable_storage_target_names=(
                    self._collect_legacy_callable_storage_target_names(hir_module)
                ),
                static_witness_tables=[],
                constructor_tables=[],
                static_witness_table_counter=0,
                constructor_table_counter=0,
                external_function_declaration_names=set(),
            )
        )
        module_state = self.capture_function_module_state()
        self.apply_function_module_state(
            replace(
                module_state,
                runtime_vref_method_names=(
                    self._collect_runtime_vref_method_names(vref_target_names)
                ),
                runtime_vref_reachable_method_names=(
                    self._collect_runtime_vref_reachable_method_names(vref_target_names)
                ),
            )
        )

        self._zero_cost_analysis_cache.clear_module_eligibility()
    def lower_module(self: FunctionLoweringHost, hir_module: HirModule) -> MirModule:
        """Lower a semantically analyzed HIR module to MIR.

        Args:
            hir_module: The HIR module to lower.

        Returns:
            The lowered MIR module preserving function, lifecycle, and ABI metadata.
        """

        return MirModuleLoweringOrchestrator(self).run(hir_module)

    def _lower_module_function_values(
        self: FunctionLoweringHost,
        hir_module: HirModule,
        mir: MirModule,
        demand: PreludeDefinitionDemand,
    ) -> None:
        """Complete escaping function-value targets while avoiding duplicate lowering."""

        # Step 1: Regular declarations live in mir.functions; local functions enter
        # _nested_functions while lowering outer functions. Function-value completion must see both,
        # or escaping local functions get re-lowered and emit duplicate ABI symbols.
        lowered_function_names = {
            func.name for func in (*mir.functions, *self._nested_functions)
        }
        for target in self._collect_function_value_targets(hir_module):
            lowered_name = self._lowered_function_name(target)
            if lowered_name in lowered_function_names:
                continue
            if self._module_function_lowering_should_skip(target):
                continue
            if demand.holds(lowered_name):
                # A prelude definition left out at its declaration site: the MIR of the code
                # that takes it as a value names it, so ``resolve()`` lowers it then.
                continue
            if self._should_externalize_imported_dependency(target):
                self._append_external_function_declaration(target, mir)
            else:
                mir_func = self._lower_function(target)
                self._append_lowered_definition(
                    mir,
                    mir_func,
                    internal=is_prelude_definition(target, None),
                )
            lowered_function_names.add(lowered_name)

    def _finalize_module_lowering(
        self: FunctionLoweringHost,
        mir: MirModule,
    ) -> None:
        """Append module lifecycle, nested functions, and type-object ABI tables."""

        if self._needs_module_lifecycle_functions():
            mir.functions.append(self._lower_module_init_function())
            mir.functions.append(self._lower_module_fini_function())
        mir.functions.extend(self._nested_functions)
        mir.type_object_static_witness_tables.extend(
            self._type_object_static_witness_tables
        )
        mir.type_object_constructor_tables.extend(self._type_object_constructor_tables)
    def _lower_module_declarations(
        self: FunctionLoweringHost,
        hir_module: HirModule,
        mir: MirModule,
        demand: PreludeDefinitionDemand,
    ) -> None:
        """Lower top-level function/class/protocol and namespace class declarations."""

        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                if decl.symbol_identity.owner_name or self._is_class_member_alias(decl):
                    continue
                if self._is_varargs_template(decl):
                    continue
                if self._is_kwargs_template(decl):
                    continue
                if self._is_generic_function_template(decl):
                    continue
                if self._is_union_param_template(decl):
                    continue
                if self._is_class_constraint_param_template(decl):
                    continue
                if self._is_duck_param_template(decl):
                    continue
                if self._is_signature_only_interface(decl):
                    continue
                if self._should_externalize_imported_dependency(decl):
                    self._append_external_function_declaration(decl, mir)
                    continue
                demand.lower_definition(mir, decl, None)
            elif isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                if self._should_externalize_imported_dependency(decl):
                    self._declare_external_class_methods_once(decl, mir)
                    continue
                self._lower_class_once(decl, mir, demand)
            elif isinstance(decl, HirProtocol):
                self._lower_protocol_defaults(decl, mir)
        for decl in self._iter_namespace_class_declarations(hir_module):
            if self._is_generic_class_template(decl):
                continue
            if self._should_externalize_imported_dependency(decl):
                self._declare_external_class_methods_once(decl, mir)
                continue
            self._lower_class_once(decl, mir, demand)

    def _should_externalize_imported_dependency(
        self: FunctionLoweringHost,
        decl: HirNode,
    ) -> bool:
        if isinstance(decl, HirFunction) and decl.provenance.provider_sealed_interface:
            return True
        if decl.provenance.is_std_prelude and not is_forced_dynamic_module("std"):
            # Standard library hot paths lower locally with internal linkage for inlining,
            # while `@interface` methods are caught above and truncated to `std.cylib`.
            return False
        if not (self)._externalize_imported_dependencies:
            return False
        if _is_compile_time_specialization(decl):
            origin_module = decl.provenance.origin_module_name
            if origin_module is not None and is_forced_dynamic_module(origin_module):
                symbol = (
                    self._function_abi_symbol_name(decl)
                    if isinstance(decl, HirFunction)
                    else None
                )
                return record_forced_specialization(decl, self._classes, abi_symbol=symbol)
            # Static rail: providers only ship template payloads for compile-time
            # specializations, so the importer lowers concrete instances locally.
            return False
        if decl.provenance.imported_dependency:
            return True
        origin_module = decl.provenance.origin_module_name
        return origin_module is not None and origin_module != (self)._module_name

    def _collect_external_dependency_value_type_origins(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> dict[str, str]:
        return collect_external_dependency_value_type_origins(self, hir_module)

    def _append_external_function_declaration(
        self: FunctionLoweringHost,
        func: HirFunction,
        mir: MirModule,
        *,
        cls: HirClass | None = None,
    ) -> None:
        mf = self._function_signature(func, cls=cls)
        mf.is_external_declaration = True
        if mf.name in self._external_function_declaration_names:
            return
        self._external_function_declaration_names.add(mf.name)
        mir.functions.append(mf)

    def _module_function_lowering_should_skip(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return (
            bool(func.symbol_identity.owner_name or self._is_class_member_alias(func))
            or self._is_varargs_template(func)
            or self._is_kwargs_template(func)
            or self._is_generic_function_template(func)
            or self._is_union_param_template(func)
            or self._is_class_constraint_param_template(func)
            or self._is_duck_param_template(func)
            or self._is_signature_only_interface(func)
        )

    def _collect_function_value_targets(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> list[HirFunction]:
        targets: list[HirFunction] = []
        seen: set[int] = set()

        def add_expr(expr: HirExpression | None) -> None:
            if expr is None:
                return
            for node in self._walk_expressions(expr):
                target = node.function_value_target
                if isinstance(target, HirFunction) and id(target) not in seen:
                    seen.add(id(target))
                    targets.append(target)

        for func in self._all_runtime_callable_scan_functions(hir_module):
            for param in (func).params or []:
                add_expr((param).default)
            for stmt in self._walk_statements((func).body):
                for expr in self._stmt_expressions(stmt):
                    add_expr(expr)
        for decl in hir_module.declarations:
            if isinstance(decl, HirVarDecl):
                add_expr(decl.initializer)
        return targets

    def _declare_external_class_methods_once(
        self: FunctionLoweringHost, cls: HirClass, mir: MirModule
    ) -> None:
        class_id = id(cls)
        class_key = (cls.provenance.origin_module_name, cls.name)
        if class_id in self._lowered_class_ids or class_key in self._lowered_class_keys:
            return
        self._lowered_class_ids.add(class_id)
        self._lowered_class_keys.add(class_key)
        for member in cls.members:
            if not isinstance(member, HirFunction):
                continue
            if self._is_generic_function_template(member):
                continue
            if self._is_kwargs_template(member):
                continue
            if self._is_union_param_template(member):
                continue
            if self._is_class_constraint_param_template(member):
                continue
            if self._is_duck_param_template(member):
                continue
            if self._is_signature_only_interface(member):
                continue
            mf = self._function_signature(member, cls=cls)
            mf.is_external_declaration = True
            if mf.name in self._external_function_declaration_names:
                continue
            self._external_function_declaration_names.add(mf.name)
            mir.functions.append(mf)


def _is_compile_time_specialization(decl: HirNode) -> bool:
    """Return whether a declaration is a concrete compile-time specialization instance."""

    if isinstance(decl, HirClass):
        return decl.is_generic_class_instance
    if isinstance(decl, HirFunction):
        return any(decl.specialization.is_instance(kind) for kind in FunctionSpecializationKind)
    return False
