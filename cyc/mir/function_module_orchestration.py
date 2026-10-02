"""模块 lowering 编排。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

from cyc.hir.symbol_identity import function_owner_symbol_name, set_function_owner

__all__: list[str] = [
    "FunctionModuleOrchestrationMixin",
    "MirModuleLoweringOrchestrator",
]

from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.class_layout import ordered_class_field_names
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListType,
    HirModule,
    HirNode,
    HirProtocol,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirModule
from cyc.mir.module_abi import MirCallableAbiMetadata


@dataclass(slots=True)
class MirModuleLoweringOrchestrator:
    """拥有 MIR 模块 lowering 的稳定阶段顺序。"""

    host: FunctionLoweringHost

    def run(self, hir_module: HirModule) -> MirModule:
        """按准备、声明、function-value 补集和收尾顺序生成 MIR。"""

        self.host._prepare_module_lowering(hir_module)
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
        self.host._lower_module_declarations(hir_module, mir)
        self.host._lower_module_function_values(hir_module, mir)
        self.host._finalize_module_lowering(mir)
        return mir


class FunctionModuleOrchestrationMixin:
    """封装 module_surface 相关的 MIR lowering 行为。"""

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
        """安装模块级 class、dependency、lifecycle 与 vref lowering 状态。"""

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
        self._prepare_vref_callable_param_abi_metadata(hir_module)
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
                runtime_vref_method_names=self._collect_runtime_vref_method_names(
                    hir_module
                ),
                runtime_vref_reachable_method_names=(
                    self._collect_runtime_vref_reachable_method_names(hir_module)
                ),
            )
        )

    def lower_module(self: FunctionLoweringHost, hir_module: HirModule) -> MirModule:
        """把完成语义分析的 HIR 模块降低为 MIR。

        Args:
            hir_module: 待降低的 HIR 模块。

        Returns:
            保持函数、生命周期与 ABI 元数据的 MIR 模块。
        """

        return MirModuleLoweringOrchestrator(self).run(hir_module)

    def _lower_module_function_values(
        self: FunctionLoweringHost,
        hir_module: HirModule,
        mir: MirModule,
    ) -> None:
        """补齐逃逸 function-value 目标并避免重复 lowering。"""

        # Step 1: 普通声明在 mir.functions，本地函数在遍历外层函数时先进入
        # _nested_functions。function-value 补集必须同时看见两者，否则逃逸的
        # 本地函数会被再次 lowering，并产生同名 ABI 定义。
        lowered_function_names = {
            func.name for func in (*mir.functions, *self._nested_functions)
        }
        for target in self._collect_function_value_targets(hir_module):
            lowered_name = self._lowered_function_name(target)
            if lowered_name in lowered_function_names:
                continue
            if self._module_function_lowering_should_skip(target):
                continue
            if self._should_externalize_imported_dependency(target):
                self._append_external_function_declaration(target, mir)
            else:
                mir.functions.append(self._lower_function(target))
            lowered_function_names.add(lowered_name)

    def _finalize_module_lowering(
        self: FunctionLoweringHost,
        mir: MirModule,
    ) -> None:
        """追加 module lifecycle、nested functions 与 type-object ABI 表。"""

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
    ) -> None:
        """降低顶层 function/class/protocol 与 namespace class 声明。"""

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
                mir_func = self._lower_function(decl)
                mir.functions.append(mir_func)
            elif isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                if self._should_externalize_imported_dependency(decl):
                    self._declare_external_class_methods_once(decl, mir)
                    continue
                self._lower_class_once(decl, mir)
            elif isinstance(decl, HirProtocol):
                self._lower_protocol_defaults(decl, mir)
        for decl in self._iter_namespace_class_declarations(hir_module):
            if self._is_generic_class_template(decl):
                continue
            if self._should_externalize_imported_dependency(decl):
                self._declare_external_class_methods_once(decl, mir)
                continue
            self._lower_class_once(decl, mir)

    def _should_externalize_imported_dependency(
        self: FunctionLoweringHost,
        decl: HirNode,
    ) -> bool:
        if not (self)._externalize_imported_dependencies:
            return False
        if decl.provenance.imported_dependency:
            return True
        origin_module = decl.provenance.origin_module_name
        return origin_module is not None and origin_module != (self)._module_name

    def _collect_external_dependency_value_type_origins(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> dict[str, str]:
        origins: dict[str, str] = {}

        def collect_type(
            typ: HirType | None,
            *,
            origin_module: str | None,
            in_runtime_container: bool = False,
        ) -> None:
            typ = self._canonical_type(typ)
            if typ is None or origin_module is None:
                return
            if isinstance(typ, HirUnresolvedType):
                if (
                    in_runtime_container
                    and typ.name
                    not in {
                        "int8",
                        "int16",
                        "int32",
                        "int64",
                        "uint8",
                        "uint16",
                        "uint32",
                        "uint64",
                        "float32",
                        "float64",
                        "bool",
                        "str",
                        "None",
                        "NoneType",
                        "ExceptionRecord",
                        "slice",
                    }
                    and "." not in typ.name
                ):
                    _ = origins.setdefault(typ.name, origin_module)
                return
            if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
                collect_type(
                    typ.inner,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                )
                return
            if isinstance(typ, HirArrayType):
                collect_type(
                    typ.inner,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                )
                return
            if isinstance(typ, (HirListType, HirSetType)):
                collect_type(
                    typ.inner, origin_module=origin_module, in_runtime_container=True
                )
                return
            if isinstance(typ, HirDictType):
                collect_type(
                    typ.key, origin_module=origin_module, in_runtime_container=True
                )
                collect_type(
                    typ.value, origin_module=origin_module, in_runtime_container=True
                )
                return
            if isinstance(typ, HirTupleType):
                for element in typ.elements:
                    collect_type(
                        element,
                        origin_module=origin_module,
                        in_runtime_container=in_runtime_container,
                    )
                return
            if is_variant_family_type(typ):
                for member in typ.members:
                    collect_type(
                        member,
                        origin_module=origin_module,
                        in_runtime_container=in_runtime_container,
                    )
                return
            if isinstance(typ, HirFuncType):
                collect_type(
                    typ.return_type,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                )
                for param in typ.params:
                    collect_type(
                        param,
                        origin_module=origin_module,
                        in_runtime_container=in_runtime_container,
                    )

        for decl in hir_module.declarations:
            if not isinstance(
                decl, HirFunction
            ) or not self._should_externalize_imported_dependency(decl):
                continue
            origin_module = decl.provenance.origin_module_name
            collect_type(
                self._function_effective_return_type(decl), origin_module=origin_module
            )
            for param in (decl).params or []:
                collect_type(
                    param.type_annotation or (param).resolved_type,
                    origin_module=origin_module,
                )
        return origins

    def _append_external_function_declaration(
        self: FunctionLoweringHost, func: HirFunction, mir: MirModule
    ) -> None:
        mf = self._function_signature(func)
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
