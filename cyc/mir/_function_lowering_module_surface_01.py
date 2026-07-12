"""Function lowering 的 module_surface 职责分片 1。"""

from __future__ import annotations

from cyc.hir.symbol_identity import function_owner_symbol_name, set_function_owner

__all__: list[str] = []

from cyc.mir.functions import (
    HirArrayType,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirListType,
    HirModule,
    HirProtocol,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
    MirModule,
    grounding_for_module,
    is_variant_family_type,
    ordered_class_field_names,
)

class _FunctionLoweringModuleSurface01:
    """封装 module_surface 相关的 MIR lowering 行为。"""

    def _function_effective_return_type(self, func: HirFunction):
        return (
            func.return_type
            or getattr(func, "_return_constraint_type", None)
            or getattr(func, "_surface_return_type", None)
        )

    def _build_class_fields(self, hir_module: HirModule):
        """Pre-scan classes to build field index maps."""
        self._classes = {
            decl.name: decl
            for decl in self._iter_class_surface_declarations(hir_module)
            if isinstance(decl, HirClass)
            and not self._is_generic_class_template(decl)
        }
        self._protocols = {
            decl.name: decl
            for decl in self._iter_class_surface_declarations(hir_module)
            if isinstance(decl, HirProtocol)
        }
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

    def _iter_class_surface_declarations(self, hir_module: HirModule):
        for decl in hir_module.declarations:
            yield decl
            if isinstance(decl, HirModule):
                for nested in decl.declarations:
                    yield nested

    def lower_module(self, hir_module: HirModule) -> MirModule:
        self._module_name = hir_module.name
        self._lowered_class_ids: set[int] = set()
        self._lowered_class_keys: set[tuple[str | None, str]] = set()
        self._grounding = grounding_for_module(hir_module.name)
        self._build_class_fields(hir_module)
        self._external_dependency_value_type_origins = self._collect_external_dependency_value_type_origins(hir_module)
        self._external_dependency_value_type_names = set(self._external_dependency_value_type_origins)
        self._nested_functions = []
        self._lowered_protocol_default_names = set()
        self._module_global_decls = self._collect_module_global_decls(hir_module)
        self._module_lifecycle_zero_cost_enabled = self._module_lifecycle_supports_zero_cost_fast_path(hir_module)
        self._mark_clean_callable_field_storage(hir_module)
        self._prepare_vref_callable_param_abi_metadata(hir_module)
        self._legacy_callable_storage_target_names = self._collect_legacy_callable_storage_target_names(hir_module)
        self._runtime_vref_method_names = self._collect_runtime_vref_method_names(hir_module)
        self._runtime_vref_reachable_method_names = self._collect_runtime_vref_reachable_method_names(hir_module)
        self._type_object_static_witness_tables = []
        self._type_object_constructor_tables = []
        self._type_object_static_witness_table_counter = 0
        self._type_object_constructor_table_counter = 0
        self._external_function_declaration_names = set()
        mir = MirModule(
            name=hir_module.name,
            legacy_callable_storage_target_names=tuple(sorted(self._legacy_callable_storage_target_names)),
            external_dependency_value_type_origins=tuple(sorted(self._external_dependency_value_type_origins.items())),
        )
        mir.global_vars.extend(self._collect_module_globals(hir_module))
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                if getattr(decl, '_owner_class_name', None) or self._is_class_member_alias(decl):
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
        if self._needs_module_lifecycle_functions():
            mir.functions.append(self._lower_module_init_function())
            mir.functions.append(self._lower_module_fini_function())
        mir.functions.extend(self._nested_functions)
        mir.type_object_static_witness_tables.extend(self._type_object_static_witness_tables)
        mir.type_object_constructor_tables.extend(self._type_object_constructor_tables)
        return mir

    def _should_externalize_imported_dependency(self, decl) -> bool:
        if not getattr(self, "_externalize_imported_dependencies", False):
            return False
        if decl.provenance.imported_dependency:
            return True
        origin_module = decl.provenance.origin_module_name
        return origin_module is not None and origin_module != getattr(self, "_module_name", None)

    def _collect_external_dependency_value_type_origins(self, hir_module: HirModule) -> dict[str, str]:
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
                    and typ.name not in {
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
                    origins.setdefault(typ.name, origin_module)
                return
            if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
                collect_type(typ.inner, origin_module=origin_module, in_runtime_container=in_runtime_container)
                return
            if isinstance(typ, HirArrayType):
                collect_type(typ.inner, origin_module=origin_module, in_runtime_container=in_runtime_container)
                return
            if isinstance(typ, (HirListType, HirSetType)):
                collect_type(typ.inner, origin_module=origin_module, in_runtime_container=True)
                return
            if isinstance(typ, HirDictType):
                collect_type(typ.key, origin_module=origin_module, in_runtime_container=True)
                collect_type(typ.value, origin_module=origin_module, in_runtime_container=True)
                return
            if isinstance(typ, HirTupleType):
                for element in typ.elements:
                    collect_type(element, origin_module=origin_module, in_runtime_container=in_runtime_container)
                return
            if is_variant_family_type(typ):
                for member in typ.members:
                    collect_type(member, origin_module=origin_module, in_runtime_container=in_runtime_container)
                return
            if isinstance(typ, HirFuncType):
                collect_type(typ.return_type, origin_module=origin_module, in_runtime_container=in_runtime_container)
                for param in typ.params:
                    collect_type(param, origin_module=origin_module, in_runtime_container=in_runtime_container)

        for decl in hir_module.declarations:
            if not isinstance(decl, HirFunction) or not self._should_externalize_imported_dependency(decl):
                continue
            origin_module = decl.provenance.origin_module_name
            collect_type(self._function_effective_return_type(decl), origin_module=origin_module)
            for param in getattr(decl, "params", []) or []:
                collect_type(
                    param.type_annotation or getattr(param, "resolved_type", None),
                    origin_module=origin_module,
                )
        return origins

    def _append_external_function_declaration(self, func: HirFunction, mir: MirModule) -> None:
        mf = self._function_signature(func)
        mf.is_external_declaration = True
        if mf.name in self._external_function_declaration_names:
            return
        self._external_function_declaration_names.add(mf.name)
        mir.functions.append(mf)

    def _module_function_lowering_should_skip(self, func: HirFunction) -> bool:
        return (
            bool(getattr(func, "_owner_class_name", None) or self._is_class_member_alias(func))
            or self._is_varargs_template(func)
            or self._is_kwargs_template(func)
            or self._is_generic_function_template(func)
            or self._is_union_param_template(func)
            or self._is_class_constraint_param_template(func)
            or self._is_duck_param_template(func)
            or self._is_signature_only_interface(func)
        )

    def _collect_function_value_targets(self, hir_module: HirModule) -> list[HirFunction]:
        targets: list[HirFunction] = []
        seen: set[int] = set()

        def add_expr(expr: HirExpression | None) -> None:
            if expr is None:
                return
            for node in self._walk_expressions(expr):
                target = getattr(node, "_function_value_target", None)
                if isinstance(target, HirFunction) and id(target) not in seen:
                    seen.add(id(target))
                    targets.append(target)

        for func in self._all_runtime_callable_scan_functions(hir_module):
            for param in getattr(func, "params", []) or []:
                add_expr(getattr(param, "default", None))
            for stmt in self._walk_statements(getattr(func, "body", [])):
                for expr in self._stmt_expressions(stmt):
                    add_expr(expr)
        for decl in hir_module.declarations:
            if isinstance(decl, HirVarDecl):
                add_expr(decl.initializer)
        return targets

    def _declare_external_class_methods_once(self, cls: HirClass, mir: MirModule) -> None:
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
